#!/usr/bin/env bash
# Boot the ISO while recording BOTH serial output and the actual VGA console.
# This avoids mistaking an unconfigured serial console for a failed machine boot.
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
ISO="${ROOT_DIR}/out/Light-OS-amd64-live.iso"
LOG_DIR="${ROOT_DIR}/out/qemu-smoke"
SERIAL_LOG="${LOG_DIR}/serial.log"
PID_FILE="${LOG_DIR}/qemu.pid"

for command in qemu-system-x86_64 sha256sum grep python3 tesseract; do
    command -v "$command" >/dev/null 2>&1 || {
        printf 'Required command not found: %s\\n' "$command" >&2
        exit 2
    }
done
python3 -c 'from vncdotool import api' || {
    echo "vncdotool Python package is required for VGA capture." >&2
    exit 2
}

[[ -s "$ISO" ]] || { printf 'Missing or empty ISO: %s\\n' "$ISO" >&2; exit 2; }
(cd "$(dirname "$ISO")" && sha256sum --check "$(basename "$ISO").sha256")
mkdir -p "$LOG_DIR"
: > "$SERIAL_LOG"
rm -f "$LOG_DIR"/vga-*.png "$LOG_DIR"/vga-*.txt "$LOG_DIR"/login-detected

echo "Starting Light OS in QEMU with serial logging and VGA/VNC capture."
qemu-system-x86_64 \
    -machine q35,accel=tcg \
    -cpu max \
    -m 2048 \
    -smp 2 \
    -vga std \
    -cdrom "$ISO" \
    -boot order=d,menu=off \
    -display none \
    -vnc 127.0.0.1:1 \
    -serial "file:$SERIAL_LOG" \
    -monitor none \
    -no-reboot \
    >"${LOG_DIR}/qemu.stdout.log" 2>&1 &
QEMU_PID=$!
printf '%s\\n' "$QEMU_PID" > "$PID_FILE"

cleanup() {
    if kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
        wait "$QEMU_PID" 2>/dev/null || true
    fi
}
trap cleanup EXIT

# Poll the rendered VGA screen and preserve dated evidence throughout boot.
python3 - "$LOG_DIR" <<'PY' &
import sys, time
from pathlib import Path
from subprocess import run
from vncdotool import api

directory = Path(sys.argv[1])
client = None
deadline = time.monotonic() + 120
while time.monotonic() < deadline:
    try:
        client = api.connect("127.0.0.1::5901")
        break
    except Exception:
        time.sleep(2)
if client is None:
    (directory / "vnc-error.txt").write_text("VNC server did not become available.")
    raise SystemExit(1)

try:
    index = 0
    capture_deadline = time.monotonic() + 700
    while time.monotonic() < capture_deadline:
        shot = directory / f"vga-{index:02d}.png"
        textfile = directory / f"vga-{index:02d}.txt"
        client.captureScreen(str(shot))
        result = run(["tesseract", str(shot), "stdout"], capture_output=True,
                     text=True, check=False)
        textfile.write_text(result.stdout, encoding="utf-8")
        index += 1
        normalized = result.stdout.casefold()
        if "light-os login:" in normalized or "login:" in normalized:
            (directory / "login-detected").write_text(result.stdout, encoding="utf-8")
            break
        # Some headless QEMU boots remain at the Debian live boot menu.
        # Send Enter whenever OCR still sees the prompt; this is safe to retry
        # and avoids a single missed VNC key event stalling the whole smoke test.
        if "press enter to boot" in normalized:
            (directory / "boot-menu-before-enter.txt").write_text(result.stdout, encoding="utf-8")
            with (directory / "boot-menu-keypresses.log").open("a", encoding="utf-8") as events:
                events.write(f"frame {index}: sent Enter\\n")
            client.keyPress("enter")
            time.sleep(3)
            continue
        time.sleep(20)
finally:
    client.disconnect()
PY
CAPTURE_PID=$!

for attempt in $(seq 1 360); do
    if grep -Fq 'light-os login:' "$SERIAL_LOG" 2>/dev/null ||
       [[ -s "$LOG_DIR/login-detected" ]]; then
        echo "PASS: a login prompt was detected."
        [[ -s "$LOG_DIR/login-detected" ]] && cat "$LOG_DIR/login-detected"
        tail -n 60 "$SERIAL_LOG" || true
        kill "$CAPTURE_PID" 2>/dev/null || true
        exit 0
    fi
    if ! kill -0 "$QEMU_PID" 2>/dev/null; then
        echo "QEMU exited before reaching a login prompt." >&2
        cat "${LOG_DIR}/qemu.stdout.log" >&2 || true
        tail -n 100 "$SERIAL_LOG" >&2 || true
        wait "$CAPTURE_PID" 2>/dev/null || true
        exit 1
    fi
    sleep 2
done

echo "FAIL: timed out waiting for a login prompt. VGA screenshots and OCR are retained." >&2
cat "${LOG_DIR}/qemu.stdout.log" >&2 || true
tail -n 160 "$SERIAL_LOG" >&2 || true
wait "$CAPTURE_PID" 2>/dev/null || true
for evidence in "$LOG_DIR"/vga-*.txt; do
    [[ -f "$evidence" ]] && { echo "===== $evidence"; cat "$evidence"; }
done
exit 1
