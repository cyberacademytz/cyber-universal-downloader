# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""HTTrack adapter for offline website mirroring.

Safety: robots.txt is always honoured (``-s2``), crawls are depth/page/size
bounded, and only a few connections are opened by default.
"""

from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import urlsplit

from cud.core.models import EngineId, WebMode
from cud.core.paths import sanitize_filename
from cud.engines.webcrawler import USER_AGENT
from cud.engines.base import (
    Engine, EngineContext, EngineError, Progress, find_executable, run_process,
)

_MAX_DEPTH = 10
STALL_NO_PAGES = 75      # seconds without a single page before giving up on HTTrack
STALL_WITH_PAGES = 180   # seconds without growth once pages are arriving


def dir_size(path: Path) -> int:
    """Total size in bytes of regular files below ``path``."""
    return dir_stats(path)[0]


def dir_stats(path: Path) -> tuple[int, int, int]:
    """``(bytes, html pages, other files)`` below ``path``, ignoring HTTrack's own ``hts-*`` bookkeeping."""
    total = pages = files = 0
    for item in path.rglob("*"):
        try:
            if not item.is_file() or item.name.startswith("hts-") or "hts-cache" in item.parts:
                continue
            total += item.stat().st_size
            if item.suffix.lower() in (".html", ".htm"):
                pages += 1
            else:
                files += 1
        except OSError:
            continue
    return total, pages, files


class HttrackEngine(Engine):
    """Mirrors a website with ``httrack``."""

    id = EngineId.HTTRACK
    name = "HTTrack"
    install_hint = "Install the `httrack` package."

    def __init__(self, executable: str | None = None) -> None:
        self._exe = executable

    def executable(self) -> str | None:
        return self._exe or find_executable("httrack")

    def site_dir(self, ctx: EngineContext) -> Path:
        """Per-job output directory named after the host."""
        host = urlsplit(ctx.record.url).hostname or "website"
        return ctx.work_dir / sanitize_filename(host, default="website")

    def build_command(self, ctx: EngineContext, exe: str | None = None, site: Path | None = None) -> list[str]:
        """Return the HTTrack argument vector (URL validated as http/https by the router)."""
        opts = ctx.options
        url = ctx.record.url
        if urlsplit(url).scheme not in ("http", "https"):
            raise EngineError("Website downloads need an http or https link.")
        depth = 1 if opts.web_mode == WebMode.SINGLE.value else max(1, min(_MAX_DEPTH, int(opts.max_depth)))
        max_pages = 1 if opts.web_mode == WebMode.SINGLE.value else max(1, int(opts.max_pages))
        max_bytes = max(1, int(opts.max_disk_mb)) * 1024 * 1024
        cmd = [
            exe or self.require(), url, "-O", str(site or self.site_dir(ctx)),
            f"-r{depth}", f"-#L{max_pages}", f"-M{max_bytes}",
            "-s2",                     # ALWAYS obey robots.txt
            "-c4", "-q", "-T25", "-R2", "-F", USER_AGENT,
            "-e" if opts.follow_external else "-a",
        ]
        cmd = [c for c in cmd if c]
        limit = ctx.speed_limit_bytes()
        if limit:
            cmd.append(f"-A{limit}")
        proxy = ctx.settings.get("proxy_url")
        if proxy:
            parts = urlsplit(proxy)
            if parts.scheme in ("http", "https") and parts.hostname:
                cmd += ["-P", f"{parts.hostname}:{parts.port or 8080}"]
        return cmd

    def run(self, ctx: EngineContext) -> None:
        self.run_to(ctx, self.site_dir(ctx))

    def run_to(self, ctx: EngineContext, site: Path) -> None:
        """Mirror into ``site`` (used by the adaptive website engine). Stalled runs are aborted."""
        cmd = self.build_command(ctx, site=site)
        site.mkdir(parents=True, exist_ok=True)
        host = urlsplit(ctx.record.url).hostname or site.name
        max_bytes = max(1, int(ctx.options.max_disk_mb)) * 1024 * 1024
        max_pages = 1 if ctx.options.web_mode == WebMode.SINGLE.value else max(1, int(ctx.options.max_pages))
        now = time.monotonic()
        st = {"last": 0.0, "size": 0, "grew": now, "t": now}
        ctx.report(Progress(title=host, activity="starting HTTrack…"))

        def tick() -> None:
            t = time.monotonic()
            if t - st["last"] < 1.5:
                return
            st["last"] = t
            size, pages, files = dir_stats(site)
            if size > st["size"]:
                st["grew"] = t
            speed = max(0.0, (size - st["size"]) / max(0.001, t - st["t"]))
            st["size"], st["t"] = size, t
            ctx.report(Progress(downloaded=size, speed=speed, percent=min(max(size / max_bytes, pages / max_pages), 0.99),
                                title=host, activity=f"{pages} pages, {files} files · HTTrack"))
            stalled = t - st["grew"]
            if stalled > (STALL_NO_PAGES if pages == 0 else STALL_WITH_PAGES):
                raise EngineError(f"HTTrack made no progress for {int(stalled)} s (the site may block it or be very slow).")

        code, tail = run_process(cmd, lambda _line: None, ctx.control, env=ctx.proxy_env(), tick=tick)
        if code != 0:
            detail = tail[-1] if tail else "HTTrack failed"
            raise EngineError(f"HTTrack stopped with an error: {detail}", retryable=False)
        size, pages, files = dir_stats(site)
        if pages == 0:
            raise EngineError("No pages were downloaded. The site may block crawlers (robots.txt) or be unreachable.",
                              retryable=False)
        ctx.report(Progress(downloaded=size, total=size, percent=1.0, activity=f"{pages} pages, {files} files"))
