"""Read-only inventory, retain callback through disconnect."""
import faulthandler
import time
from threading import Event
from collections import Counter
from cuesdk import CueSdk, CorsairDeviceFilter, CorsairDeviceType, CorsairError, CorsairSessionState
faulthandler.enable()
sdk = CueSdk()
ready = Event()
def on_state(evt):
    print("State:", evt.state, flush=True)
    if evt.state == CorsairSessionState.CSS_Connected:
        ready.set()
def check(err):
    if err != CorsairError.CE_Success:
        raise RuntimeError(str(err))
check(sdk.connect(on_state))
callback_keepalive = sdk.session_state_changed_event_handler
try:
    if not ready.wait(10):
        raise RuntimeError("Connection timeout")
    time.sleep(1)
    devices, err = sdk.get_devices(CorsairDeviceFilter(device_type_mask=int(CorsairDeviceType.CDT_All)))
    check(err)
    print("Device count:", len(devices), flush=True)
    for device in devices:
        print("Model:", device.model, "type:", device.type, "LEDs:", device.led_count, "channels:", device.channel_count, flush=True)
        positions, err = sdk.get_led_positions(device.device_id)
        print("Positions status:", err, flush=True)
        if err == CorsairError.CE_Success:
            print("LED group counts:", dict(Counter(p.id >> 16 for p in positions)), flush=True)
            print("Positions:", [(p.id,p.cx,p.cy) for p in positions], flush=True)
finally:
    print("Disconnect:", sdk.disconnect(), flush=True)
    time.sleep(0.5)
