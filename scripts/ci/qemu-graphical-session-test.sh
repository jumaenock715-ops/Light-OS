#!/usr/bin/env bash
# Boot the built ISO, enter its real local graphical session, and inspect the
# rendered Light Shell panel + populated application launcher over QEMU VNC.
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
ISO="${ROOT_DIR}/out/Light-OS-amd64-live.iso"
LOG_DIR="${ROOT_DIR}/out/qemu-graphical"
SERIAL_LOG="${LOG_DIR}/serial.log"
QEMU_LOG="${LOG_DIR}/qemu.log"
SCREENSHOT="${LOG_DIR}/light-os-desktop.png"
OCR_FILE="${LOG_DIR}/desktop-ocr.txt"
PID_FILE="${LOG_DIR}/qemu.pid"

for command in qemu-system-x86_64 sha256sum python3 tesseract; do
    command -v "$command" >/dev/null 2>&1 || {
        printf 'Required command not found: %s\n' "$command" >&2
        exit 2
    }
done
[[ -s "$ISO" ]] || { printf 'Missing or empty ISO: %s\n' "$ISO" >&2; exit 2; }
mkdir -p "$LOG_DIR"
(
    cd "$(dirname "$ISO")"
    sha256sum --check "$(basename "$ISO").sha256"
)
: > "$SERIAL_LOG"

printf '%s\n' 'Starting Light OS in QEMU with a virtual VGA display and VNC capture.'
qemu-system-x86_64 \
    -machine q35,accel=tcg \
    -cpu max \
    -m 3072 \
    -smp 2 \
    -vga std \
    -cdrom "$ISO" \
    -boot order=d,menu=off \
    -display none \
    -vnc 127.0.0.1:1 \
    -serial "file:$SERIAL_LOG" \
    -monitor none \
    -no-reboot \
    >"$QEMU_LOG" 2>&1 &
QEMU_PID=$!
printf '%s\n' "$QEMU_PID" > "$PID_FILE"

cleanup() {
    if kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
        wait "$QEMU_PID" 2>/dev/null || true
    fi
}
trap cleanup EXIT

python3 - "$SCREENSHOT" "$OCR_FILE" <<'PY'
import re
import sys
import time
from pathlib import Path
from subprocess import run
from vncdotool import api

screenshot = Path(sys.argv[1])
ocr_file = Path(sys.argv[2])
client = None
deadline = time.monotonic() + 150

while time.monotonic() < deadline:
    try:
        client = api.connect("127.0.0.1::5901")
        break
    except Exception:
        time.sleep(2)
if client is None:
    raise SystemExit("FAIL: QEMU VNC display did not become available.")

def type_text(value):
    for character in value:
        client.keyPress("minus" if character == "-" else character)

def capture_text():
    client.captureScreen(str(screenshot))
    result = run(["tesseract", str(screenshot), "stdout"], check=True,
                 capture_output=True, text=True)
    text = result.stdout
    ocr_file.write_text(text, encoding="utf-8")
    return text

try:
    # tty autologin is disabled in the image. Authenticate explicitly and
    # require a real shell prompt; a login banner is never treated as success.
    def is_shell(text):
        return bool(re.search(r"light@light-os:[^\\n]*[$#]", text.casefold()))

    login_deadline = time.monotonic() + 240
    screen_text = ""
    while time.monotonic() < login_deadline:
        screen_text = capture_text()
        lowered = screen_text.casefold()
        if is_shell(screen_text):
            authenticated = True
            break
        if "authentication failure" in lowered or "login incorrect" in lowered:
            raise SystemExit(f"FAIL: live-user authentication rejected: {screen_text!r}")
        if "login:" in lowered and "password:" not in lowered:
            type_text("light")
            client.keyPress("enter")
            password_deadline = time.monotonic() + 20
            while time.monotonic() < password_deadline:
                time.sleep(1)
                screen_text = capture_text()
                lowered = screen_text.casefold()
                if is_shell(screen_text):
                    authenticated = True
                    break
                if "authentication failure" in lowered or "login incorrect" in lowered:
                    raise SystemExit(f"FAIL: live username rejected: {screen_text!r}")
                if "password:" in lowered:
                    type_text("live")
                    client.keyPress("enter")
                    shell_deadline = time.monotonic() + 30
                    while time.monotonic() < shell_deadline:
                        time.sleep(1)
                        screen_text = capture_text()
                        lowered = screen_text.casefold()
                        if is_shell(screen_text):
                            authenticated = True
                            break
                        if "authentication failure" in lowered or "login incorrect" in lowered:
                            raise SystemExit(f"FAIL: live password rejected: {screen_text!r}")
                    break
            break
        time.sleep(2)

    if not authenticated:
        raise SystemExit(
            "FAIL: no authenticated light-user shell prompt appeared. "
            f"Last screen: {screen_text!r}"
        )

    # Clear any residual getty text and run the production session launcher.
    client.keyPress("enter")
    time.sleep(1)

    # This starts the installed labwc session. The test flag only opens the
    # production launcher automatically; it does not replace any UI widgets.
    type_text("light-session-test")
    client.keyPress("enter")

    render_deadline = time.monotonic() + 180
    latest = ""
    while time.monotonic() < render_deadline:
        time.sleep(5)
        latest = capture_text()
        lowered = latest.casefold()
        if all(token in lowered for token in (
            "applications", "search applications", "mousepad", "terminal"
        )):
            print("PASS: rendered Light Shell panel and populated application launcher.")
            print(latest)
            break
    else:
        raise SystemExit(
            "FAIL: graphical session did not render the expected panel and real app list. "
            f"Last OCR output: {latest!r}"
        )
finally:
    if client is not None:
        client.disconnect()
PY

printf '\nGraphical session screenshot: %s\n' "$SCREENSHOT"
printf 'OCR evidence: %s\n' "$OCR_FILE"
