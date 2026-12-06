# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Library / History screen: search and filter finished downloads."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from cud.core.models import DownloadRecord, Kind, Platform, Status, format_size
from cud.gui.util import (
    choice_dialog, clear_listbox, confirm_dialog, copy_text, empty_state, icon_button, kind_badge, message_dialog,
    page_header, set_a11y_label, status_pill,
)

if TYPE_CHECKING:
    from cud.gui.app import MainWindow

_STATUS_FILTERS: list[tuple[str, list[Status] | None]] = [
    ("Completed", [Status.COMPLETED]), ("Failed", [Status.FAILED]),
    ("Canceled", [Status.CANCELED]), ("All", None),
]
_DATE_FILTERS = [("Any time", None), ("Today", 1), ("Last 7 days", 7), ("Last 30 days", 30)]
_PLATFORMS = [None, *[p for p in Platform if p is not Platform.AUTO]]
_KINDS = [None, *Kind]


def _dropdown(labels: list[str]) -> Gtk.DropDown:
    return Gtk.DropDown.new_from_strings(labels)


class LibraryPage(Gtk.Box):
    """Searchable history backed by the SQLite ``downloads`` table."""

    def __init__(self, window: "MainWindow") -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.win = window
        self._source: int | None = None
        for side in ("top", "bottom"):
            getattr(self, f"set_margin_{side}")(24)
        for side in ("start", "end"):
            getattr(self, f"set_margin_{side}")(28)
        self.append(page_header("Library", "Search everything you have downloaded."))

        self.search = Gtk.SearchEntry(placeholder_text="Search downloads…", hexpand=True)
        self.search.add_css_class("dest-bar")
        self.search.connect("search-changed", self._schedule)
        search_row = Gtk.Box(spacing=10)
        search_row.append(self.search)
        clear = Gtk.Button(label="Clear history…")
        clear.add_css_class("soft")
        clear.set_tooltip_text("Delete history records (downloaded files are kept)")
        set_a11y_label(clear, "Clear history")
        clear.connect("clicked", self._clear_history)
        search_row.append(clear)
        self.append(search_row)

        filters = Gtk.Box(spacing=10)
        self.platform = _dropdown(["All platforms"] + [p.label for p in _PLATFORMS[1:]])
        self.kind = _dropdown(["All types"] + [k.value.capitalize() for k in _KINDS[1:]])
        self.status = _dropdown([s[0] for s in _STATUS_FILTERS])
        self.date = _dropdown([d[0] for d in _DATE_FILTERS])
        self.folder = Gtk.Entry(placeholder_text="Folder contains…", hexpand=True)
        for widget in (self.platform, self.kind, self.status, self.date):
            widget.connect("notify::selected", self._schedule)
            filters.append(widget)
        self.folder.connect("changed", self._schedule)
        filters.append(self.folder)
        self.append(filters)

        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.listbox.set_placeholder(empty_state(
            "folder-documents-symbolic", "No downloads match", "Try a different search or filter."))
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_child(self.listbox)
        self.append(scroller)
        self.refresh()

    def _clear_history(self, _button: Gtk.Button) -> None:
        def do(statuses: tuple[Status, ...]) -> None:
            count = self.win.manager.clear_finished(statuses)
            self.win.settings.set("recent_cleared_at", time.time())
            self.win.home.refresh_recent()
            self.win.toast(f"Removed {count} record(s)")

        choice_dialog(self.win, "Clear history", "Only the records are deleted; downloaded files stay on disk.",
                      [("Completed downloads", (Status.COMPLETED,)),
                       ("Failed and canceled", (Status.FAILED, Status.CANCELED)),
                       ("Everything finished", (Status.COMPLETED, Status.FAILED, Status.CANCELED))], do)

    def _schedule(self, *_args) -> None:
        if self._source:
            GLib.source_remove(self._source)
        self._source = GLib.timeout_add(250, self._run)

    def _run(self) -> bool:
        self._source = None
        self.refresh()
        return GLib.SOURCE_REMOVE

    def on_event(self, event: str, rec: DownloadRecord) -> None:
        """Refresh after status changes (not on every progress tick)."""
        if event in ("status", "removed", "added"):
            self._schedule()

    def refresh(self) -> None:
        """Query the database with the current filters and rebuild the list."""
        platform = _PLATFORMS[self.platform.get_selected()]
        kind = _KINDS[self.kind.get_selected()]
        statuses = _STATUS_FILTERS[self.status.get_selected()][1]
        days = _DATE_FILTERS[self.date.get_selected()][1]
        since = time.time() - days * 86400 if days else None
        records = self.win.db.list_downloads(
            statuses, search=self.search.get_text().strip(),
            platform=platform.value if platform else "", kind=kind.value if kind else "",
            folder=self.folder.get_text().strip(), since=since, newest_first=True, limit=500)
        clear_listbox(self.listbox)
        for rec in records:
            self.listbox.append(self._row(rec))

    def _row(self, rec: DownloadRecord) -> Gtk.Widget:
        row = Gtk.Box(spacing=12)
        row.add_css_class("dl-card")
        row.append(kind_badge(rec.kind.value))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        name = Gtk.Label(label=rec.display_name, xalign=0, ellipsize=3)
        name.add_css_class("row-title")
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(rec.finished_at or rec.created_at))
        meta = Gtk.Label(xalign=0, ellipsize=3, label=(
            f"{rec.platform.label} · {rec.kind.value} · {rec.status.value} · "
            f"{format_size(rec.total_bytes)} · {when}"))
        meta.add_css_class("dim-label")
        path = Gtk.Label(label=rec.output_path or rec.dest_dir, xalign=0, ellipsize=3)
        path.add_css_class("dim-label")
        for label in (name, meta, path):
            text.append(label)
        row.append(text)
        path_str = rec.output_path or rec.dest_dir
        buttons = [
            ("document-open-symbolic", "Open file", lambda _b: self._open_file(path_str)),
            ("folder-open-symbolic", "Open containing folder", lambda _b: self.win.open_folder(rec.output_path, rec.dest_dir)),
            ("edit-copy-symbolic", "Copy path", lambda _b: copy_text(self, path_str)),
            ("view-refresh-symbolic", "Re-download", lambda _b: self._redownload(rec)),
            ("user-trash-symbolic", "Delete record", lambda _b: self._delete(rec)),
        ]
        for icon, tip, cb in buttons:
            button = icon_button(icon, tip, cb)
            button.add_css_class("round-icon")
            if icon == "document-open-symbolic":
                button.set_sensitive(bool(rec.output_path) and Path(rec.output_path).exists())
            row.append(button)
        return row

    def _open_file(self, path: str) -> None:
        if Path(path).exists():
            self.win.open_file(path)
        else:
            message_dialog(self.win, "File not found", "The file was moved or deleted.")

    def _redownload(self, rec: DownloadRecord) -> None:
        self.win.manager.redownload(rec.id)
        self.win.toast("Added to the queue again")

    def _delete(self, rec: DownloadRecord) -> None:
        confirm_dialog(self.win, "Delete this record?",
                       "Only the history entry is removed. The downloaded file stays on disk.",
                       lambda: self.win.manager.remove(rec.id), yes_label="Delete record")
