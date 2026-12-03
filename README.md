# Light OS

**Light OS** is an independent Linux-based operating system project designed to provide two integrated but separately managed computing environments:

- **Normal User** — a native Linux desktop with Linux applications and system tools.
- **Ethereal User** — a complete Android environment with its own Android framework, services, launcher, settings and application lifecycle.

The project aims to support ARM64 phones and tablets first, while also developing an x86-64/AMD64 edition for computers and tablets. Hardware support will be qualified per device; universal compatibility is not assumed.

> **Project status: Linux foundation and first desktop prototype.** A feature is not considered complete until its code, build, tests and documented acceptance criteria demonstrate that it works.

## Core principles

1. **Two real environments, not a visual simulation.** Linux and Android must each run their own applications and services.
2. **Isolation with deliberate integration.** Android runs with a controlled security boundary. Shared files, clipboard, notifications, audio and input are provided through explicit integration services.
3. **Linux remains usable independently.** An Android runtime failure must not take down the Linux desktop.
4. **Hardware-specific engineering.** Device support requires verified kernel, firmware, display, input, power, audio, networking and boot support.
5. **Reproducible builds.** Dependencies, source revisions, build inputs, artifacts and checksums must be recorded.
6. **Test before declaring completion.** Boot, installation, suspend/resume, updates, recovery and cross-environment behaviour are release requirements.

## User experience

### Normal User — Linux

The target desktop has a continuous bottom taskbar with centered controls, a translucent launcher with Recents, Search and Apps, and a separate right-side Quick Settings and notification panel. Linux terminal and native applications remain available.

The first Light Shell prototype now provides a Wayland panel, installed-application search and launching, a clock, a terminal shortcut, Wi-Fi control through NetworkManager and volume control through PipeWire. Window tracking, Recents, notifications, full Settings and mobile interaction remain future work.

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
- Packaging: Debian packages and APT for the Linux base.

The GTK/labwc combination is the first implementation choice for the desktop prototype. It does not prevent later components from using Qt where Qt is a better fit.

## Repository map

See docs/architecture/overview.md for the architecture and docs/roadmap.md for staged development.

## Development status

| Area | Status |
|---|---|
| Project and architecture foundation | Implemented |
| Debian AMD64 base image configuration | Implemented; ISO boot test pending |
| Wayland compositor and Light Shell prototype | Implemented; runtime validation pending |
| Full desktop settings, notifications and window tracking | Not implemented |
| Android runtime and Ethereal session | Not implemented |
| Linux–Android integration | Not implemented |
| Installer, recovery and device qualification | Not implemented |

## Contributing

Read CONTRIBUTING.md before submitting changes. Security boundaries and threat assumptions are documented in SECURITY.md.

## License

The project license has not yet been selected. Until a license is added, do not assume that this repository grants permission to redistribute or relicense its contents. Third-party components retain their own licenses.
