"""Interactive-user supervisor; only terminates its own lighting worker."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import logging
from logging.handlers import RotatingFileHandler
import os
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
RUN = ROOT / "runtime"
RUN.mkdir(exist_ok=True)
log = logging.getLogger("supervisor")
log.setLevel(logging.INFO)
handler = RotatingFileHandler(RUN / "supervisor.log", maxBytes=262144, backupCount=2, encoding="utf-8")
handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
log.addHandler(handler)
kernel = c.WinDLL("kernel32", use_last_error=True)
kernel.CreateMutexW.argtypes = [c.c_void_p, w.BOOL, w.LPCWSTR]
kernel.CreateMutexW.restype = w.HANDLE
kernel.CloseHandle.argtypes = [w.HANDLE]
kernel.CloseHandle.restype = w.BOOL
mutex = kernel.CreateMutexW(None, True, "Local\\InfinityCommanderActivityLight")
if not mutex:
    raise c.WinError(c.get_last_error())
if c.get_last_error() == 183:
    kernel.CloseHandle(mutex)
    sys.exit(0)

powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
# Match observed local package entrypoint; never return or record command arguments.
query = r"""$s=(Get-Process -Id $PID).SessionId; Get-CimInstance Win32_Process -Filter "Name='node.exe'" | Where-Object { $_.SessionId -eq $s -and $_.CommandLine -match '(?i)\\node_modules\\@wonderwhy-er\\desktop-commander\\dist\\index\.js(?=["\s]|$)' } | ForEach-Object { $_.ProcessId }"""
def discover():
    result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", query],
                            capture_output=True, text=True, timeout=10,
                            creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    pids = [int(line.strip()) for line in result.stdout.splitlines() if line.strip().isdigit()]
    if len(pids) == 1:
        return pids[0]
    if pids:
        return None
    # Limited interactive tokens may not read the elevated node command line.
    # Only accept the unique observed launch topology in this session when
    # its command line is unavailable. Never match a different visible entrypoint.
    fallback = r"""$s=(Get-Process -Id $PID).SessionId; $all=Get-CimInstance Win32_Process | Where-Object SessionId -eq $s; $m=@{}; $all | ForEach-Object {$m[[int]$_.ProcessId]=$_}; foreach($p in $all){if($p.Name -ne 'node.exe' -or $p.CommandLine){continue}; $a=$m[[int]$p.ParentProcessId]; if($a.Name -ne 'node.exe'){continue}; $b=$m[[int]$a.ParentProcessId]; if($b.Name -ne 'cmd.exe'){continue}; $d=$m[[int]$b.ParentProcessId]; if($d.Name -eq 'node.exe'){$p.ProcessId}}"""
    result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", fallback],
                            capture_output=True, text=True, timeout=10,
                            creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    pids = [int(line.strip()) for line in result.stdout.splitlines() if line.strip().isdigit()]
    if len(pids) == 1:
        log.info("DISCOVERY topology fallback PID=%d", pids[0])
        return pids[0]
    return None

def stop_owned(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=5)

# A job with KILL_ON_JOB_CLOSE also cleans up the worker if the
# supervisor itself is abruptly terminated by Task Scheduler.
class BasicLimits(c.Structure):
    _fields_ = [("PerProcessUserTimeLimit", c.c_int64), ("PerJobUserTimeLimit", c.c_int64),
                ("LimitFlags", w.DWORD), ("MinimumWorkingSetSize", c.c_size_t),
                ("MaximumWorkingSetSize", c.c_size_t), ("ActiveProcessLimit", w.DWORD),
                ("Affinity", c.c_size_t), ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD)]
class IOCounters(c.Structure):
    _fields_ = [(name, c.c_uint64) for name in ("ReadOperationCount", "WriteOperationCount",
                "OtherOperationCount", "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]
class ExtendedLimits(c.Structure):
    _fields_ = [("BasicLimitInformation", BasicLimits), ("IoInfo", IOCounters),
                ("ProcessMemoryLimit", c.c_size_t), ("JobMemoryLimit", c.c_size_t),
                ("PeakProcessMemoryUsed", c.c_size_t), ("PeakJobMemoryUsed", c.c_size_t)]
kernel.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]
kernel.CreateJobObjectW.restype = w.HANDLE
kernel.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
kernel.SetInformationJobObject.restype = w.BOOL
kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
kernel.AssignProcessToJobObject.restype = w.BOOL
job = kernel.CreateJobObjectW(None, None)
if not job:
    raise c.WinError(c.get_last_error())
limits = ExtendedLimits()
limits.BasicLimitInformation.LimitFlags = 0x2000
if not kernel.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits)):
    kernel.CloseHandle(job)
    raise c.WinError(c.get_last_error())

child = None
beat = RUN / "heartbeat"
stop = RUN / "stop"
log.info("SUPERVISOR READY")
try:
    while not stop.exists():
        try:
            pid = discover()
            if pid is None:
                time.sleep(3)
                continue
            beat.unlink(missing_ok=True)
            child = subprocess.Popen([sys.executable, "-I", "-S", "-X", "faulthandler", str(ROOT / "activity_worker.py"), str(pid)],
                                     cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW)
            if not kernel.AssignProcessToJobObject(job, int(child._handle)):
                stop_owned(child)
                raise c.WinError(c.get_last_error())
            log.info("START child=%d commander=%d", child.pid, pid)
            last_stamp = None
            last_seen = time.monotonic()
            limit = 20
            while child.poll() is None and not stop.exists():
                try:
                    stamp = beat.stat().st_mtime_ns
                except FileNotFoundError:
                    stamp = None
                if stamp is not None and stamp != last_stamp:
                    last_stamp = stamp
                    last_seen = time.monotonic()
                    limit = 12
                if time.monotonic() - last_seen > limit:
                    log.warning("DEADMAN child=%d heartbeat expired", child.pid)
                    stop_owned(child)
                    break
                time.sleep(0.5)
            stop_owned(child)
            log.info("END child=%d exit=%s", child.pid, child.returncode)
            child = None
        except Exception:
            log.exception("Supervisor cycle failed")
            stop_owned(child)
            child = None
        if not stop.exists():
            time.sleep(3)
finally:
    stop_owned(child)
    kernel.CloseHandle(job)
    kernel.CloseHandle(mutex)
    log.info("SUPERVISOR EXIT")
