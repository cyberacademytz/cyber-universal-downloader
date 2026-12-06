# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Download Queue screen: Active / Paused / Completed / Failed / Canceled tabs."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from cud.core.models import DownloadRecord, Status, format_eta, format_size
from cud.gui.util import (
    confirm_dialog, empty_state, icon_button, kind_badge, page_header,
    set_a11y_label, status_pill,
)

if TYPE_CHECKING:
    from cud.gui.app import MainWindow

_TABS: list[tuple[str, tuple[Status, ...], str, str]] = [
    ("Active", (Status.QUEUED, Status.RUNNING), "folder-download-symbolic", "Nothing is downloading"),
    ("Paused", (Status.PAUSED,), "media-playback-pause-symbolic", "No paused downloads"),
    ("Completed", (Status.COMPLETED,), "emblem-ok-symbolic", "No finished downloads yet"),
    ("Failed", (Status.FAILED,), "dialog-warning-symbolic", "No failed downloads"),
    ("Canceled", (Status.CANCELED,), "process-stop-symbolic", "No canceled downloads"),
]


def _bucket(status: Status) -> int:
    for index, tab in enumerate(_TABS):
        if status in tab[1]:
            return index
    return 0


class DownloadRow(Gtk.Box):
    """One queue entry: badge, name, status pill, progress, statistics and actions."""

    def __init__(self, window: "MainWindow", rec: DownloadRecord) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.win = window
        self.rec = rec
        self.add_css_class("dl-card")

        top = Gtk.Box(spacing=14)
        top.append(kind_badge(rec.kind.value))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER, spacing=2)
        title_row = Gtk.Box(spacing=10)
        self.name = Gtk.Label(xalign=0, ellipsize=3)
        self.name.add_css_class("row-title")
        self.pill = Gtk.Label(valign=Gtk.Align.CENTER)
        title_row.append(self.name)
        title_row.append(self.pill)
        self.meta = Gtk.Label(xalign=0, ellipsize=3)
        self.meta.add_css_class("dim-label")
        text.append(title_row)
        text.append(self.meta)
        top.append(text)

        self.btn_pause = icon_button("media-playback-pause-symbolic", "Pause", lambda _b: self.win.manager.pause(self.rec.id))
        self.btn_resume = icon_button("media-playback-start-symbolic", "Resume", lambda _b: self.win.manager.resume(self.rec.id))
        self.btn_cancel = icon_button("process-stop-symbolic", "Cancel", lambda _b: self.win.manager.cancel(self.rec.id))
        self.btn_retry = icon_button("view-refresh-symbolic", "Retry", lambda _b: self.win.manager.retry(self.rec.id))
        self.btn_folder = icon_button("folder-open-symbolic", "Open folder",
                                      lambda _b: self.win.open_folder(self.rec.output_path, self.rec.dest_dir))
        self.btn_remove = icon_button("user-trash-symbolic", "Remove from list", self._confirm_remove)
        for button in (self.btn_pause, self.btn_resume, self.btn_cancel, self.btn_retry,
                       self.btn_folder, self.btn_remove):
            button.add_css_class("round-icon")
            top.append(button)
        self.append(top)

        self.bar = Gtk.ProgressBar()
        self.append(self.bar)
        self.stats = Gtk.Label(xalign=0)
        self.stats.add_css_class("dim-label")
        self.append(self.stats)
        self.error = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.error.add_css_class("error-text")
        self.append(self.error)
        self.update(rec)

    def _confirm_remove(self, _button: Gtk.Button) -> None:
        confirm_dialog(self.win, "Remove this download from the list?",
                       "Downloaded files stay on disk.",
                       lambda: self.win.manager.remove(self.rec.id), yes_label="Remove")

    def update(self, rec: DownloadRecord) -> None:
        """Refresh every widget from ``rec``."""
        self.rec = rec
        self.name.set_text(rec.display_name)
        status_pill(self.pill, rec.status.value)
        self.meta.set_text(f"{rec.platform.label}  ·  {rec.dest_dir}")
        running = rec.status is Status.RUNNING
        if running and rec.total_bytes == 0:
            self.bar.pulse()
        else:
            self.bar.set_fraction(1.0 if rec.status is Status.COMPLETED else rec.progress)
        self.bar.set_visible(rec.status is not Status.CANCELED)
        set_a11y_label(self.bar, f"Progress for {rec.display_name}", f"{rec.progress * 100:.0f} percent")
        size = (f"{format_size(rec.downloaded_bytes)} of {format_size(rec.total_bytes)}" if rec.total_bytes
                else f"{format_size(rec.downloaded_bytes)} downloaded")
        parts = [f"{rec.progress * 100:.0f}%", size]
        if rec.activity:
            parts.append(rec.activity)
        if running:
            parts += [f"{format_size(rec.speed)}/s", f"ETA {format_eta(rec.eta)}"]
        if rec.retries:
            parts.append(f"retries: {rec.retries}")
        self.stats.set_text("  ·  ".join(parts))
        self.error.set_text(rec.error)
        self.error.set_visible(bool(rec.error))
        self.btn_pause.set_visible(rec.status in (Status.QUEUED, Status.RUNNING))
        self.btn_resume.set_visible(rec.status is Status.PAUSED)
        self.btn_cancel.set_visible(rec.status in (Status.QUEUED, Status.RUNNING, Status.PAUSED))
        self.btn_retry.set_visible(rec.status in (Status.FAILED, Status.CANCELED))
        self.btn_folder.set_visible(rec.status is Status.COMPLETED)


class QueuePage(Gtk.Box):
    """Segmented-tab queue view; state lives in SQLite so it survives restarts."""

    def __init__(self, window: "MainWindow") -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.win = window
        self._rows: dict[int, tuple[DownloadRow, int]] = {}
        self._refresh_source: int | None = None
        for side in ("top", "bottom"):
            getattr(self, f"set_margin_{side}")(26)
        for side in ("start", "end"):
            getattr(self, f"set_margin_{side}")(34)
        self.append(page_header("Queue", "Everything that is downloading, waiting or finished."))

        self.tab_buttons: list[Gtk.ToggleButton] = []
        segmented = Gtk.Box(halign=Gtk.Align.START)
        segmented.add_css_class("linked")
        segmented.add_css_class("segmented")
        self.stack = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self._lists: list[Gtk.ListBox] = []
        for index, (name, _statuses, icon, empty_text) in enumerate(_TABS):
            button = Gtk.ToggleButton(label=name)
            if self.tab_buttons:
                button.set_group(self.tab_buttons[0])
            button.set_active(index == 0)
            button.connect("toggled", lambda b, n=str(index): b.get_active() and self.stack.set_visible_child_name(n))
            self.tab_buttons.append(button)
            segmented.append(button)

            listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
            listbox.set_placeholder(empty_state(icon, empty_text))
            scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
            scroller.set_child(listbox)
            self.stack.add_named(scroller, str(index))
            self._lists.append(listbox)
        bar = Gtk.Box(spacing=12)
        bar.append(segmented)
        bar.append(Gtk.Box(hexpand=True))
        clear = Gtk.Button(label="Clear finished")
        clear.add_css_class("soft")
        clear.set_tooltip_text("Remove completed, failed and canceled entries from this list")
        set_a11y_label(clear, "Clear finished downloads")
        clear.connect("clicked", self._clear_finished)
        bar.append(clear)
        self.append(bar)
        self.append(self.stack)
        self.refresh()

    def _remove_row(self, row: DownloadRow, bucket: int) -> None:
        holder = row.get_parent()
        if holder is not None:
            holder.set_child(None)
            self._lists[bucket].remove(holder)

    def _clear_finished(self, _button: Gtk.Button) -> None:
        confirm_dialog(self.win, "Clear all finished entries?",
                       "Completed, failed and canceled entries are removed from the list. Downloaded files stay on disk.",
                       lambda: self.win.toast(f"Cleared {self.win.manager.clear_finished()} entries"),
                       yes_label="Clear")

    # ---- events -------------------------------------------------------------
    def on_event(self, event: str, rec: DownloadRecord) -> None:
        """Handle a manager event on the GTK main loop."""
        known = self._rows.get(rec.id)
        if event == "progress" and known and _bucket(rec.status) == known[1]:
            known[0].update(rec)
            return
        if self._refresh_source is None:
            self._refresh_source = GLib.timeout_add(150, self._refresh_cb)

    def _refresh_cb(self) -> bool:
        self._refresh_source = None
        self.refresh()
        return GLib.SOURCE_REMOVE

    def refresh(self) -> None:
        """Reconcile the visible rows with the database."""
        records = self.win.db.list_downloads()
        seen: set[int] = set()
        counts = [0] * len(_TABS)
        for rec in records:
            seen.add(rec.id)
            bucket = _bucket(rec.status)
            counts[bucket] += 1
            known = self._rows.get(rec.id)
            if known is None:
                row = DownloadRow(self.win, rec)
                if bucket == 0:
                    self._lists[bucket].append(row)
                else:
                    self._lists[bucket].prepend(row)
                self._rows[rec.id] = (row, bucket)
            elif known[1] != bucket:
                # Never move a widget between lists (GTK keeps stale parents): drop it and build a new row.
                self._remove_row(known[0], known[1])
                row = DownloadRow(self.win, rec)
                self._lists[bucket].prepend(row)
                self._rows[rec.id] = (row, bucket)
            else:
                known[0].update(rec)
        for download_id in list(self._rows):
            if download_id not in seen:
                row, bucket = self._rows.pop(download_id)
                self._remove_row(row, bucket)
        for index, tab in enumerate(_TABS):
            self.tab_buttons[index].set_label(f"{tab[0]}  {counts[index]}" if counts[index] else tab[0])
