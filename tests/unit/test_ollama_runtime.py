"""Offline platform guards for the optional Windows-only Ollama sampler."""

import os
import runpy
import sys
from pathlib import Path

import pytest

from deepinvestigator.evaluation import ollama_runtime


def test_non_windows_import_and_calls_never_access_windows_dlls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    namespace = runpy.run_path(str(Path(ollama_runtime.__file__)))
    with pytest.raises(RuntimeError, match="Windows DLLs are unavailable"):
        namespace["WinDLL"]("kernel32")
    with pytest.raises(RuntimeError, match="supports Windows only"):
        namespace["available_physical_ram_bytes"]()
    with pytest.raises(RuntimeError, match="supports Windows only"):
        namespace["sample_process_memory"]()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows memory API smoke test")
def test_windows_memory_calls_remain_read_only() -> None:
    assert ollama_runtime.available_physical_ram_bytes() > 0
    samples = ollama_runtime.sample_process_memory()
    assert any(item.pid == os.getpid() and item.name == "python.exe" for item in samples)
