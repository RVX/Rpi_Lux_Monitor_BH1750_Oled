import sys
import time
import signal
import subprocess
import smbus2
import getpass
import socket
from collections import deque
from luma.core.interface.serial import i2c
from luma.core.render import canvas
from luma.oled.device import ssd1306

# Minimal commands after editing this file:
# - Run once after service-file changes: sudo systemctl daemon-reload
# - Stop monitor: sudo systemctl stop rpi_lux_monitor_bh1750_oled.service
# - Start monitor: sudo systemctl start rpi_lux_monitor_bh1750_oled.service
# - Apply code changes quickly: sudo systemctl restart rpi_lux_monitor_bh1750_oled.service

# Hardware setup
I2C_PORT = 1  # I2C bus number on Raspberry Pi (usually 1).
OLED_ADDR = 0x3C  # OLED I2C address (common: 0x3C or 0x3D).
BH1750_ADDR = 0x23  # BH1750 I2C address (common: 0x23 or 0x5C).
BH1750_MODE = 0x10  # BH1750 continuous high-resolution mode.

# Data/history tuning
HISTORY_SIZE = 64  # Number of lux samples kept for trend graph.

# Refresh timing
REFRESH_SECONDS = 0.8  # Main loop period: screen + lux update rate.
SYSINFO_REFRESH_SECONDS = 5.0  # Update period for user/IP/CPU temp.

# Light thresholds
LOW_LUX_THRESHOLD = 15.0  # Show low-light alert below this lux level.
NIGHT_LUX_THRESHOLD = 5.0  # Switch to dim contrast below this lux level.
LUX_FOR_MAX_CONTRAST = 120.0  # Lux level where display reaches MAX_CONTRAST.
CONTRAST_GAMMA = 0.70  # <1.0 brightens faster, >1.0 brightens slower.

# Display brightness
MIN_CONTRAST = 1  # Min contrast level of screen in night mode.
MAX_CONTRAST = 200  # Max contrast level of screen in day mode.

RUNNING = True


def handle_stop_signal(signum, frame):
    # Allow clean shutdown when systemd stops the service.
    del signum, frame
    global RUNNING
    RUNNING = False


def init_oled():
    # If your OLED address changes, update OLED_ADDR above.
    serial = i2c(port=I2C_PORT, address=OLED_ADDR)
    return ssd1306(serial)


def init_sensor_bus():
    return smbus2.SMBus(I2C_PORT)


def get_primary_ip():
    # UDP connect is lightweight and avoids spawning shell commands each loop.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except Exception:
        return "0.0.0.0"


def get_cpu_temp():
    # Fast path on Linux/Raspberry Pi; fallback keeps compatibility on other setups.
    try:
        with open("/sys/class/thermal/thermal_zone0/temp", "r", encoding="utf-8") as f:
            milli_c = f.read().strip()
        return f"{int(milli_c) / 1000:.1f} C"
    except Exception:
        try:
            result = subprocess.run(
                ["vcgencmd", "measure_temp"],
                capture_output=True,
                text=True,
                check=True,
            )
            raw = result.stdout.strip()
            if "=" in raw:
                raw = raw.split("=", 1)[1]
            temp_num = raw.split("'", 1)[0].strip()
            return f"{temp_num} C" if temp_num else "0 C"
        except Exception:
            return "0 C"


def get_sys_info():
    user_host = f"{getpass.getuser()}@{socket.gethostname()}"
    ip = get_primary_ip()
    temp = get_cpu_temp()
    return user_host, ip, temp


def read_lux(bus):
    try:
        data = bus.read_i2c_block_data(BH1750_ADDR, BH1750_MODE, 2)
        return (data[0] << 8 | data[1]) / 1.2
    except Exception:
        # None means "sensor read failed" (different from real 0.0 lux).
        return None


def trim_text(text, max_chars):
    # Keep text inside 128x64 without overlapping other fields.
    if max_chars <= 1:
        return text[:1]
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1] + "~"


def compute_contrast_from_lux(lux):
    # Map ambient light to display contrast so brightness changes are easier to notice.
    if lux is None:
        return MAX_CONTRAST

    if lux <= NIGHT_LUX_THRESHOLD:
        return MIN_CONTRAST

    if lux >= LUX_FOR_MAX_CONTRAST:
        return MAX_CONTRAST

    span = LUX_FOR_MAX_CONTRAST - NIGHT_LUX_THRESHOLD
    if span <= 0:
        return MAX_CONTRAST

    normalized = (lux - NIGHT_LUX_THRESHOLD) / span
    curved = normalized ** CONTRAST_GAMMA
    return int(round(MIN_CONTRAST + (MAX_CONTRAST - MIN_CONTRAST) * curved))


def draw_dashboard(device, history, user_info, ip, temp, lux, blink_state):
    # This function only renders UI; data acquisition stays in main().
    with canvas(device) as draw:
        draw.text((0, 0), trim_text(user_info, 15), fill="white")
        draw.text((90, 0), trim_text(temp, 6), fill="white")
        draw.text((0, 18), trim_text(ip, 21), fill="white")

        if lux is None:
            draw.text((15, 38), "SENSOR ERROR", fill="white")
            draw.text((15, 50), "CHECK I2C", fill="white")
            return blink_state

        if lux < LOW_LUX_THRESHOLD:
            if blink_state:
                draw.text((20, 38), "LOW LUX LEVEL!", fill="white")
                draw.text((45, 50), f"{lux:.2f} LX", fill="white")
            return not blink_state

        draw.text((0, 35), f"Luz: {lux:.2f} LX", fill="white")
        points = []
        for i, val in enumerate(history):
            # 64 history samples map to 128 px width (2 px per point index).
            x = i * 2
            y_height = int(min((val / 1000) * 15, 15))
            y = 63 - y_height
            points.append((x, y))

        if len(points) > 1:
            draw.line(points, fill="white", joint="curve")

        return blink_state


def main():
    print("OLED monitor iniciado.", flush=True)

    signal.signal(signal.SIGINT, handle_stop_signal)
    signal.signal(signal.SIGTERM, handle_stop_signal)

    try:
        device = init_oled()
        bus = init_sensor_bus()
    except Exception as exc:
        print(f"Error inicializando hardware: {exc}", flush=True)
        return 1

    history = deque([0.0] * HISTORY_SIZE, maxlen=HISTORY_SIZE)
    blink_state = True
    # Cache slow-changing data to reduce CPU overhead.
    last_sysinfo_update = 0.0
    user_info, ip, temp = get_sys_info()

    try:
        while RUNNING:
            now = time.monotonic()
            if now - last_sysinfo_update >= SYSINFO_REFRESH_SECONDS:
                # Update user/IP/temp less frequently than lux sampling.
                user_info, ip, temp = get_sys_info()
                last_sysinfo_update = now

            lux = read_lux(bus)

            if lux is not None:
                history.append(lux)
            else:
                # Keep graph flowing even on temporary sensor failures.
                history.append(0.0)

            try:
                device.contrast(compute_contrast_from_lux(lux))
            except Exception as exc:
                print(f"No se pudo ajustar contraste: {exc}", flush=True)

            blink_state = draw_dashboard(device, history, user_info, ip, temp, lux, blink_state)
            time.sleep(REFRESH_SECONDS)
    finally:
        try:
            bus.close()
        except Exception:
            pass

    return 0


if __name__ == "__main__":
    sys.exit(main())