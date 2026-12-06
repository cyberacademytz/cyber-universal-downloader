# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Helpers that keep credentials out of logs, error messages and the UI."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_SENSITIVE_KEYS = (
    "token", "key", "password", "passwd", "pass", "secret", "sig",
    "signature", "auth", "session", "cookie", "credential",
)
_URL_USERINFO = re.compile(r"(?P<scheme>[a-zA-Z][a-zA-Z0-9+.-]*://)[^/\s:@]+(?::[^/\s@]*)?@")
_KV_SECRET = re.compile(
    r"(?i)\b(?P<k>[\w-]*(?:token|password|passwd|secret|api[_-]?key|signature|cookie)[\w-]*)"
    r"(?P<sep>\s*[=:]\s*)(?P<v>[^\s&;,\"']+)"
)
_AUTH_HEADER = re.compile(r"(?i)(authorization\s*:\s*)(?:bearer|basic)?\s*\S+")


def _is_sensitive(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in _SENSITIVE_KEYS)


def redact_url(url: str) -> str:
    """Remove ``user:pass@`` and mask sensitive query parameters in ``url``."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<invalid url>"
    netloc = parts.netloc.rsplit("@", 1)[-1]
    query = urlencode(
        [(k, "REDACTED" if _is_sensitive(k) else v) for k, v in parse_qsl(parts.query, keep_blank_values=True)]
    )
    return urlunsplit((parts.scheme, netloc, parts.path, query, parts.fragment))


def redact_text(text: str) -> str:
    """Mask credentials embedded in free-form text (URLs, key=value, auth headers)."""
    text = _URL_USERINFO.sub(r"\g<scheme>REDACTED@", text)
    text = _AUTH_HEADER.sub(r"\1REDACTED", text)
    return _KV_SECRET.sub(lambda m: f"{m.group('k')}{m.group('sep')}REDACTED", text)


def redact_args(args: Iterable[str]) -> list[str]:
    """Return a copy of a command line that is safe to log."""
    return [redact_text(a) for a in args]


class RedactingFilter(logging.Filter):
    """Logging filter that scrubs credentials from every record."""

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: D401
        record.msg = redact_text(record.getMessage())
        record.args = ()
        return True
