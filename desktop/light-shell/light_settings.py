# SPDX-License-Identifier: Apache-2.0
"""Persistent, schema-versioned session settings for Light OS."""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Callable, Optional

SCHEMA_VERSION = 2
DEFAULTS = {"darkMode": True, "accentColor": "#e2b05c", "doNotDisturb": False}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def default_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "light-os" / "session.json"


def _valid(key: str, value) -> bool:
    if key == "accentColor":
        return isinstance(value, str) and bool(_HEX.match(value))
    return isinstance(value, bool)


class SessionSettings:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else default_path()
        self._values = dict(DEFAULTS)
        self._listeners: list[Callable[[str, object], None]] = []
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return  # missing or corrupt file: keep defaults
        if not isinstance(data, dict):
            return
        # Versions 0 and 1 lacked later keys; missing or invalid keys fall back to defaults.
        for key in DEFAULTS:
            if key in data and _valid(key, data[key]):
                self._values[key] = data[key].lower() if key == "accentColor" else data[key]

    def subscribe(self, listener: Callable[[str, object], None]) -> None:
        self._listeners.append(listener)

    def get(self, key: str):
        return self._values[key]

    @property
    def dark_mode(self) -> bool:
        return self._values["darkMode"]

    @property
    def accent_color(self) -> str:
        return self._values["accentColor"]

    @property
    def do_not_disturb(self) -> bool:
        return self._values["doNotDisturb"]

    def _write(self, values: dict) -> bool:
        payload = {"schemaVersion": SCHEMA_VERSION, **values}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".session-", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(payload, handle, indent=2)
                os.replace(tmp, self.path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except OSError:
            return False
        return True

    def _set(self, key: str, value) -> bool:
        if not _valid(key, value):
            return False
        if key == "accentColor":
            value = value.lower()
        if self._values[key] == value:
            return True
        if not self._write({**self._values, key: value}):
            return False  # state only changes after a successful write
        self._values[key] = value
        for listener in list(self._listeners):
            listener(key, value)
        return True

    def set_dark_mode(self, enabled: bool) -> bool:
        return self._set("darkMode", enabled)

    def set_accent_color(self, color: str) -> bool:
        return self._set("accentColor", color)

    def set_do_not_disturb(self, enabled: bool) -> bool:
        return self._set("doNotDisturb", enabled)
