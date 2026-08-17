# Multi-prover backend handoff

## Goal

Give the proof agent one typed asynchronous interface for Rocq, Lean, and Isabelle. The initial implementations will use CoqPyt, LeanITP, and IsaREPL. These are the prover families used by NTP4VC.

Rocq runs through the typed asynchronous `CoqPytBackend`. The former `CoqInterface` compatibility module has been removed. External proof callers use `ProverBackend` through the backend factory; `CoqPytSession` remains an internal low-level implementation detail of the Rocq adapter.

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
- Add backend contract tests using a deterministic stub backend.

Stop when the interface, types, exceptions, stub backend, and contract tests agree. Run the new unit tests. Update the decisions and test record below, then commit. Suggested commit: `feat: define prover backend contract`.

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

Status: complete.

- Pin and document the Lean and REPL versions used by NTP4VC.
- Implement `LeanReplBackend` and its protocol parser.
- Add parser unit tests, contract tests, and a minimal Lean integration fixture.
- Document unsupported queries or lifecycle differences explicitly.

Stop when the contract suite and minimal Lean proof pass in a fresh container. Update setup and test records, then commit. Suggested commit: `feat: add LeanITP prover backend`.

#### Lean lifecycle differences from Rocq

- There is no native abort command in Lean tactic mode, so `classify_command` never returns `ABORT`. The agent stops through its attempt limits instead.
- `sorry` closes all goals in the REPL's report while marking the proof unsound. The backend rejects any command that leaves a `sorry` so that `ProofState.is_complete` keeps meaning "proved".
- Queries take two native forms. A command starting with `#` runs against the file's environment; anything else runs as a tactic against the current proof state and its resulting state is discarded. Both leave the proof unchanged because Lean proof states are immutable.
- Helper scopes need Mathlib: the declaration is `have name : statement` and the close command is `guard_goal_nums N`, where `N` is the goal count recorded when the scope was opened.
- Opening a theorem elaborates the whole file, including its imports. This is the Lean equivalent of the CoqPyt cold start and costs far more than any single tactic, so `open` has its own timeout.

### 5. Add Isabelle

Status: blocked on prover infrastructure. Setup tooling is in place; no backend code has been written.

The blocker is upstream, not in this repository. IsaREPL hard-depends on an Isabelle patched to export `Thy_Info.register_thy`; the author states this in `isabelle-packaging-ci/PACKAGING_DESIGN.md` ("`register_thy` is a hard dependency of Isa-REPL"). Stock `Isabelle2025-2`, which is what this container has, does not export it, so upstream's `repl_server.sh` fails at startup with `Value or constructor (register_thy) has not been declared in structure Thy_Info`.

What is verified working:

- `IsaREPL` client from the pinned `Isa-REPL` checkout imports and exposes the asynchronous API the backend needs: `eval`, `context`, `record_state`, `rollback`, `fact`, `hammer`, `load_theory`, `set_thy_qualifier`, `close`.
- All four Isabelle components are registered, and `isabelle build -b Isa_REPL` succeeds.
- `scripts/provers/isa_repl_server.sh` binds the socket and the server reports that it is listening.

What is not resolved:

- The server accepts no clients. Replacing upstream's `Isabelle_Thread.join` with a blocking loop keeps the process and the listening socket alive indefinitely, so the earlier "server exits after a few seconds" symptom is resolved and was only a bootstrap artefact. The accept thread forked inside `REPL_Server.startup` still never services a connection: the kernel completes the TCP handshake from the listen backlog, and the client then blocks forever in `Client.__aenter__` before the version exchange. Removing `REPL.disable_output ()` does not change this. The client and server agree on protocol version `0.14.1`, so this is not a handshake mismatch.
- The likely cause is the same missing patch. `isabelle-packaging-ci/PACKAGING_DESIGN.md` states that the patch modifies Pure/ML and Scala, not only that it adds `register_thy`, so stock Isabelle is not expected to run this server's threading and socket code at all.
- Container memory is a second, independent constraint. About 3 GB of the 7.8 GB is available; the rest is the VS Code server. The stock 4 GB JVM heap gets the server OOM-killed at startup, and a server on the `NTP4Verif` base session — the one NTP4VC obligations need — was OOM-killed even before reaching the `register_thy` error.

Next step is to obtain a patched Isabelle rather than to keep working around the stock one. The author builds one from `my_better_isabelle_prover` through `Admin/build_release` and publishes it to a conda channel; asking the NTP4VC authors for their prepared image is the cheaper route, since NTP4VC and this repository come from the same group. Note that the memory constraint is independent and survives that fix: a server on the `NTP4Verif` base session was OOM-killed here regardless of patching.

Do not write `IsaREPLBackend` before a server can be kept alive and probed: its state, error, and rollback mapping cannot be verified against the documented client API alone.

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
- 2026-08-16: Pin the vendored production source to the complete upstream CoqPyt tag `v1.1.0` at commit `f47237a3cdb8d0d9d6d3195971d529f5750fdf02`, rather than carrying selected compatibility patches from that release. Record the base pin and every LemmaNet patch in `coqpyt/UPSTREAM.toml`.
- 2026-08-14: `CoqPytSession.load` accepts an optional theorem name; omitting it preserves the first-unproven-proof behavior for low-level diagnostics.
- 2026-08-15: For Dune-managed sources, `CoqPytBackend` uses a private standalone workspace, preserves the original source basename, and forwards typed Rocq library mappings. This retains Dune module identity without modifying the benchmark checkout.
- 2026-08-15: `ProofController`, context queries, interactive sessions, CLI construction, and cleanup depend on `ProverBackend`. Rocq is the only implemented and default backend; selecting Lean or Isabelle raises an explicit unsupported-backend error until their milestones.
- 2026-08-15: Keep proof policy in the agent. Backends classify native commands and render helper-lemma and fallback-automation syntax; they continue to own process control, state parsing, query execution, and certificate generation.
- 2026-08-15: Preserve every source file by proving in a private copy. Only an explicit `save_proof(destination, overwrite=...)` writes a certificate, and it never implicitly overwrites the source.
- 2026-08-16: Remove `backend.coq_interface` instead of retaining a temporary alias. Repository and external proof entry points must construct the typed asynchronous `ProverBackend` through the factory. `CoqPytSession` is retained only because `CoqPytBackend` needs a low-level CoqPyt lifecycle wrapper; it is not the public proof-agent contract.
- 2026-08-16: Exclude random private workspace paths from CoqPyt disk-cache keys while retaining the original project identity, normalized library mappings, and `_CoqProject` options. Use the versioned `coqpyt_cache_1.1.0_v4` namespace and automatically remove the obsolete unversioned `coqpyt_cache` directory, including format-2 and format-3 keys. Different logical projects still have different keys by design.
- 2026-08-16: Keep deterministic NTP4VC migration coverage as the default. Add a separately gated live test that permits one explicitly authorized model request, limits the agent to one step, asserts exactly one API call, replays the certificate with `coqc`, and preserves the benchmark source.
- 2026-08-16: Restore detailed CLI startup and completion diagnostics, including backend configuration, policy toggles, token counts, cache hit rate, and estimated cost. Never log the API key. Emit final statistics from `finally` so success, failure, and cancellation have the same accounting and cleanup path.
- 2026-08-16: Configure `NUS-Program-Verification/LemmaNet` as the `upstream` Git remote and merge upstream `main` at `b9aff7b`. Preserve the typed backend boundary: translate the incoming goal cache, desynchronization handling, path validation, defensive CoqPyt parsing, interactive reporting, and helper-lemma lifecycle instead of restoring `CoqInterface`. Keep CoqPyt pinned to v1.1.0 and record the imported downstream patches as local vendoring revision `1.1.0+lemmanet.2`.
- 2026-08-17: Keep the deterministic backend test double, name it `StubProverBackend`, and locate it under `proof-search/tests`. It is shared test infrastructure for contract and agent-policy tests, not a runtime backend or compatibility entry point.

- 2026-08-17: The NTP4VC checkout used for this work is the external `/workspace/NTP4VC`, not the repository's `benchmarks/` submodules. The Lean and Isabelle obligations, the built Why3 Lean library, and the `NTP4Verif` Isabelle session all come from there.
- 2026-08-17: `LeanITP` named in the original plan does not exist, and NTP4VC drives Lean only through `lake build` for syntax checking. Use `leanprover-community/repl` at `bump_to_v4.21.0` (`b4967b3`) instead, which matches NTP4VC's pinned `leanprover/lean4:v4.21.0` toolchain and whose immutable `proofState` identifiers map onto the existing opaque-checkpoint contract. Affected files: `proof-search/backend/lean_*.py`.
- 2026-08-17: Pin the Lean REPL and the Isabelle REPL components externally through `scripts/provers/` rather than vendoring them as CoqPyt is. Both are built artifacts rather than importable Python, so a pinned commit plus a build script is the reproducible form. Record every pin in `scripts/provers/PINS.toml`.
- 2026-08-17: The Lean backend rejects any command that leaves a `sorry`. The REPL reports a sorried state as having no open goals, so without this guard `ProofState.is_complete` would report an unsound proof as proved.
- 2026-08-17: Lean context queries accept both environment commands and tactic-level searches. Tactic queries run against the current proof state and their resulting state is discarded, which is safe only because Lean proof states are immutable.
- 2026-08-17: A Lean REPL request that times out leaves an unread answer in the stream. `LeanReplSession` marks itself desynchronized and the backend closes it, rather than returning a stale answer to a later caller.
- 2026-08-17: Install the IsaREPL Python client from the pinned `Isa-REPL` checkout rather than from PyPI. PyPI's `IsaREPL` 0.14.1 is an older synchronous client that carries the same version number as the asynchronous client on the `Isabelle2025-2` branch and does not match that server. Affected files: `scripts/provers/setup_isa_repl.sh`.
- 2026-08-17: Pin `Performant_Isabelle_ML` to `main` (`91e90a0`) rather than to its `Isabelle2025-2` branch. Only `main` writes the golden-ratio hash constants through `Word.fromLarge`; the branch version raises `Overflow` on Isabelle's default 31-bit-word Poly/ML platform. Switching Isabelle to the 64-bit platform is the alternative and was rejected because it invalidates the prebuilt `HOL-Library` and `NTP4Verif` heaps and does not fit this container's memory.
- 2026-08-17: Do not write `IsaREPLBackend` until an IsaREPL server can be kept alive and probed. The client API is documented, but the state, error, and rollback mapping the contract needs cannot be verified from documentation alone, and an unverified adapter would claim support the repository does not have.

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

2026-08-15: An exploratory SV-COMP source exposed an upstream indexing failure, but SV-COMP is outside this repository's NTP4VC benchmark scope. It is not used as a Milestone 3 acceptance case and is not a blocker for the NTP4VC migration.

2026-08-16: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_coqpyt_version_pin.py proof-search/tests/test_coqpyt_cache_key.py proof-search/tests/test_prover_backend_contract.py proof-search/tests/test_coqpyt_backend_unit.py proof-search/tests/test_proof_controller_backend.py proof-search/tests/test_context_search.py proof-search/tests/test_cli_backend.py` — 43 passed in 2.37s.

2026-08-16: `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 46 passed, 21 deselected. The pre-existing `PytestReturnNotNoneWarning` in `test_get_similar_history.py` remains.

2026-08-16: After moving to `coqpyt_cache_1.1.0_v4`, the first deterministic NTP4VC agent run passed in 453.85s and removed 4,695 obsolete entries from the unversioned cache. The immediate repeat passed in 10.96s and reused 369 current entries.

2026-08-16: `PYTHONPATH=proof-search pytest -vv -s proof-search/tests/test_coqpyt_backend.py::test_real_backend_contract proof-search/tests/test_agent_rocq_workflow.py::test_existing_rocq_workflow_runs_through_agent` — 2 passed in 325.02s with Rocq 9.0.0; certificate replay passed.

2026-08-16: `LEMMANET_RUN_LIVE_API=1 PYTHONPATH=proof-search pytest -vv -s proof-search/tests/test_agent_ntp4vc_smoke.py::test_ntp4vc_g4_with_single_live_model_request` — 1 passed in 13.50s. The test made exactly one authorized model request, received `exact I.`, completed `func_literals_Top_g4.g4`, replayed the saved certificate with `coqc`, and left the source unchanged. The credential was supplied only through the process environment and was not written or logged.

2026-08-16 upstream sync: `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 57 passed, 36 deselected, with the pre-existing `PytestReturnNotNoneWarning`.

2026-08-16 upstream sync: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_interactive_helper_lemma.py` — 15 passed against real Rocq in 177.32s.

2026-08-16 upstream sync: focused CoqPyt cache, context, Rocq 9, session-cache, pin, and stable-key tests — 12 passed in 0.46s.

2026-08-16 upstream sync: real backend contract and existing migrated agent workflow — 2 passed in 189.33s; certificate replay passed.

2026-08-16 upstream sync: deterministic NTP4VC `func_literals_Top_g4.g4` agent smoke — 1 passed in 12.67s with no model request; source preservation and library mappings passed.

2026-08-17: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_prover_backend_contract.py proof-search/tests/test_proof_controller_backend.py proof-search/tests/test_context_search.py proof-search/tests/test_cli_backend.py` — 32 passed in 3.32s after moving and renaming the deterministic backend stub and covering its unknown-theorem error.

2026-08-17: `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 58 passed, 36 deselected in 3.37s. The pre-existing `PytestReturnNotNoneWarning` in `test_get_similar_history.py` remains.

2026-08-17 Lean: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_lean_protocol_unit.py proof-search/tests/test_lean_backend_unit.py` — 31 passed in 0.17s with no Lean toolchain involved.

2026-08-17 Lean: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_lean_backend.py` — 3 passed in 141.55s against Lean 4.21.0 and Mathlib from `/workspace/NTP4VC/data/why3`. The run covered open, rejection atomicity, the `sorry` guard, branching, checkpoint and rollback, both query forms, a helper scope, completion, and certificate saving; the saved certificate replayed with `lake env lean`, and the fixture source was unchanged.

2026-08-17 Lean: `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 90 passed, 39 deselected in 3.61s. The pre-existing `PytestReturnNotNoneWarning` in `test_get_similar_history.py` remains.

For later milestones, record the date, container command, result, and relevant skipped tests.

## Current handoff

- Last completed milestone: 4, the Lean REPL backend.
- Milestone 3 commits:
  - `f8bc4b889396ece605a4d232ca7853f55bd7cefd` — separate the Rocq session, add the backend factory, preserve Dune basenames and mappings, and stabilize cache identity;
  - `2d9080b96a85ff778373fa115342262c1efba694` — run proof control and context search through `ProverBackend`;
  - `a579d02ab7f079ecb84fc620bc5e9fc1dbbfc24e` — select/configure Rocq through the CLI and close resources on normal, failure, cancellation, and teardown paths;
  - `0e2a51f57c9581350302feaf3a9913b79f0c75e6` — retire runtime and test references to `CoqInterface`;
  - `e72ff7aed04053f1bb2d6212d6c2c27205739779` — validate the migrated repository and deterministic NTP4VC Rocq workflows; and
  - `a79a6b1ad56c018b52f039a37b7aa06257961935` — keep native helper, command classification, normalization, and automation syntax behind the backend;
  - `9770c97a726416ab28d2639f92e5fe70e8c5b7bf` — pin the complete vendored CoqPyt source to v1.1.0, remove the legacy interface, and version/clean the cache namespace;
  - `ec15bd8ef2828b19d26f89879061c901b0122572` — restore verbose CLI startup, token, cache, cost, and final-status diagnostics; and
  - `dcffcd93b119aee2fb24d04da9c8cebe412df788` — add the explicitly gated, exactly-one-request live NTP4VC validation.
- Compatibility layer: none. `backend.coq_interface` was deleted; external proof callers must use `ProverBackend` through the backend factory. `CoqPytSession` exists only inside the Rocq adapter and low-level diagnostics.
- Post-Milestone 3 upstream synchronization: merge commit `76d1c787bf20bd04ff12130097db9b804313283b` integrates parent `main` tip `b9aff7b72e69796f914c0b17cc75371765210d81` through the standard `upstream` remote. Incoming legacy-interface changes were ported to the typed async backend; the compatibility layer remains absent.
- Known risks:
  - The first use of a new CoqPyt version/project identity remains slow because CoqPyt parses and serializes the imported Why3/Rocq context. The measured cold NTP4VC run took 453.85 seconds; the immediate warm repeat took 10.96 seconds. Random private paths no longer cause repeated misses.
  - NTP4VC startup depends on prebuilt Why3/Rocq artifacts and exact library mappings. A CoqPyt version change, source/import change, library-mapping change, or `_CoqProject` option change intentionally creates a new identity and pays the cold cost.
  - The live smoke used one request and a deliberately trivial `True` theorem. It proves the end-to-end model/backend/certificate path, not model effectiveness on representative NTP4VC obligations.
- Milestone 4 commits:
  - `c8412b8` — parse the Lean 4 REPL protocol;
  - `9d4c17a` — add the Lean REPL prover backend;
  - `26030d2` — select the Lean backend from configuration and the CLI; and
  - `67e1368` — pin and install the Lean REPL toolchain.
- Lean setup: run `scripts/provers/setup_lean_repl.sh` and export the printed path as `LEAN_REPL_PATH`, or set `lean.repl_path`. Point `lean.project_root` (or `--lean-project`, or `LEAN_PROJECT_ROOT`) at `/workspace/NTP4VC/data/why3`, which supplies Mathlib and the generated Why3 library.
- Known Lean risks:
  - Only 2 of the 71 generated `Why3` Lean modules and 2 VC modules are built in the current container, so most NTP4VC Lean obligations cannot be opened until `lake build` is run for them. The integration fixture avoids this by importing only `Mathlib.Tactic`.
  - Elaborating imports dominates `open`: `import Mathlib.Tactic` took about 12 seconds and `import Why3.Base` about 90 seconds. This cost is paid once per session, not per tactic.
  - Helper scopes and the default `aesop` automation require Mathlib. A Lean project without Mathlib can prove goals but cannot open helper scopes.
- Exact Milestone 5 task: unblock the IsaREPL server first, then implement `IsaREPLBackend` and its protocol parser, parser unit tests, contract tests, and a minimal Isabelle integration fixture, and verify process cleanup and recovery after malformed or rejected commands.
- Milestone 5 setup status: see the Milestone 5 section above. `scripts/provers/setup_isa_repl.sh` reproduces everything that works; the remaining blocker is the patched Isabelle that IsaREPL requires.
- Environment changed outside the repository during Milestone 5 work: the four IsaREPL components are registered in `~/.isabelle/Isabelle2025-2/etc/components`; `Isa_REPL`, `Auto_Sledgehammer`, and `Performant_Isabelle_ML` heaps were built; the client packages plus `watchdog`, `lmdb`, `platformdirs`, and `xxhash` were installed into `/opt/venv`; and `~/.isabelle/Isabelle2025-2/etc/settings` was created to cap the JVM and Poly/ML heaps. Deleting that settings file restores Isabelle's stock memory behaviour, at the cost of the server being OOM-killed here.
- The worktree was clean at the start of Milestone 3. `temp_paper/` was not modified or committed.
