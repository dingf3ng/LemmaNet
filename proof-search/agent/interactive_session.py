"""Interactive REPL over the asynchronous proof controller."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from agent import visualizer
from agent.proof_controller import ProofController
from backend.prover_backend import ProverBackend
from utils.logger import setup_logger

_COMMANDS = [
    "step",
    "run",
    "tactic ",
    "hint ",
    "rollback",
    "search ",
    "status",
    "tree",
    "explain",
    "help",
    "quit",
]


class InteractiveSessionManager:
    """Coordinate human actions with the same typed backend used by the agent."""

    def __init__(self, controller: ProofController) -> None:
        self.controller = controller
        self.backend: ProverBackend = controller.backend
        self._generator = None
        self._done = False
        self.logger = setup_logger("InteractiveSession")
        self._readline_available = False
        self._history_file: Optional[Path] = None
        self._setup_readline()

    def _setup_readline(self) -> None:
        try:
            import readline
        except ImportError:
            return
        self._readline_available = True
        self._history_file = Path.home() / ".autorocq_history"
        if self._history_file.exists():
            try:
                readline.read_history_file(str(self._history_file))
            except OSError:
                pass
        readline.set_completer(self._completer)
        readline.parse_and_bind("tab: complete")

    def _completer(self, text: str, state: int) -> Optional[str]:
        matches = [command for command in _COMMANDS if command.startswith(text)]
        return matches[state] if state < len(matches) else None

    def _save_readline_history(self) -> None:
        if not self._readline_available or self._history_file is None:
            return
        try:
            import readline

            readline.write_history_file(str(self._history_file))
        except (ImportError, OSError):
            pass

    async def start(self, theorem_name: Optional[str] = None) -> bool:
        if not await self.controller._init_proof_session(theorem_name):
            print("Failed to initialize proof session.")
            return False
        self._generator = self.controller.step_generator()
        self._done = False
        self._display_state()
        print("Interactive mode. Type 'help' for available commands.")
        self._do_help()
        await self._repl()
        self.controller._finish_proof(self.controller._tactics_with_states)
        return self.controller.is_successful

    async def _repl(self) -> None:
        while not self._done:
            try:
                raw = input("autorocq> ").strip()
            except (EOFError, KeyboardInterrupt):
                self._do_quit()
                return
            if not raw:
                continue
            command, _, argument = raw.partition(" ")
            if command == "step":
                await self._do_step()
            elif command == "run":
                await self._do_run()
            elif command == "tactic":
                await self._do_user_tactic(argument.strip())
            elif command == "hint":
                self._do_hint(argument.strip())
            elif command == "rollback":
                try:
                    steps = int(argument.strip()) if argument.strip() else 1
                    if steps <= 0:
                        raise ValueError
                except ValueError:
                    print("Usage: rollback [n]  (n must be positive)")
                    continue
                await self._do_rollback(steps)
            elif command == "search":
                await self._do_search(argument.strip())
            elif command == "status":
                self._display_state()
            elif command == "tree":
                self._do_tree()
            elif command == "explain":
                self._do_explain()
            elif command == "help":
                self._do_help()
            elif command == "quit":
                self._do_quit()
            else:
                print(f"Unknown command: {command!r}")

    async def _do_step(self) -> None:
        result = await self._advance_one()
        if result is None:
            return
        self._report(result)
        if result["type"] != "done":
            self._display_state()

    async def _do_run(self) -> None:
        goals_before = self.controller.goals()
        while not self._done:
            result = await self._advance_one()
            if result is None:
                return
            self._report(result)
            if (
                result["type"] in {"done", "rollback"}
                or result.get("proof_complete")
                or self.controller.goals() != goals_before
            ):
                self._display_state()
                return

    async def _do_user_tactic(
        self, tactic: str, *, silent: bool = False
    ) -> None:
        if not tactic:
            print("Usage: tactic <tactic_string>")
            return
        accepted = await self.controller.apply_user_tactic(tactic)
        if not accepted:
            print(f"Tactic failed: {self.controller.last_error()}")
            return
        if not silent:
            print(f"Tactic applied: {tactic}")
        if self.controller.state.is_complete:
            print("Proof complete.")
            self._done = True
        elif not silent:
            self._display_state()

    def _do_hint(self, hint: str) -> None:
        if not hint:
            print("Usage: hint <text>")
            return
        self.controller._pending_hints.append(hint)
        print("Hint queued for the next agent step.")

    async def _do_rollback(self, steps: int) -> None:
        if not self.controller._tactics_with_states:
            print("No tactics to roll back.")
            return
        if await self.controller.rollback(steps):
            print(f"Rolled back {steps} tactic(s).")
            self._display_state()
        else:
            print(f"Rollback failed: {self.controller.last_error()}")

    async def _do_search(self, command: str) -> None:
        if not command:
            print("Usage: search <native prover query>")
            return
        context_search = self.controller.context_manager.context_search
        if context_search is None:
            print("Context search is disabled in this session.")
            return
        result = await context_search.search(
            command, goal_context=self.controller.goals()
        )
        print(result.content if result and result.content else "No results.")

    def _do_explain(self) -> None:
        print(visualizer.render_explain(self.controller.context_manager))

    def _do_help(self) -> None:
        print("Commands:")
        print("  step              — agent takes one action")
        print("  run               — agent runs until proof state changes")
        print("  tactic <command>  — apply a native prover command")
        print("  hint <text>       — inject guidance into the next agent step")
        print("  rollback [n]      — undo the last n accepted commands")
        print("  search <command>  — run a native context query")
        print("  status            — display the current proof state")
        print("  tree              — display the proof tree")
        print("  explain           — show the last agent action")
        print("  help              — show this help")
        print("  quit              — exit")

    def _do_tree(self) -> None:
        print(visualizer.render_tree(self.controller.proof_tree))

    def _do_quit(self) -> None:
        self._save_readline_history()
        self._done = True

    async def _advance_one(self):
        if self._generator is None or self._done:
            return None
        try:
            result = await anext(self._generator)
        except StopAsyncIteration:
            self._done = True
            return {"type": "done", "success": self.controller.is_successful}
        if result.get("type") == "done" or result.get("proof_complete"):
            self._done = True
        return result

    def _display_state(self) -> None:
        print(visualizer.render_state(self.controller.goals()))

    @staticmethod
    def _report(result) -> None:
        result_type = result.get("type")
        if result_type == "tactic":
            tactic = result.get("tactic", "?")
            success = result.get("success", False)
            print(visualizer.render_action("tactic", tactic, success), end="")
            if success and result.get("proof_complete"):
                print("Proof complete.")
            elif not success:
                print(f"  — {result.get('error', '')}")
        elif result_type == "rollback":
            print(
                f"Agent rolled back {result.get('distance', 0)} step(s)."
                if result.get("success")
                else "Agent rollback failed."
            )
        elif result_type == "done":
            print("Proof complete." if result.get("success") else "Session ended.")
