# Light OS

**Light OS** is an independent Linux-based operating system project designed to provide two integrated but separately managed computing environments:

- **Normal User** — a native Linux desktop with Linux applications and system tools.
- **Ethereal User** — a complete Android environment with its own Android framework, services, launcher, settings and application lifecycle.

The project aims to support ARM64 phones and tablets first, while also developing an x86-64/AMD64 edition for computers and tablets. Hardware support will be qualified per device; universal compatibility is not assumed.

> **Project status: Architecture and foundation stage.** This repository is being initialized. A feature is not considered implemented until its code, build, tests and documented acceptance criteria demonstrate that it works.

## Core principles

1. **Two real environments, not a visual simulation.** Linux and Android must each run their own applications and services.
2. **Isolation with deliberate integration.** Android runs with a controlled security boundary. Shared files, clipboard, notifications, audio and input are provided through explicit integration services.
3. **Linux remains usable independently.** An Android runtime failure must not take down the Linux desktop.
4. **Hardware-specific engineering.** Device support requires verified kernel, firmware, display, input, power, audio, networking and boot support.
5. **Reproducible builds.** Dependencies, source revisions, build inputs, artifacts and checksums must be recorded.
6. **Test before declaring completion.** Boot, installation, suspend/resume, updates, recovery and cross-environment behaviour are release requirements.

## User experience

### Normal User — Linux

The Linux desktop is planned around a continuous bottom taskbar with centered controls and a translucent launcher containing Recents, Search and Apps. A separate right-side panel provides Quick Settings and notifications. Linux terminal and native applications remain available.

### Ethereal User — Android

The Android environment is planned as a complete session, not simply an Android app launcher. It includes a home screen, app drawer, Android settings, Quick Settings, notifications, navigation and Android application management. Switching back to Linux should not unnecessarily terminate the Android session.

## Initial technical direction

- Linux base: Debian, with the exact stable release and package baseline pinned in build manifests.
- Init and service management: systemd.
- Desktop protocol: Wayland.
- Desktop shell: custom Light Shell, with Qt 6 / Qt Quick under evaluation.
- Android: AOSP-derived Android userspace and runtime. Existing projects such as Waydroid may be evaluated as references or interim components, but must pass the project's architecture, security and device-support requirements before adoption.
- Packaging: Debian packages and APT for the Linux base.
- Build automation: GitHub Actions for suitable CI tasks; resource-intensive Android builds may require dedicated build machines.

These are engineering directions, not claims that the components have already been implemented.

## Repository map

See [docs/architecture/overview.md](docs/architecture/overview.md) for the architecture and [docs/roadmap.md](docs/roadmap.md) for staged development.

## Development status

| Area | Status |
|---|---|
| Project definition and repository foundation | In progress |
| Linux base image build configuration | Implemented; ISO build and boot validation pending |
| Light Shell and desktop | Not implemented |
| Android runtime and Ethereal session | Not implemented |
| Linux–Android integration | Not implemented |
| Installer and recovery | Not implemented |
| Device support and release qualification | Not implemented |

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting changes. Security boundaries and threat assumptions are documented in [SECURITY.md](SECURITY.md).

## License

The project license has not yet been selected. Until a license is added, do not assume that this repository grants permission to redistribute or relicense its contents. Third-party components retain their own licenses.
