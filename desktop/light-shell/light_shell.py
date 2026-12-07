#!/usr/bin/python3
# SPDX-License-Identifier: Apache-2.0
"""Light OS panel, application launcher and host Quick Settings."""
from __future__ import annotations
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from ctypes import CDLL

CDLL("libgtk4-layer-shell.so.0")
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk
from gi.repository import Gtk4LayerShell as LayerShell
from light_settings import SessionSettings
from light_theme import build_css
from light_notifications import NotificationCenter, NotificationService
from light_alerts import NotificationAlertRuntime
from light_side_panel import SidePanel


WORKSPACE_NAME_SLOTS = {
    "lightos-workspace-1": 1,
    "lightos-workspace-2": 2,
    "lightos-workspace-3": 3,
    "lightos-workspace-4": 4,
}


def command_exists(name: str) -> bool:
    return shutil.which(name) is not None


def run_command(argv: list[str], callback, timeout: float = 4) -> None:
    """Run a host command without blocking GTK's main loop."""
    try:
        process = subprocess.Popen(argv, text=True, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, start_new_session=True)
    except OSError as exc:
        callback(False, str(exc))
        return
    deadline = GLib.get_monotonic_time() + int(timeout * 1_000_000)

    def poll_process() -> bool:
        if process.poll() is None and GLib.get_monotonic_time() >= deadline:
            process.kill()
        if process.poll() is None:
            return GLib.SOURCE_CONTINUE
        stdout, stderr = process.communicate()
        if process.returncode == 0:
            callback(True, stdout.strip())
        else:
            callback(False, (stderr or stdout).strip() or
                     f"Command exited with status {process.returncode}")
        return GLib.SOURCE_REMOVE

    GLib.timeout_add(50, poll_process)


class LightShell(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id="org.lightos.LightShell", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.panel = self.launcher = self.quick = self.app_list = self.search = None
        self.settings = SessionSettings()
        self.notification_center = NotificationCenter()
        self.notification_center.do_not_disturb = self.settings.do_not_disturb
        self.notification_center.critical_bypass_dnd = self.settings.critical_bypass_dnd
        self.notification_service = NotificationService(self.notification_center)
        self.alert_runtime = None
        self.css_provider: Gtk.CssProvider | None = None
        self.launch_status = self.wifi_button = self.clock_label = None
        self.window_box = self.workspace_box = None
        self.workspace_buttons: dict[int, Gtk.Button] = {}
        self.panel_records: dict[str, dict] = {}
        self.monitor_model = None
        self.window_signature: tuple = ()
        self.window_widgets: dict[str, list[tuple]] = {}
        self.windows: dict[str, dict] = {}
        self.window_tracker = None
        self.window_tracker_watch = None
        self.window_tracker_buffer = ""
        self.window_tracker_retry_source = None
        self.window_tracker_retry_attempt = 0
        self.workspace_refresh_pending = False
        self.wifi_refresh_pending = False
        self.apps: list[Gio.AppInfo] = []
        self.recent_ids: list[str] = []
        self.view_mode = "apps"
        self.state_dir = os.path.join(os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state")), "light-os")
        self.recent_path = os.path.join(self.state_dir, "recent-apps.json")
        self.workspace_identity_path = os.path.join(self.state_dir, "workspace-identities.json")
        self.workspace_slots: dict[str, int] = {}
        self.workspace_group_outputs: dict[int, tuple[str, ...]] = {}
        self._load_workspace_identities()

    def do_activate(self) -> None:
        if self.panel_records:
            for record in self.panel_records.values():
                record["panel"].present()
            return
        if not LayerShell.is_supported():
            print("Light Shell requires Wayland wlr-layer-shell support.", file=sys.stderr)
            self.quit()
            return
        self._install_css()
        self.alert_runtime = NotificationAlertRuntime(self, self.settings, self.notification_center,
                                                       self.notification_service, LayerShell)
        self.notification_service.start()
        display = Gdk.Display.get_default()
        self.monitor_model = display.get_monitors() if display is not None else None
        monitors = []
        if self.monitor_model is not None:
            monitors = [self.monitor_model.get_item(i) for i in range(self.monitor_model.get_n_items())]
        if not monitors:
            monitors = [None]
        self._build_panel(monitors[0])
        for monitor in monitors[1:]:
            self._build_additional_panel(monitor)
        self._build_launcher()
        self._build_quick_settings()
        for record in self.panel_records.values():
            record["panel"].present()
        if self.monitor_model is not None:
            self.monitor_model.connect("items-changed", self._monitors_changed)
        self._update_clock()
        GLib.timeout_add_seconds(15, self._update_clock)
        self._refresh_wifi()
        GLib.timeout_add_seconds(10, self._refresh_wifi)
        self._refresh_bluetooth()
        GLib.timeout_add_seconds(15, self._refresh_bluetooth)
        self._start_window_tracker()
        self._refresh_workspaces()
        GLib.timeout_add_seconds(2, self._refresh_workspaces)
        # CI uses the same production widgets and app discovery, but opens the
        # launcher automatically so its contents can be verified in a screenshot.
        if os.environ.get("LIGHT_OS_TEST_MODE") == "1":
            GLib.timeout_add(1800, self._open_launcher_for_test)

    def _open_launcher_for_test(self) -> bool:
        if self.launcher is not None:
            self.launcher.present()
            LayerShell.set_keyboard_mode(self.launcher, LayerShell.KeyboardMode.EXCLUSIVE)
        marker = os.environ.get("LIGHT_OS_TEST_MARKER")
        if marker:
            try:
                with open(marker, "w", encoding="utf-8") as result:
                    result.write(f"panel=constructed\\nlauncher=visible\\nlauncher-layout=centered-layer\\nquick-panel=constructed\\nnotifications=constructed\\npanels={len(self.panel_records)}\\n")
            except OSError as exc:
                print(f"Could not write graphical test marker: {exc}", file=sys.stderr)
        return GLib.SOURCE_REMOVE

    def _install_css(self) -> None:
        self.css_provider = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, self.css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
        self.settings.subscribe(self._on_setting_changed)
        self._apply_theme()

    def _apply_theme(self) -> None:
        if self.css_provider is not None:
            css = build_css(self.settings.dark_mode, self.settings.accent_color)
            self.css_provider.load_from_data(css.encode("utf-8"))

    def _on_setting_changed(self, key: str, _value) -> None:
        if key in ("darkMode", "accentColor", "doNotDisturb", "notificationSounds",
                   "bannerTimeoutMs", "criticalBypassDnd", "appNotifications"):
            if key == "doNotDisturb":
                self.notification_center.do_not_disturb = bool(_value)
                self.notification_center._changed()
                if self.alert_runtime is not None:
                    self.alert_runtime.on_dnd_changed(bool(_value))
            elif key == "criticalBypassDnd":
                self.notification_center.critical_bypass_dnd = bool(_value)
            if self.alert_runtime is not None:
                self.alert_runtime.on_setting_changed(key, _value)
            self._apply_theme()
            self._refresh_theme_controls()

    def _layer_window(self, window: Gtk.Window, namespace: str) -> None:
        LayerShell.init_for_window(window)
        LayerShell.set_namespace(window, namespace)
        LayerShell.set_layer(window, LayerShell.Layer.TOP)
        LayerShell.set_keyboard_mode(window, LayerShell.KeyboardMode.ON_DEMAND)

    def _build_panel(self, monitor=None) -> None:
        connector = monitor.get_connector() if monitor is not None else "default"
        if not connector:
            connector = f"monitor-{len(self.panel_records) + 1}"
        self._build_panel_surface(monitor, connector)

    def _build_additional_panel(self, monitor) -> None:
        connector = monitor.get_connector() or f"monitor-{len(self.panel_records) + 1}"
        if connector in self.panel_records:
            return
        self._build_panel_surface(monitor, connector)

    def _build_panel_surface(self, monitor, connector: str) -> None:
        """Build the same panel surface for every connected monitor."""
        panel = Gtk.ApplicationWindow(application=self)
        panel.set_title("Light Shell" if not self.panel_records else f"Light Shell — {connector}")
        panel.set_default_size(900, 68)
        panel.add_css_class("light-panel")
        self._layer_window(panel, "light-shell-panel")
        if monitor is not None:
            LayerShell.set_monitor(panel, monitor)
        for edge in (LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT, LayerShell.Edge.BOTTOM):
            LayerShell.set_anchor(panel, edge, True)
        LayerShell.set_exclusive_zone(panel, 72)

        record = {"panel": panel, "monitor": monitor, "connector": connector}
        surface = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        surface.add_css_class("panel-surface")
        surface.set_margin_start(12)
        surface.set_margin_end(12)
        surface.set_margin_bottom(8)
        panel.set_child(surface)

        brand = Gtk.Button(label="◈")
        brand.add_css_class("panel-button")
        brand.set_tooltip_text(f"Light OS · {connector}")
        brand.connect("clicked", lambda *_: self._toggle_record_popover(record, "launcher"))

        launcher_button = Gtk.Button(label="●  Apps")
        launcher_button.add_css_class("panel-button")
        launcher_button.set_tooltip_text("Open application launcher")
        launcher_button.connect("clicked", lambda *_: self._toggle_record_popover(record, "launcher"))

        window_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        window_scroll = Gtk.ScrolledWindow()
        window_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        window_scroll.set_min_content_width(180)
        window_scroll.set_max_content_width(440)
        window_scroll.set_propagate_natural_width(False)
        window_scroll.set_child(window_box)

        center_group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        center_group.set_halign(Gtk.Align.CENTER)
        center_group.append(launcher_button)
        center_group.append(window_scroll)

        terminal_button = Gtk.Button(label="Terminal")
        terminal_button.add_css_class("panel-button")
        terminal_button.connect("clicked", self._launch_terminal)

        workspace_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        workspace_box.add_css_class("workspace-controls")
        workspace_buttons = {}
        for number in range(1, 5):
            button = Gtk.Button(label=str(number))
            button.add_css_class("panel-button")
            button.set_tooltip_text(f"Switch to workspace {number}")
            button.connect("clicked", self._switch_workspace, number)
            workspace_buttons[number] = button
            workspace_box.append(button)

        clock = Gtk.Label(label="")
        clock.add_css_class("muted-label")
        quick_button = Gtk.Button(label="☷")
        quick_button.add_css_class("panel-button")
        quick_button.set_tooltip_text("Quick Settings")
        quick_button.connect("clicked", lambda *_: self._toggle_record_popover(record, "quick"))

        end_group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        end_group.set_halign(Gtk.Align.END)
        end_group.append(terminal_button)
        end_group.append(workspace_box)
        end_group.append(clock)
        end_group.append(quick_button)

        layout = Gtk.CenterBox()
        layout.set_hexpand(True)
        layout.set_start_widget(brand)
        layout.set_center_widget(center_group)
        layout.set_end_widget(end_group)
        surface.append(layout)

        record.update({
            "workspace_buttons": workspace_buttons, "clock": clock,
            "window_box": window_box, "quick_anchor": quick_button,
        })
        self.panel_records[connector] = record
        if len(self.panel_records) == 1:
            self._sync_primary_panel_refs()

    def _monitors_changed(self, model, position, removed, added) -> None:
        present = {}
        for index in range(model.get_n_items()):
            monitor = model.get_item(index)
            connector = monitor.get_connector() or f"monitor-{index + 1}"
            present[connector] = monitor
        for connector in list(self.panel_records):
            if connector not in present:
                record = self.panel_records.pop(connector)
                launcher = record.get("launcher")
                if launcher is not None:
                    launcher.close()
                quick_panel = record.get("quick")
                if quick_panel is not None:
                    quick_panel.close()
                record["panel"].close()
        for connector, monitor in present.items():
            if connector not in self.panel_records:
                if not self.panel_records:
                    self._build_panel(monitor)
                    self._build_launcher()
                    self._build_quick_settings()
                else:
                    self._build_additional_panel(monitor)
                self._build_launcher()
                self._build_quick_settings()
                self.panel_records[connector]["panel"].present()
        self._sync_primary_panel_refs()
        self._refresh_workspaces()
        self._update_clock()

    def _sync_primary_panel_refs(self) -> None:
        """Keep legacy shell-wide actions attached to a live panel after hotplug."""
        if not self.panel_records:
            self.panel = self.launcher = self.quick = None
            self.app_list = self.search = self.launch_status = None
            self.wifi_button = self.clock_label = None
            self.window_box = self.workspace_box = None
            self.workspace_buttons = {}
            return
        record = next(iter(self.panel_records.values()))
        self.panel = record["panel"]
        self.launcher = record.get("launcher")
        self.quick = record.get("quick")
        self.app_list = record.get("app_list")
        self.search = record.get("search")
        self.launch_status = record.get("launch_status")
        self.wifi_button = record.get("wifi_button")
        self.clock_label = record["clock"]
        self.window_box = record["window_box"]
        self.workspace_buttons = record["workspace_buttons"]

    def _make_popover(self, parent: Gtk.Widget, css_class: str, width: int) -> Gtk.Popover:
        popover = Gtk.Popover()
        popover.add_css_class(css_class)
        popover.set_position(Gtk.PositionType.TOP)
        popover.set_autohide(True)
        popover.set_has_arrow(False)
        popover.set_size_request(width, -1)
        popover.set_parent(parent)
        return popover

    def _toggle_popover(self, popover: Gtk.Popover | None) -> None:
        if popover is None:
            return
        if popover.get_visible():
            popover.popdown()
        else:
            popover.popup()
            if popover is self.launcher and self.search is not None:
                self.search.grab_focus()

    def _build_launcher(self) -> None:
        """Build a true centred, monitor-local layer-shell launcher surface."""
        for record in self.panel_records.values():
            if record.get("launcher") is not None:
                continue
            window = Gtk.ApplicationWindow(application=self)
            window.set_title("Light OS Launcher")
            window.set_decorated(False)
            window.add_css_class("launcher-overlay")
            LayerShell.init_for_window(window)
            LayerShell.set_namespace(window, "light-shell-launcher")
            LayerShell.set_layer(window, LayerShell.Layer.TOP)
            if record.get("monitor") is not None:
                LayerShell.set_monitor(window, record["monitor"])
            for edge in (LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT,
                         LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM):
                LayerShell.set_anchor(window, edge, True)
            LayerShell.set_exclusive_zone(window, -1)
            LayerShell.set_keyboard_mode(window, LayerShell.KeyboardMode.ON_DEMAND)

            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            card.add_css_class("launcher-card")
            card.set_size_request(520, -1)
            card.set_halign(Gtk.Align.CENTER)
            card.set_valign(Gtk.Align.CENTER)
            title = Gtk.Label(label="Light OS")
            title.set_xalign(0)
            title.add_css_class("title-label")
            card.append(title)
            tabs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            tab_buttons = {}
            previous = None
            for mode, label in (("recents", "Recents"), ("search", "Search"), ("apps", "Apps")):
                button = Gtk.ToggleButton.new_with_label(label)
                button.add_css_class("panel-button")
                if previous is not None:
                    button.set_group(previous)
                previous = button
                button.connect("toggled", self._select_launcher_view, mode, record)
                tabs.append(button)
                tab_buttons[mode] = button
            card.append(tabs)
            search = Gtk.SearchEntry()
            search.set_placeholder_text("Find an installed application")
            search.connect("search-changed", self._render_apps)
            card.append(search)
            scroll = Gtk.ScrolledWindow()
            scroll.set_min_content_height(340)
            scroll.set_max_content_height(480)
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroll.add_css_class("launcher-app-scroll")
            app_list = Gtk.ListBox()
            app_list.add_css_class("launcher-app-list")
            app_list.set_selection_mode(Gtk.SelectionMode.NONE)
            scroll.set_child(app_list)
            card.append(scroll)
            status = Gtk.Label(label="Your recently opened applications appear in Recents.")
            status.set_xalign(0)
            status.add_css_class("status-label")
            card.append(status)

            centering = Gtk.CenterBox()
            centering.set_orientation(Gtk.Orientation.VERTICAL)
            centering.set_hexpand(True)
            centering.set_vexpand(True)
            centering.set_center_widget(card)
            window.set_child(centering)
            record.update({"launcher": window, "search": search, "app_list": app_list,
                           "launch_status": status, "tab_buttons": tab_buttons, "view_mode": "apps"})
            if self.launcher is None:
                self.launcher, self.search, self.app_list = window, search, app_list
                self.launch_status, self.tab_buttons = status, tab_buttons
            tab_buttons["apps"].set_active(True)
            window.set_visible(False)
        self._load_recents()
        self._populate_apps()

    def _toggle_record_popover(self, record: dict, key: str) -> None:
        popover = record.get(key)
        if popover is None:
            return
        if key == "quick":
            if popover.get_visible():
                popover.set_visible(False)
            else:
                popover.present()
            return
        if popover.get_visible():
            LayerShell.set_keyboard_mode(popover, LayerShell.KeyboardMode.ON_DEMAND)
            popover.set_visible(False)
        else:
            LayerShell.set_keyboard_mode(popover, LayerShell.KeyboardMode.EXCLUSIVE)
            popover.present()
            record["search"].grab_focus()

    def _load_recents(self) -> None:
        try:
            with open(self.recent_path, "r", encoding="utf-8") as source:
                data = json.load(source)
            if isinstance(data, list):
                self.recent_ids = [item for item in data if isinstance(item, str)][:12]
        except (OSError, json.JSONDecodeError):
            self.recent_ids = []

    def _save_recents(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.recent_path), exist_ok=True)
            temporary = self.recent_path + ".tmp"
            with open(temporary, "w", encoding="utf-8") as target:
                json.dump(self.recent_ids[:12], target)
            os.replace(temporary, self.recent_path)
        except OSError as exc:
            print(f"Could not save Light OS recent applications: {exc}", file=sys.stderr)

    def _select_launcher_view(self, button: Gtk.ToggleButton, mode: str, record: dict) -> None:
        if not button.get_active():
            return
        record["view_mode"] = mode
        record["search"].set_visible(mode == "search")
        if mode != "search":
            record["search"].set_text("")
        self._render_apps()

    def _populate_apps(self) -> None:
        self.apps = sorted(
            (app for app in Gio.AppInfo.get_all() if app.should_show()),
            key=lambda app: app.get_display_name().casefold(),
        )
        self._render_apps()

    def _render_apps(self, *_args) -> None:
        if not self.panel_records:
            return
        by_id = {app.get_id(): app for app in self.apps if app.get_id()}
        for record in self.panel_records.values():
            app_list, search, status = record.get("app_list"), record.get("search"), record.get("launch_status")
            if app_list is None:
                continue
            child = app_list.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                app_list.remove(child)
                child = nxt
            mode = record.get("view_mode", "apps")
            selected = ([by_id[app_id] for app_id in self.recent_ids if app_id in by_id]
                        if mode == "recents" else self.apps)
            query = search.get_text().strip().casefold() if mode == "search" else ""
            matches = 0
            for app in selected:
                name = app.get_display_name()
                if query and query not in name.casefold():
                    continue
                matches += 1
                row = Gtk.ListBoxRow()
                row.add_css_class("launcher-app-row")
                button = Gtk.Button()
                button.add_css_class("launcher-app-button")
                line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                icon = app.get_icon()
                if icon is not None:
                    image = Gtk.Image.new_from_gicon(icon)
                    image.set_pixel_size(24)
                    line.append(image)
                label = Gtk.Label(label=name)
                label.set_xalign(0)
                label.set_hexpand(True)
                line.append(label)
                button.set_child(line)
                button.set_hexpand(True)
                button.connect("clicked", self._launch_app, app, record)
                row.set_child(button)
                app_list.append(row)
            if mode == "recents" and not selected:
                status.set_text("No recent applications yet. Open an app from Apps to add it here.")
            elif mode == "search" and query and not matches:
                status.set_text("No applications match that search.")
            else:
                status.set_text("Select an application to open it.")

    def _launch_app(self, _button: Gtk.Button, app: Gio.AppInfo, record: dict) -> None:
        try:
            app.launch([], None)
            app_id = app.get_id()
            if app_id:
                self.recent_ids = [item for item in self.recent_ids if item != app_id]
                self.recent_ids.insert(0, app_id)
                self.recent_ids = self.recent_ids[:12]
                self._save_recents()
            record["launch_status"].set_text(f"Starting {app.get_display_name()}…")
            LayerShell.set_keyboard_mode(record["launcher"], LayerShell.KeyboardMode.ON_DEMAND)
            record["launcher"].set_visible(False)
        except GLib.Error as exc:
            record["launch_status"].set_text(f"Could not start application: {exc.message}")

    def _launch_terminal(self, *_args) -> None:
        if not command_exists("foot"):
            self._show_status("Terminal is not installed in this build.")
            return
        try:
            Gio.Subprocess.new(["foot"], Gio.SubprocessFlags.NONE)
        except GLib.Error as exc:
            self._show_status(f"Could not start terminal: {exc.message}")

    def _show_status(self, message: str) -> None:
        if self.launch_status is not None:
            self.launch_status.set_text(message)
        if self.launcher is not None:
            self.launcher.present()
            LayerShell.set_keyboard_mode(self.launcher, LayerShell.KeyboardMode.EXCLUSIVE)

    def _switch_workspace(self, _button: Gtk.Button, number: int) -> None:
        # wtype emits an actual virtual-keyboard key press; wlrctl's "type"
        # command is intended for text entry and is not a reliable shortcut API.
        if not command_exists("wtype"):
            self._show_status("Workspace buttons require wtype; use Super+1–4 meanwhile.")
            return
        run_command(
            ["wtype", "-M", "logo", "-k", str(number), "-m", "logo"],
            lambda ok, error: None if ok else self._show_status(
                f"Could not switch to workspace {number}: {error}"
            ),
        )

    def _load_workspace_identities(self) -> None:
        """Load workspace identity keys to stable panel-slot assignments."""
        try:
            with open(self.workspace_identity_path, "r", encoding="utf-8") as source:
                data = json.load(source)
            if isinstance(data, dict):
                self.workspace_slots = {
                    workspace_id: slot
                    for workspace_id, slot in data.items()
                    if isinstance(workspace_id, str)
                    and isinstance(slot, int)
                    and not isinstance(slot, bool)
                    and 1 <= slot <= 4
                }
        except (OSError, json.JSONDecodeError):
            self.workspace_slots = {}

    def _save_workspace_identities(self) -> None:
        try:
            os.makedirs(self.state_dir, exist_ok=True)
            temporary = self.workspace_identity_path + ".tmp"
            with open(temporary, "w", encoding="utf-8") as target:
                json.dump(self.workspace_slots, target, indent=2, sort_keys=True)
                target.write("\n")
            os.replace(temporary, self.workspace_identity_path)
        except OSError as exc:
            print(f"Could not save Light OS workspace identities: {exc}", file=sys.stderr)

    def _refresh_workspaces(self) -> bool:
        """Refresh compositor workspace state without blocking GTK."""
        if not self.panel_records or self.workspace_refresh_pending or not command_exists("light-workspaces"):
            return True
        self.workspace_refresh_pending = True
        def completed(ok: bool, output: str) -> None:
            self.workspace_refresh_pending = False
            if ok:
                self._apply_workspace_data(output)
        run_command(["light-workspaces"], completed)
        return True

    def _apply_workspace_data(self, output: str) -> None:
        try:
            data = json.loads(output)
            workspaces, groups = data.get("workspaces", []), data.get("groups", [])
            if not isinstance(workspaces, list) or not isinstance(groups, list):
                return
            self.workspace_group_outputs = {
                index: tuple(name for name in group.get("outputs", []) if isinstance(name, str))
                for index, group in enumerate(groups)
                if isinstance(group, dict) and isinstance(group.get("outputs", []), list)
            }
        except (json.JSONDecodeError, AttributeError):
            return

        active_by_group: dict[int, int] = {}
        self.active_workspace_group = None
        identities_changed = False
        for workspace in workspaces:
            if not isinstance(workspace, dict):
                continue
            name = workspace.get("name", "")
            workspace_id = workspace.get("id")
            try:
                name_slot = int(name)
            except (TypeError, ValueError):
                name_slot = 0
            if workspace_id:
                identity_key = f"protocol:{workspace_id}"
            elif name in WORKSPACE_NAME_SLOTS:
                # Labwc 0.8.x does not publish ext-workspace IDs. These
                # explicit names are owned by our rc.xml and remain stable.
                identity_key = f"configured:{name}"
            else:
                identity_key = None

            if identity_key:
                slot = self.workspace_slots.get(identity_key, 0)
                if not slot:
                    configured_slot = WORKSPACE_NAME_SLOTS.get(name, name_slot)
                    if configured_slot in self.workspace_buttons:
                        slot = configured_slot
                        self.workspace_slots[identity_key] = slot
                        identities_changed = True
            else:
                # Unknown, ID-less compositor workspaces get only a
                # session-local numeric-name fallback.
                slot = name_slot
            group_index = workspace.get("group")
            if workspace.get("active") is True and isinstance(group_index, int):
                active_by_group[group_index] = slot
                self.active_workspace_group = group_index

        if identities_changed:
            self._save_workspace_identities()
        for connector, record in self.panel_records.items():
            group_for_output = next(
                (index for index, outputs in self.workspace_group_outputs.items()
                 if connector in outputs), None
            )
            panel_active = active_by_group.get(group_for_output, 0)
            buttons = record["workspace_buttons"]
            for number, button in buttons.items():
                if number == panel_active:
                    button.add_css_class("workspace-active")
                    outputs = self.workspace_group_outputs.get(group_for_output, ())
                    scope = ", ".join(outputs) if outputs else "compositor workspace group"
                    button.set_tooltip_text(f"Workspace {number} · Active · {scope}")
                else:
                    button.remove_css_class("workspace-active")
                    button.set_tooltip_text(
                        f"Workspace {number} · {connector} group" if group_for_output is not None
                        else f"Workspace {number} · output group unavailable"
                    )

    def do_shutdown(self) -> None:
        if self.alert_runtime is not None:
            self.alert_runtime.shutdown()
            self.alert_runtime = None
        self.notification_service.stop()
        self.notification_center.close_storage()
        tracker = self.window_tracker
        self.window_tracker = None
        if tracker is not None and tracker.poll() is None:
            try:
                if tracker.stdin is not None:
                    tracker.stdin.close()
                tracker.terminate()
                tracker.wait(timeout=2)
            except (OSError, subprocess.SubprocessError):
                tracker.kill()
        super().do_shutdown()

    def _start_window_tracker(self) -> None:
        """Start or schedule recovery of the persistent foreign-toplevel client."""
        if self.window_tracker is not None and self.window_tracker.poll() is None:
            return
        helper = shutil.which("light-toplevels")
        if helper is None:
            self._schedule_window_tracker_retry()
            return
        try:
            self.window_tracker = subprocess.Popen(
                [helper], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, bufsize=1,
            )
            self.window_tracker_buffer = ""
            self.window_tracker_watch = GLib.io_add_watch(
                self.window_tracker.stdout.fileno(),
                GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                self._on_window_tracker_io,
            )
            self.window_tracker_retry_attempt = 0
        except OSError as exc:
            self.window_tracker = None
            self._show_status(f"Could not start window tracker: {exc}")
            self._schedule_window_tracker_retry()

    def _schedule_window_tracker_retry(self) -> None:
        """Retry with bounded backoff; never create parallel tracker processes."""
        if self.window_tracker_retry_source is not None:
            return
        delay = min(2 ** min(self.window_tracker_retry_attempt, 5), 30)
        self.window_tracker_retry_attempt += 1
        self.window_tracker_retry_source = GLib.timeout_add_seconds(
            delay, self._retry_window_tracker
        )

    def _retry_window_tracker(self) -> bool:
        self.window_tracker_retry_source = None
        self._start_window_tracker()
        return GLib.SOURCE_REMOVE

    def _on_window_tracker_io(self, fd: int, condition: GLib.IOCondition) -> bool:
        if condition & GLib.IO_IN:
            try:
                chunk = os.read(fd, 65536).decode("utf-8", errors="replace")
            except OSError:
                chunk = ""
            self.window_tracker_buffer += chunk
            while "\n" in self.window_tracker_buffer:
                line, self.window_tracker_buffer = self.window_tracker_buffer.split("\n", 1)
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                identity = str(event.get("id", ""))
                if event.get("event") == "window" and identity:
                    self.windows[identity] = event
                elif event.get("event") == "closed" and identity:
                    self.windows.pop(identity, None)
                elif event.get("event") in ("focus_error", "action_error"):
                    self._show_status("That window has already closed or is no longer controllable.")
                self._render_window_buttons()
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            tracker = self.window_tracker
            self.window_tracker = None
            self.window_tracker_watch = None
            if tracker is not None:
                for stream in (tracker.stdin, tracker.stdout):
                    if stream is not None:
                        stream.close()
            self.window_tracker_buffer = ""
            self.windows.clear()
            self.window_signature = ()
            self._render_window_buttons()
            self._schedule_window_tracker_retry()
            return False
        return True

    def _refresh_windows(self) -> bool:
        self._render_window_buttons()
        return True

    def _render_window_buttons(self) -> None:
        windows = sorted(
            self.windows.values(),
            key=lambda item: (
                not bool(item.get("active")),
                (item.get("title") or "").casefold(),
                item.get("id", ""),
            ),
        )
        signature = tuple(
            (item.get("id"), item.get("app_id"), item.get("active"),
             item.get("minimized"), item.get("maximized"), item.get("fullscreen"),
             tuple(sorted(item.get("outputs", []))) if isinstance(item.get("outputs"), list) else ())
            for item in windows
        )
        if signature != self.window_signature:
            self.window_signature = signature
            self._set_window_buttons(windows)
        else:
            self._refresh_window_titles(windows)

    def _refresh_window_titles(self, windows: list[dict]) -> None:
        """Update labels and tooltips in place so open popovers survive title changes."""
        for item in windows:
            identity = str(item.get("id", ""))
            title = item.get("title") or item.get("app_id") or "Untitled window"
            label = title if len(title) <= 18 else title[:17] + "…"
            state_names = [name for flag, name in (
                ("minimized", "Minimized"), ("maximized", "Maximized"),
                ("fullscreen", "Fullscreen")) if item.get(flag)]
            state_description = ", ".join(state_names) if state_names else "Normal"
            for button, menu_button in self.window_widgets.get(identity, []):
                if button.get_label() != label:
                    button.set_label(label)
                button.set_tooltip_text(
                    f"{title} · {item.get('app_id', '')} · Window {identity} · {state_description}"
                )
                menu_button.set_tooltip_text(f"Window actions for {title}")

    def _set_window_buttons(self, windows: list[dict]) -> None:
        self.window_widgets = {}
        self.window_signature = tuple(
            (item.get("id"), item.get("app_id"), item.get("active"),
             item.get("minimized"), item.get("maximized"), item.get("fullscreen"),
             tuple(sorted(item.get("outputs", []))) if isinstance(item.get("outputs"), list) else ())
            for item in windows
        )
        primary_connector = next(iter(self.panel_records), None)
        for connector, record in self.panel_records.items():
            box = record["window_box"]
            # Windows spanning outputs appear on each associated panel.
            # Until output membership arrives, show the window on the primary panel only.
            panel_windows = [
                item for item in windows
                if connector in item.get("outputs", [])
                or (not item.get("outputs") and connector == primary_connector)
            ]
            child = box.get_first_child()
            while child is not None:
                following = child.get_next_sibling()
                box.remove(child)
                child = following
            for item in panel_windows:
                identity = str(item.get("id", ""))
                title = item.get("title") or item.get("app_id") or "Untitled window"
                label = title if len(title) <= 18 else title[:17] + "…"
                window_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
                button = Gtk.Button(label=label)
                button.add_css_class("panel-button")
                if item.get("active"):
                    button.add_css_class("window-active")
                state_names = []
                if item.get("minimized"):
                    state_names.append("Minimized")
                if item.get("maximized"):
                    state_names.append("Maximized")
                if item.get("fullscreen"):
                    state_names.append("Fullscreen")
                state_description = ", ".join(state_names) if state_names else "Normal"
                button.set_tooltip_text(
                    f"{title} · {item.get('app_id', '')} · Window {identity} · {state_description}"
                )
                button.connect("clicked", self._focus_window, identity)
                window_row.append(button)
                if state_names:
                    state_label = Gtk.Label(label=" / ".join(state_names))
                    state_label.add_css_class("window-state")
                    state_label.set_tooltip_text(state_description)
                    window_row.append(state_label)
                menu_button = Gtk.MenuButton(label="⋯")
                menu_button.add_css_class("panel-button")
                menu_button.set_tooltip_text(f"Window actions for {title}")
                actions = Gtk.Popover()
                action_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                can_restore = bool(item.get("minimized") or item.get("maximized") or item.get("fullscreen"))
                action_states = (
                    ("minimize", "Minimize", not bool(item.get("minimized"))),
                    ("restore", "Restore", can_restore),
                    ("maximize", "Maximize", not bool(item.get("maximized") or item.get("fullscreen"))),
                    ("close", "Close", True),
                )
                for action, caption, enabled in action_states:
                    action_button = Gtk.Button(label=caption)
                    action_button.add_css_class("panel-button")
                    action_button.set_sensitive(enabled)
                    action_button.connect("clicked", self._window_action, identity, action, actions)
                    action_box.append(action_button)
                actions.set_child(action_box)
                menu_button.set_popover(actions)
                window_row.append(menu_button)
                box.append(window_row)
                self.window_widgets.setdefault(identity, []).append((button, menu_button))

    def _window_action(self, _button: Gtk.Button, identity: str, action: str,
                       popover: Gtk.Popover) -> None:
        tracker = self.window_tracker
        if tracker is None or tracker.poll() is not None or tracker.stdin is None:
            self._show_status("Window controls unavailable: compositor tracker is not running.")
            return
        try:
            tracker.stdin.write(f"{action} {identity}\n")
            tracker.stdin.flush()
            popover.popdown()
        except (BrokenPipeError, OSError) as exc:
            self._show_status(f"Could not {action} window {identity}: {exc}")

    def _focus_window(self, _button: Gtk.Button, identity: str) -> None:
        tracker = self.window_tracker
        if tracker is None or tracker.poll() is not None or tracker.stdin is None:
            self._show_status("Window switching unavailable: compositor tracker is not running.")
            return
        try:
            tracker.stdin.write(f"focus {identity}\n")
            tracker.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            self._show_status(f"Could not focus window {identity}: {exc}")

    def _build_quick_settings(self) -> None:
        """Create an independent right-edge Control Centre on each monitor."""
        for record in self.panel_records.values():
            if record.get("quick") is not None:
                continue
            callbacks = {
                "wifi": self._toggle_wifi,
                "bluetooth": self._toggle_bluetooth,
                "volume": self._change_volume_direction,
                "toggle_theme": self._toggle_dark_mode,
                "set_accent": self._set_accent_value,
                "clear_notifications": self.notification_service.clear,
                "close_notification": self.notification_service.close_notification,
                "invoke_notification_action": self.notification_service.invoke_action,
            }
            panel = SidePanel(self, record.get("monitor"), record["connector"],
                              self.settings, self.notification_center, callbacks)
            record["quick"] = panel
            record["wifi_button"] = panel.wifi_button
            if self.quick is None:
                self.quick, self.wifi_button = panel, panel.wifi_button
        self._refresh_theme_controls()
        self._refresh_wifi()
        self._refresh_bluetooth()

    def _change_volume_direction(self, direction: str) -> None:
        self._change_volume(None, direction)

    def _set_accent_value(self, color: str) -> None:
        if not self.settings.set_accent_color(color):
            self._show_status("Could not save appearance settings.")

    def _refresh_bluetooth(self) -> bool:
        panels = [r["quick"] for r in self.panel_records.values() if r.get("quick") is not None]
        if not panels:
            return True
        if not command_exists("bluetoothctl"):
            for panel in panels:
                panel.set_bluetooth_state(None, "bluetoothctl is not installed")
            return True
        def completed(ok: bool, output: str) -> None:
            current = [r["quick"] for r in self.panel_records.values() if r.get("quick") is not None]
            if not ok:
                for panel in current:
                    panel.set_bluetooth_state(None, output or "Bluetooth service unavailable")
                return
            enabled = "Powered: yes" in output
            for panel in current:
                panel.set_bluetooth_state(enabled)
        run_command(["bluetoothctl", "show"], completed)
        return True

    def _toggle_bluetooth(self) -> None:
        def state_received(ok: bool, output: str) -> None:
            if not ok:
                self._show_status("Could not read Bluetooth state.")
                return
            target = "off" if "Powered: yes" in output else "on"
            run_command(["bluetoothctl", "power", target],
                        lambda success, _out: self._refresh_bluetooth() if success else
                        self._show_status("Could not change Bluetooth power state."))
        run_command(["bluetoothctl", "show"], state_received)

    def _refresh_theme_controls(self) -> None:
        for record in self.panel_records.values():
            panel = record.get("quick")
            if panel is not None:
                panel.refresh_settings()

    def _toggle_dark_mode(self, *_args) -> None:
        if not self.settings.set_dark_mode(not self.settings.dark_mode):
            self._show_status("Could not save appearance settings.")

    def _set_accent(self, _button: Gtk.Button, color: str) -> None:
        if not self.settings.set_accent_color(color):
            self._show_status("Could not save appearance settings.")

    def _refresh_wifi(self) -> bool:
        buttons = [r["quick"] for r in self.panel_records.values() if r.get("quick") is not None]
        if not buttons:
            return True
        if not command_exists("nmcli"):
            for button in buttons:
                button.set_wifi_state(None, "nmcli is not installed")
            return True
        if self.wifi_refresh_pending:
            return True
        self.wifi_refresh_pending = True
        def completed(ok: bool, output: str) -> None:
            self.wifi_refresh_pending = False
            current = [r["quick"] for r in self.panel_records.values() if r.get("quick") is not None]
            if not ok:
                for button in current:
                    button.set_wifi_state(None, "NetworkManager did not return Wi-Fi state")
                return
            enabled = output.strip().upper() == "ENABLED"
            for button in current:
                button.set_wifi_state(enabled)
        run_command(["nmcli", "-t", "-f", "WIFI", "general"], completed)
        return True

    def _toggle_wifi(self, *_args) -> None:
        def state_received(ok: bool, state: str) -> None:
            if not ok:
                self._show_status("NetworkManager did not return Wi-Fi state.")
                return
            target = "off" if state.upper() == "ENABLED" else "on"
            def changed(change_ok: bool, _output: str) -> None:
                if not change_ok:
                    self._show_status("Could not change Wi-Fi. Check authorization and NetworkManager.")
                self._refresh_wifi()
            run_command(["nmcli", "radio", "wifi", target], changed)
        run_command(["nmcli", "-t", "-f", "WIFI", "general"], state_received)

    def _change_volume(self, _button: Gtk.Button, direction: str) -> None:
        if not command_exists("wpctl"):
            self._show_status("Volume unavailable: wpctl is not installed.")
            return
        delta = "5%+" if direction == "up" else "5%-"
        run_command(
            ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", delta],
            lambda ok, _output: None if ok else self._show_status(
                "Could not change volume. Check that PipeWire is running."
            ),
        )

    def do_shutdown(self) -> None:
        if self.alert_runtime is not None:
            self.alert_runtime.shutdown()
            self.alert_runtime = None
        self.notification_center.close_storage()
        super().do_shutdown()

    def _update_clock(self) -> bool:
        value = datetime.now().astimezone().strftime("%a  %H:%M")
        for record in self.panel_records.values():
            record["clock"].set_text(value)
        return True


def main() -> int:
    return LightShell().run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
