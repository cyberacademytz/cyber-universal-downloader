# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""User-triggered engine update checks (read-only: nothing is installed automatically)."""

from __future__ import annotations

import json
import urllib.request

from cud.engines.base import Engine


def latest_pypi_version(package: str, timeout: float = 10.0) -> str | None:
    """Return the newest released version of ``package`` on PyPI, or ``None`` on failure."""
    url = f"https://pypi.org/pypi/{package}/json"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 (fixed https URL)
            return str(json.load(resp)["info"]["version"])
    except Exception:
        return None


def check_engine_updates(engines: dict) -> list[str]:
    """Human-readable status lines for each engine (blocking: run off the UI thread)."""
    lines: list[str] = []
    for engine in engines.values():
        assert isinstance(engine, Engine)
        if not engine.is_available():
            lines.append(f"{engine.name}: not installed. {engine.install_hint}")
            continue
        installed = engine.version() or "unknown version"
        line = f"{engine.name}: {installed}"
        package = {"yt-dlp": "yt-dlp", "gallery-dl": "gallery-dl"}.get(engine.name)
        if package:
            latest = latest_pypi_version(package)
            if latest is None:
                line += " (could not check for updates)"
            elif latest not in installed:
                line += f" → newer version {latest} is available; update it with your package manager or pipx"
            else:
                line += " (up to date)"
        lines.append(line)
    return lines
