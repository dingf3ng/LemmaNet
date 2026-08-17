"""Isabelle backend driven through Isabelle-MCP's PIDE/LSP component.

Isabelle is document-oriented: the proof is text in a theory file and the
prover evaluates it. This adapter therefore works the way the Rocq adapter
does, proving in a private copy and rolling back by re-evaluating a shorter
proof, rather than stepping a REPL.

The `isabelle mcp_server` component ships a prebuilt jar and needs no patched
Isabelle, which is why it is used in place of IsaREPL.
"""

from __future__ import annotations

import asyncio
import re
import tempfile
from pathlib import Path
from typing import Any, Callable, Sequence

from utils.logger import setup_logger
from .isabelle_theory import (
    TheoremRegion, discover_theorem_name, is_terminal_command, locate_theorem,
    render_certificate, render_working_copy, rename_theory,
)
from .prover_backend import (
    BackendCapabilities, Checkpoint, CommandKind, CommandRejectedError, CommandResult,
    ContextEntry, FeedbackSeverity, Goal, GoalId, HelperLemmaCommands, HelperLemmaSpec,
    InvalidCheckpointError, InvalidLifecycleError, LifecycleState, ProofState,
    ProverBackend, ProverFeedback, ProverProtocolError, ProvingContext, QueryResult,
    SavedProofCertificate, TheoremIdentity,
)

logger = setup_logger("IsabelleBackend")

_DEFAULT_LOGIC = "HOL"
_DEFAULT_AUTOMATION = "apply auto"
_WORKING_THEORY = "LemmaNetWorking"
_UNSOUND = re.compile(r"^\s*(?:sorry|oops)\b")
_STRUCTURAL = re.compile(r"^\s*(?:next|\{|\}|\.\.)\s*$")
# `find_theorems` accepts a bare pattern; a leading keyword selects the form.
_QUERY_KEYWORDS = ("name:", "intro", "elim", "dest", "solves", "simp:")


class IsabelleBackend(ProverBackend):
    """Expose Isabelle through the asynchronous backend contract.

    The theorem's source file is never modified. Proving happens in a private
    copy whose theory header is renamed to match its temporary file name, which
    Isabelle requires. Session-qualified imports resolve through the configured
    logic and session directories, so the copy does not have to live beside the
    original.

    Two constraints come from the underlying client and are not hidden here:

    - a session belongs to the event loop that opened it, because the client's
      subprocess transport, reader task, and locks are created there. Drive one
      backend from one `asyncio.run`, as the CLI does; a session cannot be
      opened in one loop and used in another;
    - `isabelle_mcp` keeps one evaluation state per process, so two sessions
      that are live at the same time contend for it. Use one backend at a time
      in a process.
    """

    _capabilities = BackendCapabilities()

    def __init__(
        self,
        *,
        logic: str = _DEFAULT_LOGIC,
        session_dirs: Sequence[str] = (),
        timeout: int = 120,
        automation: str | None = _DEFAULT_AUTOMATION,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._logic = logic
        self._session_dirs = list(session_dirs)
        self._timeout = timeout
        self._automation = automation
        self._client_factory = client_factory
        self._lifecycle = LifecycleState.CREATED
        self._client: Any | None = None
        self._theorem: TheoremIdentity | None = None
        self._source_text: str | None = None
        self._working_text: str | None = None
        self._region: TheoremRegion | None = None
        self._working_path: Path | None = None
        self._temporary_directory: tempfile.TemporaryDirectory[str] | None = None
        self._goals: tuple[Goal, ...] = ()
        self._global_entries: tuple[ContextEntry, ...] = ()
        self._backend_token = object()
        self._session_token: object | None = None
        self._revision = 0
        self._commands: list[str] = []
        self._checkpoints: dict[int, tuple[tuple[str, ...], tuple[Goal, ...]]] = {}

    @property
    def lifecycle(self) -> LifecycleState:
        return self._lifecycle

    @property
    def capabilities(self) -> BackendCapabilities:
        return self._capabilities

    def _require(self, operation: str, *expected: LifecycleState) -> None:
        if self._lifecycle not in expected:
            raise InvalidLifecycleError(operation, self._lifecycle, expected)

    def _build_client(self) -> Any:
        if self._client_factory is not None:
            return self._client_factory(
                logic=self._logic, session_dirs=self._session_dirs
            )
        try:
            from isabelle_mcp import component
            from isabelle_mcp.lsp_client import IsabelleLSPClient
        except ImportError as error:
            raise ProverProtocolError(
                "the isabelle-mcp package is required; run "
                "scripts/provers/setup_isabelle_mcp.sh"
            ) from error
        # Registers the prebuilt Scala component; no Isabelle patch or rebuild.
        component.ensure_component()
        return IsabelleLSPClient(
            logic=self._logic, session_dirs=self._session_dirs
        )

    async def open(self, theorem: TheoremIdentity) -> ProofState:
        self._require("open", LifecycleState.CREATED)
        source = theorem.source.path.resolve()
        if not source.is_file():
            raise ProverProtocolError(f"Isabelle source does not exist: {source}")
        text = source.read_text(encoding="utf-8")
        region = locate_theorem(text, theorem.name)

        temporary_directory = tempfile.TemporaryDirectory(prefix="lemmanet_isabelle_")
        working_path = Path(temporary_directory.name) / f"{_WORKING_THEORY}.thy"
        working_text = rename_theory(text, _WORKING_THEORY)
        self._temporary_directory = temporary_directory
        self._working_path = working_path
        self._source_text = text
        self._working_text = working_text
        self._region = region
        self._theorem = theorem

        client = self._build_client()
        self._client = client
        try:
            await client.start()
            await client.initialize()
            self._session_token = object()
            self._lifecycle = LifecycleState.OPEN
            self._goals, _ = await self._evaluate((), 0)
            state = self._read_state()
            if state.goals == ():
                raise ProverProtocolError(
                    f"theorem {theorem.name!r} reported no goal to prove"
                )
            logger.info(
                "Opened Isabelle theorem %s with logic %s", theorem.name, self._logic
            )
            return state
        except BaseException:
            await self.close()
            raise

    def _write_working_copy(self, commands: Sequence[str]) -> int:
        assert self._working_text is not None and self._region is not None
        assert self._working_path is not None
        text, last_line = render_working_copy(
            self._working_text, self._region, commands
        )
        self._working_path.write_text(text, encoding="utf-8")
        return last_line

    async def _evaluate(
        self, commands: Sequence[str], revision: int
    ) -> tuple[tuple[Goal, ...], tuple[ProverFeedback, ...]]:
        """Write the proof so far, evaluate it, and read back goals and errors.

        This does not change the backend's own state, so a caller can evaluate
        a candidate proof and discard the result.
        """
        from isabelle_mcp.evaluation import evaluate_to, sync_file_locked
        from isabelle_mcp.tools.goal import goal as goal_tool
        from isabelle_mcp.utils import MCPLine

        last_line = self._write_working_copy(commands)
        path = str(self._working_path)
        await asyncio.wait_for(sync_file_locked(self._client, path), self._timeout)
        view = await asyncio.wait_for(
            evaluate_to(self._client, path, last_line), self._timeout
        )
        errors = self._errors(view, last_line)
        state = await asyncio.wait_for(
            goal_tool(self._client, path, MCPLine(last_line)), self._timeout
        )
        goals = tuple(
            Goal(GoalId(f"r{revision}-g{index}"), text)
            for index, text in enumerate(state.subgoals)
        )
        return goals, errors

    def _errors(self, view: Any, last_line: int) -> tuple[ProverFeedback, ...]:
        """Collect errors that belong to the proof commands just evaluated.

        An unfinished proof also makes the theory's closing `end` fail, and
        that error is reported even though the command was never asked for.
        Only errors overlapping the commands themselves reject a command.
        """
        assert self._region is not None
        first_line = self._region.placeholder_line
        feedback = []
        for snapshot in getattr(view, "files", ()) or ():
            for start, end in getattr(snapshot, "errors", ()) or ():
                if end < first_line or start > last_line:
                    continue
                feedback.append(
                    ProverFeedback(
                        getattr(view, "message", "Isabelle reported an error"),
                        FeedbackSeverity.ERROR,
                        f"{start}:{end}",
                    )
                )
        return tuple(feedback)

    def _read_state(self) -> ProofState:
        assert self._theorem is not None
        context = ProvingContext(self._global_entries, ())
        return ProofState(self._theorem, self._goals, context, self._revision)

    async def state(self) -> ProofState:
        self._require("state", LifecycleState.OPEN, LifecycleState.COMPLETE)
        return self._read_state()

    async def apply(self, command: str) -> CommandResult:
        self._require("apply", LifecycleState.OPEN)
        before = self._read_state()
        if not command.strip():
            raise CommandRejectedError(command, before, (
                ProverFeedback("empty command", FeedbackSeverity.ERROR),
            ))
        attempt = self._commands + [command.strip()]
        goals, errors = await self._evaluate(attempt, self._revision + 1)
        if errors:
            # Restore the accepted prefix so a rejection leaves no trace in the
            # working copy, and keep the goals the caller already saw.
            await self._evaluate(self._commands, self._revision)
            raise CommandRejectedError(command, before, errors)
        self._commands = attempt
        self._revision += 1
        self._goals = goals
        state = self._read_state()
        if state.is_complete:
            self._lifecycle = LifecycleState.COMPLETE
        return CommandResult(command, state)

    def classify_command(self, command: str) -> CommandKind:
        normalized = command.strip()
        if _UNSOUND.match(normalized):
            return CommandKind.UNSOUND_COMPLETION
        if _STRUCTURAL.match(normalized):
            return CommandKind.STRUCTURAL
        return CommandKind.PROOF_STEP

    def automation_command(self) -> str | None:
        return self._automation

    def helper_lemma_commands(self, spec: HelperLemmaSpec) -> HelperLemmaCommands:
        """Render an Isabelle `subgoal` scope for an agent-selected lemma.

        `have` inside an apply-script needs a structured proof block, so the
        helper statement is introduced with `subgoal_tac`, which leaves the
        helper goal open and closes when it is discharged.
        """
        return HelperLemmaCommands(
            f'apply (subgoal_tac "{spec.statement}")',
            "prefer 2",
            "apply assumption",
        )

    async def checkpoint(self) -> Checkpoint:
        self._require("checkpoint", LifecycleState.OPEN, LifecycleState.COMPLETE)
        self._checkpoints[self._revision] = (tuple(self._commands), self._goals)
        return Checkpoint(self._backend_token, self._session_token, self._revision)

    async def rollback(self, checkpoint: Checkpoint) -> ProofState:
        self._require("rollback", LifecycleState.OPEN, LifecycleState.COMPLETE)
        valid = (
            checkpoint._backend_token is self._backend_token
            and checkpoint._session_token is self._session_token
            and checkpoint._payload in self._checkpoints
        )
        if not valid:
            raise InvalidCheckpointError("checkpoint is not valid for this session")
        commands, goals = self._checkpoints[checkpoint._payload]
        self._commands = list(commands)
        self._revision = checkpoint._payload
        await self._evaluate(self._commands, self._revision)
        self._goals = goals
        self._lifecycle = (
            LifecycleState.COMPLETE if not goals else LifecycleState.OPEN
        )
        return self._read_state()

    async def query(self, command: str) -> QueryResult:
        """Run one native Isabelle diagnostic command in the proof context.

        Any Isar diagnostic command is accepted, which is the same breadth the
        Rocq backend gives for `Search`/`Print`/`Locate`/`About`/`Check`:

        ==================================  ====================================
        purpose                             Isabelle command
        ==================================  ====================================
        search for a pattern                ``find_theorems "_ + _ = _"``
        search for a constant               ``find_consts "int => int"``
        print a fact's statement            ``thm conjI``
        summarise a named theorem           ``print_statement conjI``
        type-check and elaborate a term     ``term "drop 1 xs"``
        show a type                         ``typ "int list"``
        ==================================  ====================================

        The command is evaluated at the current proof position and then removed,
        so the proof itself is unchanged.
        """
        self._require("query", LifecycleState.OPEN, LifecycleState.COMPLETE)
        before = self._read_state()
        stripped = command.strip()
        if not stripped:
            raise CommandRejectedError(command, before, (
                ProverFeedback("empty query", FeedbackSeverity.ERROR),
            ))
        from isabelle_mcp.evaluation import evaluate_to, sync_file_locked
        from isabelle_mcp.tools.command_output import command_output
        from isabelle_mcp.utils import MCPLine

        last_line = self._write_working_copy(self._commands + [stripped])
        path = str(self._working_path)
        try:
            await asyncio.wait_for(sync_file_locked(self._client, path), self._timeout)
            view = await asyncio.wait_for(
                evaluate_to(self._client, path, last_line), self._timeout
            )
            errors = self._errors(view, last_line)
            if errors:
                raise CommandRejectedError(command, before, errors)
            result = await asyncio.wait_for(
                command_output(self._client, path, MCPLine(last_line)), self._timeout
            )
        finally:
            # Remove the query from the working copy whatever happened.
            await self._evaluate(self._commands, self._revision)
        messages = getattr(result, "messages", ()) or ()
        output = "\n".join(
            getattr(message, "message", "") for message in messages
            if getattr(message, "kind", "") != "state"
        )
        return QueryResult(command, output or "no output")

    async def save_proof(
        self, destination: Path, *, overwrite: bool = False
    ) -> SavedProofCertificate:
        self._require("save_proof", LifecycleState.COMPLETE)
        destination = destination.resolve()
        if destination.exists() and not overwrite:
            raise FileExistsError(destination)
        assert self._source_text is not None and self._region is not None
        assert self._theorem is not None
        # Isabelle requires a theory's name to match its file name, so the
        # certificate is named after where it is saved. Saving under the
        # original file name therefore reproduces the original header.
        certificate = rename_theory(
            render_certificate(
                self._source_text, self._region, tuple(self._commands)
            ),
            destination.stem,
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", dir=destination.parent, delete=False, encoding="utf-8"
        ) as temporary:
            temporary.write(certificate)
            temporary_path = Path(temporary.name)
        try:
            temporary_path.replace(destination)
        finally:
            temporary_path.unlink(missing_ok=True)
        commands = tuple(self._commands)
        if not is_terminal_command(commands[-1] if commands else ""):
            commands = commands + ("done",)
        return SavedProofCertificate(
            self._theorem, destination, "isabelle-source", commands
        )

    async def close(self) -> None:
        client = self._client
        temporary_directory = self._temporary_directory
        self._client = None
        self._temporary_directory = None
        self._working_path = None
        self._checkpoints.clear()
        self._session_token = None
        self._lifecycle = LifecycleState.CLOSED
        if client is not None:
            try:
                await asyncio.wait_for(client.shutdown(), 30)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                # A prover that will not shut down cleanly is killed instead.
                kill = getattr(client, "kill", None)
                if kill is not None:
                    kill()
        if temporary_directory is not None:
            temporary_directory.cleanup()
