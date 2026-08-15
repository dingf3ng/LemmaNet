# Multi-prover backend handoff

## Goal

Give the proof agent one typed asynchronous interface for Rocq, Lean, and Isabelle. The initial implementations will use CoqPyt, LeanITP, and IsaREPL. These are the prover families used by NTP4VC.

The existing Rocq integration is in `proof-search/backend/coq_interface.py`. It is synchronous and is used directly by agent and test code. Preserve its behavior until the common interface and Rocq adapter have contract tests.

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

Status: not started.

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
- 2026-08-15: Keep `CoqInterface` and `CoqPytBackend` in strict error mode. Port CoqPyt 1.1.0's Rocq 9 `Corelib.Init` and AST obligation/fixpoint indexing support from upstream tag `v1.1.0` (`f47237a3cdb8d0d9d6d3195971d529f5750fdf02`) instead of suppressing indexing failures. Prefix disk-cache keys with cache format version 2 so contexts created by the incomplete indexer are not reused.
- 2026-08-14: `CoqInterface.load` accepts an optional theorem name; omitting it preserves the existing first-unproven-proof behavior until agent migration.
- 2026-08-15: For Dune-managed sources, `CoqPytBackend` uses a private standalone workspace, preserves the original source basename, and forwards typed Rocq library mappings. This retains Dune module identity without modifying the benchmark checkout.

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

For later milestones, record the date, container command, result, and relevant skipped tests.

## Current handoff

- Last completed milestone: 2, CoqPyt compatibility adapter and Rocq contract validation.
- Last milestone commits: `5c034b0a38c23407265ae67241d7522e45ef8b5a` (`feat: add CoqPyt prover backend`), `429d61d745d8bff5b43d2688df00c36676d80260` (`test: validate CoqPyt backend contract`), `6ee8d4a` (`fix: restore strict Rocq notation indexing`), and `e479318` (`fix: isolate Rocq backend workspace`).
- Known risk: a cold NTP4VC CoqPyt context takes about five to seven minutes. The private random workspace is part of CoqPyt’s cache key, so separate backend sessions do not reuse imported-library caches. Cache format version 2 prevents reuse of old incomplete indexes but does not remove obsolete files.
- Next task: migrate `ProofController`, context search, CLI construction, and interactive session from direct `CoqInterface` calls to `ProverBackend`, with Rocq as the default backend. Once no runtime or test references remain, mark `CoqInterface` deprecated and retain only a documented compatibility import if required.
- Existing user changes were present in `README.md`, `deps.opam`, and `benchmarks/ntp4vc` before Milestone 0. Do not include them in the documentation commit.
