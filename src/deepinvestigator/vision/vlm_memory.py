"""Read-only process memory monitoring, not OS-enforced memory containment."""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

from pydantic import Field

from deepinvestigator.vision.language import Contract


class MemorySample(Contract):
    available_bytes: int = Field(ge=0)
    resident_bytes: int = Field(ge=0)
    peak_bytes: int = Field(ge=0)
    method: str


def sample_memory(pid: int | None = None) -> MemorySample:
    """Windows working set / Linux RSS; peaks are process-lifetime high-water marks."""
    pid = os.getpid() if pid is None else pid
    if sys.platform == "win32":
        from ctypes import wintypes

        class Status(ctypes.Structure):
            _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
                (name, ctypes.c_ulonglong)
                for name in (
                    "total",
                    "available",
                    "page",
                    "avail_page",
                    "virtual",
                    "avail_virtual",
                    "ext",
                )
            ]

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t)
                for name in (
                    "peak",
                    "working",
                    "pool_peak",
                    "pool",
                    "nonpool_peak",
                    "nonpool",
                    "pagefile",
                    "peak_pagefile",
                )
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(Status)]
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        status, counters = Status(), Counters()
        status.length, counters.cb = ctypes.sizeof(status), ctypes.sizeof(counters)
        handle = kernel.OpenProcess(0x0400 | 0x0010, False, pid)
        if not handle:
            raise OSError("memory monitoring unavailable")
        try:
            if not kernel.GlobalMemoryStatusEx(
                ctypes.byref(status)
            ) or not psapi.GetProcessMemoryInfo(
                handle,
                ctypes.byref(counters),
                counters.cb,
            ):
                raise OSError("memory monitoring unavailable")
            return MemorySample(
                available_bytes=status.available,
                resident_bytes=counters.working,
                peak_bytes=counters.peak,
                method="Windows working set; process-lifetime PeakWorkingSetSize",
            )
        finally:
            kernel.CloseHandle(handle)
    if sys.platform != "linux":
        raise OSError("memory monitoring unsupported")
    available = (
        int(
            next(
                line.split()[1]
                for line in Path("/proc/meminfo").read_text().splitlines()
                if line.startswith("MemAvailable:")
            )
        )
        * 1024
    )
    values = {
        line.split(":")[0]: line.split()[1]
        for line in Path(f"/proc/{pid}/status").read_text().splitlines()
        if line.startswith(("VmRSS:", "VmHWM:"))
    }
    return MemorySample(
        available_bytes=available,
        resident_bytes=int(values["VmRSS"]) * 1024,
        peak_bytes=int(values["VmHWM"]) * 1024,
        method="Linux VmRSS; process-lifetime VmHWM",
    )
