#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
ISO="${ROOT_DIR}/out/Light-OS-amd64-live.iso"
LOG_DIR="${ROOT_DIR}/out/qemu-smoke"
SERIAL_LOG="${LOG_DIR}/serial.log"
PID_FILE="${LOG_DIR}/qemu.pid"

for command in qemu-system-x86_64 sha256sum grep; do
    command -v "$command" >/dev/null 2>&1 || {
        printf 'Required command not found: %s\n' "$command" >&2
        exit 2
    }
done

[[ -s "$ISO" ]] || { printf 'Missing or empty ISO: %s\n' "$ISO" >&2; exit 2; }
(cd "$(dirname "$ISO")" && sha256sum --check "$(basename "$ISO").sha256")
mkdir -p "$LOG_DIR"
: > "$SERIAL_LOG"

printf '%s\n' 'Starting Light OS ISO in QEMU (TCG, 2 GiB RAM, serial console).'
qemu-system-x86_64 \
    -machine q35,accel=tcg \
    -cpu max \
    -m 2048 \
    -smp 2 \
    -cdrom "$ISO" \
    -boot order=d,menu=off \
    -display none \
    -serial "file:$SERIAL_LOG" \
    -monitor none \
    -no-reboot \
    >"${LOG_DIR}/qemu.stdout.log" 2>&1 &
QEMU_PID=$!
printf '%s\n' "$QEMU_PID" > "$PID_FILE"

cleanup() {
    if kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
        wait "$QEMU_PID" 2>/dev/null || true
    fi
}
trap cleanup EXIT

for attempt in $(seq 1 360); do
    if grep -Fq 'light-os login:' "$SERIAL_LOG"; then
        printf '%s\n' 'PASS: Light OS reached its serial login prompt.'
        tail -n 60 "$SERIAL_LOG"
        exit 0
    fi
    if ! kill -0 "$QEMU_PID" 2>/dev/null; then
        printf '%s\n' 'QEMU exited before the login prompt.' >&2
        cat "${LOG_DIR}/qemu.stdout.log" >&2 || true
        tail -n 100 "$SERIAL_LOG" >&2 || true
        exit 1
    fi
    sleep 2
done

printf '%s\n' 'FAIL: timed out waiting for the Light OS serial login prompt.' >&2
cat "${LOG_DIR}/qemu.stdout.log" >&2 || true
tail -n 160 "$SERIAL_LOG" >&2 || true
exit 1
