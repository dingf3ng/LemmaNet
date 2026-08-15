# Multi-prover backend handoff

## Goal

Give the proof agent one typed asynchronous interface for Rocq, Lean, and Isabelle. The initial implementations will use CoqPyt, LeanITP, and IsaREPL. These are the prover families used by NTP4VC.

Rocq runs through the typed asynchronous `CoqPytBackend`. The former `CoqInterface` name remains only as a deprecated compatibility import for external callers; runtime and test code use `CoqPytSession` or `ProverBackend` directly.

## Proposed contract

The interface needs operations equivalent to:

```python
class ProverBackend:
    async def open(self, file, theorem): ...
    async def state(self): ...
    async def apply(self, command): ...
    async def checkpoint(self): ...
    async def rollback(self, checkpoint): ...
    async def query(self, command): ...
    async def is_complete(self): ...
    async def save_proof(self): ...
    async def close(self): ...
```

Do not freeze these signatures before answering the contract questions in Milestone 1. In particular, `open` and `save_proof` need explicit path and overwrite behavior, and every operation needs a typed result or documented exception.

## Paper-derived boundary

Section 4 of `temp_paper/Agentic Verification of Software Systems.pdf` is the source of truth for the proof-search design.

The backend must provide the observations and transitions used by that design:

- open a named lemma with its initial proving context and goal;
- apply one tactic and report whether it was accepted;
- return the resulting open subgoals after an accepted tactic;
- return the prover error after a rejected tactic without advancing the proof state;
- run a prover-native context query and return its output;
- report when all goals are closed; and
- produce or save a replayable proof certificate.

The agent owns the policy and derived state described in Section 4:

- deciding whether to generate a tactic or request more context;
- maintaining and interpreting the proof tree;
- selecting the next open subgoal;
- revising a tactic after one error;
- detecting persistent errors and choosing a context query;
- enforcing attempt limits; and
- storing and retrieving historical successful proof steps.

Rollback is an agent action supported by a backend mechanism. The agent chooses when and how far to roll back; the backend restores an opaque checkpoint. Prover-specific query syntax remains in each adapter unless a later design decision introduces typed, portable query operations.

## Milestones

### 0. Development instructions

Status: complete.

- Add repository-wide container, Git, testing, implementation, and writing rules.
- Add this handoff document.

Stop and commit when only `AGENTS.md` and `handoff.md` are staged. Suggested commit: `docs: add multi-prover development handoff`.

### 1. Define the backend contract

Status: complete.

- Extract the proof-search actions, observations, and ownership boundaries from Section 4 of the paper.
- Write paper-derived scenarios for tactic success, tactic rejection, branching subgoals, context query, completion, and certificate production.
- Keep proof-tree interpretation, feedback policy, and historical-proof learning out of the backend.
- Define lifecycle states: created, open, complete, and closed.
- Define typed values for source location, theorem identity, proving context, goal, proof state, command result, prover feedback, query result, checkpoint, and saved certificate.
- Define a small exception hierarchy for invalid lifecycle calls, rejected commands, timeouts, protocol failures, and unsupported operations.
- Decide whether `apply` accepts one prover command or a batch.
- Decide whether `save_proof` returns text, writes a path, or supports both through separate operations.
- Decide cancellation and timeout behavior.
- Define optional capabilities only where the three tools cannot share semantics.
- Add backend contract tests using a deterministic fake backend.

Stop when the interface, types, exceptions, fake backend, and contract tests agree. Run the new unit tests. Update the decisions and test record below, then commit. Suggested commit: `feat: define prover backend contract`.

### 2. Adapt the Rocq backend

Status: complete.

- Implement `CoqPytBackend` behind the common interface.
- Trace every use of `CoqInterface` in the agent, CLI, and tests, and map each use to the paper-derived contract or to agent-owned state.
- Reuse `CoqInterface` at first; do not combine the adapter with a rewrite of CoqPyt handling.
- Map CoqPyt state and failures into common types and exceptions.
- Implement opaque checkpoints and deterministic rollback.
- Ensure `close` is safe after partial `open` failure and safe when called more than once.
- Run the contract suite against the adapter and add focused Rocq integration tests.

Stop when the adapter passes the contract tests without changing agent behavior. Run relevant existing backend tests, update this file, and commit. Suggested commit: `feat: add CoqPyt prover backend`.

### 3. Migrate the agent

Status: complete.

- Make proof control depend on `ProverBackend`, not `CoqInterface`.
- Add backend selection to configuration and the CLI. Keep Rocq as the default during migration.
- Replace prover-specific assumptions in proof state, rollback, completion, and proof saving.
- Keep compatibility at the outer boundary if existing scripts require it.
- Run the current Rocq examples and regression suite.

Stop when the existing Rocq workflow uses the common interface end to end. Record any temporary compatibility layer and its removal condition, then commit. Suggested commit: `refactor: run proof agent through prover backend`.

### 4. Add Lean

Status: not started.

- Pin and document the Lean and LeanITP versions used by NTP4VC.
- Implement `LeanITPBackend` and its protocol parser.
- Add parser unit tests, contract tests, and a minimal Lean integration fixture.
- Document unsupported queries or lifecycle differences explicitly.

Stop when the contract suite and minimal Lean proof pass in a fresh container. Update setup and test records, then commit. Suggested commit: `feat: add LeanITP prover backend`.

### 5. Add Isabelle

Status: not started.

- Pin and document the Isabelle and IsaREPL versions used by NTP4VC.
- Implement `IsaREPLBackend` and its protocol parser.
- Add parser unit tests, contract tests, and a minimal Isabelle integration fixture.
- Verify process cleanup and recovery after malformed or rejected commands.

Stop when the contract suite and minimal Isabelle proof pass in a fresh container. Update setup and test records, then commit. Suggested commit: `feat: add IsaREPL prover backend`.

### 6. Validate NTP4VC

Status: not started.

- Select at least one small NTP4VC theorem per prover with known expected results.
- Run each through the same agent entry point and backend selection path.
- Check state rendering, command rejection, rollback, completion detection, and saved proof output.
- Document commands, tool versions, runtime requirements, and reproducible failures.
- Update user documentation only after the commands have been verified in the container.

Stop when all three smoke tests are reproducible. Commit code and fixtures separately from large result data. Suggested commit: `test: validate prover backends on NTP4VC`.

## Decisions

- 2026-08-14: Derive the backend contract from Section 4 of the paper before adapting existing code. The backend owns prover interaction and raw feedback. The agent owns the proof tree, decision policy, feedback strategy, and historical learning. Affected plan: Milestones 1 and 2.
- 2026-08-14: `apply` accepts one native command; rejection raises `CommandRejectedError` with feedback and unchanged state. This matches Section 4 and avoids partial batch success.
- 2026-08-14: Completion is `ProofState.is_complete`, derived from empty goals and mirrored by `COMPLETE`; there is no separate completion call.
- 2026-08-14: Checkpoints are opaque and valid only for their creating backend current session while retained. Rollback may move `COMPLETE` back to `OPEN`.
- 2026-08-14: Saving is allowed only from `COMPLETE`, targets a caller-selected path, rejects existing files by default, and atomically replaces only with `overwrite=True`.
- 2026-08-14: Timeout raises `ProverTimeoutError`; cancellation propagates `asyncio.CancelledError`. Both preserve state or close the session if restoration is impossible.
- 2026-08-14: `open` is valid from `CREATED`; `apply` from `OPEN`; state, checkpoint, rollback, and query from `OPEN` or `COMPLETE`; save from `COMPLETE`; and idempotent close from every state.
- 2026-08-15: Keep `CoqPytSession` and `CoqPytBackend` in strict error mode. Port CoqPyt 1.1.0's Rocq 9 `Corelib.Init` and AST obligation/fixpoint indexing support from upstream tag `v1.1.0` (`f47237a3cdb8d0d9d6d3195971d529f5750fdf02`) instead of suppressing indexing failures. Prefix disk-cache keys with cache format version 2 so contexts created by the incomplete indexer are not reused.
- 2026-08-14: `CoqPytSession.load` accepts an optional theorem name; omitting it preserves the first-unproven-proof behavior for low-level diagnostics.
- 2026-08-15: For Dune-managed sources, `CoqPytBackend` uses a private standalone workspace, preserves the original source basename, and forwards typed Rocq library mappings. This retains Dune module identity without modifying the benchmark checkout.
- 2026-08-15: `ProofController`, context queries, interactive sessions, CLI construction, and cleanup depend on `ProverBackend`. Rocq is the only implemented and default backend; selecting Lean or Isabelle raises an explicit unsupported-backend error until their milestones.
- 2026-08-15: Keep proof policy in the agent. Backends classify native commands and render helper-lemma and fallback-automation syntax; they continue to own process control, state parsing, query execution, and certificate generation.
- 2026-08-15: Preserve every source file by proving in a private copy. Only an explicit `save_proof(destination, overwrite=...)` writes a certificate, and it never implicitly overwrites the source.
- 2026-08-15: Deprecate `backend.coq_interface.CoqInterface` as a warning-emitting alias to `CoqPytSession`. Remove the compatibility module when supported external entry points have migrated to `CoqPytSession` for low-level diagnostics or `ProverBackend` for proof execution.
- 2026-08-15: Exclude random private workspace paths from CoqPyt disk-cache keys. Cache format version 3 keys private sessions by the original project workspace, normalized library mappings, and `_CoqProject` options. This restores warm-cache reuse without conflating different logical projects; older cache files are left in place and are not reused.
- 2026-08-15: Validate NTP4VC migration with a deterministic tactic double (`exact I.`), not a model call. The earlier paid validation is not repeated.

Add future dated entries with the choice, reason, and affected files. Do not use this section as a work log.

## Test record

No implementation tests run for Milestone 0; it changes documentation only.

2026-08-14: `pytest -q proof-search/tests/test_prover_backend_contract.py` — 9 passed in 0.05s.

2026-08-14: `pytest -q proof-search/tests/test_prover_backend_contract.py proof-search/tests/test_coqpyt_backend_unit.py proof-search/coqpyt/tests/test_context.py` — 16 passed in 0.49s.

2026-08-14: `pytest -q proof-search/tests/test_coqpyt_backend.py::test_real_backend_contract` — 1 passed in 168.84s with Rocq 9.0.0; saved certificate also passed `coqc`.

2026-08-15: From `proof-search/coqpyt`, `pytest -q tests/proof_file/test_cache.py tests/test_context.py tests/test_rocq9_compat.py` — 6 passed in 31.59s.

2026-08-15: `timeout 360s pytest -vv -s proof-search/tests/test_coqpyt_backend.py::test_real_backend_contract` — 1 passed in 170.92s with strict CoqPyt error handling and Rocq 9.0.0; no missing-notation warnings occurred, and the saved certificate passed `coqc`.

2026-08-15: `pytest -q proof-search/tests/test_prover_backend_contract.py proof-search/tests/test_coqpyt_backend_unit.py proof-search/coqpyt/tests/test_context.py proof-search/coqpyt/tests/test_rocq9_compat.py` — 18 passed in 0.47s.

2026-08-15: `pytest -q proof-search/tests/test_coqpyt_backend_unit.py proof-search/tests/test_prover_backend_contract.py` — 14 passed in 0.08s after the isolated-workspace repair.

2026-08-15: `timeout 360s pytest -q proof-search/tests/test_coqpyt_backend.py::test_real_backend_contract` — 1 passed in 155.67s.

2026-08-15: One real OpenAI Responses API call with `gpt-5.2` returned `exact I.` for NTP4VC theorem `func_literals_Top_g4.g4 : True`. `CoqPytBackend` accepted the tactic, reached `COMPLETE`, saved the certificate, preserved the source, closed the session, and `coqc` replay passed with the generated Why3 library mappings.

2026-08-15: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_prover_backend_contract.py proof-search/tests/test_coqpyt_backend_unit.py proof-search/tests/test_proof_controller_backend.py proof-search/tests/test_context_search.py proof-search/tests/test_cli_backend.py` — 37 passed in 2.30s after moving native helper, classification, normalization, and automation syntax behind the backend.

2026-08-15: `PYTHONPATH=proof-search pytest -q -m 'not integration' proof-search/tests` — 42 passed, 20 deselected in 2.27s. One pre-existing `PytestReturnNotNoneWarning` remains in `test_get_similar_history.py`.

2026-08-15: `timeout 900s env PYTHONPATH=proof-search pytest -vv -s proof-search/tests/test_coqpyt_backend.py::test_real_backend_contract proof-search/tests/test_agent_rocq_workflow.py::test_existing_rocq_workflow_runs_through_agent proof-search/tests/test_agent_ntp4vc_smoke.py::test_ntp4vc_g4_runs_through_agent_without_model_call` — 3 passed in 174.92s with Rocq 9.0.0. Both saved certificates passed `coqc`; tracked and NTP4VC source files were unchanged; the NTP4VC test made no model request.

2026-08-15: The first cold deterministic NTP4VC migrated-agent run passed in 480.97s; an immediate warm repeat passed in 12.68s. This demonstrates reuse with the stable version-3 project identity while retaining the cold-start cost for a new project cache.

2026-08-15: A strict-mode exploratory run against `main_assert_rte_signed_overflow.v` stopped after 179.45s with CoqPyt's `pop from empty list` while indexing the larger source. The migrated repository `examples/example.v` workflow was used for the required existing Rocq smoke instead; strict error handling remains enabled and the larger-source failure is a known adapter risk.

For later milestones, record the date, container command, result, and relevant skipped tests.

## Current handoff

- Last completed milestone: 3, proof agent migration to the typed asynchronous backend.
- Milestone 3 commits:
  - `f8bc4b889396ece605a4d232ca7853f55bd7cefd` — separate the Rocq session, add the backend factory, preserve Dune basenames and mappings, and stabilize cache identity;
  - `2d9080b96a85ff778373fa115342262c1efba694` — run proof control and context search through `ProverBackend`;
  - `a579d02ab7f079ecb84fc620bc5e9fc1dbbfc24e` — select/configure Rocq through the CLI and close resources on normal, failure, cancellation, and teardown paths;
  - `0e2a51f57c9581350302feaf3a9913b79f0c75e6` — retire runtime and test references to `CoqInterface`;
  - `e72ff7aed04053f1bb2d6212d6c2c27205739779` — validate the migrated repository and deterministic NTP4VC Rocq workflows; and
  - `a79a6b1ad56c018b52f039a37b7aa06257961935` — keep native helper, command classification, normalization, and automation syntax behind the backend.
- Compatibility layer: `backend.coq_interface.CoqInterface` warns and aliases `CoqPytSession`. Remove it after supported external entry points use `CoqPytSession` or `ProverBackend`; no repository runtime or test imports it.
- Known risks:
  - A new NTP4VC cache identity still takes about eight minutes to index; a warm repeat takes about 13 seconds. Random private workspace paths no longer defeat reuse, but format-version-2 and older cache files remain on disk and are ignored.
  - NTP4VC startup depends on prebuilt Why3/Rocq artifacts and correct library mappings. Cache misses or changed `_CoqProject` options create a new identity and pay the cold cost.
  - Strict CoqPyt indexing still fails on at least one larger SV-COMP source with `pop from empty list`; do not suppress the error. Add a focused indexing regression before repairing it.
- Exact Milestone 4 task: determine and pin the Lean and LeanITP versions used by NTP4VC in the development container; implement `LeanITPBackend` behind the existing contract with typed state/error mapping and explicit lifecycle cleanup; add parser unit tests, the common contract tests, and one minimal real Lean integration fixture; document unsupported queries or lifecycle differences. Do not add Isabelle or move proof policy into the adapter.
- The worktree was clean at the start of Milestone 3. `temp_paper/` was not modified or committed.
