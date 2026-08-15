"""Construction and selection of prover backends."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Mapping

from .coqpyt_backend import CoqLibraryPath, CoqPytBackend
from .prover_backend import ProverBackend


class UnknownBackendError(ValueError):
    """Raised when configuration names an unavailable backend."""


SUPPORTED_BACKENDS = ("rocq",)


def create_backend(
    name: str,
    *,
    timeout: int = 10,
    library_paths: Iterable[Mapping[str, str]] = (),
    coqproject_extra_options: Iterable[str] = (),
    workspace: Path | None = None,
) -> ProverBackend:
    """Create a configured backend without opening a prover session."""
    normalized = name.strip().lower()
    if normalized != "rocq":
        raise UnknownBackendError(
            f"unsupported backend {name!r}; available: {', '.join(SUPPORTED_BACKENDS)}"
        )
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
