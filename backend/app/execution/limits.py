"""Operating-system resource limits for sandbox processes.

* Windows: the child is assigned to a Job Object limiting committed memory,
  CPU time and the number of active processes (1, so it cannot spawn
  children), with kill-on-close so the whole tree dies with the job.
* POSIX: ``setrlimit`` caps address space, CPU seconds, file size and open
  files; the child gets its own session so the process group can be killed.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass


@dataclass
class Limits:
    memory_mb: int
    cpu_seconds: int
    max_file_mb: int = 20
    max_open_files: int = 256


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class _BASIC_LIMIT(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _EXTENDED_LIMIT(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BASIC_LIMIT),
            ("IoInfo", _IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _JobObjectExtendedLimitInformation = 9
    _LIMIT_PROCESS_TIME = 0x2
    _LIMIT_ACTIVE_PROCESS = 0x8
    _LIMIT_PROCESS_MEMORY = 0x100
    _LIMIT_JOB_MEMORY = 0x200
    _LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x400
    _LIMIT_KILL_ON_JOB_CLOSE = 0x2000

    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL
    _kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD
    ]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.TerminateJobObject.restype = wintypes.BOOL
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class ProcessLimiter:
    """Applies limits to a started child process and can kill its whole tree."""

    def __init__(self, limits: Limits):
        self.limits = limits
        self._job = None
        self.enforced: list[str] = []

    # -- spawn-time configuration -----------------------------------------
    def popen_kwargs(self) -> dict:
        if sys.platform == "win32":
            return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
        return {"start_new_session": True, "preexec_fn": self._posix_preexec}

    def _posix_preexec(self) -> None:  # pragma: no cover - runs in the child
        import resource

        mem = self.limits.memory_mb * 1024 * 1024
        for res, value in (
            (resource.RLIMIT_AS, mem),
            (resource.RLIMIT_CPU, self.limits.cpu_seconds),
            (resource.RLIMIT_FSIZE, self.limits.max_file_mb * 1024 * 1024),
            (resource.RLIMIT_NOFILE, self.limits.max_open_files),
        ):
            try:
                resource.setrlimit(res, (value, value))
            except (ValueError, OSError):
                pass
        os.nice(5)

    # -- post-spawn --------------------------------------------------------
    def attach(self, proc: subprocess.Popen) -> None:
        if sys.platform != "win32":
            self.enforced = ["rlimit_as", "rlimit_cpu", "rlimit_fsize", "rlimit_nofile", "new_session"]
            return
        job = _kernel32.CreateJobObjectW(None, None)
        if not job:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
        info = _EXTENDED_LIMIT()
        basic = info.BasicLimitInformation
        basic.LimitFlags = (
            _LIMIT_KILL_ON_JOB_CLOSE
            | _LIMIT_PROCESS_MEMORY
            | _LIMIT_JOB_MEMORY
            | _LIMIT_ACTIVE_PROCESS
            | _LIMIT_PROCESS_TIME
            | _LIMIT_DIE_ON_UNHANDLED_EXCEPTION
        )
        basic.ActiveProcessLimit = 1
        basic.PerProcessUserTimeLimit = int(self.limits.cpu_seconds * 10_000_000)  # 100ns units
        mem = self.limits.memory_mb * 1024 * 1024
        info.ProcessMemoryLimit = mem
        info.JobMemoryLimit = mem
        ok = _kernel32.SetInformationJobObject(
            job, _JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)
        )
        if not ok:
            err = ctypes.get_last_error()
            _kernel32.CloseHandle(job)
            raise OSError(err, "SetInformationJobObject failed")
        if not _kernel32.AssignProcessToJobObject(job, int(proc._handle)):  # type: ignore[attr-defined]
            err = ctypes.get_last_error()
            _kernel32.CloseHandle(job)
            raise OSError(err, "AssignProcessToJobObject failed")
        self._job = job
        self.enforced = ["job_memory", "job_cpu_time", "job_single_process", "job_kill_on_close"]

    def kill(self, proc: subprocess.Popen) -> None:
        if sys.platform == "win32":
            if self._job:
                _kernel32.TerminateJobObject(self._job, 1)
            else:
                proc.kill()
            return
        import signal

        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            proc.kill()

    def close(self) -> None:
        if sys.platform == "win32" and self._job:
            _kernel32.CloseHandle(self._job)
            self._job = None
