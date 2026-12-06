# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Adaptive website engine: picks and chains the best technique for each site.

Techniques, in the order the *automatic* plan tries them:

1. **HTTrack**: fast and proven for classic static sites (used when installed).
2. **Built-in crawler**: handles redirects, cookies, gzip, srcset/lazy-load/CSS assets, sitemaps,
   odd URLs, resume, and rewrites links for offline use.
3. **JavaScript rendering**: the built-in crawler driving a headless Chromium-family browser,
   for single-page apps whose content only exists after scripts run.

A site that is clearly JavaScript-driven goes straight to rendering. If a technique produces
nothing (or a single page although the site has many), the next one is tried and the best result kept.
robots.txt is always honoured; sites that require a login or block automated clients are reported
clearly instead of being worked around.
"""

from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from cud.core.models import EngineId, WebMode
from cud.core.paths import sanitize_filename
from cud.engines.base import Engine, EngineContext, EngineError, Progress
from cud.engines.httrack_engine import HttrackEngine
from cud.engines.webcrawler import (
    CrawlConfig, CrawlError, SiteCrawler, SiteProbe, count_html_pages, find_browser, probe_site,
)

_LABELS = {"httrack": "HTTrack", "builtin": "built-in crawler", "browser": "JavaScript rendering"}


class WebsiteEngine(Engine):
    """Offline website copies using the most suitable technique."""

    id = EngineId.WEBSITE
    name = "Website mirror"
    install_hint = ""

    def __init__(self, httrack: HttrackEngine | None = None, browser: str | None = None) -> None:
        self.httrack = httrack or HttrackEngine()
        self._browser = browser

    # The built-in crawler only needs Python, so this engine is always available.
    def executable(self) -> str | None:
        return sys.executable

    def version(self) -> str | None:
        parts = ["built-in crawler"]
        if self.httrack.is_available():
            parts.append("HTTrack")
        if self.browser():
            parts.append("browser rendering")
        return ", ".join(parts)

    def browser(self) -> str | None:
        """Chromium-family browser used for JavaScript rendering, if any."""
        return self._browser or find_browser()

    # ---- planning ------------------------------------------------------------
    def plan(self, technique: str, single: bool, probe: SiteProbe) -> list[str]:
        """Ordered list of techniques to try."""
        have_http, have_browser = self.httrack.is_available(), bool(self.browser())
        if technique == "httrack":
            return ["httrack", "builtin"] if have_http else ["builtin"]
        if technique == "builtin":
            return ["builtin"]
        if technique == "browser":
            return ["browser"] if have_browser else ["builtin"]
        if probe.spa:
            return ["browser", "builtin"] if have_browser else ["builtin"]
        if single:
            return ["builtin"] + (["browser"] if have_browser else [])
        order = (["httrack"] if have_http else []) + ["builtin"]
        return order + (["browser"] if have_browser else [])

    # ---- run ----------------------------------------------------------------------
    def run(self, ctx: EngineContext) -> None:
        url = ctx.record.url
        if urlsplit(url).scheme not in ("http", "https"):
            raise EngineError("Website downloads need an http or https link.")
        opts = ctx.options
        host = urlsplit(url).hostname or "website"
        site_name = sanitize_filename(host, default="website")
        ctx.report(Progress(title=host, activity="checking the site…"))
        probe = probe_site(url, ctx.control, ctx.settings.get("proxy_url") or "")
        if not probe.robots_ok:
            raise EngineError("This site's robots.txt does not allow automated downloading, so CUD will not copy it.")
        if not probe.reachable:
            if probe.status in (401, 403):
                raise EngineError(f"The site refused access (HTTP {probe.status}). It needs a login or blocks automated "
                                  "clients, and CUD does not bypass site restrictions.")
            if probe.status == 404:
                raise EngineError("The page was not found (HTTP 404). Check the address.")
            raise EngineError(f"The site could not be reached: {probe.error or 'no response'}", retryable=probe.status in (0, 429, 500, 502, 503, 504))

        single = opts.web_mode == WebMode.SINGLE.value
        steps = self.plan(opts.web_technique, single, probe)
        attempts_root = ctx.work_dir / ".cud-attempts"
        best: tuple[int, Path] | None = None
        failures: list[str] = []
        for index, step in enumerate(steps):
            ctx.control.raise_if_stopped()
            target = attempts_root / step
            ctx.report(Progress(title=host, activity=f"{_LABELS[step]}…"))
            try:
                pages = self._attempt(step, ctx, url, target / site_name, host)
            except EngineError as exc:
                failures.append(f"{_LABELS[step]}: {exc.message}")
                continue
            except CrawlError as exc:
                failures.append(f"{_LABELS[step]}: {exc.message}")
                if not exc.retryable and index == len(steps) - 1 and best is None:
                    raise EngineError(exc.message, retryable=False) from exc
                continue
            if best is None or pages > best[0]:
                best = (pages, target / site_name)
            # good enough? a single page is only acceptable if the site really is one page
            if pages > 1 or single or probe.page_links <= 3:
                break
            failures.append(f"{_LABELS[step]}: only {pages} page found; trying another technique")
        if best is None or best[0] == 0:
            detail = "; ".join(failures) or "nothing was downloaded"
            raise EngineError(f"The website could not be copied ({detail}).", retryable=False)
        final = ctx.work_dir / site_name
        if final.exists():
            shutil.rmtree(final, ignore_errors=True)
        shutil.move(str(best[1]), str(final))
        shutil.rmtree(attempts_root, ignore_errors=True)
        ctx.report(Progress(percent=1.0, title=host, activity=f"{best[0]} pages"))

    def _attempt(self, step: str, ctx: EngineContext, url: str, site_dir: Path, host: str) -> int:
        site_dir.parent.mkdir(parents=True, exist_ok=True)
        if step == "httrack":
            self.httrack.run_to(ctx, site_dir)
            return count_html_pages(site_dir)
        opts = ctx.options
        single = opts.web_mode == WebMode.SINGLE.value
        cfg = CrawlConfig(
            start_url=url, out_dir=site_dir, max_depth=int(opts.max_depth), max_pages=int(opts.max_pages),
            max_bytes=max(1, int(opts.max_disk_mb)) * 1024 * 1024, single_page=single,
            follow_external=bool(opts.follow_external), render=(step == "browser"),
            limit_bps=ctx.speed_limit_bytes(), proxy=ctx.settings.get("proxy_url") or "",
            browser=self.browser() if step == "browser" else None)
        max_bytes = cfg.max_bytes

        meter = {"t": time.monotonic(), "bytes": 0, "speed": 0.0}

        def progress(result, current: str) -> None:
            now = time.monotonic()
            if now - meter["t"] >= 1.0:
                meter["speed"] = max(0.0, (result.bytes - meter["bytes"]) / (now - meter["t"]))
                meter["t"], meter["bytes"] = now, result.bytes
            fraction = max(result.bytes / max_bytes, result.pages / max(1, cfg.max_pages if not single else 1))
            where = urlsplit(current).path or "/" if current else ""
            if result.pages == 0 and result.files == 0:
                activity = f"connecting… ({result.requests} request{'s' if result.requests != 1 else ''})"
            else:
                activity = f"{result.pages} pages, {result.files} files"
            if where:
                activity += f" · {where[:40]}"
            ctx.report(Progress(downloaded=result.bytes, speed=meter["speed"], percent=min(fraction, 0.99),
                                title=host, activity=activity))

        crawler = SiteCrawler(cfg, ctx.control, progress)
        result = crawler.run()
        return result.pages
