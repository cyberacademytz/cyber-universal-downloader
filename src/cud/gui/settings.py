# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Settings screen."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from cud import ACCEPTABLE_USE_NOTICE
from cud.core.settings import SettingsError
from cud.core.updates import check_engine_updates
from cud.gui.util import choose_folder, message_dialog, page_header, run_in_thread, set_a11y_label

if TYPE_CHECKING:
    from cud.gui.app import MainWindow

_QUALITIES = [("Best available", "best"), ("2160p (4K)", "2160"), ("1440p", "1440"),
              ("1080p", "1080"), ("720p", "720"), ("480p", "480"), ("360p", "360")]
_THEMES = [("Dark", "dark"), ("Light", "light"), ("Follow system", "system")]

LEGAL_NOTICE = (
    "Cyber Universal Downloader is a general-purpose download manager.\n\n"
    "Responsible use\n"
    "• Respect copyright, website terms of service, privacy and robots.txt.\n"
    "• Do not use CUD to bypass logins, paywalls, DRM, rate limits or other access "
    "restrictions. CUD does not include features for that and never will.\n"
    "• You are responsible for how you use downloaded content.\n\n"
    "CUD is provided \"as is\" under the MIT licence, without warranty."
)


def _group(title: str) -> tuple[Gtk.Box, Gtk.Box]:
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    heading = Gtk.Label(label=title.upper(), xalign=0)
    heading.add_css_class("section-title")
    outer.append(heading)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    body.add_css_class("card")
    outer.append(body)
    return outer, body


def _row(label: str, widget: Gtk.Widget) -> Gtk.Box:
    row = Gtk.Box(spacing=12)
    row.append(Gtk.Label(label=label, xalign=0, hexpand=True))
    row.append(widget)
    set_a11y_label(widget, label)
    return row


class SettingsPage(Gtk.ScrolledWindow):
    """Edit and persist application settings."""

    def __init__(self, window: "MainWindow") -> None:
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.win = window
        s = window.settings
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        for side in ("top", "bottom"):
            getattr(root, f"set_margin_{side}")(24)
        for side in ("start", "end"):
            getattr(root, f"set_margin_{side}")(36)
        self.set_child(root)
        root.append(page_header("Settings", "Make CUD work the way you like."))

        # downloads
        group, body = _group("Downloads")
        dir_box = Gtk.Box(spacing=8)
        self.download_dir = Gtk.Entry(text=str(s.get("download_dir")), width_chars=30)
        browse = Gtk.Button(label="Browse…")
        browse.add_css_class("soft")
        browse.connect("clicked", lambda _b: choose_folder(
            self.win, "Default download folder", self.download_dir.get_text(), self.download_dir.set_text))
        dir_box.append(self.download_dir)
        dir_box.append(browse)
        self.quality = Gtk.DropDown.new_from_strings([q[0] for q in _QUALITIES])
        self.quality.set_selected([q[1] for q in _QUALITIES].index(s.get("quality")))
        self.max_sim = Gtk.SpinButton.new_with_range(1, 10, 1)
        self.max_sim.set_value(s.get("max_simultaneous"))
        self.retries = Gtk.SpinButton.new_with_range(0, 10, 1)
        self.retries.set_value(s.get("max_retries"))
        self.speed = Gtk.SpinButton.new_with_range(0, 10_000_000, 100)
        self.speed.set_value(s.get("speed_limit_kbps"))
        for row in (_row("Default download folder", dir_box), _row("Default video quality", self.quality),
                    _row("Maximum simultaneous downloads", self.max_sim),
                    _row("Automatic retries", self.retries),
                    _row("Network speed limit (KB/s, 0 = unlimited)", self.speed)):
            body.append(row)
        root.append(group)

        # proxy
        group, body = _group("Proxy")
        self.proxy_url = Gtk.Entry(text=s.get("proxy_url"), placeholder_text="http://host:port", width_chars=30)
        self.proxy_user = Gtk.Entry(text=s.get("proxy_username"), width_chars=20)
        self.proxy_pass = Gtk.PasswordEntry(show_peek_icon=True, width_chars=20)
        note = Gtk.Label(label="The password is stored in your system keyring when available, "
                               "otherwise only for this session.", xalign=0, wrap=True)
        note.add_css_class("dim-label")
        for row in (_row("Proxy address", self.proxy_url), _row("Username", self.proxy_user),
                    _row("Password", self.proxy_pass), note):
            body.append(row)
        root.append(group)

        # appearance + behaviour
        group, body = _group("Appearance & behaviour")
        self.theme = Gtk.DropDown.new_from_strings([t[0] for t in _THEMES])
        self.theme.set_selected([t[1] for t in _THEMES].index(s.get("theme")))
        self.clipboard = Gtk.Switch(active=bool(s.get("watch_clipboard")), valign=Gtk.Align.CENTER)
        self.updates = Gtk.Switch(active=bool(s.get("check_engine_updates")), valign=Gtk.Align.CENTER)
        body.append(_row("Theme", self.theme))
        body.append(_row("Detect links on the clipboard", self.clipboard))
        body.append(_row("Check for engine updates at startup", self.updates))
        root.append(group)

        save = Gtk.Button(label="Save settings", halign=Gtk.Align.START)
        save.add_css_class("suggested-action")
        save.connect("clicked", self._save)
        root.append(save)

        # engines
        group, body = _group("Download engines")
        self.engine_status = Gtk.Label(xalign=0, wrap=True, selectable=True)
        check = Gtk.Button(label="Check engines and updates", halign=Gtk.Align.START)
        check.connect("clicked", self._check_engines)
        body.append(self.engine_status)
        body.append(check)
        root.append(group)

        # legal
        group, body = _group("Legal notice & acceptable use")
        notice = Gtk.Label(label=ACCEPTABLE_USE_NOTICE + "\n\n" + LEGAL_NOTICE, xalign=0, wrap=True,
                           selectable=True)
        body.append(notice)
        root.append(group)

    def _save(self, _button: Gtk.Button) -> None:
        s = self.win.settings
        try:
            s.set("download_dir", self.download_dir.get_text().strip())
            s.set("quality", _QUALITIES[self.quality.get_selected()][1])
            s.set("max_simultaneous", self.max_sim.get_value_as_int())
            s.set("max_retries", self.retries.get_value_as_int())
            s.set("speed_limit_kbps", self.speed.get_value_as_int())
            s.set("proxy_url", self.proxy_url.get_text())
            s.set("proxy_username", self.proxy_user.get_text().strip())
            password = self.proxy_pass.get_text()
            if password:
                s.set_proxy_password(password)
                self.proxy_pass.set_text("")
            s.set("theme", _THEMES[self.theme.get_selected()][1])
            s.set("watch_clipboard", self.clipboard.get_active())
            s.set("check_engine_updates", self.updates.get_active())
        except SettingsError as exc:
            message_dialog(self.win, "Settings not saved", str(exc))
            return
        self.win.apply_theme()
        self.win.manager._wake.set()  # pick up a changed concurrency limit immediately
        self.win.toast("Settings saved")

    def _check_engines(self, _button: Gtk.Button) -> None:
        self.engine_status.set_text("Checking…")
        engines = self.win.manager.engines
        run_in_thread(lambda: check_engine_updates(engines),
                      lambda lines, err: self.engine_status.set_text(
                          "\n".join(lines) if err is None else f"Could not check: {err}"))
