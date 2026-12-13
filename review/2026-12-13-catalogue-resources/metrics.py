from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path


def footprint(root: Path) -> dict[str, int]:
    counts = {
        "objects": 0,
        "publications": 0,
        "backup": 0,
        "latest": 0,
        "other": 0,
        "version_dirs": 0,
    }
    base = Path(root)
    if base.is_symlink() or os.path.isjunction(base) or not base.is_dir():
        raise ValueError('Missing or linked benchmark directory.')

    stack: list[tuple[Path, tuple[str, ...]]] = [(base, ())]
    while stack:
        current, rel_parts = stack.pop()
        with os.scandir(current) as entries:
            for entry in entries:
                if entry.is_symlink() or os.path.isjunction(entry.path):
                    continue
                parts = (*rel_parts, entry.name)
                if entry.is_dir(follow_symlinks=False):
                    if (
                        len(parts) == 4
                        and parts[:3] == ("source", "authority", "objects")
                    ) or (
                        len(parts) == 3 and parts[:2] == ("source", "publications")
                    ):
                        counts["version_dirs"] += 1
                    stack.append((Path(entry.path), parts))
                elif entry.is_file(follow_symlinks=False):
                    size = entry.stat(follow_symlinks=False).st_size
                    if len(parts) >= 4 and parts[:3] == ("source", "authority", "objects"):
                        counts["objects"] += size
                    elif len(parts) >= 3 and parts[:2] == ("source", "publications"):
                        counts["publications"] += size
                    elif parts == ("backup.sqlite",):
                        counts["backup"] += size
                    elif parts == ("latest.sqlite",):
                        counts["latest"] += size
                    else:
                        counts["other"] += size
    counts["bytes"] = sum(counts.values()) - counts["version_dirs"]
    return counts


def peak_rss_bytes() -> int:
    if os.name == "nt":
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(
            kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(counters.PeakWorkingSetSize)

    import resource

    maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(maxrss) if sys.platform == "darwin" else int(maxrss) * 1024
