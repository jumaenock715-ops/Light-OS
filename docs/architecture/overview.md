# Light OS — System Architecture

**Status:** Proposed architecture; subject to implementation tests and hardware validation.

## 1. System model

Light OS has a Linux host system and a managed Android environment. They share physical hardware but do not share unrestricted process privileges or application data.

```text
                         LIGHT OS
+--------------------------------------------------------------+
|                         User interfaces                      |
|                                                              |
|  NORMAL USER                         ETHEREAL USER            |
|  +--------------------------+        +----------------------+ |
|  | Light Shell              |        | Ethereal Launcher    | |
|  | Taskbar / Launcher       |        | Android System UI    | |
|  | Linux Settings           |        | Android Settings     | |
|  | Linux applications       |        | Android applications | |
|  +-------------+------------+        +-----------+----------+ |
|                |                                 |            |
|  +-------------v------------+        +-----------v----------+ |
|  | Wayland session          |        | Android framework    | |
|  | Native Linux services    |        | ART / system services| |
|  +-------------+------------+        +-----------+----------+ |
|                |                                 |            |
|  +-------------v-----------------+   +-----------v----------+ |
|  | Linux host services          |   | Managed Android      | |
|  | systemd / D-Bus / PipeWire   |   | runtime / namespaces | |
|  | Network / storage / devices  |   | Binder / HAL layer   | |
|  +---------------+--------------+   +-----------+----------+ |
|                  |                              |            |
|                  +----------+  +----------------+            |
|                             |  |                             |
|                  +----------v--v----------------+             |
|                  | Permission-checked bridges   |             |
|                  | Files / clipboard / audio    |             |
|                  | notifications / input        |             |
|                  +---------------+--------------+             |
|                                  |                            |
|                  +---------------v--------------+             |
|                  | Linux kernel and device      |             |
|                  | drivers / firmware           |             |
|                  +------------------------------+             |
+--------------------------------------------------------------+
```

The diagram describes intended boundaries. It does not imply that these services or bridges currently exist.

## 2. Linux host

The host is responsible for boot, hardware, storage, networking, users, security policy, updates, recovery and the native Linux desktop.

Initial choices under evaluation:

- Debian stable as the base distribution.
- systemd for service supervision and boot.
- Wayland for the display protocol.
- A custom Light Shell, with Qt 6 / Qt Quick as the initial UI technology candidate.
- PipeWire for audio routing, subject to platform compatibility.
- D-Bus for Linux service communication where appropriate.

The Linux environment must remain functional when Android is stopped, unavailable or crashed.

## 3. Normal User session

The Normal User is a Linux desktop session. It includes:

- A continuous bottom taskbar with centered controls.
- A translucent launcher window with Recents, Search and an Apps view.
- A separate Quick Settings and notifications panel.
- Real settings backed by host services and hardware interfaces.
- Native Linux applications, file manager and terminal.
- An Android-session entry point that asks the session manager to start or switch to Ethereal User.

The shell must not fake controls. A control is only exposed as operational when it is connected to a real service and reports its state.

## 4. Ethereal User session

Ethereal User is a managed Android environment with a distinct Android user/data space and its own application lifecycle.

It requires, as applicable to the target device:

- Android framework and system services.
- ART runtime and Android package manager.
- Binder IPC and required kernel support.
- Android permissions and application sandboxing.
- Graphics, audio, input, camera, sensors, power and networking adaptation.
- Android home screen, app drawer, Settings, Quick Settings and notification shade.
- Session persistence and lifecycle management.

A container-based Android runtime may be suitable on some x86-64 systems. It must not be assumed to work on ARM64 phones or tablets without device-specific work. AOSP device builds and vendor hardware adaptation may be necessary on mobile devices.

Google Mobile Services, Play Store distribution, certification, hardware attestation and proprietary application dependencies are separate matters. Basic APK compatibility does not guarantee these services or every Android application will work.

## 5. Session manager

A host-side session manager will coordinate:

- Starting, stopping, pausing and resuming Android.
- Switching visible sessions without confusing the two user environments.
- Android runtime health checks and restart policy.
- Resource limits and battery-aware background behaviour.
- Display, input and audio focus transitions.
- Clean shutdown and recovery after runtime failure.

Keeping Android alive in the background is a policy goal, not an unconditional promise. Memory pressure, battery state and user settings may require pausing or stopping it.

## 6. Integration bridges

Cross-environment communication must use narrow, documented interfaces. Planned bridges include:

| Bridge | Required behaviour |
|---|---|
| Files | Explicit shared locations, access checks and safe file-picker integration |
| Clipboard | Controlled text and supported image transfer; no unrestricted host access |
| Notifications | Deliver Android notifications to the host panel without duplicate ownership |
| Audio | Route streams and handle device changes and focus |
| Display | Coordinate resolution, rotation, scaling and multi-display behaviour |
| Input | Keyboard, pointer, touch, stylus and navigation handling |
| Network | Deliberate connectivity sharing and isolation policy |
| Hardware | Permission-checked access to supported cameras, sensors and other devices |

Each bridge needs an interface specification, failure handling and tests before it is treated as complete.

## 7. Security and identity

The Linux host is authoritative for hardware and system administration. Android applications must not receive unrestricted host root access. Android app data must remain separate from Linux home directories. Cross-environment access must be mediated, logged where appropriate and revocable.

See [../../SECURITY.md](../../SECURITY.md).

## 8. Architecture decisions still open

The following must be resolved through prototypes and evidence, not assumptions:

1. Android implementation strategy per architecture and device class.
2. Kernel baseline and required Android kernel features.
3. Wayland compositor and shell process architecture.
4. ARM64 boot chain, firmware and vendor driver strategy.
5. Android graphics and audio integration strategy.
6. Installer and partitioning model for each supported device class.
7. Update, rollback and recovery design.
8. Supported device matrix and minimum hardware requirements.

## 9. Design rule

Prefer a small number of well-defined services with explicit APIs over a monolithic shell. Keep UI code separate from privileged hardware and system operations. Every privileged operation must have a defined caller, authorization rule, error path and test.
