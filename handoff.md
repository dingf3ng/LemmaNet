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

## Milestones

### 0. Development instructions

Status: complete.

- Add repository-wide container, Git, testing, implementation, and writing rules.
- Add this handoff document.

Stop and commit when only `AGENTS.md` and `handoff.md` are staged. Suggested commit: `docs: add multi-prover development handoff`.

### 1. Define the backend contract

Status: not started.

- Trace every use of `CoqInterface` in the agent, CLI, and tests.
- Define lifecycle states: created, open, complete, and closed.
- Define typed values for source location, theorem identity, proof state, command result, query result, checkpoint, and saved proof.
- Define a small exception hierarchy for invalid lifecycle calls, rejected commands, timeouts, protocol failures, and unsupported operations.
- Decide whether `apply` accepts one prover command or a batch.
- Decide whether `save_proof` returns text, writes a path, or supports both through separate operations.
- Decide cancellation and timeout behavior.
- Define optional capabilities only where the three tools cannot share semantics.
- Add backend contract tests using a deterministic fake backend.

Stop when the interface, types, exceptions, fake backend, and contract tests agree. Run the new unit tests. Update the decisions and test record below, then commit. Suggested commit: `feat: define prover backend contract`.

### 2. Adapt the Rocq backend

Status: not started.

- Implement `CoqPytBackend` behind the common interface.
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

None yet. Add dated entries with the choice, reason, and affected files. Do not use this section as a work log.

## Test record

No implementation tests run for Milestone 0; it changes documentation only.

For later milestones, record the date, container command, result, and relevant skipped tests.

## Current handoff

- Last completed milestone: 0, development instructions.
- Next task: inventory all `CoqInterface` callers and draft the types and lifecycle for Milestone 1.
- Existing user changes were present in `README.md`, `deps.opam`, and `benchmarks/ntp4vc` before Milestone 0. Do not include them in the documentation commit.
