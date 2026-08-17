"""Prover-agnostic rendering of typed proof state for prompts and the UI.

Shared by `context_manager.py` and `proof_controller.py`. It exists as its own
module because `proof_controller.py` imports `ContextManager`, so the renderers
cannot live in either file without a circular import.
"""

from __future__ import annotations

from backend.prover_backend import ContextEntry, ProofState

# Keeps the initial prompt bounded on NTP4VC obligations, which can carry many
# generated global declarations. The agent's `query` tool is the paper-intended
# way to look up anything not shown here.
_MAX_GLOBAL_ENTRIES = 20


def render_goals(state: ProofState) -> str:
    """Render typed goals for prompts and the existing proof-tree UI."""
    if not state.goals:
        return ""
    if len(state.goals) == 1:
        return state.goals[0].conclusion
    return "\n\n".join(
        f"Goal {index + 1}:\n{goal.conclusion}"
        for index, goal in enumerate(state.goals)
    )


def render_hypotheses(state: ProofState) -> str:
    """Render hypotheses for the focused goal."""
    if not state.goals:
        return ""
    return "\n".join(
        render_context_entry(entry) for entry in state.goals[0].hypotheses
    )


def render_context_entry(entry: ContextEntry) -> str:
    if entry.value_text is None:
        return f"{entry.name} : {entry.type_text}"
    return f"{entry.name} := {entry.value_text} : {entry.type_text}"


def render_global_context(
    state: ProofState, *, limit: int = _MAX_GLOBAL_ENTRIES
) -> str:
    """Render a capped slice of the global declarations `open` reported."""
    entries = state.context.global_entries
    if not entries:
        return ""
    shown = entries[:limit]
    rendered = "\n".join(render_context_entry(entry) for entry in shown)
    remaining = len(entries) - len(shown)
    if remaining > 0:
        rendered += (
            f"\n... and {remaining} more; use 'query' to look up a specific one."
        )
    return rendered


def render_initial_context(state: ProofState) -> str:
    """Render the theorem, goal, hypotheses, and global context for the initial prompt.

    Built entirely from the typed `ProofState` every backend returns, so it
    needs no prover-specific source parsing. The agent's `query` tool covers
    anything not surfaced here, matching the paper's context-awareness design:
    the agent decides what more it needs rather than receiving everything
    upfront.
    """
    lines = [f"Theorem: {state.theorem.name}", "", "Goal:", render_goals(state)]
    hypotheses = render_hypotheses(state)
    if hypotheses:
        lines += ["", "Hypotheses:", hypotheses]
    global_context = render_global_context(state)
    if global_context:
        lines += ["", "Available global declarations:", global_context]
    return "\n".join(lines)
