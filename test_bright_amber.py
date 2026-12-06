"""Bounded shared-mode RGB identification test; no cooling/profile writes."""
import faulthandler
import time
from threading import Event
from cuesdk import CueSdk, CorsairDeviceFilter, CorsairDeviceType, CorsairError, CorsairSessionState, CorsairLedColor

faulthandler.enable()
sdk = CueSdk()
ready = Event()

def state_changed(evt):
    print("State:", evt.state, flush=True)
    if evt.state == CorsairSessionState.CSS_Connected:
        ready.set()

def check(err):
    if err != CorsairError.CE_Success:
        raise RuntimeError(str(err))

check(sdk.connect(state_changed))
callback_keepalive = sdk.session_state_changed_event_handler
try:
    if not ready.wait(10):
        raise RuntimeError("Connection timeout")
    time.sleep(1)
    devices, err = sdk.get_devices(CorsairDeviceFilter(device_type_mask=int(CorsairDeviceType.CDT_All)))
    check(err)
    candidates = [d for d in devices if d.model == "Commander CORE"]
    if len(candidates) != 1:
        raise RuntimeError("Expected exactly one Commander CORE")
    device = candidates[0]
    positions, err = sdk.get_led_positions(device.device_id)
    check(err)
    ids = list(range(720897, 720918))
    group = [p for p in positions if p.id in ids]
    if len(positions) != 69 or len(group) != 21 or not all(p.cy == 5.0 and 30 <= p.cx <= 430 for p in group):
        raise RuntimeError("LED layout changed; no color writes")
    colors = [CorsairLedColor(i, 255, 80, 0, 255) for i in ids]
    print("Setting 21 candidate pump LEDs to amber for 15 seconds", flush=True)
    check(sdk.set_led_colors(device.device_id, colors))
    print("Color write accepted", flush=True)
    time.sleep(15)
finally:
    print("Disconnect:", sdk.disconnect(), flush=True)
    time.sleep(0.5)
