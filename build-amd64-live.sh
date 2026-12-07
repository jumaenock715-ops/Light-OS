#!/usr/bin/env bash
set -Eeuo pipefail
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
CONFIG_DIR="${ROOT_DIR}/build/live-build/amd64/config"
OUTPUT_DIR="${ROOT_DIR}/out"
WORK_DIR="${OUTPUT_DIR}/live-amd64"
ISO_NAME="Light-OS-amd64-live.iso"
for command in lb rsync sha256sum file xorriso install; do
    if ! command -v "${command}" >/dev/null 2>&1; then
        printf 'Required command not found: %s\n' "${command}" >&2
        exit 2
    fi
done
if [[ "${EUID}" -ne 0 ]]; then
    printf 'Run this build as root (for example: sudo %s).\n' "$0" >&2
    exit 2
fi
if [[ ! -d "${CONFIG_DIR}" ]]; then
    printf 'Missing live-build configuration: %s\n' "${CONFIG_DIR}" >&2
    exit 2
fi
printf '%s\n' '==> Preparing clean AMD64 build workspace'
rm -rf -- "${WORK_DIR}"
mkdir -p -- "${WORK_DIR}" "${OUTPUT_DIR}"
rsync -a -- "${CONFIG_DIR}/" "${WORK_DIR}/config/"
INCLUDES="${WORK_DIR}/config/includes.chroot"
# Compile a tiny Wayland client against the same ext-workspace protocol labwc exposes.
PROTOCOL_XML="/usr/share/wayland-protocols/staging/ext-workspace/ext-workspace-v1.xml"
GENERATED_DIR="${WORK_DIR}/generated-workspace"
mkdir -p -- "${GENERATED_DIR}" "${INCLUDES}/usr/bin"
if [[ ! -r "${PROTOCOL_XML}" ]]; then
    printf 'Missing ext-workspace protocol XML: %s\n' "${PROTOCOL_XML}" >&2
    exit 1
fi
wayland-scanner client-header "${PROTOCOL_XML}" "${GENERATED_DIR}/ext-workspace-v1-client-protocol.h"
wayland-scanner private-code "${PROTOCOL_XML}" "${GENERATED_DIR}/ext-workspace-v1-protocol.c"
install -D -m 0755 "${ROOT_DIR}/desktop/light-shell/light-workspaces.c" "${GENERATED_DIR}/light-workspaces.c"
cc -std=c11 -O2 -Wall -Wextra -Wno-unused-parameter \
    -I"${GENERATED_DIR}" \
    "${GENERATED_DIR}/light-workspaces.c" \
    "${GENERATED_DIR}/ext-workspace-v1-protocol.c" \
    -lwayland-client -o "${INCLUDES}/usr/bin/light-workspaces"
# Compile a persistent foreign-toplevel client. Its live protocol handles are
# unique window identities and focus targets; title/app-id changes cannot retarget it.
TOPLEVEL_XML="${ROOT_DIR}/desktop/light-shell/protocols/wlr-foreign-toplevel-management-unstable-v1.xml"
if [[ ! -r "${TOPLEVEL_XML}" ]]; then
    printf 'Missing foreign-toplevel protocol XML: %s\n' "${TOPLEVEL_XML}" >&2
    exit 1
fi
wayland-scanner client-header "${TOPLEVEL_XML}" "${GENERATED_DIR}/wlr-foreign-toplevel-management-unstable-v1-client-protocol.h"
wayland-scanner private-code "${TOPLEVEL_XML}" "${GENERATED_DIR}/wlr-foreign-toplevel-management-unstable-v1-protocol.c"
cc -std=c11 -O2 -Wall -Wextra -Wno-unused-parameter \
    -I"${GENERATED_DIR}" \
    "${ROOT_DIR}/desktop/light-shell/light-toplevels.c" \
    "${GENERATED_DIR}/wlr-foreign-toplevel-management-unstable-v1-protocol.c" \
    -lwayland-client -o "${INCLUDES}/usr/bin/light-toplevels"
install -D -m 0644 "${ROOT_DIR}/desktop/light-shell/light_shell.py" "${INCLUDES}/usr/lib/light-os/light_shell.py"
install -D -m 0644 "${ROOT_DIR}/desktop/light-shell/light_android.py" "${INCLUDES}/usr/lib/light-os/light_android.py"
install -D -m 0644 "${ROOT_DIR}/desktop/light-shell/light_settings.py" "${INCLUDES}/usr/lib/light-os/light_settings.py"
install -D -m 0644 "${ROOT_DIR}/desktop/light-shell/light_theme.py" "${INCLUDES}/usr/lib/light-os/light_theme.py"
install -D -m 0755 "${ROOT_DIR}/desktop/labwc/autostart" "${INCLUDES}/etc/xdg/labwc/autostart"
install -D -m 0644 "${ROOT_DIR}/desktop/labwc/rc.xml" "${INCLUDES}/etc/xdg/labwc/rc.xml"
install -D -m 0755 "${ROOT_DIR}/desktop/session/light-session" "${INCLUDES}/usr/bin/light-session"
install -D -m 0755 "${ROOT_DIR}/desktop/session/light-shell" "${INCLUDES}/usr/bin/light-shell"
install -D -m 0644 "${ROOT_DIR}/desktop/session/light-os.desktop" "${INCLUDES}/usr/share/wayland-sessions/light-os.desktop"
# Enable the live image user to enter Light OS automatically on tty1.
install -D -m 0644 "${ROOT_DIR}/desktop/session/autologin.conf" "${INCLUDES}/etc/systemd/system/getty@tty1.service.d/override.conf"
install -D -m 0644 "${ROOT_DIR}/desktop/session/light-session.sh" "${INCLUDES}/etc/profile.d/light-session.sh"
# Select the GTK and wlroots portal implementations for the LightOS session.
install -D -m 0644 "${ROOT_DIR}/desktop/session/lightos-portals.conf" "${INCLUDES}/usr/share/xdg-desktop-portal/portals.conf"
cd -- "${WORK_DIR}"
printf '%s\n' '==> Configuring Debian 13 (Trixie) live-build'
lb config \
    --mode debian \
    --distribution trixie \
    --architectures amd64 \
    --binary-images iso-hybrid \
    --archive-areas "main contrib non-free-firmware" \
    --debian-installer false \
    --apt-recommends false \
    --bootappend-live "boot=live components username=light hostname=light-os locales=en_US.UTF-8 keyboard-layouts=us console=tty0 console=ttyS0,115200n8" \
    --iso-application "Light OS" \
    --iso-publisher "Light OS Project" \
    --iso-volume "LIGHT_OS_01"
printf '%s\n' '==> Building live ISO (this can take some time)'
lb build
BUILT_ISO="${WORK_DIR}/live-image-amd64.hybrid.iso"
if [[ ! -s "${BUILT_ISO}" ]]; then
    printf 'Expected ISO was not produced: %s\n' "${BUILT_ISO}" >&2
    printf 'Build directory contents:\n' >&2
    find "${WORK_DIR}" -maxdepth 2 -type f -printf '%P\n' >&2 || true
    exit 1
fi
FINAL_ISO="${OUTPUT_DIR}/${ISO_NAME}"
install -m 0644 -- "${BUILT_ISO}" "${FINAL_ISO}"
printf '%s\n' '==> Validating ISO image'
file "${FINAL_ISO}"
xorriso -indev "${FINAL_ISO}" -toc
# Store a relocatable checksum: the ISO is downloaded into a different path
# by CI and by users, so never embed the build container's absolute path.
(
    cd -- "${OUTPUT_DIR}"
    sha256sum -- "${ISO_NAME}" | tee "${ISO_NAME}.sha256"
)
printf '\nBuild complete: %s\n' "${FINAL_ISO}"
