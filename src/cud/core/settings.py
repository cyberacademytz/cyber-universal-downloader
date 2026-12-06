# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Application settings stored in SQLite, with validation.

Proxy passwords are never written to the database: they go to the system
keyring when the optional ``keyring`` package is available, otherwise they
live in memory for the current session only.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from cud.core.database import Database

try:  # optional dependency
    import keyring  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - depends on environment
    keyring = None

_KEYRING_SERVICE = "cyber-universal-downloader"

DEFAULTS: dict[str, Any] = {
    "download_dir": str(Path.home() / "Downloads"),
    "quality": "best",
    "audio_format": "mp3",
    "max_simultaneous": 3,
    "max_retries": 3,
    "speed_limit_kbps": 0,
    "proxy_url": "",
    "proxy_username": "",
    "theme": "dark",
    "check_engine_updates": False,
    "accepted_aup": False,
    "watch_clipboard": True,
    "recent_cleared_at": 0.0,
}

_QUALITIES = {"best", "2160", "1440", "1080", "720", "480", "360"}
_THEMES = {"system", "light", "dark"}


class SettingsError(ValueError):
    """Raised for invalid setting values."""


def _validate(key: str, value: Any) -> Any:
    if key not in DEFAULTS:
        raise SettingsError(f"Unknown setting: {key}")
    if key in ("max_simultaneous", "max_retries", "speed_limit_kbps"):
        try:
            value = int(value)
        except (TypeError, ValueError) as exc:
            raise SettingsError(f"{key} must be a whole number.") from exc
        bounds = {"max_simultaneous": (1, 10), "max_retries": (0, 10),
                  "speed_limit_kbps": (0, 10_000_000)}[key]
        if not bounds[0] <= value <= bounds[1]:
            raise SettingsError(f"{key} must be between {bounds[0]} and {bounds[1]}.")
    elif key == "quality" and value not in _QUALITIES:
        raise SettingsError(f"quality must be one of {sorted(_QUALITIES)}.")
    elif key == "theme" and value not in _THEMES:
        raise SettingsError("theme must be system, light or dark.")
    elif key == "proxy_url":
        value = str(value or "").strip()
        if value:
            parts = urlsplit(value)
            if parts.scheme not in ("http", "https", "socks5", "socks5h") or not parts.hostname:
                raise SettingsError("Proxy must look like http://host:port or socks5://host:port.")
            if parts.username or parts.password:
                raise SettingsError("Enter the proxy username and password in their own fields.")
    elif key in ("check_engine_updates", "accepted_aup", "watch_clipboard"):
        value = bool(value)
    elif key == "recent_cleared_at":
        value = float(value or 0)
    elif key in ("download_dir", "proxy_username", "audio_format"):
        value = str(value or "")
    return value


class Settings:
    """Typed, validated access to persisted settings."""

    def __init__(self, db: Database) -> None:
        self._db = db
        self._lock = threading.RLock()
        self._session_password = ""

    def get(self, key: str) -> Any:
        """Return the stored value or the default."""
        if key not in DEFAULTS:
            raise SettingsError(f"Unknown setting: {key}")
        return self._db.get_setting(key, DEFAULTS[key])

    def set(self, key: str, value: Any) -> None:
        """Validate and persist a value."""
        self._db.set_setting(key, _validate(key, value))

    def all(self) -> dict[str, Any]:
        """Return every setting with defaults filled in."""
        return {k: self.get(k) for k in DEFAULTS}

    # ---- proxy credentials ----------------------------------------------
    def set_proxy_password(self, password: str) -> bool:
        """Store the proxy password in the keyring; returns False if only kept in memory."""
        self._session_password = password
        user = self.get("proxy_username")
        if keyring is not None and user:
            try:
                keyring.set_password(_KEYRING_SERVICE, user, password)
                return True
            except Exception:  # pragma: no cover - backend specific
                return False
        return False

    def proxy_password(self) -> str:
        """Return the proxy password from the keyring or this session."""
        user = self.get("proxy_username")
        if keyring is not None and user:
            try:
                stored = keyring.get_password(_KEYRING_SERVICE, user)
                if stored:
                    return stored
            except Exception:  # pragma: no cover
                pass
        return self._session_password

    def proxy_url_with_auth(self) -> str:
        """Proxy URL including credentials, for use in subprocess *environments* only."""
        url = self.get("proxy_url")
        user = self.get("proxy_username")
        if not url or not user:
            return url
        parts = urlsplit(url)
        auth = quote(user, safe="")
        password = self.proxy_password()
        if password:
            auth += ":" + quote(password, safe="")
        return f"{parts.scheme}://{auth}@{parts.netloc}"
