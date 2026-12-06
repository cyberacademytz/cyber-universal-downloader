# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""The ``cud`` command line interface."""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Sequence

from cud import ACCEPTABLE_USE_NOTICE, __version__
from cud.core.models import (
    DownloadOptions, DownloadRecord, Platform, Status, WebMode, format_eta, format_size,
)
from cud.core.paths import PathError
from cud.core.queue_manager import NeedsChoiceError, QueueManager
from cud.core.router import InvalidUrlError, probe_content_type
from cud.core.settings import SettingsError
from cud.main import bootstrap, setup_logging

_PLATFORM_CHOICES = [p.value for p in Platform if p is not Platform.GALLERY] + ["gallery"]


def build_download_parser() -> argparse.ArgumentParser:
    """Parser for ``cud [options] URL``."""
    p = argparse.ArgumentParser(
        prog="cud", description="Cyber Universal Downloader: a universal download manager.",
        epilog=ACCEPTABLE_USE_NOTICE + "  Other commands: cud queue|gui|daemon|engines")
    p.add_argument("url", help="http(s)/ftp/magnet link to download")
    p.add_argument("--platform", choices=sorted(set(_PLATFORM_CHOICES)), default="auto")
    p.add_argument("--dest", help="destination folder (default: configured download folder)")
    p.add_argument("--audio-only", action="store_true", help="extract audio (MP3)")
    p.add_argument("--quality", choices=["best", "2160", "1440", "1080", "720", "480", "360"])
    p.add_argument("--format", dest="container", choices=["mp4", "mkv", "webm"])
    p.add_argument("--subtitles", action="store_true")
    p.add_argument("--playlist", action="store_true", help="download whole playlists")
    p.add_argument("--template", help="yt-dlp style filename template")
    p.add_argument("--filename", help="output file name (direct downloads)")
    p.add_argument("--conflict", choices=["rename", "overwrite", "skip"], default="rename")
    p.add_argument("--connections", type=int, default=4, help="parallel connections (1-16)")
    p.add_argument("--sequential", action="store_true", help="torrent: prefer sequential order")
    p.add_argument("--limit", type=int, default=0, metavar="KBPS", help="speed limit in KB/s")
    p.add_argument("--website", action="store_true", help="treat the URL as a website")
    p.add_argument("--mode", choices=[m.value for m in WebMode], default="mirror",
                   help="website mode (with --website)")
    p.add_argument("--technique", choices=["auto", "httrack", "builtin", "browser"], default="auto",
                   help="website technique (default: auto; 'browser' renders JavaScript)")
    p.add_argument("--max-depth", type=int, default=2)
    p.add_argument("--max-pages", type=int, default=200)
    p.add_argument("--max-size-mb", type=int, default=500)
    p.add_argument("--follow-external", action="store_true")
    p.add_argument("--no-wait", action="store_true",
                   help="only add to the queue; the GUI or `cud daemon` downloads it")
    p.add_argument("--version", action="version", version=f"cud {__version__}")
    return p


def build_queue_parser() -> argparse.ArgumentParser:
    """Parser for ``cud queue ...``."""
    p = argparse.ArgumentParser(prog="cud queue", description="Inspect and control the queue.")
    sub = p.add_subparsers(dest="action", required=True)
    lst = sub.add_parser("list", help="list downloads")
    lst.add_argument("--status", choices=[s.value for s in Status])
    clear = sub.add_parser("clear", help="delete records of finished downloads (files are kept)")
    clear.add_argument("--status", choices=["completed", "failed", "canceled", "all"], default="all")
    for name in ("pause", "resume", "cancel", "retry", "remove"):
        sub.add_parser(name).add_argument("id", type=int)
    return p


def options_from_args(args: argparse.Namespace, default_quality: str) -> DownloadOptions:
    """Translate parsed CLI arguments into :class:`DownloadOptions`."""
    opts = DownloadOptions(
        quality=args.quality or default_quality, audio_only=args.audio_only,
        subtitles=args.subtitles, playlist=args.playlist, filename=args.filename or "",
        conflict_policy=args.conflict, connections=max(1, min(16, args.connections)),
        sequential=args.sequential, speed_limit_kbps=max(0, args.limit),
        web_mode=args.mode, web_technique=args.technique, max_depth=max(1, args.max_depth), max_pages=max(1, args.max_pages),
        max_disk_mb=max(1, args.max_size_mb), follow_external=args.follow_external,
    )
    if args.container:
        opts.container = args.container
    if args.template:
        opts.filename_template = args.template
    return opts


def _fmt_row(r: DownloadRecord) -> str:
    pct = f"{r.progress * 100:5.1f}%"
    return (f"{r.id:>4}  {r.status.value:<9} {pct}  {r.platform.value:<10} "
            f"{format_size(r.downloaded_bytes):>9}/{format_size(r.total_bytes):<9} {r.display_name[:50]}")


def cmd_download(argv: Sequence[str]) -> int:
    """Handle ``cud URL``."""
    args = build_download_parser().parse_args(argv)
    db, settings, manager = bootstrap()
    platform = Platform(args.platform)
    if args.website:
        platform = Platform.WEBSITE
    opts = options_from_args(args, settings.get("quality"))
    dest = args.dest or settings.get("download_dir")
    try:
        route = manager.resolve_route(args.url, platform, opts, probe=probe_content_type)
        if route.needs_user_choice:
            raise NeedsChoiceError(route.reason)
        rec = manager.add(args.url, dest, platform, opts, route=route, start=False)
    except (InvalidUrlError, PathError) as exc:
        print(f"cud: {exc}", file=sys.stderr)
        return 2
    except NeedsChoiceError:
        print("cud: could not tell what this link is. Re-run with --platform direct, "
              "--platform video or --website.", file=sys.stderr)
        return 2
    print(f"Queued #{rec.id}: {rec.platform.label} via {rec.engine.value} → {rec.dest_dir}")
    if args.no_wait:
        return 0
    return _run_until_done(manager, rec.id)


def _run_until_done(manager: QueueManager, download_id: int) -> int:
    done = threading.Event()

    def listener(event: str, rec: DownloadRecord) -> None:
        if rec.id != download_id:
            return
        if event == "progress":
            sys.stdout.write(f"\r{_fmt_row(rec)}  {format_eta(rec.eta):>7}   ")
            sys.stdout.flush()
        if rec.status.is_final or rec.status is Status.PAUSED:
            done.set()

    manager.subscribe(listener)
    manager.start()
    signal.signal(signal.SIGINT, lambda *_: done.set())
    while not done.wait(0.5):
        pass
    final = manager.db.get(download_id)
    if final and final.status.is_active:       # Ctrl+C: pause and keep partial data
        manager.pause(download_id)
        time.sleep(1.0)
    manager.shutdown()
    final = manager.db.get(download_id)
    print()
    if final is None:
        return 1
    if final.status is Status.COMPLETED:
        print(f"Saved: {final.output_path or final.dest_dir}" + (f"  ({final.error})" if final.error else ""))
        return 0
    print(f"{final.status.value.capitalize()}: {final.error or 'stopped'}", file=sys.stderr)
    return 1


def cmd_queue(argv: Sequence[str]) -> int:
    """Handle ``cud queue ...``."""
    args = build_queue_parser().parse_args(argv)
    db, _settings, manager = bootstrap()
    if args.action == "list":
        statuses = [Status(args.status)] if args.status else None
        rows = db.list_downloads(statuses)
        if not rows:
            print("The queue is empty.")
        for rec in rows:
            print(_fmt_row(rec))
        return 0
    if args.action == "clear":
        chosen = (Status.COMPLETED, Status.FAILED, Status.CANCELED) if args.status == "all" else (Status(args.status),)
        print(f"Removed {manager.clear_finished(chosen)} record(s).")
        return 0
    if db.get(args.id) is None:
        print(f"cud: no download with id {args.id}", file=sys.stderr)
        return 1
    getattr(manager, args.action)(args.id)
    print(f"{args.action} requested for #{args.id}")
    return 0


def cmd_gui(args: Sequence[str]) -> int:
    """Start the GUI.

    By default the GUI is launched as a detached background process so the terminal
    is released immediately. ``--foreground`` keeps it attached (used by the desktop
    launcher and for debugging).
    """
    if "--foreground" in args or "-f" in args:
        from cud.main import run_gui
        return run_gui()
    try:
        import gi
        gi.require_version("Gtk", "4.0")
    except (ImportError, ValueError):
        print("cud: GTK 4 for Python is missing. Install it with:\n"
              "  sudo apt install python3-gi gir1.2-gtk-4.0", file=sys.stderr)
        return 1
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("cud: no graphical session found (DISPLAY/WAYLAND_DISPLAY is not set).", file=sys.stderr)
        return 1
    if not _preflight_import():
        return 1
    from cud.core.paths import app_data_dir
    log_path = app_data_dir() / "gui.log"
    log_file = open(log_path, "ab")  # noqa: SIM115 - handed to the child
    child = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "cud", "gui", "--foreground"],
        stdin=subprocess.DEVNULL, stdout=log_file, stderr=log_file,
        start_new_session=True, close_fds=True)
    log_file.close()
    for _ in range(12):                      # if it dies right away, show why instead of staying silent
        time.sleep(0.15)
        if child.poll() is not None:
            tail = log_path.read_text(errors="replace").splitlines()[-15:]
            print("cud: the window could not start. Last lines of " + str(log_path) + ":\n" + "\n".join(tail),
                  file=sys.stderr)
            return 1
    print("Cyber Universal Downloader started.")
    return 0


def _preflight_import() -> bool:
    """Import the GUI in this process first so a broken installation prints its traceback right here."""
    import importlib
    import traceback
    try:
        importlib.import_module("cud.gui.app")
    except Exception:
        traceback.print_exc()
        print("\ncud: the GUI failed to load (see above).", file=sys.stderr)
        return False
    return True


def cmd_daemon() -> int:
    """Run the queue worker in the foreground (no GUI)."""
    setup_logging()
    _db, _settings, manager = bootstrap()
    manager.subscribe(lambda ev, rec: ev == "status" and print(f"#{rec.id} {rec.status.value}", flush=True))
    manager.start()
    print("cud daemon running; press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        manager.shutdown()
    return 0


def cmd_engines() -> int:
    """Print which engines are installed."""
    _db, _settings, manager = bootstrap()
    for engine in manager.engines.values():
        version = engine.version() if engine.is_available() else None
        print(f"{engine.name:<11} {'OK  ' + (version or ''):<30}" if version or engine.is_available()
              else f"{engine.name:<11} missing — {engine.install_hint}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of the ``cud`` command."""
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if not argv:
            build_download_parser().print_help()
            return 2
        head = argv[0]
        if head == "queue":
            return cmd_queue(argv[1:])
        if head == "gui":
            return cmd_gui(argv[1:])
        if head == "daemon":
            return cmd_daemon()
        if head == "engines":
            return cmd_engines()
        return cmd_download(argv)
    except SettingsError as exc:
        print(f"cud: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
