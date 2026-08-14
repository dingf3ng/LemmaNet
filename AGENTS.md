# Development rules

These rules apply to the whole repository.

## Work in the development container

- Run code, tests, formatters, and prover tools inside the development container.
- Do not assume that packages installed on the host are available in the container.
- Keep setup reproducible. Record new system, opam, and Python dependencies in the repository.
- Do not put credentials, machine-specific paths, caches, generated proof data, or build output in Git.
- Check `git status` before editing. Existing changes belong to the user; do not rewrite or discard them.
- Make small commits at the checkpoints listed in `handoff.md`. Container work may be lost if it is not committed.
- Before each commit, inspect the staged diff and stage only files that belong to the milestone.

## Implementation

- Keep prover-independent policy outside prover adapters.
- Put prover-specific syntax, process control, and response parsing behind the backend interface.
- Use explicit data types for proof states, command results, checkpoints, and errors. Do not pass loosely structured dictionaries across the common interface.
- Define the lifecycle and failure behavior of every backend operation. Reject calls made in an invalid lifecycle state.
- Treat checkpoints as opaque backend-owned values. A caller may store one and pass it back to the backend, but must not inspect or modify it.
- Preserve existing behavior while migrating the Rocq backend. Add compatibility code only when its removal condition is clear.
- Do not hide unsupported features. Raise a specific error or expose a documented capability flag.
- Release prover processes and temporary resources on success, failure, cancellation, and test teardown.
- Avoid broad refactors in feature commits. Keep changes easy to review and revert.

## Tests

- Add contract tests that run against every backend implementation.
- Unit-test response parsing and error mapping without starting a prover when possible.
- Mark tests that require an installed prover as integration tests. They must skip with a clear reason when the executable or benchmark data is absent.
- Cover open, state, successful and failed commands, checkpoint, rollback, query, completion, proof saving, and cleanup.
- Add a regression test before fixing a backend bug.
- Run the smallest relevant test set while developing and the full available suite before a milestone commit. Record commands and results in `handoff.md`.

## Python style

- Follow the style already used in the touched module unless a configured formatter says otherwise.
- Add type hints to new public APIs and use `pathlib.Path` for filesystem paths.
- Use descriptive names. Keep functions focused and control flow direct.
- Catch only errors that can be handled or translated. Preserve the original exception as the cause when translating it.
- Write docstrings for public contracts and behavior that is not clear from the type signature. Do not narrate the code.
- Use the project logger in library code. Do not add decorative symbols or emoji to logs.

## Writing style

- Use simple, precise words.
- State facts, decisions, constraints, and unresolved questions directly.
- Do not add generic introductions, repeated summaries, inflated claims, or filler.
- Do not call work "robust", "clean", "seamless", or "comprehensive" without evidence.
- Comments must explain a constraint or a non-obvious choice. Delete comments that only restate the code.

## Handoff

- Update `handoff.md` when a milestone changes state or a design decision is made.
- Leave the tree buildable at each handoff.
- Record the last commit, tests run, known failures, and the exact next task.
- If work stops before a milestone is complete, commit only a coherent state. Otherwise leave the partial files unstaged and describe them in `handoff.md`.
