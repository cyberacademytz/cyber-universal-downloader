# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Home / New Download screen."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from cud.core.models import (
    SELECTABLE_PLATFORMS, DownloadRecord, Kind, Platform, Route, Status, format_size,
)
from cud.core.paths import PathError, validate_dest_dir
from cud.core.queue_manager import NeedsChoiceError
from cud.core.router import InvalidUrlError, probe_content_type, validate_url
from cud.gui.options import OptionsPanel
from cud.gui.util import (
    choice_dialog, choose_folder, empty_state, logo_picture, message_dialog,
    clear_listbox, platform_icon, run_in_thread, set_a11y_label,
)
from cud.gui.queue import DownloadRow

if TYPE_CHECKING:
    from cud.gui.app import MainWindow


class HomePage(Gtk.ScrolledWindow):
    """Paste a link, pick options and start a download."""

    def __init__(self, window: "MainWindow") -> None:
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.win = window
        self._route: Route | None = None
        self._route_key: tuple[str, str, str] | None = None
        self._debounce: int | None = None
        self._clip_url = ""

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        for side in ("top", "bottom"):
            getattr(root, f"set_margin_{side}")(26)
        for side in ("start", "end"):
            getattr(root, f"set_margin_{side}")(34)
        self.set_child(root)

        # hero banner with the logo
        hero = Gtk.Overlay()
        hero.add_css_class("hero")
        hero.set_overflow(Gtk.Overflow.HIDDEN)
        hero.set_child(logo_picture("banner.png", 150))
        scrim = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.FILL,
                        valign=Gtk.Align.FILL)
        scrim.add_css_class("hero-scrim")
        self.hero_title = Gtk.Label(label="", xalign=0, valign=Gtk.Align.CENTER, vexpand=True, width_chars=19)
        self.hero_title.add_css_class("hero-title")
        scrim.append(self.hero_title)
        hero.add_overlay(scrim)
        root.append(hero)

        # clipboard banner
        self.clip_revealer = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        clip_box = Gtk.Box(spacing=12)
        clip_box.add_css_class("banner")
        clip_box.append(Gtk.Image.new_from_icon_name("edit-paste-symbolic"))
        self.clip_label = Gtk.Label(xalign=0, hexpand=True, ellipsize=3)
        use = Gtk.Button(label="Use this link")
        use.add_css_class("suggested-action")
        use.connect("clicked", self._use_clipboard_url)
        dismiss = Gtk.Button(label="Dismiss")
        dismiss.add_css_class("soft")
        dismiss.connect("clicked", lambda _b: self.clip_revealer.set_reveal_child(False))
        for w in (self.clip_label, use, dismiss):
            clip_box.append(w)
        self.clip_revealer.set_child(clip_box)
        root.append(self.clip_revealer)

        # pill-shaped link bar
        bar = Gtk.Box(spacing=10)
        bar.add_css_class("url-bar")
        bar.append(Gtk.Image.new_from_icon_name("insert-link-symbolic"))
        self.url_entry = Gtk.Entry(placeholder_text="Paste link here", hexpand=True)
        self.url_entry.set_input_purpose(Gtk.InputPurpose.URL)
        set_a11y_label(self.url_entry, "Link to download", "Paste the link you want to download")
        self.url_entry.connect("changed", self._schedule_detect)
        self.url_entry.connect("activate", lambda _e: self._on_download())
        paste = Gtk.Button.new_from_icon_name("edit-paste-symbolic")
        paste.add_css_class("round-icon")
        paste.add_css_class("flat")
        paste.set_tooltip_text("Paste from clipboard")
        set_a11y_label(paste, "Paste from clipboard")
        paste.connect("clicked", self._paste_now)
        bar.append(self.url_entry)
        bar.append(paste)
        root.append(bar)

        self.detect_label = Gtk.Label(xalign=0, halign=Gtk.Align.START)
        self.detect_label.add_css_class("status-chip")
        self.detect_label.set_visible(False)
        root.append(self.detect_label)

        # platform picker: logos only (name in tooltip and in the caption)
        chips_head = Gtk.Box(spacing=10)
        chips_title = Gtk.Label(label="SOURCE", xalign=0)
        chips_title.add_css_class("section-title")
        self.chip_caption = Gtk.Label(label=Platform.AUTO.label, xalign=0)
        self.chip_caption.add_css_class("chip-caption")
        chips_head.append(chips_title)
        chips_head.append(self.chip_caption)
        root.append(chips_head)
        self.chips = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=40,
                                 column_spacing=4, row_spacing=4, homogeneous=True)
        self._platform_index = 0
        self._chip_buttons: list[Gtk.ToggleButton] = []
        for index, plat in enumerate(SELECTABLE_PLATFORMS):
            chip = Gtk.ToggleButton()
            chip.add_css_class("chip")
            chip.set_child(platform_icon(plat.value, 34))
            chip.set_tooltip_text(plat.label)
            if self._chip_buttons:
                chip.set_group(self._chip_buttons[0])
            chip.set_active(index == 0)
            set_a11y_label(chip, f"Source: {plat.label}")
            chip.connect("toggled", self._on_chip, index)
            self._chip_buttons.append(chip)
            self.chips.append(chip)
        root.append(self.chips)

        # destination
        dest_title = Gtk.Label(label="SAVE TO", xalign=0)
        dest_title.add_css_class("section-title")
        root.append(dest_title)
        dest = Gtk.Box(spacing=8)
        dest.add_css_class("dest-bar")
        dest.append(Gtk.Image.new_from_icon_name("folder-symbolic"))
        self.dest_entry = Gtk.Entry(text=str(self.win.settings.get("download_dir")), hexpand=True)
        set_a11y_label(self.dest_entry, "Destination folder")
        browse = Gtk.Button(label="Browse…")
        browse.add_css_class("soft")
        set_a11y_label(browse, "Choose destination folder")
        browse.connect("clicked", self._browse)
        dest.append(self.dest_entry)
        dest.append(browse)
        root.append(dest)

        # options
        self.options = OptionsPanel(on_change=self._schedule_detect)
        self.options.apply_defaults(str(self.win.settings.get("quality")))
        root.append(self.options)

        # download button
        self.download_button = Gtk.Button(halign=Gtk.Align.START)
        self.download_button.add_css_class("download-button")
        self._button_row = Gtk.Box(spacing=10)
        self._button_row.append(Gtk.Image.new_from_icon_name("folder-download-symbolic"))
        self._button_label = Gtk.Label(label="Download")
        self._button_row.append(self._button_label)
        self.download_button.set_child(self._button_row)
        set_a11y_label(self.download_button, "Download")
        self.download_button.connect("clicked", lambda _b: self._on_download())
        root.append(self.download_button)

        # recent downloads
        recent_head = Gtk.Box(spacing=10)
        recent_title = Gtk.Label(label="RECENT DOWNLOADS", xalign=0, hexpand=True)
        recent_title.add_css_class("section-title")
        clear_recent = Gtk.Button(label="Clear")
        clear_recent.add_css_class("soft")
        clear_recent.set_tooltip_text("Clear this list (your Library history is kept)")
        set_a11y_label(clear_recent, "Clear recent downloads")
        clear_recent.connect("clicked", self._clear_recent)
        recent_head.append(recent_title)
        recent_head.append(clear_recent)
        root.append(recent_head)
        self.recent = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.recent.set_placeholder(empty_state(
            "folder-download-symbolic", "No downloads yet",
            "Your latest three downloads, with live progress, appear here. Older ones are in Library."))
        root.append(self.recent)

        self._recent_rows: dict[int, DownloadRow] = {}
        self._recent_source: int | None = None
        self._tw_source: int | None = None
        self._tw_state = {"i": 0, "phase": "type", "hold": 0, "tick": 0}
        self.connect("map", lambda *_: self._start_typewriter())
        self.connect("unmap", lambda *_: self._stop_typewriter())

        self._clipboard = Gdk.Display.get_default().get_clipboard()
        self._clipboard.connect("changed", lambda _c: self.check_clipboard())
        self.refresh_recent()

    # ---- animated headline ---------------------------------------------------
    _HEADLINE = "Download anything"

    def _start_typewriter(self) -> None:
        if self._tw_source is None:
            self._tw_state.update(i=0, phase="type", hold=0, tick=0)
            self._tw_source = GLib.timeout_add(70, self._typewriter_tick)

    def _stop_typewriter(self) -> None:
        if self._tw_source is not None:
            GLib.source_remove(self._tw_source)
            self._tw_source = None

    def _typewriter_tick(self) -> bool:
        st, text = self._tw_state, self._HEADLINE
        st["tick"] += 1
        if st["phase"] == "type":
            st["i"] += 1
            if st["i"] >= len(text):
                st.update(i=len(text), phase="hold", hold=0)
        elif st["phase"] == "hold":
            st["hold"] += 1
            if st["hold"] > 55:
                st["phase"] = "erase"
        elif st["phase"] == "erase":
            st["i"] -= 2
            if st["i"] <= 0:
                st.update(i=0, phase="wait", hold=0)
        else:
            st["hold"] += 1
            if st["hold"] > 6:
                st["phase"] = "type"
        cursor = "▌" if st["phase"] in ("type", "erase") or (st["tick"] // 6) % 2 == 0 else " "
        self.hero_title.set_text(text[: st["i"]] + cursor)
        return GLib.SOURCE_CONTINUE

    # ---- clipboard ---------------------------------------------------------
    def check_clipboard(self) -> None:
        """Look for a URL on the clipboard (reads asynchronously)."""
        if not self.win.settings.get("watch_clipboard"):
            return
        self._clipboard.read_text_async(None, self._on_clipboard_text)

    def _on_clipboard_text(self, clipboard: Gdk.Clipboard, result) -> None:
        try:
            text = clipboard.read_text_finish(result)
        except GLib.Error:
            return
        if not text:
            return
        text = text.strip()
        try:
            validate_url(text)
        except InvalidUrlError:
            return
        if text == self.url_entry.get_text().strip() or text == self._clip_url:
            return
        self._clip_url = text
        short = text if len(text) < 70 else text[:67] + "…"
        self.clip_label.set_text(f"Link found on your clipboard: {short}")
        self.clip_revealer.set_reveal_child(True)

    def _use_clipboard_url(self, _button: Gtk.Button) -> None:
        self.url_entry.set_text(self._clip_url)
        self.clip_revealer.set_reveal_child(False)
        self.url_entry.grab_focus()

    # ---- detection ---------------------------------------------------------
    def _selected_platform(self) -> Platform:
        return SELECTABLE_PLATFORMS[self._platform_index]

    def _on_chip(self, chip: Gtk.ToggleButton, index: int) -> None:
        if chip.get_active():
            self._platform_index = index
            self.chip_caption.set_text(SELECTABLE_PLATFORMS[index].label)
            self._schedule_detect()

    def _paste_now(self, _button: Gtk.Button) -> None:
        def on_text(clipboard: Gdk.Clipboard, result) -> None:
            try:
                text = clipboard.read_text_finish(result)
            except GLib.Error:
                return
            if text:
                self.url_entry.set_text(text.strip())

        self._clipboard.read_text_async(None, on_text)

    def _set_detect(self, text: str, tone: str = "") -> None:
        self.detect_label.remove_css_class("good")
        self.detect_label.remove_css_class("warn")
        if tone:
            self.detect_label.add_css_class(tone)
        self.detect_label.set_text(text)
        self.detect_label.set_visible(bool(text))

    def _schedule_detect(self, *_args) -> None:
        if self._debounce:
            GLib.source_remove(self._debounce)
        self._debounce = GLib.timeout_add(450, self._detect)

    def _detect(self) -> bool:
        self._debounce = None
        url = self.url_entry.get_text().strip()
        if not url:
            self._route = None
            self._set_detect("")
            self.options.set_kind(None)
            return GLib.SOURCE_REMOVE
        platform = self._selected_platform()
        mode = self.options.web_mode_value()
        key = (url, platform.value, mode)
        self._set_detect("Checking link…")

        def work() -> Route:
            return self.win.manager.resolve_route(url, platform, self.options.get_options(),
                                                  probe=probe_content_type)

        def done(route: Route | None, error: Exception | None) -> None:
            if self.url_entry.get_text().strip() != url:
                return  # stale result
            if error is not None:
                self._route, self._route_key = None, None
                self._set_detect(str(error), "warn")
                self.options.set_kind(None)
                return
            self._route, self._route_key = route, key
            assert route is not None
            if route.needs_user_choice:
                self._set_detect("Not sure what this link is — you will be asked when you download.", "warn")
                self.options.set_kind(Kind.WEBSITE)
            else:
                self._set_detect(f"●  {route.platform.label}  →  {route.engine.value}  ·  {route.reason}", "good")
                self.options.set_kind(route.kind)
                self._estimate(url, route)

        run_in_thread(work, done)
        return GLib.SOURCE_REMOVE

    def _estimate(self, url: str, route: Route) -> None:
        engine = self.win.manager.engines.get(route.engine)
        if engine is None or route.kind is Kind.WEBSITE:
            return
        options = self.options.get_options()

        def done(size: int | None, _err: Exception | None) -> None:
            if self.url_entry.get_text().strip() == url:
                self.options.set_estimate(size)

        run_in_thread(lambda: engine.estimate_size(url, options), done)

    # ---- actions -------------------------------------------------------------
    def _browse(self, _button: Gtk.Button) -> None:
        choose_folder(self.win, "Choose destination folder", self.dest_entry.get_text(),
                      self.dest_entry.set_text)

    def _on_download(self) -> None:
        url = self.url_entry.get_text().strip()
        try:
            validate_url(url)
            dest = validate_dest_dir(self.dest_entry.get_text())
        except (InvalidUrlError, PathError) as exc:
            message_dialog(self.win, "Cannot start this download", str(exc))
            return
        platform = self._selected_platform()
        options = self.options.get_options()
        self.download_button.set_sensitive(False)
        self._button_label.set_text("Starting…")

        def work() -> Route:
            return self.win.manager.resolve_route(url, platform, options, probe=probe_content_type)

        def done(route: Route | None, error: Exception | None) -> None:
            self._reset_button()
            if error is not None:
                message_dialog(self.win, "Cannot start this download", str(error))
                return
            assert route is not None
            if route.needs_user_choice:
                choice_dialog(
                    self.win, "What is this link?",
                    "CUD could not tell automatically. Choose how to download it:",
                    [("A website (offline copy)", Platform.WEBSITE), ("A video or audio page", Platform.VIDEO),
                     ("A direct file", Platform.DIRECT)],
                    lambda chosen: self._enqueue(url, dest, chosen, options))
            else:
                self._enqueue(url, dest, route.platform, options, route)

        run_in_thread(work, done)

    def _reset_button(self) -> None:
        self.download_button.set_sensitive(True)
        self._button_label.set_text("Download")

    def _enqueue(self, url: str, dest, platform: Platform, options, route: Route | None = None) -> None:
        try:
            record = self.win.manager.add(url, dest, platform, options, route=route)
        except (InvalidUrlError, PathError, NeedsChoiceError) as exc:
            message_dialog(self.win, "Cannot start this download", str(exc))
            return
        self.url_entry.set_text("")
        self.win.toast(f"Added “{record.platform.label}” download to the queue")
        self.win.show_page("queue")

    # ---- recent (latest three, live) ---------------------------------------------
    _RECENT_COUNT = 3

    def _recent_records(self) -> list[DownloadRecord]:
        cleared = float(self.win.settings.get("recent_cleared_at") or 0)
        records = self.win.db.list_downloads(newest_first=True, limit=40)
        shown = [r for r in records if r.status is not Status.CANCELED and r.created_at > cleared]
        return shown[: self._RECENT_COUNT]

    def refresh_recent(self) -> None:
        """Show the newest three downloads (any status). New ones push older ones down; older ones live in Library."""
        records = self._recent_records()
        if [r.id for r in records] == list(self._recent_rows):
            for rec in records:
                self._recent_rows[rec.id].update(rec)
            return
        clear_listbox(self.recent)
        self._recent_rows = {}
        for rec in records:
            row = DownloadRow(self.win, rec)
            self.recent.append(row)
            self._recent_rows[rec.id] = row

    def on_event(self, event: str, rec: DownloadRecord) -> None:
        """Keep the recent list live (called on the GTK main loop)."""
        row = self._recent_rows.get(rec.id)
        if event == "progress" and row is not None and row.rec.status is rec.status:
            row.update(rec)
            return
        if self._recent_source is None:
            self._recent_source = GLib.timeout_add(120, self._recent_tick)

    def _recent_tick(self) -> bool:
        self._recent_source = None
        self.refresh_recent()
        return GLib.SOURCE_REMOVE

    def _clear_recent(self, _button: Gtk.Button) -> None:
        self.win.settings.set("recent_cleared_at", time.time())
        self.refresh_recent()
        self.win.toast("Recent list cleared (history is still in Library)")
