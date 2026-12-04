# Light Shell — desktop foundation milestone

Light Shell is the host-side panel and launcher for the Normal User session.

## Current implementation

- GTK 4 application running as a Wayland layer-shell surface.
- Continuous bottom panel reserves its screen area from maximized windows.
- Centered launcher with Recents, Search and Apps views; recent application choices persist in the user session state directory.
- Applications launch through registered desktop entries using GIO.
- Live taskbar window list uses the wlroots foreign-toplevel protocol through `wlrctl`; selecting a window asks labwc to focus it.
- Four labwc workspaces can be selected from the panel using `wtype` virtual-keyboard events or with Super+1–4. Super+Shift+1–4 sends the active window to a workspace without switching to it.
- Terminal button starts foot; clock displays host local time.
- Quick Settings reads and toggles Wi-Fi through NetworkManager (nmcli).
- Volume buttons adjust the default PipeWire sink through wpctl.
- labwc starts a neutral swaybg background and the shell at session startup.

Window tracking requires the packaged `wlrctl` utility and a compositor exposing the foreign-toplevel protocol. Panel workspace buttons use packaged `wtype` to emit Super+number key events through the Wayland virtual-keyboard protocol; the labwc keyboard bindings remain the fallback. The taskbar currently shows up to five window titles and focuses by app ID plus title; it does not yet expose per-window workspace membership or live workspace highlighting.

Controls report unavailable when their host command or service is missing. No fake battery, brightness, Bluetooth, or notification controls are exposed yet.

## Runtime requirements

- Wayland compositor implementing zwlr_layer_shell_v1 and zwlr_foreign_toplevel_management_v1 (labwc is the initial compositor).
- GTK 4, PyGObject and GTK 4 Layer Shell introspection/shared library.
- `wlrctl`, `wtype`, NetworkManager, PipeWire/wpctl, foot and swaybg.

## Starting a development session

The current image does not yet include a graphical login manager. After logging in on a text console as the live user, start the desktop with:

    light-session

labwc starts the background and Light Shell from its system session autostart file. The Wayland session descriptor is installed for use by a display manager when one is added.

To run only the shell inside an existing compatible Wayland session:

    light-shell

## Current limitations

- The window list is limited to five visible entries and identifies windows by app ID/title, not a compositor-global unique handle.
- Workspace membership and active-workspace indication are not yet exposed in the panel.
- No notification daemon/panel integration or Settings application.
- Wi-Fi changes depend on NetworkManager policy and user authorization.
- No Android session controls until the Ethereal runtime exists.
- Runtime interaction has not yet been validated on physical hardware.

## Validation

    python3 -m py_compile desktop/light-shell/light_shell.py
    wlrctl toplevel list
