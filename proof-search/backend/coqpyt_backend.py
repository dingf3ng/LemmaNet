"""Rocq backend implemented as a compatibility adapter over CoqInterface."""

from __future__ import annotations

import asyncio
import shutil
import tempfile
from pathlib import Path
from typing import Callable
from uuid import uuid4

from .coq_interface import CoqInterface
from .prover_backend import (
    BackendCapabilities, Checkpoint, CommandRejectedError, CommandResult,
    ContextEntry, FeedbackSeverity, Goal, GoalId, InvalidCheckpointError, InvalidLifecycleError,
    LifecycleState, ProofState, ProverBackend, ProverFeedback,
    ProverProtocolError, ProverTimeoutError, ProvingContext, QueryResult,
    SavedProofCertificate, TheoremIdentity,
)


class CoqPytBackend(ProverBackend):
    """Expose CoqInterface through the asynchronous backend contract.

    CoqPyt edits its input file, so this adapter works on a sibling temporary
    copy. The source named by ``TheoremIdentity`` changes only through an
    explicit save to that path.
    """

    _capabilities = BackendCapabilities()

    def __init__(
        self, *, timeout: int = 10,
        interface_factory: Callable[..., CoqInterface] = CoqInterface,
    ) -> None:
        self._timeout = timeout
        self._interface_factory = interface_factory
        self._lifecycle = LifecycleState.CREATED
        self._interface: CoqInterface | None = None
        self._theorem: TheoremIdentity | None = None
        self._working_path: Path | None = None
        self._backend_token = object()
        self._session_token: object | None = None
        self._revision = 0
        self._commands: list[str] = []
        self._checkpoints: dict[int, tuple[int, tuple[str, ...]]] = {}
        self._certificate_finalized = False

    @property
    def lifecycle(self) -> LifecycleState:
        return self._lifecycle

    @property
    def capabilities(self) -> BackendCapabilities:
        return self._capabilities

    def _require(self, operation: str, *expected: LifecycleState) -> None:
        if self._lifecycle not in expected:
            raise InvalidLifecycleError(operation, self._lifecycle, expected)

    async def _run(self, function, *args):
        task = asyncio.create_task(asyncio.to_thread(function, *args))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            try:
                await task
            finally:
                await self.close()
            raise

    async def open(self, theorem: TheoremIdentity) -> ProofState:
        self._require("open", LifecycleState.CREATED)
        source = theorem.source.path.resolve()
        if not source.is_file():
            raise ProverProtocolError(f"Rocq source does not exist: {source}")
        workspace = (theorem.source.workspace or source.parent).resolve()
        working_path = source.parent / f"lemmanet_backend_{uuid4().hex}.v"
        shutil.copyfile(source, working_path)
        interface = self._interface_factory(
            str(working_path), workspace=str(workspace), timeout=self._timeout,
            error_mode="warning"
        )
        self._working_path = working_path
        self._interface = interface
        try:
            loaded = await self._run(interface.load, theorem.name)
            if not loaded:
                message = interface.get_last_error() or f"theorem not found: {theorem.name}"
                if "timeout" in message.lower():
                    raise ProverTimeoutError(message)
                raise ProverProtocolError(message)
            self._theorem = theorem
            self._session_token = object()
            self._lifecycle = LifecycleState.OPEN
            state = self._read_state()
            if state.is_complete:
                self._lifecycle = LifecycleState.COMPLETE
            return state
        except BaseException:
            await self.close()
            raise

    def _goal_entries(self, goal) -> tuple[ContextEntry, ...]:
        entries = []
        for hypothesis in goal.hyps:
            entries.extend(
                ContextEntry(name, hypothesis.ty, hypothesis.definition)
                for name in hypothesis.names
            )
        return tuple(entries)

    def _open_goals(self) -> tuple[Goal, ...]:
        assert self._interface is not None and self._interface.proof_file is not None
        answer = self._interface.proof_file.current_goals
        if answer is None or answer.goals is None:
            return ()
        config = answer.goals
        raw_goals = list(config.goals)
        for left, right in config.stack:
            raw_goals.extend(left)
            raw_goals.extend(right)
        raw_goals.extend(config.shelf)
        raw_goals.extend(config.given_up)
        return tuple(
            Goal(GoalId(f"r{self._revision}-g{index}"), goal.ty,
                 self._goal_entries(goal))
            for index, goal in enumerate(raw_goals)
        )

    def _context(self, goals: tuple[Goal, ...]) -> ProvingContext:
        assert self._interface is not None
        global_entries = tuple(
            ContextEntry(name, getattr(term, "text", str(term)))
            for name, term in self._interface.get_context_terms().items()
        )
        local_entries = goals[0].hypotheses if goals else ()
        return ProvingContext(global_entries, local_entries)

    def _read_state(self) -> ProofState:
        assert self._theorem is not None
        goals = self._open_goals()
        return ProofState(self._theorem, goals, self._context(goals), self._revision)

    async def state(self) -> ProofState:
        self._require("state", LifecycleState.OPEN, LifecycleState.COMPLETE)
        return await self._run(self._read_state)

    async def apply(self, command: str) -> CommandResult:
        self._require("apply", LifecycleState.OPEN)
        if not command.strip():
            before = await self.state()
            raise CommandRejectedError(command, before, (
                ProverFeedback("empty command", FeedbackSeverity.ERROR),
            ))
        before = await self.state()
        assert self._interface is not None
        accepted = await self._run(self._interface.apply_tactic, command)
        if not accepted:
            message = self._interface.get_last_error() or "command rejected by Rocq"
            if "timeout" in message.lower():
                raise ProverTimeoutError(message)
            raise CommandRejectedError(command, before, (
                ProverFeedback(message, FeedbackSeverity.ERROR),
            ))
        self._revision += 1
        self._commands.append(command.strip())
        state = await self.state()
        if state.is_complete:
            self._lifecycle = LifecycleState.COMPLETE
        return CommandResult(command, state)

    async def checkpoint(self) -> Checkpoint:
        self._require("checkpoint", LifecycleState.OPEN, LifecycleState.COMPLETE)
        assert self._interface is not None
        step = self._interface.get_current_step_number()
        self._checkpoints[self._revision] = (step, tuple(self._commands))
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
        step, commands = self._checkpoints[checkpoint._payload]
        assert self._interface is not None
        if not await self._run(self._interface.reset_by_step, step):
            raise ProverProtocolError(
                self._interface.get_last_error() or "Rocq rollback failed"
            )
        self._revision = checkpoint._payload
        self._commands = list(commands)
        self._certificate_finalized = False
        self._lifecycle = LifecycleState.OPEN
        state = await self.state()
        if state.is_complete:
            self._lifecycle = LifecycleState.COMPLETE
        return state

    async def query(self, command: str) -> QueryResult:
        self._require("query", LifecycleState.OPEN, LifecycleState.COMPLETE)
        before = await self.state()
        assert self._interface is not None
        output = await self._run(self._interface.search, command)
        error_prefixes = ("Query error:", "Error executing", "Unsupported query")
        if output.startswith(error_prefixes):
            raise CommandRejectedError(command, before, (
                ProverFeedback(output, FeedbackSeverity.ERROR),
            ))
        return QueryResult(command, output)

    async def save_proof(self, destination: Path, *, overwrite: bool = False
                         ) -> SavedProofCertificate:
        self._require("save_proof", LifecycleState.COMPLETE)
        destination = destination.resolve()
        if destination.exists() and not overwrite:
            raise FileExistsError(destination)
        assert self._interface is not None and self._working_path is not None
        if not self._certificate_finalized:
            if not await self._run(self._interface.apply_tactic, "Qed."):
                raise ProverProtocolError(
                    self._interface.get_last_error() or "Rocq rejected Qed"
                )
            self._certificate_finalized = True
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
        try:
            shutil.copyfile(self._working_path, temporary_path)
            temporary_path.replace(destination)
        finally:
            temporary_path.unlink(missing_ok=True)
        assert self._theorem is not None
        return SavedProofCertificate(
            self._theorem, destination, "rocq-source", tuple(self._commands) + ("Qed.",)
        )

    async def close(self) -> None:
        interface, working_path = self._interface, self._working_path
        self._interface = None
        self._working_path = None
        self._checkpoints.clear()
        self._session_token = None
        self._lifecycle = LifecycleState.CLOSED
        if interface is not None:
            await asyncio.to_thread(interface.close)
        if working_path is not None:
            working_path.unlink(missing_ok=True)
