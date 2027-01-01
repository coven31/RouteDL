"""Одинаковое окружение и жизненный цикл дочерних процессов Qt."""
import os
import subprocess

from PySide6.QtCore import QProcess, QProcessEnvironment

from routedl_paths import get_base_dir, get_data_dir

PY_FLAGS = ["-B", "-X", "utf8"]  # python-embed с ._pth игнорирует переменные PYTHON*


if os.name == "nt":
    import ctypes as ct
    from ctypes import wintypes as wt

    # Windows 10/11: закрытие последнего дескриптора Job Object завершает также
    # процессы, запущенные CLI (включая ffmpeg), даже при аварийном выходе окна.
    class _Limits(ct.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ct.c_longlong),
            ("PerJobUserTimeLimit", ct.c_longlong),
            ("LimitFlags", wt.DWORD),
            ("MinimumWorkingSetSize", ct.c_size_t),
            ("MaximumWorkingSetSize", ct.c_size_t),
            ("ActiveProcessLimit", wt.DWORD),
            ("Affinity", ct.c_size_t),
            ("PriorityClass", wt.DWORD),
            ("SchedulingClass", wt.DWORD),
        ]

    class _ExtendedLimits(ct.Structure):
        _fields_ = [
            ("BasicLimitInformation", _Limits),
            ("IoInfo", ct.c_ulonglong * 6),
            ("MemoryLimits", ct.c_size_t * 4),
        ]

    _kernel = ct.WinDLL("kernel32", use_last_error=True)

    def _api(name, result, *args):
        fn = getattr(_kernel, name)
        fn.argtypes, fn.restype = args, result
        return fn

    _create = _api("CreateJobObjectW", wt.HANDLE, wt.LPVOID, wt.LPCWSTR)
    _set = _api("SetInformationJobObject", wt.BOOL, wt.HANDLE, ct.c_int, wt.LPVOID, wt.DWORD)
    _assign = _api("AssignProcessToJobObject", wt.BOOL, wt.HANDLE, wt.HANDLE)
    _open = _api("OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
    _close = _api("CloseHandle", wt.BOOL, wt.HANDLE)

    def _attach(p):
        proc = _open(0x0101, False, p.processId())  # SET_QUOTA | TERMINATE
        if not proc:
            return
        try:
            job = _create(None, None)
            if not job:
                return
            limits = _ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if _set(job, 9, ct.byref(limits), ct.sizeof(limits)) and _assign(job, proc):
                p.route_job = job
            else:
                _close(job)
        finally:
            _close(proc)


def _release(p):
    job = getattr(p, "route_job", None)
    if job:
        p.route_job = None
        _close(job)
        return True
    return False


def child_process(parent, *, info_offset=None, merge=True):
    p = QProcess(parent)
    base = get_base_dir()
    env = QProcessEnvironment.systemEnvironment()
    env.insert("PYTHONIOENCODING", "utf-8")
    env.insert("PYTHONUTF8", "1")
    env.insert("PYTHONUNBUFFERED", "1")
    env.insert("ROUTEDL_GUI", "1")
    env.insert("ROUTEDL_DATA_DIR", get_data_dir())
    env.insert("PATH", os.path.join(base, "bin") + os.pathsep + env.value("PATH"))
    if info_offset:
        env.insert("ROUTEDL_PORT_OFFSET", info_offset)
    p.setProcessEnvironment(env)
    p.setWorkingDirectory(base)
    if merge:
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
    if os.name == "nt":
        p.started.connect(lambda: _attach(p))
        p.finished.connect(lambda *_: _release(p))
    return p


def stop_tree(p):
    if p is None or p.state() == QProcess.ProcessState.NotRunning:
        return
    if _release(p):
        return
    # В ограниченном окружении Windows может запретить вложенные группы.
    pid = int(p.processId())
    if os.name == "nt" and pid:
        try:
            result = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                                    creationflags=subprocess.CREATE_NO_WINDOW, timeout=2)
            if result.returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
    p.kill()
