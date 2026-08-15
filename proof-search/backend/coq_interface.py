"""Deprecated compatibility import for the pre-backend Rocq API.

External callers should construct :class:`backend.coqpyt_backend.CoqPytBackend`
through the backend factory. This alias remains for third-party scripts that
still import ``backend.coq_interface`` and can be removed once those scripts
have migrated to ``ProverBackend``.
"""

from __future__ import annotations

import warnings

from .coqpyt_session import CoqPytSession

warnings.warn(
    "backend.coq_interface is deprecated; use CoqPytBackend through "
    "ProverBackend instead",
    DeprecationWarning,
    stacklevel=2,
)

# Removal condition: delete this alias after supported external entry points no
# longer import backend.coq_interface.
CoqInterface = CoqPytSession

__all__ = ["CoqInterface"]
