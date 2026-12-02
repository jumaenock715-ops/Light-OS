# Light OS Development Roadmap

This roadmap is a sequence of verifiable engineering milestones. A milestone is complete only when its acceptance tests pass and evidence is recorded.

## L0 — Foundations

### L0.1: Repository and build foundation
- [x] Create independent Light OS repository.
- [x] Establish initial project and architecture documentation.
- [ ] Select and document the exact Debian stable package baseline.
- [ ] Add coding standards, dependency policy and reproducible build metadata.
- [ ] Add CI for formatting, static checks and documentation validation.
- [ ] Establish artifact naming, checksums and build logs.

**Exit criteria:** a clean checkout can run the documented validation pipeline.

### L0.2: Bootable Linux base
- [ ] Produce and validate the first minimal bootable ISO (automated build currently being debugged).
- [ ] Boot in VMware and verify the supported x86-64 target.
- [ ] Verify user creation, storage, network, logs and service supervision.
- [ ] Add automated boot smoke tests.
- [ ] Document known limitations and recovery procedure.

**Exit criteria:** repeatable boot and shutdown, with no critical service failures.

## L1 — Native Linux environment

### L1.1: Display and session
- [ ] Start a Wayland session.
- [ ] Implement Light Shell process lifecycle and crash recovery.
- [ ] Verify keyboard, pointer, touch where available, display scaling and rotation.

### L1.2: Desktop shell
- [ ] Continuous bottom taskbar with centered controls.
- [ ] Translucent launcher with Recents, Search and Apps.
- [ ] Separate Quick Settings and notification panel.
- [ ] Working power menu: shutdown, restart and sleep where supported.
- [ ] Native application launching and window management.

### L1.3: Real system settings
- [ ] Network and Wi-Fi.
- [ ] Display, brightness and orientation.
- [ ] Audio and output devices.
- [ ] Users and accounts.
- [ ] Security and permissions.
- [ ] Storage and system information.
- [ ] Application management.
- [ ] Power and battery information where hardware exposes it.

**Exit criteria:** visible settings change real system state and report failures accurately.

## L2 — Android / Ethereal environment

### L2.1: Runtime feasibility prototypes
- [ ] Build an x86-64 Android runtime proof of concept.
- [ ] Evaluate ARM64 strategy independently.
- [ ] Verify Binder, namespaces, graphics, audio, networking and input requirements.
- [ ] Record compatibility gaps and upstream licensing obligations.

### L2.2: Android session
- [ ] Start and stop Android from the Linux session manager.
- [ ] Boot to a functioning Android home screen.
- [ ] Install, launch, update and uninstall APKs.
- [ ] Verify Android app permissions and data isolation.
- [ ] Test runtime crash recovery without crashing the Linux host.

### L2.3: Ethereal interface
- [ ] Home screen and app drawer.
- [ ] Android Settings.
- [ ] Quick Settings and notification shade.
- [ ] Navigation and application lifecycle controls.

**Exit criteria:** a functioning Android environment, not a mock launcher or individual app window.

## L3 — Integration

- [ ] Session switching and background lifecycle policy.
- [ ] Permission-aware shared files.
- [ ] Clipboard bridge.
- [ ] Notification bridge and duplicate-delivery prevention.
- [ ] Audio routing and focus.
- [ ] Display, rotation and input transitions.
- [ ] Network policy.
- [ ] Hardware access policy.

**Exit criteria:** integration tests demonstrate reliable operation and isolation.

## L4 — Installation, updates and recovery

- [ ] Installer for each explicitly supported platform.
- [ ] Partitioning and bootloader documentation.
- [ ] Update and rollback mechanism.
- [ ] Recovery environment.
- [ ] Integrity checks and checksums.
- [ ] Data-preserving upgrade tests.

**Exit criteria:** a user can install, boot, update, recover and uninstall or roll back using documented procedures.

## L5 — Device qualification and release

Each device must have its own support record covering boot, display, touch, storage, Wi-Fi, Bluetooth, audio, camera, sensors, suspend/resume, charging, thermal behaviour and Android compatibility.

A device is not declared supported because the CPU architecture matches. Release status must be based on actual testing.

## Release gates

No release may be described as stable until it passes:
- Repeated cold boots and clean shutdowns.
- Installation and recovery tests.
- Suspend/resume and power tests where supported.
- Linux application and desktop tests.
- Android installation, lifecycle and isolation tests.
- Files, clipboard, audio, notification and input integration tests.
- Security review of privileged interfaces.
- Upgrade and rollback tests.
