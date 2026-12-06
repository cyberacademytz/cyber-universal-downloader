# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Download engine adapters (yt-dlp, aria2, HTTrack, ArchiveBox, gallery-dl)."""

from __future__ import annotations

from cud.core.models import EngineId
from cud.engines.archivebox_engine import ArchiveBoxEngine
from cud.engines.aria2_engine import Aria2Engine
from cud.engines.base import Engine
from cud.engines.gallerydl_engine import GalleryDlEngine
from cud.engines.httrack_engine import HttrackEngine
from cud.engines.website_engine import WebsiteEngine
from cud.engines.ytdlp_engine import YtDlpEngine


def default_engines() -> dict[EngineId, Engine]:
    """Return one instance of every built-in engine adapter, keyed by id."""
    httrack = HttrackEngine()
    engines: list[Engine] = [
        YtDlpEngine(),
        Aria2Engine(),
        WebsiteEngine(httrack),
        httrack,
        ArchiveBoxEngine(),
        GalleryDlEngine(),
    ]
    return {engine.id: engine for engine in engines}


__all__ = ["default_engines", "Engine"]
