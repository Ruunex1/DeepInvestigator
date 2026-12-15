"""Windows-local, dependency-free resource sampling for an optional Ollama run."""

import sys
from ctypes import Structure, byref, c_size_t, create_unicode_buffer, sizeof
from ctypes.wintypes import BOOL, DWORD, HANDLE
from dataclasses import dataclass
from threading import Event, Thread
from typing import Any

if sys.platform == "win32":
    from ctypes import WinDLL
else:

    def WinDLL(_name: str, *, use_last_error: bool = False) -> Any:
        raise RuntimeError("Windows DLLs are unavailable on this platform")


def available_physical_ram_bytes() -> int:
    if sys.platform != "win32":
        raise RuntimeError("The local Ollama benchmark currently supports Windows only")

    class MemoryStatus(Structure):
        _fields_ = [
            ("length", DWORD),
            ("memory_load", DWORD),
            ("total_physical", c_size_t),
            ("available_physical", c_size_t),
            ("total_page_file", c_size_t),
            ("available_page_file", c_size_t),
            ("total_virtual", c_size_t),
            ("available_virtual", c_size_t),
            ("available_extended_virtual", c_size_t),
        ]

    status = MemoryStatus()
    status.length = sizeof(status)
    if not WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx(byref(status)):
        raise OSError("Could not read available physical RAM")
    return int(status.available_physical)


@dataclass(frozen=True)
class ProcessMemory:
    pid: int
    name: str
    working_set_bytes: int
    private_bytes: int


def sample_process_memory() -> list[ProcessMemory]:
    """Capture client and Ollama-named processes without a psutil dependency."""
    if sys.platform != "win32":
        raise RuntimeError("The local Ollama memory sampler currently supports Windows only")

    class Counters(Structure):
        _fields_ = [
            ("size", DWORD),
            ("faults", DWORD),
            ("peak_working_set", c_size_t),
            ("working_set", c_size_t),
            ("quota_peak_paged", c_size_t),
            ("quota_paged", c_size_t),
            ("quota_peak_nonpaged", c_size_t),
            ("quota_nonpaged", c_size_t),
            ("pagefile", c_size_t),
            ("peak_pagefile", c_size_t),
            ("private_usage", c_size_t),
        ]

    kernel = WinDLL("kernel32", use_last_error=True)
    psapi = WinDLL("psapi", use_last_error=True)
    kernel.GetCurrentProcessId.restype = DWORD
    own_pid = int(kernel.GetCurrentProcessId())
    kernel.OpenProcess.argtypes = [DWORD, BOOL, DWORD]
    kernel.OpenProcess.restype = HANDLE
    kernel.CloseHandle.argtypes = [HANDLE]
    process_ids = (DWORD * 4_096)()
    returned = DWORD()
    if not psapi.EnumProcesses(process_ids, sizeof(process_ids), byref(returned)):
        raise OSError("Could not enumerate processes")
    samples = []
    for pid in process_ids[: returned.value // sizeof(DWORD)]:
        handle = kernel.OpenProcess(0x0410, False, pid)
        if not handle:
            continue
        try:
            path = create_unicode_buffer(32_768)
            length = DWORD(len(path))
            if not kernel.QueryFullProcessImageNameW(handle, 0, path, byref(length)):
                continue
            name = path.value.rsplit("\\", 1)[-1].lower()
            if pid != own_pid and not name.startswith("ollama"):
                continue
            counters = Counters()
            counters.size = sizeof(counters)
            if not psapi.GetProcessMemoryInfo(handle, byref(counters), DWORD(counters.size)):
                continue
            samples.append(
                ProcessMemory(pid, name, int(counters.working_set), int(counters.private_usage))
            )
        finally:
            kernel.CloseHandle(handle)
    if not any(item.pid == own_pid for item in samples):
        raise OSError("Could not sample benchmark client memory")
    return samples


class OllamaMemoryMonitor:
    """Sample simultaneous process memory; names/PIDs remain visible in output."""

    def __init__(self, *, interval_seconds: float = 0.25) -> None:
        self._interval = interval_seconds
        self._stop = Event()
        self._thread = Thread(target=self._run, daemon=True)
        self._peaks: dict[int, ProcessMemory] = {}
        self._peak_simultaneous_bytes = 0
        self._error: Exception | None = None

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        self._thread.join(timeout=5)
        if self._thread.is_alive() or self._error is not None or not self._peaks:
            raise RuntimeError("Ollama memory sampling failed") from self._error
        return {
            "method": (
                "Windows EnumProcesses/GetProcessMemoryInfo, sampled every "
                f"{self._interval * 1_000:g} ms"
            ),
            "peak_simultaneous_working_set_bytes": self._peak_simultaneous_bytes,
            "processes": [
                {
                    "pid": item.pid,
                    "name": item.name,
                    "peak_sampled_working_set_bytes": item.working_set_bytes,
                    "peak_sampled_private_bytes": item.private_bytes,
                }
                for item in sorted(self._peaks.values(), key=lambda row: row.pid)
            ],
        }

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                samples = sample_process_memory()
                self._peak_simultaneous_bytes = max(
                    self._peak_simultaneous_bytes, sum(item.working_set_bytes for item in samples)
                )
                for item in samples:
                    previous = self._peaks.get(item.pid)
                    if previous is None:
                        self._peaks[item.pid] = item
                    else:
                        self._peaks[item.pid] = ProcessMemory(
                            item.pid,
                            item.name,
                            max(previous.working_set_bytes, item.working_set_bytes),
                            max(previous.private_bytes, item.private_bytes),
                        )
                self._stop.wait(self._interval)
        except Exception as exc:
            self._error = exc
