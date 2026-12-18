"""Opt-in process-wide CPU Torch thread policy; importing this module does not load Torch."""

from threading import Lock
from typing import Any

_lock = Lock()
_configured: dict[int, tuple[Any, int]] = {}


def configure_cpu_torch(torch: Any, *, threads: int, interop_threads: int = 1) -> None:
    """Set non-idempotent inter-op policy once per Torch module before model work."""
    if threads < 1 or interop_threads < 1:
        raise ValueError("Torch thread counts must be positive")
    with _lock:
        previous = _configured.get(id(torch))
        if previous is None or previous[0] is not torch:
            try:
                torch.set_num_interop_threads(interop_threads)
            except RuntimeError as error:
                raise RuntimeError("torch_interop_configuration_conflict") from error
            _configured[id(torch)] = (torch, interop_threads)
        elif previous[1] != interop_threads or torch.get_num_interop_threads() != interop_threads:
            raise RuntimeError("torch_interop_configuration_conflict")
        torch.set_num_threads(threads)
