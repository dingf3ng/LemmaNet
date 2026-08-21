# Multi-prover backend handoff

## Goal

Give the proof agent one typed asynchronous interface for Rocq, Lean, and Isabelle. These are the prover families used by NTP4VC. The implementations use CoqPyt, the leanprover-community REPL, and Isabelle-MCP's PIDE component. The plan originally named LeanITP and IsaREPL; the dated decisions below record why neither was used.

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

Status: complete.

- Pin and document the Isabelle and interaction-layer versions used by NTP4VC.
- Implement `IsabelleBackend` and its theory-text layer.
- Add parser unit tests, contract tests, and a minimal Isabelle integration fixture.
- Verify process cleanup and recovery after malformed or rejected commands.

Stop when the contract suite and minimal Isabelle proof pass in a fresh container. Update setup and test records, then commit. Suggested commit: `feat: add IsaREPL prover backend`.

#### Isabelle lifecycle differences from Rocq and Lean

- Isabelle is document-oriented, so the adapter follows the Rocq one: it proves in a private copy, applies a command by appending it and re-evaluating, and rolls back by re-evaluating a shorter proof. Rollback is replay-based, not an exact restore as in Lean.
- A theory's name must match its file name. The working copy is renamed to its temporary name, and a saved certificate is renamed to its destination; saving under the original file name therefore reproduces the original header.
- `sorry` is a terminal proof command and Isabelle prints no proof state for it, so the initial goal is read from the end of the theorem's statement rather than from the placeholder.
- An unfinished proof also makes the theory's closing `end` fail. Only errors overlapping the commands just evaluated reject a command; errors past them are an artefact of the proof still being open.
- The asynchronous client is loop-bound and `isabelle_mcp` keeps one evaluation state per process. The adapter absorbs both: every session runs on one private loop owned by the backend, and evaluations are serialized on it. Callers use any event loop, a fresh loop per call, or several live sessions, exactly as with Rocq and Lean. The residual differences are that two Isabelle sessions in one process evaluate one after another rather than in parallel, and that each session is a full Isabelle process needing about 2 GB.

### 6. Validate NTP4VC

Status: complete.

- Select at least one small NTP4VC theorem per prover with known expected results.
- Run each through the same agent entry point and backend selection path.
- Check state rendering, command rejection, rollback, completion detection, and saved proof output.
- Document commands, tool versions, runtime requirements, and reproducible failures.
- Update user documentation only after the commands have been verified in the container.

Stop when all three smoke tests are reproducible. Commit code and fixtures separately from large result data. Suggested commit: `test: validate prover backends on NTP4VC`.

#### NTP4VC validation runs

All three provers ran through `proof-search/main.py` with `--backend` selection, `--interactive`, and a scripted stdin, which drives the real controller and backend deterministically with zero model requests (each log ends with `API calls: 0`). Each script checked state rendering (`status`), a deliberately rejected command with unchanged state, an accepted command followed by `rollback`, a native context query (`search`), completion detection, and `--save-proof`. The shared configuration fixture is `proof-search/configs/ntp4vc_validation.json` (120 s prover timeout, relative `validation-output` directory, recording and history context off).

The selected obligations, scripts, and replays, run from an empty working directory:

- Rocq — `func_literals_Top_g4.g4 : True` (`data/why3/pearl/tests/func_literals_vcg/rocq/func_literals_Top_g4.v`):

  ```
  python3 /workspace/LemmaNet/proof-search/main.py \
    /workspace/NTP4VC/data/why3/pearl/tests/func_literals_vcg/rocq/func_literals_Top_g4.v \
    --theorem g4 --backend rocq \
    --config /workspace/LemmaNet/proof-search/configs/ntp4vc_validation.json \
    --library-path /workspace/NTP4VC/_build/default/generation/rocq/Why3 Why3 \
    --library-path /workspace/NTP4VC/data/why3/pearl/tests/func_literals_vcg/rocq tests.func_literals_vcg \
    --interactive --save-proof ./func_literals_Top_g4.v <<'EOF'
  status
  tactic bogus_tactic.
  status
  tactic pose proof I as HI.
  rollback
  search Search True.
  tactic exact I.
  EOF
  ```

  The certificate contains only `exact I.` and replays with `coqc -R …/Why3 Why3 -R …/rocq tests.func_literals_vcg func_literals_Top_g4.v` (one pre-existing `Zeuclid` deprecation warning, no errors).

- Lean — `add_list_AddListImp_mainqtvc.main'vc : True` (`data/why3/pearl/add_list_vcg/lean/add_list_AddListImp_mainqtvc.lean`), one of the two generated VC modules already built in this container; it imports only the two built `Why3` modules (`Why3.Base`, `Why3.why3.Ref.Ref`) plus a built helper module:

  ```
  python3 /workspace/LemmaNet/proof-search/main.py \
    /workspace/NTP4VC/data/why3/pearl/add_list_vcg/lean/add_list_AddListImp_mainqtvc.lean \
    --theorem "main'vc" --backend lean \
    --config /workspace/LemmaNet/proof-search/configs/ntp4vc_validation.json \
    --lean-project /workspace/NTP4VC/data/why3 \
    --lean-repl "$(scripts/provers/setup_lean_repl.sh | tail -1)" \
    --interactive --save-proof ./add_list_AddListImp_mainqtvc.lean <<'EOF'
  status
  tactic bogus_tactic
  status
  tactic have h : True := trivial
  rollback
  search #check And.intro
  tactic exact trivial
  EOF
  ```

  The certificate replays with `lake env lean <saved file>` from `/workspace/NTP4VC/data/why3`.

- Isabelle — `sorted_tail'vc` (`data/why3/pearl/huffman_with_two_queues_vcg/isabelle/huffman_with_two_queues_Top_sorted_tailqtvc.thy`), goal `sorted (drop 1 s)` under `sorted s`:

  ```
  python3 /workspace/LemmaNet/proof-search/main.py \
    /workspace/NTP4VC/data/why3/pearl/huffman_with_two_queues_vcg/isabelle/huffman_with_two_queues_Top_sorted_tailqtvc.thy \
    --theorem "sorted_tail'vc" --backend isabelle \
    --config /workspace/LemmaNet/proof-search/configs/ntp4vc_validation.json \
    --isabelle-logic NTP4Verif --isabelle-session-dir /workspace/NTP4VC \
    --interactive --save-proof ./huffman_with_two_queues_Top_sorted_tailqtvc.thy <<'EOF'
  status
  tactic apply no_such_method
  status
  tactic apply (cases s)
  rollback
  search find_theorems "sorted_wrt _ (drop _ _)"
  tactic apply (simp add: fact0)
  EOF
  ```

  `apply (cases s)` demonstrated branching (two rendered goals) before the rollback; the query found `List.sorted_wrt_drop`, whose `[simp]` declaration is why `apply (simp add: fact0)` closes the goal. The certificate replays with zero errors through a fresh `IsabelleLSPClient` evaluation of the saved theory (logic `NTP4Verif`, session dir `/workspace/NTP4VC`).

  All three benchmark sources kept their original `Admitted.`/`sorry` text after the runs.

Tool versions: Rocq 9.0.0 (coq-lsp 0.2.3), Lean 4.21.0 (lake 5.0.0, REPL pin `b4967b3` at the path printed by `scripts/provers/setup_lean_repl.sh`), Isabelle2025-2 with isabelle-mcp 0.3.1, Python 3.12.3. Runtime: the Rocq open costs about 10 s against the warm CoqPyt cache (about 454 s cold); the Lean open costs about 18 s with the needed `.olean` files built; the Isabelle run costs about 2.5 min end to end, dominated by prover start and per-command re-evaluation, and needs about 2 GB.

Reproducible failure found and fixed: rollback on NTP4VC Rocq obligations failed with "No 'Proof.' step found; cannot safely reset" because the generated files have no `Proof.` command; see the dated decision and `test_rollback_without_proof_marker`.

#### Section 4 check of the backend API

- Context awareness (paper §4.1): every backend exposes the Table 1 query surface through `ProverBackend.query`, and queries never advance the proof. Verified in the runs above with `Search True.` (Rocq), `#check And.intro` (Lean), and `find_theorems "sorted_wrt _ (drop _ _)"` (Isabelle); the Isabelle contract test additionally covers `thm`, `print_statement`, `term`, and `find_consts`. The decision of when to query stays in the agent: the chat session's tools are `plan`, `tactic`, `query`, `rollback`, and `helper_lemma`, and `ContextSearch` forwards a chosen query to the backend.
- Proof tree awareness (paper §4.2): the backend reports open subgoals in `ProofState.goals` after every accepted command and completion as `ProofState.is_complete`; the tree itself lives in the agent's `ProofTree`, which attached, branched (two subgoal nodes under `apply (cases s)`), and pruned nodes on rollback identically over all three backends in the logs.
- Context-assisted feedback handling (paper §4.3): a rejected command raises `CommandRejectedError` carrying the prover feedback with the state unchanged, which `ProofController` turns into a revision prompt (`_rejection_prompt`, `enable_error_feedback`); persistent errors past `max_errors` steer the model toward a context query, rollback, or new plan and add similar-history feedback (`_provide_history_feedback`); successful steps are recorded by `TacticHistoryManager` for on-the-fly learning, and the record is backend-independent — the Lean run loaded the two entries the Rocq run had just written.

### 7. Make agent prompting backend-aware

Status: complete (deterministic verification only; live re-run of the previously failing Lean/Isabelle model runs is pending explicit authorization — see Current handoff).

The Milestone 6 live test found that the typed backend contract was prover-agnostic but the agent's LLM-facing prompting was not: `agent/context_manager.py` hardcoded "Coq" and `coq_version` into the system prompt and every tool description, and `ContextManager.build_initial_prompt` re-parsed the raw source file with `utils/coq_utils.py:extract_essential_proof_content`, a Rocq-only text extractor. Against Lean and Isabelle sources this produced "(current theorem not found)" and Rocq-syntax query suggestions the other backends correctly reject, burning 25 API calls per run with zero proof progress.

- Added `agent/rendering.py`: prover-agnostic rendering of a typed `ProofState` (goal, hypotheses, a capped slice of global context) shared by `context_manager.py` and `proof_controller.py`. It is its own module because `proof_controller.py` imports `ContextManager`, so the renderers could not live in either file without a circular import. `proof_controller.py`'s `render_goals`/`render_hypotheses` now import from here instead of defining their own copies.
- Added `BackendPromptProfile` and a `rocq`/`lean`/`isabelle` lookup table in `context_manager.py`: display name, tactic examples, native query syntax, the unsound-completion command name, and the helper-lemma native construct, one entry per backend. An unrecognized `backend_name` falls back to the Rocq profile rather than raising, since a wrong prompt is recoverable and a crash here would abort a session over a cosmetic mismatch.
- `CoqChatSession` (name kept for compatibility) and `ContextManager` both take a `backend_name` constructor argument, defaulting to `"rocq"` so every existing caller that omits it is unaffected; `main.py` passes the CLI-selected `backend_name` through. The system prompt and the `tactic`/`query`/`helper_lemma` tool descriptions are now built per instance from the profile instead of fixed Coq-only class constants.
- `build_initial_prompt` now renders `self.backend_state` through `render_initial_context` instead of reading and re-parsing the source file. This is a strict improvement for all three backends, not just a Lean/Isabelle patch: it needs no prover-specific parsing, so it cannot go stale the way a syntax-specific extractor can. `coq_utils.extract_essential_proof_content` and `ContextManager.extract_essential_proof_content` are unchanged and still exercised directly by `tests/test_extract_proof_content.py`; nothing in the main flow calls them anymore.
- Two safety-rule lines in the system prompt were Rocq-specific advice ("NEVER use 'repeat'...", "Prefer 'lia' for arithmetic") and are now phrased generically (looping tactic combinators; built-in arithmetic/decision-procedure tactics), since exact equivalents for Lean and Isabelle were not validated live in this milestone.

Stop when the deterministic tests demonstrate correct per-backend prompts and the live Rocq test record's default behavior is unchanged. Get explicit authorization before spending API budget on a live re-run. Suggested commit: `fix: make agent prompting backend-aware`.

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
- 2026-08-17: Drive Isabelle through Isabelle-MCP's `isabelle mcp_server` PIDE/LSP component instead of IsaREPL, and revert the IsaREPL tooling. IsaREPL hard-depends on an Isabelle patched through `my_better_isabelle_prover`, whose patch modifies Pure/ML and Scala; Isabelle-MCP ships a prebuilt component, needs no patch, and invalidates no session heap. A spike confirmed goals, branching, atomic rejection, completion, and `find_theorems` on a real NTP4VC obligation with the `NTP4Verif` session. Affected files: `proof-search/backend/isabelle_*.py`, `scripts/provers/`.
- 2026-08-17: Integrate at the LSP layer (`IsabelleLSPClient`) rather than through MCP-over-stdio. The repository already reaches Rocq through coq-lsp, so this keeps one shape for document-oriented provers and avoids wrapping a library in an agent-facing tool protocol. The risk accepted is that the PIDE extension methods are the tool author's own rather than a third-party contract.
- 2026-08-17: The backends must be interchangeable, so `IsabelleBackend` runs every session on a private event loop it owns rather than the caller's. The asynchronous client underneath binds its subprocess transport, reader task, and locks to the creating loop, and `isabelle_mcp.evaluation` guards one in-flight evaluation per process; absorbing both in the adapter keeps the contract identical to Rocq and Lean instead of pushing an event-loop rule onto callers. Affected files: `proof-search/backend/isabelle_backend.py`.
- 2026-08-17: Add `proof-search/tests/test_backend_parity.py`, one contract scenario run against every implemented backend. `AGENTS.md` asks for contract tests that run against every implementation, and until now only the deterministic stub was covered; a shared scenario is what actually shows the three provers behave the same.
- 2026-08-17: `query` accepts any native diagnostic command in every backend, not just theorem search. Table 1 of the paper gives Rocq five query commands, and the Isabelle and Lean backends expose the same breadth through their own syntax. Affected files: `proof-search/backend/isabelle_backend.py`, `proof-search/backend/lean_backend.py`.
- 2026-08-17: Validate Milestone 6 through `main.py --interactive` with a scripted stdin rather than new test code. The interactive session drives the real CLI entry point, backend selection, `ProofController`, and state rendering deterministically with zero model requests, and the exact commands recorded in the milestone section reproduce the smoke tests by copy-paste. Affected files: `proof-search/configs/ntp4vc_validation.json`.
- 2026-08-17: Fix the live-run prompting gap by adding a small per-backend `BackendPromptProfile` table in the agent rather than moving prompt wording into each `ProverBackend` implementation. The paper's boundary keeps prover-specific syntax in the adapter and policy (including what to tell the model) in the agent; the exact tactic/query examples shown to the model are prompt-engineering choices, not part of the typed contract, and keeping them in one small agent-side table makes them easy to compare and tune across backends. Affected files: `proof-search/agent/context_manager.py`.
- 2026-08-17: Extract `render_goals`/`render_hypotheses` out of `proof_controller.py` into a new `agent/rendering.py` instead of duplicating them in `context_manager.py`. `proof_controller.py` imports `ContextManager`, so the shared renderers cannot live in either file without a circular import; a small neutral module is simpler than restructuring that import direction. Affected files: `proof-search/agent/rendering.py`, `proof-search/agent/proof_controller.py`, `proof-search/agent/context_manager.py`.
- 2026-08-17: Build the initial prompt from the typed `ProofState` for every backend, not only Lean and Isabelle. `extract_essential_proof_content`'s Rocq-source dependency slicing is no longer called from the main flow; the function and its own test are left in place since removing them was not necessary to fix the bug. The typed goal/hypotheses are capped and backed by the paper's own design: the agent is meant to decide what more context it needs through `query`, not receive everything upfront. Affected files: `proof-search/agent/context_manager.py`, `proof-search/agent/rendering.py`.
- 2026-08-17: Rocq rollback's floor is the number of steps present when the file was loaded, not a literal `Proof.` marker. NTP4VC-generated obligations write `Theorem … .` directly followed by `Admitted.`, so requiring the marker made every rollback fail on them; the loaded step count protects the same source-owned steps and also covers `Proof with …` variants. Affected files: `proof-search/backend/coqpyt_session.py`, `proof-search/tests/test_coqpyt_backend.py`.

- 2026-08-18: `IsabelleBackend` polls `evaluation_status` until an `in_progress` evaluation finishes, bounded by the session timeout, instead of calling the next tool immediately. `evaluate_to` returns when its own polling budget expires even though PIDE is still processing, leaving the module-level evaluation guard armed, so the next call failed with "Evaluation in progress"; first loads of heavy import graphs (NTP4VC `div_Div_div_sb_qrqtvc`, ~20 imported theories) routinely outlast that budget. Found by the three-backend study preflight. A true never-finishing evaluation now raises `ProverTimeoutError`. Theories importing same-directory `./` theories still cannot be opened: the backend proves in a temp-dir working copy, so relative imports never resolve; that limitation is now surfaced as the timeout. Affected files: `proof-search/backend/isabelle_backend.py`, `proof-search/tests/test_isabelle_backend_unit.py`.

- 2026-08-18: `IsabelleBackend.save_proof` requalifies fact references carrying the working theory's name (`LemmaNetWorking.<fact>`) to the certificate's destination name. Commands are accepted inside the renamed working copy, so the model legitimately cites session facts under that name; renaming only the theory header left those references dangling and the certificate failed replay while the in-session proof was valid. Observed on the NTP4VC three-backend study run of `imp_SymStateSet_of_list_to_listqtvc` (`of_list_to_list'vc`): replay reported one error, and requalifying the two `simp`/`metis` references replayed with zero errors. Affected files: `proof-search/backend/isabelle_backend.py`, `proof-search/tests/test_isabelle_backend_unit.py`.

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

2026-08-17 Isabelle: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_theory_unit.py proof-search/tests/test_isabelle_backend_unit.py` — 30 passed in 0.14s with no Isabelle involved.

2026-08-17 Isabelle: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_backend.py` — 3 passed in 164.53s against stock Isabelle2025-2. The run covered open, rejection atomicity, branching, checkpoint and rollback, five query forms, completion, and certificate saving; the saved certificate replayed without errors through a fresh prover. It also opened the real NTP4VC obligation `sorted_tail'vc` with the `NTP4Verif` session, reaching goal `sorted (drop 1 s)`, and left that benchmark file unchanged.

2026-08-17: `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 126 passed, 42 deselected in 3.01s. The pre-existing `PytestReturnNotNoneWarning` in `test_get_similar_history.py` remains.

2026-08-17 parity: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_backend_parity.py` — 3 passed in 73.23s. The same scenario ran against Rocq, Lean, and Isabelle: open, setup, checkpoint, rejected command with unchanged state, branching, rollback, query, foreign-checkpoint rejection, completion, invalid `apply` after completion, certificate saving with overwrite behaviour, source preservation, and idempotent close.

2026-08-17 Isabelle: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_backend.py` — 2 passed, 1 skipped in 124.27s, driving the backend with one `asyncio.run` per operation. The skip is `test_two_sessions_are_live_at_once`: two sessions need about 4400 MB and 3365 MB were available.

2026-08-17 Isabelle, after the container's memory was increased to 11948 MB total (8016 MB available at rest): `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_backend.py::test_two_sessions_are_live_at_once` — 1 passed in 56.06s. Two concurrent Isabelle sessions opened, advanced independently, and correctly rejected a checkpoint foreign to one of them.

2026-08-17 Rocq rollback fix: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_coqpyt_backend.py::test_rollback_without_proof_marker` — 1 passed in 11.16s against Rocq 9.0.0. The fixture states the theorem and immediately writes `Admitted.` with no `Proof.` command, checkpoints, branches with `split.`, and rolls back. Before the fix the rollback failed with "No 'Proof.' step found; cannot safely reset", observed on the real NTP4VC obligation `func_literals_Top_g4.g4`.

2026-08-17 NTP4VC validation: the three deterministic `main.py --interactive` commands recorded under Milestone 6 all exited 0 with `API calls: 0`. Each log shows the rendered state, the rejected command with an unchanged state, the accepted command and its rollback, the query output, completion, and the saved certificate. Replays passed: `coqc` (one pre-existing deprecation warning), `lake env lean` from `/workspace/NTP4VC/data/why3`, and a fresh `NTP4Verif` Isabelle evaluation with 0 errors. All three benchmark sources were byte-identical afterwards. Wall time: about 12 s for Rocq against the warm CoqPyt cache, about 20 s for Lean, about 2.5 min for Isabelle.

2026-08-17: `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 126 passed, 46 deselected in 7.84s after the rollback fix. The pre-existing `PytestReturnNotNoneWarning` in `test_get_similar_history.py` remains.

2026-08-17 live, explicitly authorized by the user: `LEMMANET_RUN_LIVE_API=1 PYTHONPATH=proof-search pytest -q proof-search/tests/test_agent_ntp4vc_smoke.py::test_ntp4vc_g4_with_single_live_model_request` — 1 passed in 23.37s: exactly one model request, `exact I.`, `coqc` replay, source preserved. The credential was supplied only through the process environment.

2026-08-17 live, explicitly authorized by the user: the same `main.py` commands as the deterministic Lean and Isabelle runs, but non-interactive with `--max-steps 6` and a real model (`openai/gpt-5.2-2025-12-11`). Both failed reproducibly with exit 1 after 25 API calls (about $0.06 each): the initial prompt contained "(current theorem not found)", the model issued Rocq-syntax queries (`Show.`, `Show Goal.`) that the Lean and Isabelle backends rejected, the consecutive rejections exhausted the context-query limit, and the run looped on `plan` calls until the step limit. The backends behaved per contract throughout: every rejection was atomic, feedback was returned, and the benchmark sources were unchanged. Root causes are agent-side and Rocq-specific prompting: the system prompt at `agent/context_manager.py:198` names Coq and `coq_version` regardless of backend, and `build_initial_prompt` extracts the theorem with `utils/coq_utils.py:extract_essential_proof_content`, which parses only Rocq syntax.

2026-08-17: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_rendering.py proof-search/tests/test_context_manager_backend_profiles.py proof-search/tests/test_cli_backend.py` — 47 passed. Covers: every backend profile is distinct and complete; an unrecognized backend name falls back to Rocq instead of raising; the system prompt and `tactic`/`query`/`helper_lemma` tool descriptions name the right prover and offer that prover's native query syntax with no other backend's syntax leaking in; omitting `backend_name` reproduces the exact original Rocq prompt text byte-for-byte; `build_initial_prompt` renders the typed goal and hypotheses correctly even when the source file holds text no Rocq parser could read (the deterministic reproduction of the live-run failure); and `main.py`'s `initialize_components` threads the CLI-selected backend into a real `ContextManager`, not just a test double.

2026-08-17: `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 151 passed, 46 deselected. No prompt-related test needed updating for the refactor; the 25 new tests are additions.

2026-08-17: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_agent_rocq_workflow.py proof-search/tests/test_agent_ntp4vc_smoke.py::test_ntp4vc_g4_runs_through_agent_without_model_call` — 2 passed in 21.33s, confirming no regression in the real deterministic Rocq agent workflow. Both tests use their own `build_initial_prompt` stub rather than the real `ContextManager`, so the dedicated tests above are what verify the fix itself.

2026-08-17 live, explicitly authorized by the user: re-ran the exact two commands that failed in the 2026-08-17 live test record above (same obligations, `--max-steps 6`, `openai/gpt-5.2-2025-12-11`), now against the fixed prompting, from an empty working directory outside the repo.

- Lean (`main'vc : True`): succeeded in 1 API call, $0.0025. The initial prompt correctly read `Theorem: main'vc` / `Goal: True`; the model issued the real Lean tactic `exact True.intro` immediately, no queries needed. The saved certificate replayed with `lake env lean` (exit 0) from `/workspace/NTP4VC/data/why3`. The benchmark source kept its `sorry`.
- Isabelle (`sorted_tail'vc`): did not complete within the 6-step budget (22 API calls, $0.0324, 78.5% cache hit rate, exit 1, "Proof incomplete") — but the failure mode is unrecognizable from the previous one. The model formed a correct plan naming the right proof idea (`sorted_wrt`/`sorted_tl`-style lemmas, case split on `s`), issued syntactically valid `find_theorems` queries, found and used a real relevant lemma (`List.linorder_class.sorted_tl: sorted ?xs ⟹ sorted (tl ?xs)`) via `apply (simp add: sorted_tl)`, and made genuine incremental progress (`sorted (drop 1 s)` → `sorted (drop (Suc 0) s)`, a full rollback and retry after one failed `apply (cases s) simp_all`) before running out of steps short of closing the goal. This is ordinary proof-search difficulty on a real obligation, not a backend-compatibility failure — the prior run never got this far because every action was rejected outright. The benchmark source kept its `sorry`; no certificate was written, correctly, since `save_proof` requires `COMPLETE` and the proof never reached it.
- Total cost: $0.0349. The API key was supplied once through a temporary out-of-repo file (never a shell env var, since this session's Bash tool spawns a fresh subprocess from a static per-session snapshot rather than a live shared shell — plain `export` in an attached terminal does not reach it), read once, and deleted immediately after both subprocess invocations had captured their own copies.
- This confirms the Milestone 7 fix on real API traffic: the specific bug (Coq-only prompting) is resolved on both previously affected backends. Isabelle proving this particular obligation end to end remains open; a follow-up attempt could raise `--max-steps`, relax `max_context_search`, or try a different obligation.

2026-08-18: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_backend_unit.py proof-search/tests/test_isabelle_theory_unit.py` — 32 passed in 1.19s, including the two new regression tests for the in-progress-evaluation wait (added first and observed failing). `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 153 passed, 46 deselected. `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_backend.py` — 3 passed in 173.58s against stock Isabelle2025-2. With the fix, the previously unopenable NTP4VC obligation `div_Div_div_sb_qrqtvc` (logic `NTP4Verif`, heaps `Why3STD`, `mach`, `pearl_multiprecision_lib` prebuilt) opened and rendered its goal; the open took about 16 minutes, dominated by prover start and the first source-load of its import graph.

2026-08-18 certificate requalification: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_backend_unit.py proof-search/tests/test_isabelle_theory_unit.py` — 33 passed (regression test added first and observed failing). `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 154 passed, 46 deselected. The affected study certificate, requalified exactly as the fixed `save_proof` emits it, replayed through a fresh `NTP4Verif` prover with zero errors.

For later milestones, record the date, container command, result, and relevant skipped tests.

## Current handoff

- Last completed milestone: 7, backend-aware agent prompting, confirmed live on both previously failing backends (see the 2026-08-17 live test record). Lean produced a real, certificate-replayed proof; Isabelle engaged correctly but did not close its obligation within the step budget.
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
- Milestone 5 commits:
  - `e5fc75e` — revert the IsaREPL tooling;
  - `133d498` — handle Isabelle theory text;
  - `c68f795` — add the Isabelle prover backend;
  - `9a7c0b8` — select Isabelle from configuration and the CLI;
  - `ec95e8a` — pin and install the Isabelle-MCP toolchain; and
  - `7232e0b` — record the Lean query surface.
- Isabelle setup: run `scripts/provers/setup_isabelle_mcp.sh`. It installs `isabelle-mcp` and registers its prebuilt Isabelle component; no patch and no heap rebuild. For NTP4VC obligations pass `--isabelle-logic NTP4Verif --isabelle-session-dir /workspace/NTP4VC`, or set `isabelle.logic` and `isabelle.session_dirs`.
- Known Isabelle risks:
  - Starting a prover costs roughly 15 to 25 seconds, and the `NTP4Verif` session is the heavier of the two measured. Each command re-evaluates the proof, which PIDE serves incrementally at about 3 seconds per step on the measured obligations.
  - Each session is a full Isabelle process costing about 2 GB: available memory fell from 3470 MB to 1511 MB when one started. The container was later given more memory (11948 MB total, 8016 MB available at rest); with that headroom `test_two_sessions_are_live_at_once` passes rather than skipping. See the 2026-08-17 test record entry below.
  - Sledgehammer is not exposed as a tool. `automation_command` defaults to `apply auto`; using sledgehammer would mean writing it into the theory and reading its output back, which is not implemented or tested.
  - `find_consts` and `find_theorems` searched the whole session, which is why the Isabelle contract test asserts non-empty rather than exact results.
- Milestone 6 commits:
  - `0af9831` — roll back Rocq proofs that have no `Proof.` command, found on the real NTP4VC obligation; and
  - the validation commit adding `proof-search/configs/ntp4vc_validation.json` and this record.
- Milestone 7 commits:
  - `8a5aaaa` — share typed-state rendering between the agent's prompt and UI layers (`agent/rendering.py`);
  - `fbcb056` — make agent prompting backend-aware (`BackendPromptProfile`, per-backend tool descriptions, `build_initial_prompt` rebuilt from typed state); and
  - `08c3639` — record the fix in this file.
- Live verification: recorded in the 2026-08-17 live test entry above. Lean produced a real, certificate-replayed proof in one API call; Isabelle engaged correctly (real plan, real lemma search, real tactic progress) but did not close its obligation in 6 steps. The specific bug this milestone targeted — Coq-only prompting making Lean and Isabelle unusable for live runs — is confirmed fixed on real API traffic.
- Every milestone in the original plan (0 through 6) plus the Milestone 7 fix is now complete and, where applicable, live-verified. There is no queued next task; natural follow-up work, none of it blocking, includes: getting the live Isabelle run to actually close a real obligation (raise `--max-steps`, relax `max_context_search`, or pick an easier one), and building or running additional NTP4VC obligations end to end now that all three backends are wired through the same agent path.
- Environment changed outside the repository: `isabelle-mcp` is installed in `/opt/venv` and its component is registered in `~/.isabelle/Isabelle2025-2/etc/components` (undo with `isabelle-mcp uninstall`). The abandoned IsaREPL attempt also left the four IsaREPL components registered there and built `Isa_REPL`, `Auto_Sledgehammer`, and `Performant_Isabelle_ML` heaps; these are unused and can be removed with `isabelle components -x`. `~/.isabelle/Isabelle2025-2/etc/settings` caps the JVM and Poly/ML heaps for this container's memory; deleting it restores Isabelle's stock behaviour.
- The worktree was clean at the start of Milestone 3. `temp_paper/` was not modified or committed.

### Round-2 infrastructure fixes

- 2026-08-19: L1/L2 complete. `LeanReplSession` retains one timed-out request and drains its late answer before sending the next request. If the drain exceeds one command-timeout interval, `LeanReplBackend` restarts the REPL, reopens the source, replays the accepted prefix, invalidates checkpoints tied to the dead process, and retries the next request. The original timed-out command is an atomic `CommandRejectedError`. Logs record timeout rejection, drain, restart, and replay time under `MITIGATION L1`/`L2` markers.
- Regression-first observation: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_lean_repl_session_unit.py proof-search/tests/test_lean_backend_unit.py` failed because `drain_timeout` and `LeanReplDrainTimeoutError` did not exist and backend timeouts propagated fatally.
- Verification: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_lean_repl_session_unit.py proof-search/tests/test_lean_backend_unit.py` — 23 passed in 0.23s.
- 2026-08-19: L3 complete. Lean tactics run under configured `lean.max_heartbeats` (default 200,000); queries use the lower 50,000 bound. Heartbeat errors are atomic rejections and log `MITIGATION L3 heartbeat_rejection`.
- Regression-first observation: the new injection test saw raw commands, and the real-REPL test initially found that `simp` was too small to exhaust one heartbeat. The final deterministic fixture uses `#reduce (List.range 10000).length`, which returns Lean's native maximum-heartbeats error.
- Verification: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_lean_backend_unit.py proof-search/tests/test_lean_repl_session_unit.py proof-search/tests/test_cli_backend.py` — 38 passed in 2.79s. `PYTHONPATH=proof-search pytest -q proof-search/tests/test_lean_backend.py -k max_heartbeats` — 1 passed, 3 deselected in 8.59s.
- 2026-08-19: L4 complete. The Lean profile now prefers `exact?`, `apply?`, `#check`, and scoped `open ... in #check`; it warns that open-ended `#find` can be slow and may be rejected.
- Regression-first observation: the new profile test failed because the prompt presented `#find` first and had no slowness warning.
- Verification: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_context_manager_backend_profiles.py` — 15 passed in 2.13s.
- 2026-08-19: I1 complete. Isabelle open scans quoted `./` imports, copies sibling theories transitively into the private workspace, rejects paths escaping the source tree, and logs copied-file count and copy time.
- Regression-first observation: the new fake-PIDE test opened the main theory but `Helper.thy` was absent from the working directory.
- Verification: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_backend_unit.py proof-search/tests/test_isabelle_theory_unit.py` — 34 passed in 1.20s. Zero-API preflight `python3 runner.py preflight isabelle sumrange_CumulativeTree_tree_of_arrayqtvc` opened `tree_of_array'vc`, rendered its goal, copied two sibling theories in 0.003s, and used 0 API calls; its expected incomplete interactive exit was 1 after scripted `quit`.
- 2026-08-19: I2 complete. An Isabelle `apply` timeout calls PIDE `cancel_evaluation`, restores the accepted prefix under a separate 120-second recovery window, and raises atomic `CommandRejectedError`. Recovery failure closes the backend and preserves the fatal timeout. Logs record restore time under `MITIGATION I2`.
- Regression-first observation: the scripted timeout propagated `ProverTimeoutError` without cancellation. The first real test showed that using the 2-second command deadline for restoration was too short; separating the recovery window made cancel-plus-restore succeed.
- Verification: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_backend_unit.py proof-search/tests/test_isabelle_theory_unit.py` — 35 passed in 1.19s. `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_backend.py -k slow_tactic` — 1 passed, 3 deselected in 32.05s against Isabelle2025-2.
- 2026-08-21: Coq fixture reset now replaces the first complete proof block even when `Proof.`, tactics, and `Qed.` share one line. It validates both delimiters before creating a backup and preserves all surrounding source text.
- Regression-first observation: the inline-proof test retained the completed proof and appended `Admitted.`, reproducing CoqPyt's `IndexError: pop from empty list`.
- Verification: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_test_utils.py` — 1 passed in 0.04s. `PYTHONPATH=proof-search pytest -q proof-search/tests/test_coqpyt_simple.py` — 1 passed in 183.06s against the real Rocq backend, with one pre-existing return-value warning.
- 2026-08-21: I3 complete for a single Isabelle session. An Isabelle-MCP client failure during proof evaluation or a diagnostic query triggers one bounded client replacement, replay of the accepted proof prefix, and one retry. Recovery failure closes the backend and raises `ProverProtocolError`. Logs record recovery time under `MITIGATION I3`.
- Regression-first observation: scripted client exits propagated from both query restoration and tactic evaluation. The new tests fail before recovery and verify non-empty prefix replay after replacement.
- Verification: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_backend_unit.py` — 26 passed in 1.24s. The previously failing real `test_real_backend_contract` passed in 92.08s. The full Isabelle module produced 3 passed and 1 failed in 231.39s: the separate two-live-session case remains environment-sensitive because the original client exited and its replacement also exited during initialization. Final non-integration suite: 173 passed, 48 deselected, one pre-existing warning in 5.41s.
- 2026-08-19: R1 complete. `ablation.max_state_chars` defaults to 12,000 and caps each rendered goal, hypothesis, and global entry with an explicit elision marker directing the model to `query`. Under-cap output remains byte-identical. ContextManager logs each elision, counts elided characters and queries after elision, and emits a final summary.
- Regression-first observation: rendering functions rejected the new `max_chars` argument and returned the complete 300-character fields.
- Verification: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_rendering.py proof-search/tests/test_context_manager_backend_profiles.py proof-search/tests/test_cli_backend.py` — 41 passed in 2.97s.
- 2026-08-19: A1 complete. Optional `llm.max_cost_usd` defaults off. At the ceiling the chat session makes no further model request; after a call crosses it, the controller stops before applying that response and reports `cost budget exhausted` as a terminal budget outcome rather than an error.
- Regression-first observation: CoqChatSession rejected the new configuration argument, and ProofController had no budget-exhausted state and applied the next tactic.
- Verification: `PYTHONPATH=proof-search pytest -q proof-search/tests/test_context_manager_backend_profiles.py proof-search/tests/test_proof_controller_backend.py proof-search/tests/test_cli_backend.py proof-search/tests/test_rendering.py` — 50 passed in 3.03s.
- 2026-08-19 milestone verification: `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 166 passed, 48 deselected in 4.77s (one pre-existing PytestReturnNotNoneWarning). `PYTHONPATH=proof-search pytest -q proof-search/tests/test_lean_backend.py` — 4 passed in 62.32s. `PYTHONPATH=proof-search pytest -q proof-search/tests/test_isabelle_backend.py` — 3 passed, 1 skipped in 153.46s; only the two-concurrent-session test skipped because it needs about 4,400 MB and 3,677 MB was available. Deterministic real Rocq workflows — 2 passed in 18.39s.
- Last completed round-2 fix: A1. All required fixes and milestone-wide verification are complete.
- Known failures: none. One Isabelle concurrency integration test is environment-skipped for documented memory headroom.
- Exact next task: prepare the paired experiment configuration/runner, build Part B targets, and run zero-API preflight.
- 2026-08-19 experiment instrumentation: every live model response now logs a structured `LLM_USAGE` record containing call number, prompt/completion/cached tokens, per-call estimated cost, and cumulative cost. This supplies the fix plan's per-step usage measurement without changing prompts or model calls.
- 2026-08-19 round-2 experiment executed at commit `ab97365`. 39 live runs (Part A: round 1's paired 10 obligations × 3 backends = 30; Part B: 3 obligations round 1 excluded on Isabelle's `./`-import limitation × 3 backends = 9), $25.89 total spend. Results, config, manifest, and per-run logs/certs in `/workspace/experiments/ntp4vc-backend-study/round2/` (`results.csv`, `study_config.json`, `manifest.json`, `runs/`, `certs/`, `replay-results.json`). Report published/updated at the round-1 artifact URL (https://claude.ai/code/artifact/b3328628-5a1d-4f39-9e21-820fa30170d0), which now covers both rounds.
  - Part A paired outcome: proved counts unchanged from round 1 (Rocq 5/10, Lean 4/10, Isabelle 5/10). Infra failures fell from 8/30 (round 1) to 1/30 (round 2): all 6 Lean REPL desyncs and both Isabelle timeouts became ordinary step-limit/budget-exhausted searches. Rocq Part A cost fell from $15.57 to $6.16, driven mainly by A1 catching `verifythis_2019_cartesian_trees` at the $2.00 ceiling instead of $12.34.
  - One new residual infra failure, not present in round 1 and not targeted by any round-2 fix: Rocq's `verifythis_2017_odd_even_sort_rearranging` crashed with `coq_lsp`'s own `Fatal error: out of memory` inside a `repeat rewrite` chain, surfaced as `CoqSessionDesync`. No dmesg/journalctl OOM-killer trace was available in this container to confirm the exact mechanism. This sits alongside the already-deferred `multiprecision/div` CoqPyt recursion limit as an open Rocq-side resource-ceiling gap; neither is fixed by R1 (which caps what the agent sees, not what `coq_lsp` holds internally).
  - Part B (the 3 newly-unblocked obligations): all opened cleanly on every backend (confirming I1); 0/9 proved within budget on any backend — a consistently hard set across all three languages, reported separately from the paired comparison per the experiment plan.
  - Mitigation firing counts across all 39 runs: L1/L2 (Lean drain/restart) 0, L3 (Lean heartbeat) 1, I1 (Isabelle sibling import copy) 6, I2 (Isabelle timeout cancel+restore) 15 (~2.6–2.7s restore each), R1 (state elision) 193 elisions / 1.26M characters capped / 37 follow-up queries. L1/L2 never fired despite being built specifically for round 1's dominant Lean failure mode — round 1's crashes were prevented entirely by L3/L4 (an adapter/prompting fix), not by exercising the language-gap fallback.
  - Certificate replay: 14/14 round-2 certificates (matching 14 proved runs) replay cleanly — 9 via `coqc`/`lake env lean`, 5 via a fresh `NTP4Verif` Isabelle evaluation. All NTP4VC source files verified byte-identical (SHA-256) to their pre-round hashes.
  - Success criteria from `experiment-round2.md`, checked: Lean infra 0/10 (PASS), Lean proved > round-1's 4/10 (MISSED — stayed 4/10), Isabelle's 2 timeout runs become non-infra (PASS in substance — both landed step-limit rather than the named budget-exhausted/proved), no Part A regression (PASS), Rocq Part A cost < $5 (MISSED — landed $6.16), all certificates replay and sources unchanged (PASS).
  - Operational note, not a backend bug: the Isabelle live-run loop died silently after 6 of 13 stems with no exception or OOM trace found; resumed and the remaining 7 completed normally on retry (two of the six original stems, `udouble` and `bitvector`, were among the ones re-run). No evidence this affected any individual run's result — each of the 39 runs is a complete, independently-timed live run with its own log and result record.
- Round-2 fix plan and experiment plan (`fix-plan.md`, `experiment-round2.md`) are both complete and closed by this experiment. Natural follow-on work, none of it blocking: root-cause the Rocq `coq_lsp` OOM (likely needs a Rocq-side analogue of L1/L2 — detect server death, restore from the last-accepted prefix — rather than another prompt/rendering change); land R2 (CoqPyt's Python recursion limit on `multiprecision/div`) so that obligation can finally be sampled; and the deferred Tier-A scale-up (stratified n ≥ 200, k ≥ 3 runs per pair, non-LLM baseline) once the infra failure rate is confirmed stable across more than one run per pair.
- Verification: `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 167 passed, 48 deselected in 4.51s; one pre-existing `PytestReturnNotNoneWarning`.

### Upstream contribution preparation

- 2026-08-21: Refactor checkpoint complete. Backend implementations now live under `backend/rocq/`, `backend/lean/`, and `backend/isabelle/`; common contract and factory modules remain at `backend/`. All runtime and test imports use the grouped package paths, with no flat compatibility modules retained.
- Verification: `PYTHONPATH=proof-search pytest -q -m 'not integration and not live_api' proof-search/tests` — 173 passed, 48 deselected, one pre-existing `PytestReturnNotNoneWarning` in 5.39s.
- Exact next task: derive four review branches from `upstream/main`: common API, and Rocq/Lean/Isabelle siblings based on that API branch.
- 2026-08-21: Contribution split complete. `contrib/prover-backend-api` is one additive API commit (`877b774`) over `upstream/main`; `contrib/rocq-backend` (`12becef`), `contrib/lean-backend` (`fc01c3a`), and `contrib/isabelle-backend` (`1cdcae5`) are sibling branches based on it. Each backend branch contains the shared API plus exactly one language package and its tests/tooling. The existing upstream `CoqInterface` and agent path are intentionally unchanged so the backend PRs remain independently auditable.
- API audit: additive only; its operations map to the original load, goal/hypothesis observation, tactic application, reset, search, completion, proof output, and close semantics. Verification: 11 contract tests passed and the three API files compile.
- Rocq audit: 27 deterministic API/adapter/vendoring tests passed; 2 real coq-lsp/coqc contract tests passed in 197.12s; 3 original `CoqInterface` regressions passed in 15.02s with one pre-existing return-value warning.
- Lean audit: 51 deterministic API/protocol/session/adapter tests passed in 0.30s; 4 real pinned-REPL/Lake integration tests passed in 55.59s; setup script syntax/help checks passed.
- Isabelle audit: 48 deterministic API/theory/adapter tests passed in 1.28s; 4 real Isabelle2025-2/Isabelle-MCP integration tests passed in 208.31s; setup script syntax/help checks passed.
- Open upstream PRs: API https://github.com/NUS-Program-Verification/LemmaNet/pull/3; Rocq https://github.com/NUS-Program-Verification/LemmaNet/pull/4; Lean https://github.com/NUS-Program-Verification/LemmaNet/pull/5; Isabelle https://github.com/NUS-Program-Verification/LemmaNet/pull/6. All target `main`; backend PR descriptions explicitly depend on #3 and explain that their API commit will disappear from the diff after #3 merges.
- Exact next task: respond to upstream review on #3 first, then rebase or refresh #4–#6 after the API merges if GitHub does not reduce their diffs automatically.
