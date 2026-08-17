"""Contract and integration tests for the Isabelle backend against Isabelle.

Each test runs its whole scenario inside one `asyncio.run`. The Isabelle client
is natively asynchronous and its subprocess transport, reader task, and locks
belong to the event loop that created them, so a session cannot span loops.
The CLI satisfies this the same way, by running everything under one loop.
"""

import asyncio
import os
import shutil
from pathlib import Path

import pytest

from backend.prover_backend import (
    CommandRejectedError, InvalidCheckpointError, LifecycleState, SourceLocation,
    TheoremIdentity,
)

pytestmark = pytest.mark.integration

NTP4VC = Path(os.environ.get("NTP4VC_ROOT", "/workspace/NTP4VC"))
NTP4VC_VC = (
    NTP4VC / "data/why3/pearl/huffman_with_two_queues_vcg/isabelle"
    / "huffman_with_two_queues_Top_sorted_tailqtvc.thy"
)

SOURCE = """theory Demo
  imports Main
begin
theorem demo_theorem:
  fixes P Q :: bool
  assumes fact0: "P \\<and> Q"
  shows "Q \\<and> P"
  sorry
end
"""


def require_isabelle():
    if shutil.which("isabelle") is None:
        pytest.skip("isabelle is required for Isabelle integration tests")
    pytest.importorskip(
        "isabelle_mcp",
        reason="isabelle-mcp is required; run scripts/provers/setup_isabelle_mcp.sh",
    )


@pytest.fixture
def demo_theorem(tmp_path: Path) -> TheoremIdentity:
    require_isabelle()
    source = tmp_path / "Demo.thy"
    source.write_text(SOURCE, encoding="utf-8")
    return TheoremIdentity(SourceLocation(source, tmp_path), "demo_theorem")


def build(**options):
    from backend.isabelle_backend import IsabelleBackend
    return IsabelleBackend(timeout=300, **options)


async def evaluated_without_errors(path: Path, logic: str, session_dirs) -> bool:
    """Replay a saved certificate through a fresh prover."""
    from isabelle_mcp import component
    from isabelle_mcp.evaluation import evaluate_to
    from isabelle_mcp.lsp_client import IsabelleLSPClient

    component.ensure_component()
    client = IsabelleLSPClient(logic=logic, session_dirs=list(session_dirs))
    await client.start()
    await client.initialize()
    try:
        total = len(path.read_text(encoding="utf-8").splitlines())
        view = await evaluate_to(client, str(path), total)
        return not any(snapshot.error_count for snapshot in view.files)
    finally:
        await client.shutdown()


def test_real_backend_contract(demo_theorem: TheoremIdentity, tmp_path: Path):
    original = demo_theorem.source.path.read_text(encoding="utf-8")

    async def scenario():
        backend = build(logic="HOL")
        try:
            state = await backend.open(demo_theorem)
            assert state.theorem == demo_theorem
            assert state.goals[0].conclusion == "Q ∧ P"
            assert backend.lifecycle is LifecycleState.OPEN

            checkpoint = await backend.checkpoint()

            before = await backend.state()
            with pytest.raises(CommandRejectedError):
                await backend.apply("apply nonsense_tactic_xyz")
            assert await backend.state() == before

            branched = (await backend.apply("apply (rule conjI)")).state
            assert [goal.conclusion for goal in branched.goals] == ["Q", "P"]
            assert branched.revision == 1

            restored = await backend.rollback(checkpoint)
            assert [goal.conclusion for goal in restored.goals] == ["Q ∧ P"]
            assert restored.revision == 0

            # The query surface matches Rocq's Search/Print/Locate/About/Check.
            query_state = await backend.state()
            searched = await backend.query('find_theorems "?P \\<and> ?Q"')
            assert "conj" in searched.output
            printed = await backend.query("thm conjI")
            assert "∧" in printed.output
            stated = await backend.query("print_statement conjI")
            assert "conjI" in stated.output
            typed = await backend.query('term "Suc 0"')
            assert typed.output
            constants = await backend.query('find_consts "nat \\<Rightarrow> nat"')
            assert constants.output
            assert await backend.state() == query_state

            with pytest.raises(CommandRejectedError):
                await backend.query("thm no_such_fact_xyz")
            assert await backend.state() == query_state

            complete = (await backend.apply("apply (simp add: fact0)")).state
            assert complete.is_complete
            assert backend.lifecycle is LifecycleState.COMPLETE

            destination = tmp_path / "Proved.thy"
            certificate = await backend.save_proof(destination)
            assert certificate.commands[-1] == "done"
            written = destination.read_text(encoding="utf-8")
            assert "sorry" not in written
            assert demo_theorem.source.path.read_text(encoding="utf-8") == original
        finally:
            await backend.close()
        assert backend.lifecycle is LifecycleState.CLOSED
        assert await evaluated_without_errors(tmp_path / "Proved.thy", "HOL", ())

    asyncio.run(scenario())


def test_foreign_checkpoint_is_rejected(demo_theorem: TheoremIdentity):
    async def scenario():
        # Sequential, not concurrent: isabelle_mcp holds one evaluation state
        # per process, so two live sessions would contend for it.
        first = build(logic="HOL")
        await first.open(demo_theorem)
        checkpoint = await first.checkpoint()
        await first.close()

        second = build(logic="HOL")
        await second.open(demo_theorem)
        try:
            with pytest.raises(InvalidCheckpointError):
                await second.rollback(checkpoint)
        finally:
            await second.close()

    asyncio.run(scenario())


def test_ntp4vc_obligation_opens_and_preserves_its_source():
    require_isabelle()
    if not NTP4VC_VC.is_file():
        pytest.skip(f"the NTP4VC obligation {NTP4VC_VC} is required")
    original = NTP4VC_VC.read_text(encoding="utf-8")

    async def scenario():
        backend = build(logic="NTP4Verif", session_dirs=[str(NTP4VC)])
        theorem = TheoremIdentity(SourceLocation(NTP4VC_VC, NTP4VC), "sorted_tail'vc")
        try:
            state = await backend.open(theorem)
            assert state.goals[0].conclusion == "sorted (drop 1 s)"
            assert backend.lifecycle is LifecycleState.OPEN
            # A rejected tactic must not disturb a benchmark obligation.
            with pytest.raises(CommandRejectedError):
                await backend.apply("apply (rule no_such_rule)")
            assert (await backend.state()).goals[0].conclusion == "sorted (drop 1 s)"
        finally:
            await backend.close()

    asyncio.run(scenario())
    assert NTP4VC_VC.read_text(encoding="utf-8") == original
