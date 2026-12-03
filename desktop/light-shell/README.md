# Light Shell — first desktop milestone

Light Shell is the host-side panel and launcher for the Normal User session.

## Current implementation
- GTK 4 application running as a Wayland layer-shell surface.
- Bottom panel reserves its screen area from maximized windows.
- Centered application launcher with live search over installed desktop applications.
- Applications launch through registered desktop entries using GIO.
- Terminal button starts foot; clock displays host local time.
- Quick Settings reads and toggles Wi-Fi through NetworkManager (nmcli).
- Volume buttons adjust the default PipeWire sink through wpctl.

Controls report unavailable when their host command or service is missing. No fake battery, brightness, Bluetooth, or notification controls are exposed yet.

## Runtime requirements
- Wayland compositor implementing zwlr_layer_shell_v1 (labwc is the initial compositor).
- GTK 4, PyGObject and GTK 4 Layer Shell introspection/shared library.
- NetworkManager, PipeWire/wpctl and foot.

## Run from a development checkout
    python3 desktop/light-shell/light_shell.py

The application intentionally exits if the compositor does not support the layer-shell protocol.

## Current limitations
- No taskbar window tracking or workspace switcher.
- No notification daemon/panel integration or Settings application.
- Wi-Fi changes depend on NetworkManager policy and user authorization.
- No Android session controls until the Ethereal runtime exists.

## Validation
    python3 -m py_compile desktop/light-shell/light_shell.py
