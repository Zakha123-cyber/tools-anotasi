"""File kunci sederhana berisi PID: mencegah batch terminal dan server mengubah status bersamaan."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable

BATCH_LOCK = ".batch.lock"    # ditulis `python -m alat_anotasi.batch` selama berjalan
SERVER_LOCK = ".server.lock"  # ditulis server selama berjalan


def pid_alive(pid: int) -> bool:
    """True bila proses dengan PID ini masih hidup. Tanpa psutil; aman di Windows
    (os.kill(pid, 0) di Windows justru menghentikan proses)."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED: ada, tetapi milik pengguna lain
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_pid(path: Path) -> int | None:
    try:
        return int(Path(path).read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def active_pid(path: Path, alive: Callable[[int], bool] = pid_alive) -> int | None:
    """PID pemegang kunci bila kunci ada dan prosesnya hidup; kunci basi (PID mati) = None."""
    pid = read_pid(path)
    return pid if pid is not None and alive(pid) else None


def acquire(path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(os.getpid()), encoding="ascii")


def release(path: Path) -> None:
    """Menghapus kunci hanya bila masih milik proses ini."""
    if read_pid(path) == os.getpid():
        try:
            Path(path).unlink()
        except OSError:
            pass
