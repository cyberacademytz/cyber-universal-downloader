# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""URL validation and routing to the right download engine."""

from __future__ import annotations

import re
import urllib.request
from collections.abc import Callable
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from cud.core.models import EngineId, Kind, Platform, Route, WebMode

_ALLOWED_SCHEMES = {"http", "https", "ftp", "ftps", "magnet"}

_PLATFORM_HOSTS: dict[Platform, tuple[str, ...]] = {
    Platform.YOUTUBE: ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    Platform.INSTAGRAM: ("instagram.com",),
    Platform.TIKTOK: ("tiktok.com",),
    Platform.X: ("x.com", "twitter.com"),
    Platform.FACEBOOK: ("facebook.com", "fb.watch", "fb.com"),
    Platform.REDDIT: ("reddit.com", "redd.it"),
    Platform.VIMEO: ("vimeo.com",),
    Platform.TWITCH: ("twitch.tv",),
    Platform.DAILYMOTION: ("dailymotion.com", "dai.ly"),
    Platform.SOUNDCLOUD: ("soundcloud.com",),
    Platform.BANDCAMP: ("bandcamp.com",),
    Platform.MIXCLOUD: ("mixcloud.com",),
    Platform.BILIBILI: ("bilibili.com", "b23.tv"),
    Platform.RUMBLE: ("rumble.com",),
    Platform.ODYSEE: ("odysee.com",),
    Platform.STREAMABLE: ("streamable.com",),
    Platform.TED: ("ted.com",),
    Platform.ARCHIVE: ("archive.org",),
    Platform.IMGUR: ("imgur.com",),
    Platform.FLICKR: ("flickr.com", "flic.kr"),
    Platform.DEVIANTART: ("deviantart.com",),
    Platform.PIXIV: ("pixiv.net",),
    Platform.ARTSTATION: ("artstation.com",),
    Platform.PINTEREST: ("pinterest.com", "pin.it"),
    Platform.TUMBLR: ("tumblr.com",),
}

_FILE_EXTENSIONS = {
    ".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".zst", ".iso", ".img",
    ".deb", ".rpm", ".appimage", ".flatpak", ".snap", ".exe", ".msi", ".dmg", ".apk",
    ".pdf", ".epub", ".mobi", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".csv",
    ".mp3", ".flac", ".wav", ".ogg", ".m4a", ".opus", ".mp4", ".mkv", ".webm", ".avi",
    ".mov", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".txt", ".json", ".xml",
    ".bin", ".patch", ".whl", ".jar",
}

_MEDIA_PLATFORMS = (
    Platform.YOUTUBE, Platform.INSTAGRAM, Platform.TIKTOK, Platform.X, Platform.FACEBOOK,
    Platform.REDDIT, Platform.VIMEO, Platform.TWITCH, Platform.DAILYMOTION, Platform.SOUNDCLOUD,
    Platform.BANDCAMP, Platform.MIXCLOUD, Platform.BILIBILI, Platform.RUMBLE, Platform.ODYSEE,
    Platform.STREAMABLE, Platform.TED, Platform.ARCHIVE, Platform.VIDEO,
)
_GALLERY_PLATFORMS = (
    Platform.IMGUR, Platform.FLICKR, Platform.DEVIANTART, Platform.PIXIV, Platform.ARTSTATION,
    Platform.PINTEREST, Platform.TUMBLR, Platform.GALLERY,
)
_PLATFORM_TO_ROUTE: dict[Platform, tuple[EngineId, Kind]] = {
    **{p: (EngineId.YTDLP, Kind.MEDIA) for p in _MEDIA_PLATFORMS},
    **{p: (EngineId.GALLERYDL, Kind.GALLERY) for p in _GALLERY_PLATFORMS},
    Platform.DIRECT: (EngineId.ARIA2, Kind.FILE),
    Platform.TORRENT: (EngineId.ARIA2, Kind.TORRENT),
}

ProbeFn = Callable[[str], "str | None"]


class InvalidUrlError(ValueError):
    """Raised when a URL is malformed or uses an unsupported scheme."""


def validate_url(raw: str) -> str:
    """Return a cleaned URL or raise :class:`InvalidUrlError` with a friendly message."""
    url = (raw or "").strip()
    if not url:
        raise InvalidUrlError("Please paste a link first.")
    if re.search(r"[\s\x00-\x1f\x7f]", url):
        raise InvalidUrlError("That link contains spaces or invalid characters.")
    if url.startswith("-"):
        raise InvalidUrlError("That does not look like a link.")
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        raise InvalidUrlError("Only http, https, ftp and magnet links are supported.")
    if scheme == "magnet":
        if "xt=urn:btih:" not in url.lower() and "xt=urn:btmh:" not in url.lower():
            raise InvalidUrlError("This magnet link is missing its torrent hash.")
        return url
    if not parts.hostname:
        raise InvalidUrlError("That link has no website address.")
    return url


def host_of(url: str) -> str:
    """Lower-cased hostname of ``url`` (empty for magnet links)."""
    return (urlsplit(url).hostname or "").lower()


def detect_platform(url: str) -> Platform:
    """Detect the platform purely from the URL (no network access)."""
    parts = urlsplit(url)
    if parts.scheme.lower() == "magnet":
        return Platform.TORRENT
    path = unquote(parts.path).lower()
    if path.endswith(".torrent"):
        return Platform.TORRENT
    host = host_of(url)
    for platform, domains in _PLATFORM_HOSTS.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            # archive.org hosts plain files too (/download/<item>/<file>.zip)
            if platform is Platform.ARCHIVE and PurePosixPath(path).suffix in _FILE_EXTENSIONS:
                return Platform.DIRECT
            return platform
    if PurePosixPath(path).suffix in _FILE_EXTENSIONS or parts.scheme.lower() in ("ftp", "ftps"):
        return Platform.DIRECT
    return Platform.AUTO


def probe_content_type(url: str, timeout: float = 8.0) -> str | None:
    """Send a HEAD request and return the Content-Type (lower-cased) or ``None``.

    Blocking network call: run it off the GTK main thread.
    """
    if urlsplit(url).scheme.lower() not in ("http", "https"):
        return None
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "cud/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:  # noqa: S310
            ctype = resp.headers.get("Content-Type", "")
    except Exception:
        return None
    return ctype.split(";")[0].strip().lower() or None


def probe_file_info(url: str, timeout: float = 8.0) -> tuple[int | None, str | None]:
    """Return ``(content_length, content_type)`` from a HEAD request (blocking)."""
    if urlsplit(url).scheme.lower() not in ("http", "https"):
        return None, None
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "cud/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:  # noqa: S310
            length = resp.headers.get("Content-Length")
            ctype = resp.headers.get("Content-Type", "").split(";")[0].strip().lower() or None
            return (int(length) if length and length.isdigit() else None), ctype
    except Exception:
        return None, None


def route(
    url: str,
    platform: Platform = Platform.AUTO,
    web_mode: str = WebMode.MIRROR.value,
    probe: ProbeFn | None = None,
) -> Route:
    """Select the engine for ``url``.

    ``platform`` is the user's explicit choice (``AUTO`` = detect). For unknown
    URLs, ``probe`` (a HEAD-request function) is used to detect direct files
    first; if that is inconclusive the result has ``needs_user_choice=True`` and
    the caller must ask the user whether this is a website, a media page or a file.
    """
    url = validate_url(url)
    chosen = platform
    reason = "selected by you"
    if chosen is Platform.AUTO:
        chosen = detect_platform(url)
        reason = "detected from the link"

    if chosen is Platform.WEBSITE:
        engine = EngineId.ARCHIVEBOX if web_mode == WebMode.ARCHIVE.value else EngineId.WEBSITE
        return Route(Platform.WEBSITE, engine, Kind.WEBSITE, reason)

    if chosen in _PLATFORM_TO_ROUTE:
        engine, kind = _PLATFORM_TO_ROUTE[chosen]
        return Route(chosen, engine, kind, reason)

    # Unknown URL: attempt direct-file detection first.
    ctype = probe(url) if probe else None
    if ctype and not ctype.startswith(("text/html", "application/xhtml")):
        return Route(Platform.DIRECT, EngineId.ARIA2, Kind.FILE, f"server reports {ctype}")
    return Route(Platform.WEBSITE, EngineId.WEBSITE, Kind.WEBSITE,
                 "could not identify this link automatically", needs_user_choice=True)
