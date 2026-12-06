# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Data models shared by the GUI, CLI, queue manager and engines."""

from __future__ import annotations

import enum
import json
import sqlite3
import time
from dataclasses import asdict, dataclass, field, fields


class Status(str, enum.Enum):
    """Lifecycle state of a download."""

    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"

    @property
    def is_active(self) -> bool:
        """True while the download is waiting for, or using, a worker."""
        return self in (Status.QUEUED, Status.RUNNING)

    @property
    def is_final(self) -> bool:
        """True when no further automatic progress will happen."""
        return self in (Status.COMPLETED, Status.FAILED, Status.CANCELED)


class Platform(str, enum.Enum):
    """Source platform / category selectable in the UI."""

    AUTO = "auto"
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    TIKTOK = "tiktok"
    X = "x"
    FACEBOOK = "facebook"
    REDDIT = "reddit"
    VIMEO = "vimeo"
    TWITCH = "twitch"
    DAILYMOTION = "dailymotion"
    SOUNDCLOUD = "soundcloud"
    BANDCAMP = "bandcamp"
    MIXCLOUD = "mixcloud"
    BILIBILI = "bilibili"
    RUMBLE = "rumble"
    ODYSEE = "odysee"
    STREAMABLE = "streamable"
    TED = "ted"
    ARCHIVE = "archive"
    IMGUR = "imgur"
    FLICKR = "flickr"
    DEVIANTART = "deviantart"
    PIXIV = "pixiv"
    ARTSTATION = "artstation"
    PINTEREST = "pinterest"
    TUMBLR = "tumblr"
    VIDEO = "video"  # any other yt-dlp supported site
    DIRECT = "direct"
    TORRENT = "torrent"
    WEBSITE = "website"
    GALLERY = "gallery"

    @property
    def label(self) -> str:
        """Human readable name."""
        return _PLATFORM_LABELS[self]


_PLATFORM_LABELS = {
    Platform.AUTO: "Auto-detect",
    Platform.YOUTUBE: "YouTube",
    Platform.INSTAGRAM: "Instagram",
    Platform.TIKTOK: "TikTok",
    Platform.X: "X",
    Platform.FACEBOOK: "Facebook",
    Platform.REDDIT: "Reddit",
    Platform.VIMEO: "Vimeo",
    Platform.TWITCH: "Twitch",
    Platform.DAILYMOTION: "Dailymotion",
    Platform.SOUNDCLOUD: "SoundCloud",
    Platform.BANDCAMP: "Bandcamp",
    Platform.MIXCLOUD: "Mixcloud",
    Platform.BILIBILI: "Bilibili",
    Platform.RUMBLE: "Rumble",
    Platform.ODYSEE: "Odysee",
    Platform.STREAMABLE: "Streamable",
    Platform.TED: "TED",
    Platform.ARCHIVE: "Internet Archive",
    Platform.IMGUR: "Imgur",
    Platform.FLICKR: "Flickr",
    Platform.DEVIANTART: "DeviantArt",
    Platform.PIXIV: "Pixiv",
    Platform.ARTSTATION: "ArtStation",
    Platform.PINTEREST: "Pinterest",
    Platform.TUMBLR: "Tumblr",
    Platform.VIDEO: "Other video site",
    Platform.DIRECT: "Direct file",
    Platform.TORRENT: "Torrent",
    Platform.WEBSITE: "Website",
    Platform.GALLERY: "Image gallery",
}

#: Platforms offered in the home-screen selector, in display order.
SELECTABLE_PLATFORMS: tuple[Platform, ...] = (
    Platform.AUTO, Platform.YOUTUBE, Platform.INSTAGRAM, Platform.TIKTOK, Platform.X,
    Platform.FACEBOOK, Platform.REDDIT, Platform.VIMEO, Platform.TWITCH, Platform.DAILYMOTION,
    Platform.SOUNDCLOUD, Platform.BANDCAMP, Platform.MIXCLOUD, Platform.BILIBILI, Platform.RUMBLE,
    Platform.ODYSEE, Platform.STREAMABLE, Platform.TED, Platform.ARCHIVE, Platform.IMGUR,
    Platform.FLICKR, Platform.DEVIANTART, Platform.PIXIV, Platform.ARTSTATION, Platform.PINTEREST,
    Platform.TUMBLR, Platform.DIRECT, Platform.TORRENT, Platform.WEBSITE,
)


class EngineId(str, enum.Enum):
    """Identifier of a download engine adapter."""

    YTDLP = "yt-dlp"
    ARIA2 = "aria2"
    WEBSITE = "website"      # adaptive website engine (HTTrack + built-in crawler + browser rendering)
    HTTRACK = "httrack"
    ARCHIVEBOX = "archivebox"
    GALLERYDL = "gallery-dl"


class Kind(str, enum.Enum):
    """Broad content type of a download (used for options and filtering)."""

    MEDIA = "media"
    FILE = "file"
    TORRENT = "torrent"
    WEBSITE = "website"
    GALLERY = "gallery"


class ConflictPolicy(str, enum.Enum):
    """What to do when the destination file already exists."""

    RENAME = "rename"
    OVERWRITE = "overwrite"
    SKIP = "skip"


class WebMode(str, enum.Enum):
    """Website download mode."""

    SINGLE = "single"
    MIRROR = "mirror"
    ARCHIVE = "archive"


@dataclass
class DownloadOptions:
    """Per-download options. Unknown keys are ignored when loading from JSON."""

    # media
    quality: str = "best"            # best | 2160 | 1440 | 1080 | 720 | 480 | 360
    container: str = "mp4"           # mp4 | mkv | webm
    audio_only: bool = False
    audio_format: str = "mp3"
    subtitles: bool = False
    playlist: bool = False
    filename_template: str = "%(title).200B.%(ext)s"   # clean names: no [video id]
    # direct files / torrents
    filename: str = ""
    conflict_policy: str = ConflictPolicy.RENAME.value
    connections: int = 4
    sequential: bool = False
    speed_limit_kbps: int = 0
    # websites
    web_mode: str = WebMode.MIRROR.value
    web_technique: str = "auto"       # auto | httrack | builtin | browser
    max_depth: int = 2
    max_pages: int = 200
    max_disk_mb: int = 500
    follow_external: bool = False
    respect_robots: bool = True      # always enforced by the engines

    def to_json(self) -> str:
        """Serialize to a JSON string."""
        return json.dumps(asdict(self), sort_keys=True)

    @classmethod
    def from_json(cls, raw: str | None) -> "DownloadOptions":
        """Load from JSON, tolerating missing or unknown keys."""
        if not raw:
            return cls()
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})


@dataclass
class DownloadRecord:
    """A row of the ``downloads`` table."""

    url: str
    dest_dir: str
    platform: Platform = Platform.AUTO
    engine: EngineId = EngineId.ARIA2
    kind: Kind = Kind.FILE
    status: Status = Status.QUEUED
    options: DownloadOptions = field(default_factory=DownloadOptions)
    id: int = 0
    title: str = ""
    output_path: str = ""
    tmp_dir: str = ""
    progress: float = 0.0
    downloaded_bytes: int = 0
    total_bytes: int = 0
    speed: float = 0.0
    eta: int | None = None
    retries: int = 0
    error: str = ""
    activity: str = ""
    owner_pid: int | None = None
    pending_command: str | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    @property
    def display_name(self) -> str:
        """Best human-readable name: title, output file name, or URL."""
        if self.title:
            return self.title
        if self.output_path:
            return self.output_path.rsplit("/", 1)[-1]
        return self.url

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "DownloadRecord":
        """Build a record from a database row."""
        return cls(
            id=row["id"], url=row["url"], dest_dir=row["dest_dir"],
            platform=Platform(row["platform"]), engine=EngineId(row["engine"]),
            kind=Kind(row["kind"]), status=Status(row["status"]),
            options=DownloadOptions.from_json(row["options_json"]),
            title=row["title"] or "", output_path=row["output_path"] or "",
            tmp_dir=row["tmp_dir"] or "", progress=row["progress"] or 0.0,
            downloaded_bytes=row["downloaded_bytes"] or 0,
            total_bytes=row["total_bytes"] or 0, speed=row["speed"] or 0.0,
            eta=row["eta"], retries=row["retries"] or 0, error=row["error"] or "", activity=row["activity"] or "",
            owner_pid=row["owner_pid"], pending_command=row["pending_command"],
            created_at=row["created_at"], updated_at=row["updated_at"],
            finished_at=row["finished_at"],
        )


@dataclass
class Route:
    """Result of URL routing: which engine handles the URL and how."""

    platform: Platform
    engine: EngineId
    kind: Kind
    reason: str = ""
    needs_user_choice: bool = False


def format_size(num: float | int | None) -> str:
    """Format a byte count as a short human-readable string."""
    if not num or num < 0:
        return "—"
    value = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return "—"


def format_eta(seconds: int | None) -> str:
    """Format an ETA in seconds as ``H:MM:SS`` / ``M:SS`` (or an em dash)."""
    if seconds is None or seconds < 0:
        return "—"
    hours, rem = divmod(int(seconds), 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"
