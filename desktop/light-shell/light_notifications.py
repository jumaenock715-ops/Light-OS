# SPDX-License-Identifier: Apache-2.0
"""Session notification history and freedesktop.org notification service."""
from __future__ import annotations
from datetime import datetime
from typing import Callable
try:
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
except ImportError:
    Gio = GLib = None


class NotificationCenter:
    def __init__(self, limit: int = 100):
        self.limit = limit
        self.records: dict[int, dict] = {}
        self.next_id = 1
        self.listeners: list[Callable[[], None]] = []

    def subscribe(self, listener: Callable[[], None]) -> None:
        self.listeners.append(listener)

    def _changed(self) -> None:
        for listener in list(self.listeners):
            listener()

    def notify(self, app_name, replaces_id, app_icon, summary, body, actions, hints, expire_timeout):
        notification_id = replaces_id if replaces_id in self.records else self.next_id
        if notification_id == self.next_id:
            self.next_id += 1
        urgency = hints.get("urgency", 1)
        if hasattr(urgency, "unpack"):
            urgency = urgency.unpack()
        self.records[notification_id] = {
            "id": notification_id, "app": app_name.strip() or "System",
            "icon": app_icon, "summary": summary.strip() or "Notification",
            "body": body.strip(), "actions": list(actions), "hints": dict(hints),
            "created": datetime.now().astimezone().strftime("%H:%M"),
            "urgency": int(urgency),
        }
        while len(self.records) > self.limit:
            self.records.pop(next(iter(self.records)))
        self._changed()
        return notification_id

    def close(self, notification_id: int) -> bool:
        if self.records.pop(notification_id, None) is None:
            return False
        self._changed()
        return True

    def clear(self) -> list[int]:
        removed = list(self.records)
        if removed:
            self.records.clear()
            self._changed()
        return removed

    def grouped(self) -> dict[str, list[dict]]:
        groups = {}
        for item in sorted(self.records.values(), key=lambda n: n["id"], reverse=True):
            groups.setdefault(item["app"], []).append(item)
        return groups


class NotificationService:
    XML = """<node><interface name="org.freedesktop.Notifications">
      <method name="GetCapabilities"><arg direction="out" type="as"/></method>
      <method name="Notify">
        <arg direction="in" type="s"/><arg direction="in" type="u"/>
        <arg direction="in" type="s"/><arg direction="in" type="s"/>
        <arg direction="in" type="s"/><arg direction="in" type="as"/>
        <arg direction="in" type="a{sv}"/><arg direction="in" type="i"/>
        <arg direction="out" type="u"/>
      </method>
      <method name="CloseNotification"><arg direction="in" type="u"/></method>
      <method name="GetServerInformation">
        <arg direction="out" type="s"/><arg direction="out" type="s"/>
        <arg direction="out" type="s"/><arg direction="out" type="s"/>
      </method>
      <signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal>
    </interface></node>"""

    def __init__(self, center: NotificationCenter):
        self.center = center
        self.owner_id = 0
        self.connection = None
        self.registration_id = 0
        if Gio is None:
            raise RuntimeError("PyGObject is required to run the session notification service")
        self.interface = Gio.DBusNodeInfo.new_for_xml(self.XML).interfaces[0]

    def start(self):
        if not self.owner_id:
            self.owner_id = Gio.bus_own_name(
                Gio.BusType.SESSION, "org.freedesktop.Notifications",
                Gio.BusNameOwnerFlags.NONE, self._bus_acquired, None, self._name_lost)

    def _bus_acquired(self, connection, _name):
        self.connection = connection
        self.registration_id = connection.register_object(
            "/org/freedesktop/Notifications", self.interface,
            self._method_call, None, None, None)

    def _name_lost(self, _connection, _name):
        self.connection = None
        self.registration_id = 0

    def _emit_closed(self, notification_id, reason):
        if self.connection is not None:
            self.connection.emit_signal(
                None, "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications", "NotificationClosed",
                GLib.Variant("(uu)", (notification_id, reason)))

    def close_notification(self, notification_id, reason=2):
        if self.center.close(notification_id):
            self._emit_closed(notification_id, reason)

    def clear(self):
        for notification_id in self.center.clear():
            self._emit_closed(notification_id, 2)

    def _method_call(self, _connection, _sender, _path, _interface, method,
                     parameters, invocation, _data):
        args = parameters.unpack()
        if method == "GetCapabilities":
            invocation.return_value(GLib.Variant("(as)", (["body"],)))
        elif method == "GetServerInformation":
            invocation.return_value(GLib.Variant(
                "(ssss)", ("Light OS", "Light OS Project", "1.0", "1.2")))
        elif method == "Notify":
            app, replaces, icon, summary, body, actions, hints, timeout = args
            notification_id = self.center.notify(
                app, replaces, icon, summary, body, actions, hints, timeout)
            invocation.return_value(GLib.Variant("(u)", (notification_id,)))
        elif method == "CloseNotification":
            self.close_notification(int(args[0]), 3)
            invocation.return_value(GLib.Variant("()", ()))
        else:
            invocation.return_dbus_error(
                "org.freedesktop.DBus.Error.UnknownMethod", f"Unknown method {method}")
