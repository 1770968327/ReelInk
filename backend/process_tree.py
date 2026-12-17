"""Isolate and cancel the AI adapter and its subprocess tree."""

from __future__ import annotations

import os
import signal
import subprocess
import threading

if os.name == "nt":
    import ctypes
    from ctypes import wintypes as wt

    # An anonymous Job Object bounds termination to this worker and children
    # it starts (FFmpeg, Deno). No executable-name or recycled-PID matching.
    class _BasicLimits(ctypes.Structure):
        _fields_ = [
            ("processTime", ctypes.c_int64),
            ("jobTime", ctypes.c_int64),
            ("flags", wt.DWORD),
            ("workingSetMin", ctypes.c_size_t),
            ("workingSetMax", ctypes.c_size_t),
            ("activeLimit", wt.DWORD),
            ("affinity", ctypes.c_size_t),
            ("priority", wt.DWORD),
            ("scheduling", wt.DWORD),
        ]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("basic", _BasicLimits),
            ("io", ctypes.c_uint64 * 6),
            ("memoryLimitsAndPeaks", ctypes.c_size_t * 4),
        ]

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.CreateJobObjectW.argtypes = (wt.LPVOID, wt.LPCWSTR)
    _kernel.CreateJobObjectW.restype = wt.HANDLE
    _kernel.SetInformationJobObject.argtypes = (wt.HANDLE, ctypes.c_int, wt.LPVOID, wt.DWORD)
    _kernel.SetInformationJobObject.restype = wt.BOOL
    _kernel.AssignProcessToJobObject.argtypes = (wt.HANDLE, wt.HANDLE)
    _kernel.AssignProcessToJobObject.restype = wt.BOOL
    _kernel.CloseHandle.argtypes = (wt.HANDLE,)
    _kernel.CloseHandle.restype = wt.BOOL

    def _attach_job(proc: subprocess.Popen) -> int:
        job = _kernel.CreateJobObjectW(None, None)
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            limits = _ExtendedLimits()
            limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not _kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise ctypes.WinError(ctypes.get_last_error())
            if not _kernel.AssignProcessToJobObject(job, int(proc._handle)):
                raise ctypes.WinError(ctypes.get_last_error())
            return job
        except BaseException:
            _kernel.CloseHandle(job)
            raise


class ProcessTree:
    """A single, cancellable worker. Always call finish() in the owner's finally.

    start() returns a binary Popen for stdin/stdout. terminate() may be called
    from a different thread even before start(). It never closes the reader's
    pipe. The owning thread does that in finish(), after its read has returned.
    """

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.job: int | None = None
        self.stopped = False
        self._guard = threading.Lock()
        self._released = False

    def start(self, cmd: list[str]) -> subprocess.Popen:
        # The worker waits for stdin. Attach it to the job *before* sending
        # any download request, so it cannot launch a detached FFmpeg.
        with self._guard:
            if self.stopped:
                raise InterruptedError("任务已取消。")
            if self.proc is not None or self._released:
                raise RuntimeError("不可重复启动同一工作进程。")
            self.proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                start_new_session=os.name != "nt",
            )
            if os.name == "nt":
                try:
                    self.job = _attach_job(self.proc)
                except BaseException:
                    self._release_tree()
                    raise
            return self.proc

    def terminate(self) -> None:
        with self._guard:
            self.stopped = True
            self._release_tree()

    def _release_tree(self) -> None:
        if self._released:
            return
        self._released = True
        if self.job:
            _kernel.CloseHandle(self.job)
            self.job = None
        elif self.proc and self.proc.poll() is None:
            if os.name == "nt":
                self.proc.kill()  # Job attachment failed before stdin was sent.
            else:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def finish(self) -> None:
        with self._guard:
            self._release_tree()
        if self.proc:
            # After a forced stop, wait for OS handles to close before a
            # resumed worker may open the same partial files.
            self.proc.wait()
            self.proc.stdout.close()
            if not self.proc.stdin.closed:
                try:
                    self.proc.stdin.close()
                except BrokenPipeError:
                    pass
