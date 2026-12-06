# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""GTK 4 application, main window, onboarding and theming."""

from __future__ import annotations

import logging

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from cud import ACCEPTABLE_USE_NOTICE, APP_ID, APP_NAME, AUTHOR, AUTHOR_URL, __version__
from cud.core.models import DownloadRecord, Status
from cud.core.updates import check_engine_updates
from cud.gui.home import HomePage
from cud.gui.library import LibraryPage
from cud.gui.queue import QueuePage
from cud.gui.settings import LEGAL_NOTICE, SettingsPage
from cud.gui.style import build_css
from cud.gui.util import (
    ASSETS, asset_path, logo_picture, open_containing_folder, open_path, run_in_thread, set_a11y_label,
)
from cud.main import bootstrap

log = logging.getLogger(__name__)

_PAGES = [
    ("home", "New download", "folder-download-symbolic"),
    ("queue", "Queue", "view-list-symbolic"),
    ("library", "Library", "folder-documents-symbolic"),
    ("settings", "Settings", "emblem-system-symbolic"),
]


class MainWindow(Gtk.ApplicationWindow):
    """Top-level window: onboarding, or sidebar + pages, plus a toast overlay."""

    def __init__(self, app: "CudApplication") -> None:
        super().__init__(application=app, title=APP_NAME)
        self.db, self.settings, self.manager = app.db, app.settings, app.manager
        self.set_default_size(1240, 820)
        self.set_size_request(980, 660)
        self.set_icon_name(APP_ID)
        self._system_dark = Gtk.Settings.get_default().get_property("gtk-application-prefer-dark-theme")
        self._last_signature = self.db.signature()
        self._nav: dict[str, Gtk.Button] = {}

        header = Gtk.HeaderBar()
        header.set_show_title_buttons(False)       # we draw our own, theme-independent window controls
        title = Gtk.Label(label=APP_NAME.upper())
        title.add_css_class("window-title")
        header.set_title_widget(title)
        header.pack_start(self._make_window_button("i", "About", self.show_about))
        header.pack_end(self._make_window_button("✕", "Close", lambda _b: self.close(), "wm-close"))
        self.max_button = self._make_window_button("□", "Maximize", self._toggle_maximize)
        header.pack_end(self.max_button)
        header.pack_end(self._make_window_button("–", "Minimize", lambda _b: self.minimize()))
        self.set_titlebar(header)
        self.connect("notify::maximized", self._on_maximized)

        self.overlay = Gtk.Overlay()
        self.set_child(self.overlay)
        self.root_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.overlay.set_child(self.root_stack)

        self.toast_revealer = Gtk.Revealer(halign=Gtk.Align.CENTER, valign=Gtk.Align.END,
                                           transition_type=Gtk.RevealerTransitionType.SLIDE_UP)
        self.toast_revealer.set_margin_bottom(28)
        self.toast_label = Gtk.Label()
        self.toast_label.add_css_class("toast")
        self.toast_revealer.set_child(self.toast_label)
        self.overlay.add_overlay(self.toast_revealer)
        self._toast_source: int | None = None

        self.root_stack.add_named(self._build_onboarding(), "onboarding")
        self.root_stack.add_named(self._build_main(), "main")
        self.root_stack.set_visible_child_name("main" if self.settings.get("accepted_aup") else "onboarding")
        self.apply_theme()
        self.show_page("home")

        self.manager.subscribe(self._on_manager_event)
        self.connect("notify::is-active", lambda *_: self.home.check_clipboard() if self.is_active() else None)
        GLib.timeout_add(1000, self._poll_database)
        if self.settings.get("check_engine_updates"):
            engines = self.manager.engines
            run_in_thread(lambda: check_engine_updates(engines), self._startup_update_result)

    # ---- window controls -----------------------------------------------------
    @staticmethod
    def _make_window_button(glyph: str, tip: str, callback, extra_class: str = "") -> Gtk.Button:
        button = Gtk.Button(label=glyph)
        button.add_css_class("wm-btn")
        if extra_class:
            button.add_css_class(extra_class)
        button.set_valign(Gtk.Align.CENTER)
        button.set_tooltip_text(tip)
        set_a11y_label(button, tip)
        button.connect("clicked", callback)
        return button

    def _toggle_maximize(self, _button: Gtk.Button) -> None:
        if self.is_maximized():
            self.unmaximize()
        else:
            self.maximize()

    def _on_maximized(self, *_args) -> None:
        maximized = self.is_maximized()
        self.max_button.set_label("❐" if maximized else "□")
        self.max_button.set_tooltip_text("Restore" if maximized else "Maximize")

    def show_about(self, *_args) -> None:
        """Show the About dialog (author, website and licence)."""
        about = Gtk.AboutDialog(transient_for=self, modal=True)
        about.set_program_name(APP_NAME)
        about.set_version(__version__)
        about.set_comments("A universal download manager for Linux.")
        about.set_website(AUTHOR_URL)
        about.set_website_label(AUTHOR)
        about.set_authors([AUTHOR])
        about.set_copyright(f"© 2026 {AUTHOR}")
        about.set_license_type(Gtk.License.MIT_X11)
        try:
            about.set_logo(Gdk.Texture.new_from_filename(asset_path("logo-square.png")))
        except GLib.Error:
            pass
        about.present()

    # ---- construction --------------------------------------------------------
    def _build_main(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sidebar.add_css_class("sidebar")
        sidebar.set_size_request(236, -1)

        logo = Gtk.Picture.new_for_filename(asset_path("logo-clear.png"))   # 190 px wide: medium size
        logo.set_halign(Gtk.Align.CENTER)
        logo.set_size_request(190, 129)
        logo.set_margin_top(4)
        name = Gtk.Label(label=APP_NAME, wrap=True, justify=Gtk.Justification.CENTER, halign=Gtk.Align.CENTER)
        name.add_css_class("brand-name")
        name.set_margin_bottom(22)
        name.set_margin_top(6)
        sidebar.append(logo)
        sidebar.append(name)

        self.stack = Gtk.Stack(hexpand=True, vexpand=True,
                               transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                               transition_duration=180)
        self.home = HomePage(self)
        self.queue_page = QueuePage(self)
        self.library = LibraryPage(self)
        self.settings_page = SettingsPage(self)
        pages = {"home": self.home, "queue": self.queue_page, "library": self.library,
                 "settings": self.settings_page}
        for key, label, icon in _PAGES:
            self.stack.add_named(pages[key], key)
            button = Gtk.Button()
            button.add_css_class("nav-item")
            row = Gtk.Box(spacing=12)
            row.append(Gtk.Image.new_from_icon_name(icon))
            row.append(Gtk.Label(label=label, xalign=0))
            button.set_child(row)
            set_a11y_label(button, label)
            button.connect("clicked", lambda _b, k=key: self.show_page(k))
            sidebar.append(button)
            self._nav[key] = button

        sidebar.append(Gtk.Box(vexpand=True))
        version = Gtk.Label(label=f"v{__version__}", xalign=0)
        version.add_css_class("brand-tag")
        version.set_margin_top(8)
        version.set_margin_start(6)
        sidebar.append(version)

        content = Gtk.Box()
        content.add_css_class("content")
        content.append(self.stack)
        content.set_hexpand(True)
        box.append(sidebar)
        box.append(content)
        return box

    def _build_onboarding(self) -> Gtk.Widget:
        outer = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        outer.add_css_class("content")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, halign=Gtk.Align.CENTER,
                       valign=Gtk.Align.CENTER)
        card.add_css_class("onboard-card")
        card.set_size_request(700, -1)
        for side in ("top", "bottom"):
            getattr(card, f"set_margin_{side}")(30)

        hero = logo_picture("banner.png", 170)
        hero.add_css_class("hero")
        hero.set_overflow(Gtk.Overflow.HIDDEN)
        title = Gtk.Label(label=f"Welcome to {APP_NAME}", wrap=True, xalign=0)
        title.add_css_class("page-title")
        sub = Gtk.Label(label="Files, videos, torrents and whole websites in one tidy place.", wrap=True, xalign=0)
        sub.add_css_class("page-sub")
        callout = Gtk.Label(label=ACCEPTABLE_USE_NOTICE, wrap=True, xalign=0)
        callout.add_css_class("callout")
        expander = Gtk.Expander(label="Read the full acceptable use policy")
        policy = Gtk.Label(label=LEGAL_NOTICE, wrap=True, xalign=0)
        policy.add_css_class("dim-label")
        policy.set_margin_top(8)
        expander.set_child(policy)
        agree = Gtk.CheckButton(label="I understand and will use CUD responsibly")
        button = Gtk.Button(label="Get started", halign=Gtk.Align.START, sensitive=False)
        button.add_css_class("suggested-action")
        button.set_size_request(180, 44)
        agree.connect("toggled", lambda c: button.set_sensitive(c.get_active()))
        button.connect("clicked", self._accept_aup)
        for widget in (hero, title, sub, callout, expander, agree, button):
            card.append(widget)
        outer.set_child(card)
        return outer

    # ---- behaviour -----------------------------------------------------------
    def _accept_aup(self, _button: Gtk.Button) -> None:
        self.settings.set("accepted_aup", True)
        self.root_stack.set_visible_child_name("main")

    def show_page(self, name: str) -> None:
        """Switch to ``home``, ``queue``, ``library`` or ``settings``."""
        self.stack.set_visible_child_name(name)
        for key, button in self._nav.items():
            (button.add_css_class if key == name else button.remove_css_class)("active")

    def toast(self, message: str) -> None:
        """Show a short transient message."""
        self.toast_label.set_text(message)
        self.toast_revealer.set_reveal_child(True)
        if self._toast_source:
            GLib.source_remove(self._toast_source)
        self._toast_source = GLib.timeout_add_seconds(4, self._hide_toast)

    def _hide_toast(self) -> bool:
        self._toast_source = None
        self.toast_revealer.set_reveal_child(False)
        return GLib.SOURCE_REMOVE

    def apply_theme(self) -> None:
        """Apply the theme setting (dark by default)."""
        theme = self.settings.get("theme")
        dark = self._system_dark if theme == "system" else theme == "dark"
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", dark)
        self.remove_css_class("cud-light" if dark else "cud-dark")
        self.add_css_class("cud-dark" if dark else "cud-light")

    # ---- live updates ------------------------------------------------------------
    def _poll_database(self) -> bool:
        """Safety net: the database is shared with `cud`/`cud daemon`, so refresh when it changes."""
        signature = self.db.signature()
        if signature != self._last_signature:
            changed_list = self._last_signature[::2] != signature[::2]     # row count or finish time moved
            self._last_signature = signature
            self.queue_page.refresh()
            self.home.refresh_recent()
            if changed_list:
                self.library._schedule()
        return GLib.SOURCE_CONTINUE

    def open_folder(self, path: str, fallback: str = "") -> None:
        """Open the folder holding a download; tell the user if that is impossible."""
        if not open_containing_folder(path, fallback):
            self.toast(f"Could not open the folder: {fallback or path}")

    def open_file(self, path: str) -> None:
        """Open a downloaded file with its default application."""
        if not open_path(path):
            self.toast("No application could open this file")

    def _on_manager_event(self, event: str, rec: DownloadRecord) -> None:
        """Called on worker threads: hop to the main loop before touching widgets."""
        GLib.idle_add(self._dispatch, event, rec)

    def _dispatch(self, event: str, rec: DownloadRecord) -> bool:
        self.queue_page.on_event(event, rec)
        self.home.on_event(event, rec)
        self.library.on_event(event, rec)
        if event == "status" and rec.status.is_final:
            if rec.status is Status.COMPLETED:
                self.toast(f"Finished: {rec.display_name}")
            elif rec.status is Status.FAILED:
                self.toast(f"Download failed: {rec.display_name}")
        return GLib.SOURCE_REMOVE

    def _startup_update_result(self, lines: list[str] | None, error: Exception | None) -> None:
        if error is None and lines and any("newer version" in line for line in lines):
            self.toast("An engine update is available — see Settings → Download engines")


class CudApplication(Gtk.Application):
    """The Cyber Universal Downloader GTK application."""

    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        GLib.set_application_name(APP_NAME)
        GLib.set_prgname(APP_ID)
        self.db, self.settings, self.manager = bootstrap()
        self.window: MainWindow | None = None

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        display = Gdk.Display.get_default()
        provider = Gtk.CssProvider()
        provider.load_from_data(build_css())
        Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        # Makes the bundled icon available when running from source (installed packages use hicolor).
        Gtk.IconTheme.get_for_display(display).add_search_path(str(ASSETS / "icons"))
        Gtk.Window.set_default_icon_name(APP_ID)
        self.manager.start()

    def do_activate(self) -> None:
        if self.window is None:
            try:
                self.window = MainWindow(self)
            except Exception as exc:  # show the problem instead of staying silent
                log.exception("could not build the main window")
                self._show_startup_error(exc)
                return
        self.window.present()

    def _show_startup_error(self, exc: Exception) -> None:
        import traceback
        dialog = Gtk.MessageDialog(
            message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE,
            text="Cyber Universal Downloader could not start",
            secondary_text=f"{exc}\n\nDetails were saved to ~/.local/share/cud/gui.log\n\n"
                           + "".join(traceback.format_exception(exc)[-3:]))
        self.add_window(dialog)
        dialog.connect("response", lambda d, _r: (d.destroy(), self.quit()))
        dialog.present()

    def do_shutdown(self) -> None:
        self.manager.shutdown()
        Gtk.Application.do_shutdown(self)
        log.info("CUD %s stopped", __version__)
