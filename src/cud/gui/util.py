# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Small GTK helpers: threading, dialogs, file chooser, clipboard, opening files."""

from __future__ import annotations

import shutil
import subprocess
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from cud.core.paths import folder_to_open


def run_in_thread(work: Callable[[], Any], on_done: Callable[[Any, Exception | None], None]) -> None:
    """Run ``work`` on a background thread, then ``on_done(result, error)`` on the GTK main loop."""

    def target() -> None:
        try:
            outcome: tuple[Any, Exception | None] = (work(), None)
        except Exception as exc:  # noqa: BLE001 - reported to the caller
            outcome = (None, exc)

        def deliver() -> bool:
            on_done(*outcome)
            return GLib.SOURCE_REMOVE

        GLib.idle_add(deliver)

    threading.Thread(target=target, daemon=True).start()


def clear_listbox(listbox: Gtk.ListBox) -> None:
    """Remove every row of a ListBox. The placeholder widget is a child too and must be skipped."""
    child = listbox.get_first_child()
    while child is not None:
        following = child.get_next_sibling()
        if isinstance(child, Gtk.ListBoxRow):
            child.set_child(None)          # release our widget so it is never left with a stale parent
            listbox.remove(child)
        child = following


def set_a11y_label(widget: Gtk.Widget, label: str, description: str | None = None) -> None:
    """Set the accessible (screen-reader) name and optional description of a widget."""
    widget.update_property([Gtk.AccessibleProperty.LABEL], [label])
    if description:
        widget.update_property([Gtk.AccessibleProperty.DESCRIPTION], [description])


def icon_button(icon: str, tooltip: str, callback: Callable[[Gtk.Button], None]) -> Gtk.Button:
    """Flat icon button with tooltip and screen-reader label."""
    button = Gtk.Button.new_from_icon_name(icon)
    button.set_tooltip_text(tooltip)
    button.add_css_class("flat")
    set_a11y_label(button, tooltip)
    button.connect("clicked", callback)
    return button


def _spawn(cmd: list[str]) -> bool:
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,  # noqa: S603
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def open_path(path: str) -> bool:
    """Open a file or folder with the default application. Returns False if nothing could open it."""
    try:
        if Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), None):
            return True
    except GLib.Error:
        pass
    for cmd in (["xdg-open", path], ["gio", "open", path]):
        if shutil.which(cmd[0]) and _spawn(cmd):
            return True
    return False


def _show_item_in_file_manager(item: Path) -> bool:
    """Ask the desktop's file manager to open the folder and highlight ``item`` (FileManager1 D-Bus API)."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(
            "org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1",
            "ShowItems", GLib.Variant("(ass)", ([Gio.File.new_for_path(str(item)).get_uri()], "")),
            None, Gio.DBusCallFlags.NONE, 2500, None)
        return True
    except GLib.Error:
        return False


def open_containing_folder(path: str, fallback: str = "") -> bool:
    """Open the folder where a download was stored (selecting the file when the file manager can).

    ``path`` is the downloaded file/folder, ``fallback`` the destination folder. Returns False on failure.
    """
    folder, item = folder_to_open(path, fallback)
    if folder is None:
        return False
    if item is not None and _show_item_in_file_manager(item):
        return True
    if open_path(str(folder)):
        return True
    for manager in ("thunar", "nautilus", "dolphin", "nemo", "pcmanfm", "pcmanfm-qt", "caja"):
        if shutil.which(manager) and _spawn([manager, str(folder)]):
            return True
    return False


def copy_text(widget: Gtk.Widget, text: str) -> None:
    """Copy ``text`` to the clipboard."""
    widget.get_clipboard().set(text)


def choose_folder(parent: Gtk.Window, title: str, initial: str, on_chosen: Callable[[str], None]) -> None:
    """Show a native folder chooser and call ``on_chosen(path)``."""
    chooser = Gtk.FileChooserNative.new(title, parent, Gtk.FileChooserAction.SELECT_FOLDER, "Select", "Cancel")
    if initial and Path(initial).is_dir():
        chooser.set_current_folder(Gio.File.new_for_path(initial))

    def on_response(dialog: Gtk.FileChooserNative, response: int) -> None:
        if response == Gtk.ResponseType.ACCEPT:
            file = dialog.get_file()
            if file and file.get_path():
                on_chosen(file.get_path())
        parent._folder_chooser = None  # type: ignore[attr-defined]

    chooser.connect("response", on_response)
    parent._folder_chooser = chooser  # type: ignore[attr-defined]  # keep a reference alive
    chooser.show()


def message_dialog(parent: Gtk.Window, title: str, text: str, error: bool = True) -> None:
    """Modal message with an OK button."""
    dialog = Gtk.MessageDialog(
        transient_for=parent, modal=True,
        message_type=Gtk.MessageType.ERROR if error else Gtk.MessageType.INFO,
        buttons=Gtk.ButtonsType.OK, text=title, secondary_text=text)
    dialog.connect("response", lambda d, _r: d.destroy())
    dialog.present()


def confirm_dialog(parent: Gtk.Window, title: str, text: str, on_yes: Callable[[], None],
                   yes_label: str = "Yes") -> None:
    """Ask a yes/no question."""
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                               text=title, secondary_text=text)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button(yes_label, Gtk.ResponseType.YES)

    def on_response(d: Gtk.MessageDialog, response: int) -> None:
        d.destroy()
        if response == Gtk.ResponseType.YES:
            on_yes()

    dialog.connect("response", on_response)
    dialog.present()


def choice_dialog(parent: Gtk.Window, title: str, text: str,
                  choices: Sequence[tuple[str, Any]], on_choice: Callable[[Any], None]) -> None:
    """Ask the user to pick one of several labelled choices."""
    window = Gtk.Window(transient_for=parent, modal=True, title=title, resizable=False)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    for side in ("top", "bottom", "start", "end"):
        getattr(box, f"set_margin_{side}")(20)
    heading = Gtk.Label(label=title, xalign=0)
    heading.add_css_class("title-3")
    body = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=48)
    box.append(heading)
    box.append(body)
    for label, value in choices:
        button = Gtk.Button(label=label)

        def picked(_b: Gtk.Button, v: Any = value) -> None:
            window.destroy()
            on_choice(v)

        button.connect("clicked", picked)
        box.append(button)
    cancel = Gtk.Button(label="Cancel")
    cancel.connect("clicked", lambda _b: window.destroy())
    box.append(cancel)
    window.set_child(box)
    window.present()


# ---------------------------------------------------------------------------
# Design helpers
# ---------------------------------------------------------------------------
ASSETS = Path(__file__).resolve().parent / "assets"

_KIND_ICONS = {
    "media": "video-x-generic-symbolic",
    "file": "folder-download-symbolic",
    "torrent": "network-transmit-receive-symbolic",
    "website": "web-browser-symbolic",
    "gallery": "image-x-generic-symbolic",
}


def asset_path(name: str) -> str:
    """Absolute path of a bundled asset (logo etc.)."""
    return str(ASSETS / name)


def kind_badge(kind_value: str) -> Gtk.Widget:
    """Rounded gradient badge with an icon for the download type."""
    box = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=False, vexpand=False)
    box.set_size_request(44, 44)
    box.add_css_class("kind-badge")
    image = Gtk.Image.new_from_icon_name(_KIND_ICONS.get(kind_value, "folder-download-symbolic"))
    image.set_pixel_size(22)
    image.set_halign(Gtk.Align.CENTER)
    image.set_valign(Gtk.Align.CENTER)
    image.set_hexpand(True)      # centres the icon *inside* the fixed-size badge only
    image.set_vexpand(True)
    box.append(image)
    return box


def status_pill(label: Gtk.Label, status_value: str) -> None:
    """Style ``label`` as a coloured status pill."""
    for css in list(label.get_css_classes()):
        if css.startswith("pill"):
            label.remove_css_class(css)
    label.add_css_class("pill")
    label.add_css_class(f"pill-{status_value}")
    label.set_text(status_value.upper())


def empty_state(icon: str, title: str, hint: str = "") -> Gtk.Widget:
    """Friendly placeholder shown inside empty lists."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER,
                  valign=Gtk.Align.CENTER)
    box.add_css_class("empty-state")
    box.set_margin_top(40)
    box.set_margin_bottom(40)
    image = Gtk.Image.new_from_icon_name(icon)
    image.set_pixel_size(56)
    heading = Gtk.Label(label=title)
    heading.add_css_class("empty-title")
    box.append(image)
    box.append(heading)
    if hint:
        sub = Gtk.Label(label=hint, wrap=True, justify=Gtk.Justification.CENTER)
        sub.add_css_class("dim-label")
        box.append(sub)
    return box


def page_header(title: str, subtitle: str) -> Gtk.Widget:
    """Standard big title + subtitle block used at the top of every page."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    heading = Gtk.Label(label=title, xalign=0)
    heading.add_css_class("page-title")
    sub = Gtk.Label(label=subtitle, xalign=0, wrap=True)
    sub.add_css_class("page-sub")
    box.append(heading)
    box.append(sub)
    return box


def logo_picture(name: str, height: int) -> Gtk.Picture:
    """A bundled image that scales down without distortion."""
    picture = Gtk.Picture.new_for_filename(asset_path(name))
    picture.set_can_shrink(True)
    picture.set_size_request(-1, height)
    if hasattr(picture, "set_content_fit") and hasattr(Gtk, "ContentFit"):
        picture.set_content_fit(Gtk.ContentFit.COVER)
    return picture


def platform_icon(platform_id: str, size: int = 34) -> Gtk.Widget:
    """Brand-style badge for a platform id (falls back to a generic symbolic icon)."""
    for ext in ("svg", "png"):
        path = ASSETS / "platforms" / f"{platform_id}.{ext}"
        if path.exists():
            image = Gtk.Image.new_from_file(str(path))
            image.set_pixel_size(size)
            return image
    image = Gtk.Image.new_from_icon_name("applications-internet-symbolic")
    image.set_pixel_size(size)
    return image
