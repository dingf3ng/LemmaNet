"""Construction and selection of prover backends."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping

from .coqpyt_backend import CoqLibraryPath, CoqPytBackend
from .isabelle_backend import IsabelleBackend
from .lean_backend import LeanReplBackend
from .prover_backend import ProverBackend


class UnknownBackendError(ValueError):
    """Raised when configuration names an unavailable backend."""


SUPPORTED_BACKENDS = ("rocq", "lean", "isabelle")


def _rocq_backend(
    *,
    timeout: int,
    library_paths: Iterable[Mapping[str, str]],
    coqproject_extra_options: Iterable[str],
    workspace: Path | None,
) -> ProverBackend:
    base = workspace.resolve() if workspace is not None else Path.cwd()
    mappings = []
    for item in library_paths:
        path = Path(item["path"])
        if not path.is_absolute():
            path = base / path
        mappings.append(CoqLibraryPath(path.resolve(), item["name"]))
    return CoqPytBackend(
        timeout=timeout,
        library_paths=mappings,
        coqproject_extra_options=coqproject_extra_options,
    )


def _lean_backend(*, timeout: int, options: Mapping[str, Any]) -> ProverBackend:
    repl_path = options.get("repl_path")
    project_root = options.get("project_root")
    return LeanReplBackend(
        repl_path=Path(repl_path) if repl_path else None,
        project_root=Path(project_root) if project_root else None,
        timeout=timeout,
        open_timeout=options.get("open_timeout"),
        max_heartbeats=options.get("max_heartbeats", 200_000),
        automation=options.get("automation", "aesop"),
        use_lake=bool(options.get("use_lake", True)),
    )


def _isabelle_backend(*, timeout: int, options: Mapping[str, Any]) -> ProverBackend:
    return IsabelleBackend(
        logic=options.get("logic") or "HOL",
        session_dirs=options.get("session_dirs") or (),
        timeout=timeout,
        automation=options.get("automation", "apply auto"),
    )


def create_backend(
    name: str,
    *,
    timeout: int = 10,
    library_paths: Iterable[Mapping[str, str]] = (),
    coqproject_extra_options: Iterable[str] = (),
    workspace: Path | None = None,
    options: Mapping[str, Any] | None = None,
) -> ProverBackend:
    """Create a configured backend without opening a prover session."""
    normalized = name.strip().lower()
    if normalized == "rocq":
        return _rocq_backend(
            timeout=timeout,
            library_paths=library_paths,
            coqproject_extra_options=coqproject_extra_options,
            workspace=workspace,
        )
    if normalized == "lean":
        return _lean_backend(timeout=timeout, options=options or {})
    if normalized == "isabelle":
        return _isabelle_backend(timeout=timeout, options=options or {})
    raise UnknownBackendError(
        f"unsupported backend {name!r}; available: {', '.join(SUPPORTED_BACKENDS)}"
    )
