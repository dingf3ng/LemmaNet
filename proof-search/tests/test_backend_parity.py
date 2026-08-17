"""One contract scenario run against every implemented backend.

The scenario below is backend-independent: it is the same sequence of contract
calls with the same assertions for Rocq, Lean, and Isabelle. Only the native
commands differ, which is the whole point of `ProverBackend` — a caller writes
one code path and chooses a prover.

Each case skips on its own when its prover or benchmark data is absent.
"""

import asyncio
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pytest

from backend.prover_backend import (
    Checkpoint, CommandRejectedError, InvalidCheckpointError,
    InvalidLifecycleError, LifecycleState, ProverBackend, SourceLocation,
    TheoremIdentity,
)

pytestmark = pytest.mark.integration

LEAN_PROJECT = Path(os.environ.get("LEAN_PROJECT_ROOT", "/workspace/NTP4VC/data/why3"))


def run(coroutine):
    return asyncio.run(coroutine)


@dataclass
class ProverCase:
    """One prover's spelling of the shared scenario."""

    name: str
    suffix: str
    source: str
    theorem: str
    branch: str
    bad: str
    closing: tuple[str, ...]
    query: str
    query_contains: str
    build: Callable[[], ProverBackend]
    workspace: Callable[[Path], Path]
    require: Callable[[], None]
    setup: tuple[str, ...] = ()
    initial_goals: int = 1
    branched_goals: int = 2


def rocq_case() -> ProverCase:
    def require():
        if shutil.which("coq-lsp") is None or shutil.which("coqc") is None:
            pytest.skip("coq-lsp and coqc are required")

    def build():
        from backend.coqpyt_backend import CoqPytBackend
        return CoqPytBackend(timeout=60)

    return ProverCase(
        name="rocq",
        suffix=".v",
        source=(
            "Lemma demo_theorem : forall P Q : Prop, P /\\ Q -> Q /\\ P.\n"
            "Proof. Admitted.\n"
        ),
        theorem="demo_theorem",
        setup=("intros P Q H.",),
        branch="split.",
        bad="nonsense_tactic.",
        closing=("destruct H as [HP HQ]; split; assumption.",),
        query="Check and_comm.",
        query_contains="and_comm",
        build=build,
        workspace=lambda directory: directory,
        require=require,
    )


def lean_case() -> ProverCase:
    def require():
        from backend.lean_backend import default_repl_path
        if default_repl_path() is None:
            pytest.skip("the Lean REPL is required")
        if shutil.which("lake") is None or not LEAN_PROJECT.is_dir():
            pytest.skip(f"lake and the Lean project {LEAN_PROJECT} are required")

    def build():
        from backend.lean_backend import LeanReplBackend
        return LeanReplBackend(timeout=120)

    return ProverCase(
        name="lean",
        suffix=".lean",
        source=(
            "import Mathlib.Tactic\n"
            "theorem demo_theorem (P Q : Prop) (h : P ∧ Q) : Q ∧ P\n"
            "  := sorry\n"
        ),
        theorem="demo_theorem",
        branch="constructor",
        bad="exact h",
        closing=("exact ⟨h.2, h.1⟩",),
        query="#check @And.symm",
        query_contains="And.symm",
        build=build,
        workspace=lambda _directory: LEAN_PROJECT,
        require=require,
    )


def isabelle_case() -> ProverCase:
    def require():
        if shutil.which("isabelle") is None:
            pytest.skip("isabelle is required")
        pytest.importorskip("isabelle_mcp", reason="isabelle-mcp is required")

    def build():
        from backend.isabelle_backend import IsabelleBackend
        return IsabelleBackend(logic="HOL", timeout=300)

    return ProverCase(
        name="isabelle",
        suffix=".thy",
        source=(
            "theory Demo\n"
            "  imports Main\n"
            "begin\n"
            "theorem demo_theorem:\n"
            "  fixes P Q :: bool\n"
            '  assumes fact0: "P \\<and> Q"\n'
            '  shows "Q \\<and> P"\n'
            "  sorry\n"
            "end\n"
        ),
        theorem="demo_theorem",
        branch="apply (rule conjI)",
        bad="apply nonsense_tactic_xyz",
        closing=("apply (simp add: fact0)",),
        query="thm conjI",
        query_contains="∧",
        build=build,
        workspace=lambda directory: directory,
        require=require,
    )


CASES = [rocq_case(), lean_case(), isabelle_case()]


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_every_backend_satisfies_the_same_contract(case: ProverCase, tmp_path: Path):
    case.require()
    # Isabelle needs the theory name to match the file name.
    stem = "Demo" if case.suffix == ".thy" else "demo"
    source = tmp_path / f"{stem}{case.suffix}"
    source.write_text(case.source, encoding="utf-8")
    original = source.read_text(encoding="utf-8")
    theorem = TheoremIdentity(
        SourceLocation(source, case.workspace(tmp_path)), case.theorem
    )
    backend = case.build()

    try:
        state = run(backend.open(theorem))
        assert state.theorem == theorem
        assert len(state.goals) == case.initial_goals
        assert not state.is_complete
        assert backend.lifecycle is LifecycleState.OPEN

        for command in case.setup:
            run(backend.apply(command))

        checkpoint = run(backend.checkpoint())
        before = run(backend.state())

        # A rejected command reports feedback and changes nothing.
        with pytest.raises(CommandRejectedError) as rejected:
            run(backend.apply(case.bad))
        assert rejected.value.feedback
        assert rejected.value.state == before
        assert run(backend.state()) == before

        # An accepted command advances the revision and can branch.
        branched = run(backend.apply(case.branch)).state
        assert len(branched.goals) == case.branched_goals
        assert branched.revision == before.revision + 1

        # Rollback returns exactly to the checkpoint.
        restored = run(backend.rollback(checkpoint))
        assert restored == before

        # A query returns output and leaves the proof untouched.
        result = run(backend.query(case.query))
        assert case.query_contains in result.output
        assert run(backend.state()) == before

        # A checkpoint from another backend is never accepted. Building one
        # directly keeps this cheap; opening a second prover is covered by each
        # backend's own suite.
        foreign = Checkpoint(object(), object(), checkpoint._payload)
        with pytest.raises(InvalidCheckpointError):
            run(backend.rollback(foreign))
        assert run(backend.state()) == before

        for command in case.closing:
            final = run(backend.apply(command)).state
        assert final.is_complete
        assert backend.lifecycle is LifecycleState.COMPLETE
        with pytest.raises(InvalidLifecycleError):
            run(backend.apply(case.branch))

        destination = tmp_path / f"saved_{stem}{case.suffix}"
        certificate = run(backend.save_proof(destination))
        assert certificate.theorem == theorem
        assert certificate.destination == destination
        assert destination.is_file()
        with pytest.raises(FileExistsError):
            run(backend.save_proof(destination))
        run(backend.save_proof(destination, overwrite=True))

        # Proving never modifies the source.
        assert source.read_text(encoding="utf-8") == original
    finally:
        run(backend.close())

    assert backend.lifecycle is LifecycleState.CLOSED
    run(backend.close())
    with pytest.raises(InvalidLifecycleError):
        run(backend.state())
