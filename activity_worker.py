"""Commander activity lighting worker. Launched by local supervisor only."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
from threading import Event
import faulthandler
import logging
from logging.handlers import RotatingFileHandler
import math
import re
import sys
import time
# Use the project-pinned SDK without a Windows venv launcher subprocess.
sys.path.insert(0, str(Path(__file__).resolve().parent / '.venv' / 'Lib' / 'site-packages'))
from cuesdk import CueSdk, CorsairDeviceFilter, CorsairDeviceType, CorsairError, CorsairSessionState, CorsairLedColor

faulthandler.enable()
ROOT = Path(__file__).resolve().parent
RUN = ROOT / "runtime"
RUN.mkdir(exist_ok=True)
logger = logging.getLogger("activity")
logger.setLevel(logging.INFO)
handler = RotatingFileHandler(RUN / "worker.log", maxBytes=262144, backupCount=2, encoding="utf-8")
handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
logger.addHandler(handler)
k = c.WinDLL("kernel32", use_last_error=True)

class ProcessEntry(c.Structure):
    _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD),
                ("th32ProcessID", w.DWORD), ("th32DefaultHeapID", c.c_size_t),
                ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", w.LONG),
                ("dwFlags", w.DWORD), ("szExeFile", w.WCHAR * 260)]

k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
k.CreateToolhelp32Snapshot.restype = w.HANDLE
for fn in (k.Process32FirstW, k.Process32NextW):
    fn.argtypes = [w.HANDLE, c.POINTER(ProcessEntry)]
    fn.restype = w.BOOL
k.CloseHandle.argtypes = [w.HANDLE]
k.CloseHandle.restype = w.BOOL
k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
k.OpenProcess.restype = w.HANDLE
k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
k.WaitForSingleObject.restype = w.DWORD

def snapshot():
    h = k.CreateToolhelp32Snapshot(2, 0)
    if h == c.c_void_p(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        e = ProcessEntry()
        e.dwSize = c.sizeof(e)
        if not k.Process32FirstW(h, c.byref(e)):
            raise c.WinError(c.get_last_error())
        rows = {}
        while True:
            rows[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile.lower())
            if not k.Process32NextW(h, c.byref(e)):
                if c.get_last_error() != 18:
                    raise c.WinError(c.get_last_error())
                return rows
    finally:
        k.CloseHandle(h)

worker = int(sys.argv[1])
handle = k.OpenProcess(0x00100000, False, worker)
if not handle:
    raise c.WinError(c.get_last_error())
rows = snapshot()
if rows.get(worker, (0, ""))[1] != "node.exe":
    k.CloseHandle(handle)
    raise RuntimeError("Expected Commander node")
excluded = {pid for pid, (ppid, name) in rows.items() if ppid == worker}
log = Path.home() / ".claude-server-commander" / "claude_tool_call.log"
header = re.compile(rb"(?m)^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z \| [a-z_]+")
identity = None
offset = 0
def new_calls():
    global identity, offset
    with log.open("rb") as f:
        import os
        st = os.fstat(f.fileno())
        key = (st.st_dev, st.st_ino)
        if identity != key or st.st_size < offset:
            identity, offset = key, st.st_size
            return False
        if st.st_size - offset > 262144:
            offset = st.st_size
            raise RuntimeError("Log delta too large")
        f.seek(offset)
        chunk = f.read(st.st_size - offset)
        offset += len(chunk)
        return bool(header.search(chunk))

sdk = CueSdk()
ready = Event()
callback_keepalive = None
connected = False
device_id = None
ids = list(range(720897, 720918))
def check(err):
    if err != CorsairError.CE_Success:
        raise RuntimeError(str(err))
def state(evt):
    if evt.state == CorsairSessionState.CSS_Connected:
        ready.set()
    if evt.state in (CorsairSessionState.CSS_Closed, CorsairSessionState.CSS_ConnectionLost):
        ready.clear()
def acquire():
    global connected, device_id, callback_keepalive
    ready.clear()
    check(sdk.connect(state))
    callback_keepalive = sdk.session_state_changed_event_handler
    connected = True
    if not ready.wait(5):
        raise RuntimeError("SDK connection timeout")
    devices, err = sdk.get_devices(CorsairDeviceFilter(device_type_mask=int(CorsairDeviceType.CDT_All)))
    check(err)
    matches = [d for d in devices if d.model == "Commander CORE"]
    if len(matches) != 1:
        raise RuntimeError("Expected exactly one Commander CORE")
    d = matches[0]
    positions, err = sdk.get_led_positions(d.device_id)
    check(err)
    group = [p for p in positions if p.id in ids]
    if len(positions) != 69 or len(group) != 21 or not all(p.cy == 5.0 and 30 <= p.cx <= 430 for p in group):
        raise RuntimeError("Unexpected LED layout")
    device_id = d.device_id
def release():
    global connected, callback_keepalive
    if connected:
        check(sdk.disconnect())
        connected = False
        # Keep the native callback alive through disconnect and closure.
        time.sleep(0.2)
        callback_keepalive = None

heartbeat = RUN / "heartbeat"
last = -1e9
last_beat = -1e9
shells = {"powershell.exe", "pwsh.exe", "cmd.exe", "bash.exe", "wsl.exe"}
leases = {}
try:
    new_calls()
    logger.info("READY commander=%d excluded=%d", worker, len(excluded))
    while True:
        now = time.monotonic()
        if now - last_beat >= 1:
            heartbeat.touch()
            last_beat = now
        if k.WaitForSingleObject(handle, 0) != 258:
            break
        rows = snapshot()
        excluded.intersection_update(rows)
        live = {pid for pid, (ppid, name) in rows.items()
                if ppid == worker and pid not in excluded and name in shells}
        leases = {pid: leases.get(pid, now + 120) for pid in live}
        if new_calls() or any(now < end for end in leases.values()):
            last = now
        desired = now - last <= 1.2
        if desired and not connected:
            acquire()
            logger.info("ACTIVE shells=%s", sorted(live))
        if not desired and connected:
            release()
            logger.info("IDLE release OK")
        if connected:
            if not ready.is_set():
                raise RuntimeError("SDK connection lost")
            green = round(85 + 170 * (1 + math.sin(2 * math.pi * now / 3)) / 2)
            check(sdk.set_led_colors(device_id, [CorsairLedColor(i, 0, green, 0, 255) for i in ids]))
        time.sleep(0.25)
except Exception:
    logger.exception("Worker stopped")
    raise
finally:
    try:
        release()
    finally:
        k.CloseHandle(handle)
        logger.info("EXIT")
