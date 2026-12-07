#!/usr/bin/env bash
# Boots labwc headless, starts Light Shell, waits for its test marker.
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"

if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ]]; then
    exec dbus-run-session -- bash "${BASH_SOURCE[0]}" "$@"
fi

OUT="${SMOKE_OUT:-${ROOT}/smoke-out}"
WORK="$(mktemp -d)"
mkdir -p "${OUT}" "${WORK}/bin" "${WORK}/labwc" "${WORK}/run"
chmod 700 "${WORK}/run"
export XDG_RUNTIME_DIR="${WORK}/run"
export XDG_STATE_HOME="${WORK}/state"
export PATH="${WORK}/bin:${PATH}"

pids=()
cleanup() {
    for pid in "${pids[@]:-}"; do kill "${pid}" 2>/dev/null || true; done
    rm -rf -- "${WORK}"
}
trap cleanup EXIT
fail() { printf 'SMOKE FAIL: %s\n' "$*" >&2; exit 1; }

# Build the Wayland helpers exactly as the image build does.
gen="${WORK}/gen"; mkdir -p "${gen}"
ws_xml=/usr/share/wayland-protocols/staging/ext-workspace/ext-workspace-v1.xml
tl_xml="${ROOT}/desktop/light-shell/protocols/wlr-foreign-toplevel-management-unstable-v1.xml"
wayland-scanner client-header "${ws_xml}" "${gen}/ext-workspace-v1-client-protocol.h"
wayland-scanner private-code  "${ws_xml}" "${gen}/ext-workspace-v1-protocol.c"
wayland-scanner client-header "${tl_xml}" "${gen}/wlr-foreign-toplevel-management-unstable-v1-client-protocol.h"
wayland-scanner private-code  "${tl_xml}" "${gen}/wlr-foreign-toplevel-management-unstable-v1-protocol.c"
cc -std=c11 -O2 -Wall -Wextra -Wno-unused-parameter -I"${gen}" \
    "${ROOT}/desktop/light-shell/light-workspaces.c" "${gen}/ext-workspace-v1-protocol.c" \
    -lwayland-client -o "${WORK}/bin/light-workspaces"
cc -std=c11 -O2 -Wall -Wextra -Wno-unused-parameter -I"${gen}" \
    "${ROOT}/desktop/light-shell/light-toplevels.c" \
    "${gen}/wlr-foreign-toplevel-management-unstable-v1-protocol.c" \
    -lwayland-client -o "${WORK}/bin/light-toplevels"

# Compositor: repo rc.xml, empty autostart (the shell is started below).
cp "${ROOT}/desktop/labwc/rc.xml" "${WORK}/labwc/rc.xml"
: > "${WORK}/labwc/autostart"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export WLR_LIBINPUT_NO_DEVICES=1 GDK_BACKEND=wayland GSK_RENDERER=cairo
labwc -C "${WORK}/labwc" >"${OUT}/labwc.log" 2>&1 &
pids+=($!)

for _ in $(seq 1 50); do
    [[ -S "${XDG_RUNTIME_DIR}/wayland-0" ]] && break
    kill -0 "${pids[0]}" 2>/dev/null || { cat "${OUT}/labwc.log" >&2; fail "labwc exited early"; }
    sleep 0.2
done
[[ -S "${XDG_RUNTIME_DIR}/wayland-0" ]] || fail "no Wayland socket after 10s"
export WAYLAND_DISPLAY=wayland-0
export GTK_A11Y=none

# Shell, using its built-in test hook.
marker="${OUT}/shell.marker"
rm -f "${marker}"
LIGHT_OS_TEST_MODE=1 LIGHT_OS_TEST_MARKER="${marker}" \
    python3 "${ROOT}/desktop/light-shell/light_shell.py" >"${OUT}/shell.log" 2>&1 &
shell_pid=$!
pids+=("${shell_pid}")

for _ in $(seq 1 100); do
    [[ -s "${marker}" ]] && break
    kill -0 "${shell_pid}" 2>/dev/null || { cat "${OUT}/shell.log" >&2; fail "shell exited early"; }
    sleep 0.2
done
[[ -s "${marker}" ]] || { cat "${OUT}/shell.log" >&2; fail "shell never wrote its marker"; }
grep -q 'panel=constructed' "${marker}" || fail "panel not constructed"

sleep 3   # let the 2s workspace poll and the window tracker run at least once
kill -0 "${shell_pid}" 2>/dev/null || fail "shell died after startup"
if grep -q 'Traceback' "${OUT}/shell.log"; then
    cat "${OUT}/shell.log" >&2; fail "Python traceback in shell log"
fi
light-workspaces | python3 -c 'import json,sys; d=json.load(sys.stdin); assert len(d["workspaces"])==4, d' \
    || fail "expected 4 workspaces from the compositor"

# Best-effort screenshot; not a pass criterion.
if command -v grim >/dev/null 2>&1; then
    grim "${OUT}/screenshot.png" || printf 'warning: grim failed\n' >&2
fi
printf 'SMOKE PASS\n'
