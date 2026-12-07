# Light OS

**Light OS** is an independent Linux-based operating system project designed to provide two integrated but separately managed computing environments:

- **Normal User** — a native Linux desktop with Linux applications and system tools.
- **Ethereal User** — a complete Android environment with its own Android framework, services, launcher, settings and application lifecycle.

The project targets ARM64 phones and tablets as a long-term goal, while developing an x86-64/AMD64 edition for computers and tablets. Hardware support is qualified per device; universal compatibility is not assumed.

> **Project status: Linux foundation and first desktop prototype.** A feature is not complete until its code, build, tests and acceptance criteria demonstrate that it works.

## Core principles

1. **Two real environments, not a visual simulation.** Linux and Android each run their own applications and services.
2. **Isolation with deliberate integration.** Android runs behind a controlled security boundary. Shared files, clipboard, notifications, audio and input use explicit integration services.
3. **Linux remains independently usable.** An Android runtime failure must not take down the Linux desktop.
4. **Hardware-specific engineering.** Device support requires verified kernel, firmware, display, input, power, audio, networking and boot support.
5. **Reproducible builds.** Dependencies, source revisions, build inputs, artifacts and checksums are recorded.
6. **Test before declaring completion.** Boot, installation, suspend/resume, updates, recovery and cross-environment behaviour are release requirements.

## User experience

### Normal User — Linux

The target desktop has a continuous bottom taskbar with centered controls, a translucent launcher with Recents, Search and Apps, and a separate right-side Quick Settings and notification panel. Linux terminal and native applications remain available.

The first Light Shell milestone provides a Wayland panel, a centered launcher with persistent Recents, Search and Apps, a live taskbar window list with focus switching, four labwc workspaces, a clock, a terminal shortcut, Wi-Fi control through NetworkManager and volume control through PipeWire. Notifications, full Settings and mobile interaction remain future work.

The AMD64 live image configures automatic login for the `light` live user on tty1 and starts `light-session` from the login profile; SSH and other terminals are excluded. The image installs the GTK/wlroots desktop portal preferences. Labwc autostart imports Wayland and XDG session variables into D-Bus activation and the systemd user manager. GitHub Actions runs a two-output headless Labwc test that exercises live window title updates, focus, minimize, restore, maximize and close, as well as session-environment setup. Physical-machine boot, portal activation and hardware validation remain pending.

### Ethereal User — Android

The Android environment is planned as a complete session, not simply an Android app launcher. It includes a home screen, app drawer, Android settings, Quick Settings, notifications, navigation and Android application management. Switching back to Linux should not unnecessarily terminate the Android session.

## Initial technical direction

- Linux base: Debian GNU/Linux 13 (Trixie) for the current AMD64 development target.
- Init and service management: systemd.
- Display protocol: Wayland.
- Initial compositor: labwc, a lightweight wlroots-based stacking compositor.
- First shell UI: GTK 4 with GTK 4 Layer Shell, providing actual Wayland layer surfaces for the panel and popovers.
- Audio: PipeWire and WirePlumber.
- Android: AOSP-derived Android userspace and runtime. Existing projects such as Waydroid may be evaluated as references or interim components, but must pass the project's architecture, security and device-support requirements before adoption.
- Packaging: Debian packages and APT.

The GTK/labwc combination is the first desktop implementation choice. It does not prevent later components from using Qt where Qt is a better fit.

## Development status

| Area | Status |
|---|---|
| Project and architecture foundation | Implemented |
| Debian AMD64 base image configuration | Implemented; physical-machine boot test pending |
| Wayland compositor and Light Shell prototype | Headless Labwc/GTK integration verified in CI; physical-machine validation pending |
| Window title updates, focus and window-state actions | Verified against live GTK windows under headless Labwc CI |
| Full desktop settings and notifications | Not implemented |
| Android runtime and Ethereal session | Not implemented |
| Linux–Android integration | Not implemented |
| Installer, recovery and device qualification | Not implemented |

## Contributing

Read CONTRIBUTING.md before submitting changes. Security boundaries and threat assumptions are documented in SECURITY.md.

## License

Project source code is licensed under **Apache License, Version 2.0**; see [LICENSE](LICENSE). Third-party components retain their respective notices and licenses.
