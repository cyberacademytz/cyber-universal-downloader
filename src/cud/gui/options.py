# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Download Options panel: shows only the options relevant to the detected URL type."""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from cud.core.models import ConflictPolicy, DownloadOptions, Kind, WebMode, format_size
from cud.gui.util import set_a11y_label

_QUALITIES = [("Best available", "best"), ("2160p (4K)", "2160"), ("1440p", "1440"),
              ("1080p", "1080"), ("720p", "720"), ("480p", "480"), ("360p", "360")]
_CONTAINERS = ["mp4", "mkv", "webm"]
_CONFLICTS = [("Rename (add a number)", ConflictPolicy.RENAME.value),
              ("Overwrite", ConflictPolicy.OVERWRITE.value), ("Skip", ConflictPolicy.SKIP.value)]
_TECHNIQUES = [("Automatic (recommended)", "auto"), ("Classic mirror (HTTrack)", "httrack"),
               ("Built-in crawler", "builtin"), ("JavaScript rendering (browser)", "browser")]
_WEB_MODES = [("Offline mirror", WebMode.MIRROR.value), ("Single page", WebMode.SINGLE.value),
              ("Archive snapshot (ArchiveBox)", WebMode.ARCHIVE.value)]


def _section(title: str) -> tuple[Gtk.Box, Gtk.Box]:
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    heading = Gtk.Label(label=title.upper(), xalign=0)
    heading.add_css_class("section-title")
    outer.append(heading)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    body.add_css_class("card")
    outer.append(body)
    return outer, body


def _row(label: str, widget: Gtk.Widget) -> Gtk.Box:
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    text = Gtk.Label(label=label, xalign=0, hexpand=True)
    row.append(text)
    row.append(widget)
    set_a11y_label(widget, label)
    return row


def _dropdown(items: list[str]) -> Gtk.DropDown:
    return Gtk.DropDown.new_from_strings(items)


class OptionsPanel(Gtk.Box):
    """Options for the current download. Call :meth:`set_kind` when the route changes."""

    def __init__(self, on_change: Callable[[], None] | None = None) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self._on_change = on_change or (lambda: None)
        self._kind: Kind | None = None

        # --- media ---
        self.media, body = _section("Video & audio options")
        self.quality = _dropdown([q[0] for q in _QUALITIES])
        self.container = _dropdown([c.upper() for c in _CONTAINERS])
        self.audio_only = Gtk.CheckButton(label="Audio only (MP3)")
        self.subtitles = Gtk.CheckButton(label="Download subtitles")
        self.playlist = Gtk.CheckButton(label="Download the whole playlist if the link is one")
        self.template = Gtk.Entry(text=DownloadOptions().filename_template, width_chars=34)
        for row in (_row("Quality", self.quality), _row("Container / format", self.container),
                    self.audio_only, self.subtitles, self.playlist,
                    _row("Filename template", self.template)):
            body.append(row)
        self.audio_only.connect("toggled", lambda *_: self._sync_audio())

        # --- direct file ---
        self.file, body = _section("File options")
        self.filename = Gtk.Entry(placeholder_text="Keep the original name", width_chars=28)
        self.conflict = _dropdown([c[0] for c in _CONFLICTS])
        self.connections = Gtk.SpinButton.new_with_range(1, 16, 1)
        self.connections.set_value(4)
        for row in (_row("Filename", self.filename), _row("If the file already exists", self.conflict),
                    _row("Parallel connections", self.connections)):
            body.append(row)

        # --- torrent ---
        self.torrent, body = _section("Torrent options")
        self.sequential = Gtk.CheckButton(label="Prefer sequential download (best effort)")
        self.speed_limit = Gtk.SpinButton.new_with_range(0, 1_000_000, 50)
        body.append(self.sequential)
        body.append(_row("Download limit (KB/s, 0 = unlimited)", self.speed_limit))
        note = Gtk.Label(label="The save location is the folder selected above.", xalign=0)
        note.add_css_class("dim-label")
        body.append(note)

        # --- website ---
        self.website, body = _section("Website options")
        self.web_mode = _dropdown([m[0] for m in _WEB_MODES])
        self.technique = _dropdown([t[0] for t in _TECHNIQUES])
        self.technique.set_tooltip_text("Automatic tries the best method for the site and falls back to others. "
                                        "JavaScript rendering needs Chromium, Chrome, Brave or Edge.")
        self.max_depth = Gtk.SpinButton.new_with_range(1, 10, 1)
        self.max_depth.set_value(2)
        self.max_pages = Gtk.SpinButton.new_with_range(1, 5000, 10)
        self.max_pages.set_value(200)
        self.max_disk = Gtk.SpinButton.new_with_range(10, 100_000, 50)
        self.max_disk.set_value(500)
        self.follow_external = Gtk.CheckButton(label="Follow links to other websites")
        self.robots = Gtk.CheckButton(label="Respect robots.txt (always on)")
        self.robots.set_active(True)
        self.robots.set_sensitive(False)
        self.robots.set_tooltip_text("CUD always honours robots.txt and site restrictions.")
        for row in (_row("Mode", self.web_mode), _row("Technique", self.technique),
                    _row("Maximum depth", self.max_depth),
                    _row("Maximum pages", self.max_pages), _row("Maximum disk usage (MB)", self.max_disk),
                    self.follow_external, self.robots):
            body.append(row)
        self.web_mode.connect("notify::selected", lambda *_: self._on_change())

        self.estimate = Gtk.Label(label="", xalign=0)
        self.estimate.add_css_class("dim-label")
        for widget in (self.media, self.file, self.torrent, self.website, self.estimate):
            self.append(widget)
        self.set_kind(None)

    # ---- visibility --------------------------------------------------------
    def set_kind(self, kind: Kind | None) -> None:
        """Show the sections relevant to ``kind`` (``None`` hides everything)."""
        self._kind = kind
        self.media.set_visible(kind is Kind.MEDIA)
        self.file.set_visible(kind is Kind.FILE)
        self.torrent.set_visible(kind is Kind.TORRENT)
        self.website.set_visible(kind is Kind.WEBSITE)
        self.estimate.set_visible(kind is not None)
        self.set_estimate(None, pending=kind is not None)

    def set_estimate(self, size: int | None, pending: bool = False) -> None:
        """Display the estimated size (``None`` = unknown)."""
        if pending:
            self.estimate.set_text("Estimated disk usage: checking…")
        elif size:
            self.estimate.set_text(f"Estimated disk usage: about {format_size(size)}")
        elif self._kind is Kind.WEBSITE:
            self.estimate.set_text("Estimated disk usage: up to the maximum you set above")
        else:
            self.estimate.set_text("Estimated disk usage: unknown")

    def _sync_audio(self) -> None:
        audio = self.audio_only.get_active()
        self.quality.set_sensitive(not audio)
        self.container.set_sensitive(not audio)

    # ---- values --------------------------------------------------------------
    def apply_defaults(self, quality: str, audio_format: str = "mp3") -> None:
        """Apply default quality from the settings."""
        for i, (_label, value) in enumerate(_QUALITIES):
            if value == quality:
                self.quality.set_selected(i)

    def web_mode_value(self) -> str:
        """Currently selected website mode."""
        return _WEB_MODES[self.web_mode.get_selected()][1]

    def get_options(self) -> DownloadOptions:
        """Collect the panel's state into :class:`DownloadOptions`."""
        return DownloadOptions(
            quality=_QUALITIES[self.quality.get_selected()][1],
            container=_CONTAINERS[self.container.get_selected()],
            audio_only=self.audio_only.get_active(),
            subtitles=self.subtitles.get_active(),
            playlist=self.playlist.get_active(),
            filename_template=self.template.get_text().strip() or DownloadOptions().filename_template,
            filename=self.filename.get_text().strip(),
            conflict_policy=_CONFLICTS[self.conflict.get_selected()][1],
            connections=self.connections.get_value_as_int(),
            sequential=self.sequential.get_active(),
            speed_limit_kbps=self.speed_limit.get_value_as_int(),
            web_mode=self.web_mode_value(),
            web_technique=_TECHNIQUES[self.technique.get_selected()][1],
            max_depth=self.max_depth.get_value_as_int(),
            max_pages=self.max_pages.get_value_as_int(),
            max_disk_mb=self.max_disk.get_value_as_int(),
            follow_external=self.follow_external.get_active(),
            respect_robots=True,
        )
