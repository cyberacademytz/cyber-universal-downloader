# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Adaptive built-in website crawler used for offline copies.

Why it exists: classic mirroring tools struggle with modern sites. This crawler adds
  * optional JavaScript rendering through a headless Chromium-family browser (single-page apps),
  * sitemap discovery, srcset/lazy-load/CSS/@import asset discovery, redirects, cookies, gzip,
  * robust local file naming (query strings, case collisions, odd characters, long names),
  * a second pass that rewrites every link so the copy works offline,
  * a resumable manifest, disk/page/depth limits and polite request pacing.

It always honours robots.txt (RFC 9309 rules) and never sends credentials; it does not try to get
around logins, paywalls, bot protection or rate limits.
"""

from __future__ import annotations

import gzip
import hashlib
import http.cookiejar
import json
import logging
import mimetypes
import os
import posixpath
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
import zlib
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

from cud.engines.base import JobControl

log = logging.getLogger(__name__)
USER_AGENT = "CUD/1.0 (+https://www.tca.ac.tz)"
ROBOT_TOKEN = "cud"
HTML_TYPES = ("text/html", "application/xhtml+xml")
_TRACKERS = ("google-analytics.com", "googletagmanager.com", "doubleclick.net", "googlesyndication.com",
             "facebook.net", "hotjar.com", "clarity.ms", "scorecardresearch.com", "segment.io")
_SKIP_PREFIXES = ("#", "javascript:", "mailto:", "tel:", "data:", "blob:", "about:", "sms:", "whatsapp:")
_MEDIA_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".svg", ".ico", ".bmp", ".mp4", ".webm",
               ".mp3", ".ogg", ".woff", ".woff2", ".ttf", ".otf", ".css", ".js")
_DYNAMIC_EXTS = (".php", ".asp", ".aspx", ".jsp", ".cgi", ".cfm", ".do", ".action")
BROWSER_NAMES = ("brave-browser", "brave", "chromium", "chromium-browser", "google-chrome",
                 "google-chrome-stable", "chrome", "microsoft-edge", "microsoft-edge-stable")


class CrawlError(Exception):
    """Fatal crawl failure with a user-facing message."""

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------
def normalize(url: str) -> str | None:
    """Canonical form of an http(s) URL (no fragment, lower-case host, default port removed)."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower()
    port = parts.port
    netloc = host if port in (None, 80 if scheme == "http" else 443) else f"{host}:{port}"
    if ":" in host:  # IPv6 literal
        netloc = f"[{host}]" + (f":{port}" if port not in (None, 80, 443) else "")
    path = re.sub(r"\s", "%20", parts.path) or "/"
    return urlunsplit((scheme, netloc, path, re.sub(r"\s", "%20", parts.query), ""))


def host_key(url: str) -> str:
    """Host without a leading ``www.`` (so example.com and www.example.com are one site)."""
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def is_tracker(url: str) -> bool:
    """True for analytics/advertising hosts that are useless in an offline copy."""
    host = (urlsplit(url).hostname or "").lower()
    return any(host == t or host.endswith("." + t) for t in _TRACKERS)


def find_browser() -> str | None:
    """Locate a Chromium-family browser able to render JavaScript headlessly."""
    for name in BROWSER_NAMES:
        found = shutil.which(name)
        if found:
            return found
    return None


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
_CSS_URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)\s'"]*))\s*\)""", re.I)
_CSS_IMPORT = re.compile(r"""@import\s+(?:"([^"]+)"|'([^']+)')""", re.I)
_META_REFRESH = re.compile(r"""url\s*=\s*['"]?([^'";]+)""", re.I)
_SRCSET = re.compile(r"""\s*([^\s,][^\s]*)(?:\s+[^,]+)?\s*(?:,|$)""")


def css_urls(text: str) -> Iterator[str]:
    """Yield every url(...) and @import target found in CSS text."""
    for match in _CSS_URL.finditer(text):
        value = next((g for g in match.groups() if g), "")
        if value:
            yield value.strip()
    for match in _CSS_IMPORT.finditer(text):
        yield next(g for g in match.groups() if g).strip()


def parse_srcset(value: str) -> list[str]:
    """URLs of a srcset attribute value."""
    return [m.group(1) for m in _SRCSET.finditer(value or "") if not m.group(1).startswith("data:")]


class LinkParser(HTMLParser):
    """Collects page links and page requisites. ``links`` holds ``(raw_url, is_page)``."""

    _ASSET_REL = {"stylesheet", "icon", "shortcut", "apple-touch-icon", "apple-touch-icon-precomposed",
                  "preload", "prefetch", "modulepreload", "manifest", "mask-icon", "image_src"}
    _PAGE_REL = {"next", "prev", "previous", "start", "index"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, bool]] = []
        self.base: str | None = None
        self.nofollow = False
        self._in_style = False
        self._css: list[str] = []

    def _add(self, raw: str | None, page: bool) -> None:
        raw = (raw or "").strip()
        if raw and not raw.lower().startswith(_SKIP_PREFIXES):
            self.links.append((raw, page))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag in ("a", "area"):
            self._add(a.get("href"), True)
        elif tag in ("iframe", "frame"):
            self._add(a.get("src"), True)
        elif tag == "link":
            rel = set(a.get("rel", "").lower().split())
            if rel & self._ASSET_REL:
                self._add(a.get("href"), False)
            elif rel & self._PAGE_REL:
                self._add(a.get("href"), True)
        elif tag == "base" and a.get("href"):
            self.base = a["href"].strip()
        elif tag == "meta":
            if a.get("http-equiv", "").lower() == "refresh":
                m = _META_REFRESH.search(a.get("content", ""))
                if m:
                    self._add(m.group(1), True)
            if a.get("name", "").lower() == "robots" and "nofollow" in a.get("content", "").lower():
                self.nofollow = True
        elif tag == "style":
            self._in_style = True
        for key in ("src", "poster", "data", "background"):
            if tag not in ("iframe", "frame") and a.get(key) and tag != "a":
                self._add(a[key], False)
        for key in ("srcset", "data-srcset"):
            for url in parse_srcset(a.get(key, "")):
                self._add(url, False)
        for key, value in a.items():
            if key.startswith("data-") and key != "data-srcset" and value.lower().split("?")[0].endswith(_MEDIA_EXTS):
                self._add(value, False)
        if a.get("style"):
            for url in css_urls(a["style"]):
                self._add(url, False)

    def handle_endtag(self, tag: str) -> None:
        if tag == "style":
            self._in_style = False
            for url in css_urls("".join(self._css)):
                self._add(url, False)
            self._css = []

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self._css.append(data)


def decode_body(body: bytes, content_type: str = "") -> tuple[str, str]:
    """Decode a document using the declared or sniffed charset. Returns ``(text, encoding)``."""
    charset = ""
    m = re.search(r"charset=([\w-]+)", content_type, re.I)
    if m:
        charset = m.group(1)
    else:
        m = re.search(rb"""<meta[^>]+charset\s*=\s*["']?([\w-]+)""", body[:4096], re.I)
        if m:
            charset = m.group(1).decode("ascii", "ignore")
    for enc in (charset, "utf-8", "latin-1"):
        if not enc:
            continue
        try:
            return body.decode(enc), enc
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", "replace"), "utf-8"


def visible_text_length(html: str) -> int:
    """Rough length of the human-visible text of an HTML document."""
    html = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1\s*>", " ", html)
    return len(re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]+>", " ", html)).strip())


def looks_like_spa(html: str) -> bool:
    """Heuristic: the HTML shell is (nearly) empty and content is built by JavaScript."""
    text = visible_text_length(html)
    shell = re.search(r"""(?i)id\s*=\s*["'](root|app|__next|__nuxt|svelte|q-app)["']|ng-app|data-reactroot""", html)
    scripts = len(re.findall(r"(?i)<script\b", html))
    noscript = re.search(r"(?is)<noscript[^>]*>[^<]*(enable|requires?)[^<]*javascript", html)
    return bool((text < 250 and (shell or noscript)) or (text < 120 and scripts >= 3))


# ---------------------------------------------------------------------------
# Networking
# ---------------------------------------------------------------------------
@dataclass
class FetchResult:
    """Outcome of one HTTP GET."""

    url: str
    final_url: str = ""
    status: int = 0
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error and 200 <= self.status < 400


class Fetcher:
    """Polite HTTP client: pacing, retries, gzip, in-memory cookies, optional proxy and speed limit."""

    def __init__(self, control: JobControl | None = None, timeout: float = 25.0, proxy: str = "",
                 min_interval: float = 0.15, limit_bps: int = 0, user_agent: str = USER_AGENT) -> None:
        handlers: list[urllib.request.BaseHandler] = [
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())]
        if proxy:
            handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        self._opener = urllib.request.build_opener(*handlers)
        self.control = control or JobControl()
        self.timeout = timeout
        self.min_interval = min_interval
        self.limit_bps = limit_bps
        self.user_agent = user_agent
        self._lock = threading.Lock()
        self._next = 0.0

    def _pace(self) -> None:
        with self._lock:
            now = time.monotonic()
            wait_for = max(0.0, self._next - now)
            self._next = max(now, self._next) + self.min_interval
        if wait_for:
            self.control.sleep(wait_for)

    def get(self, url: str, max_bytes: int = 50 * 1024 * 1024, retries: int = 2) -> FetchResult:
        """GET ``url``; never raises for HTTP/network problems (see ``FetchResult.error``)."""
        result = FetchResult(url=url)
        for attempt in range(retries + 1):
            self.control.raise_if_stopped()
            self._pace()
            request = urllib.request.Request(url, headers={
                "User-Agent": self.user_agent, "Accept-Encoding": "gzip, deflate", "Accept-Language": "en,*;q=0.5",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
            try:
                with self._opener.open(request, timeout=self.timeout) as resp:
                    return self._read(url, resp, resp.status, max_bytes)
            except urllib.error.HTTPError as exc:
                result = FetchResult(url=url, final_url=exc.geturl() or url, status=exc.code,
                                     headers={k.lower(): v for k, v in exc.headers.items()}, error=f"HTTP {exc.code}")
                if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                    retry_after = exc.headers.get("Retry-After", "")
                    self.control.sleep(min(20.0, float(retry_after)) if retry_after.isdigit() else 1.5 * (attempt + 1))
                    continue
                return result
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError) as exc:
                result = FetchResult(url=url, error=f"{getattr(exc, 'reason', exc)}")
                if attempt < retries:
                    self.control.sleep(1.5 * (attempt + 1))
                    continue
        return result

    def _read(self, url: str, resp, status: int, max_bytes: int) -> FetchResult:
        headers = {k.lower(): v for k, v in resp.headers.items()}
        chunks: list[bytes] = []
        size = 0
        while True:
            self.control.raise_if_stopped()
            chunk = resp.read(64 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                return FetchResult(url=url, final_url=resp.geturl(), status=status, headers=headers,
                                   error="file too large")
            chunks.append(chunk)
            if self.limit_bps:
                time.sleep(len(chunk) / self.limit_bps)
        body = b"".join(chunks)
        encoding = headers.get("content-encoding", "").lower()
        try:
            if encoding == "gzip" or body[:2] == b"\x1f\x8b":
                body = gzip.decompress(body)
            elif encoding == "deflate":
                try:
                    body = zlib.decompress(body)
                except zlib.error:
                    body = zlib.decompress(body, -zlib.MAX_WBITS)
        except (OSError, zlib.error, EOFError):
            pass
        return FetchResult(url=url, final_url=resp.geturl(), status=status, headers=headers, body=body)


class Robots:
    """robots.txt policy per origin (RFC 9309 behaviour for missing/unavailable files)."""

    def __init__(self, fetcher: Fetcher) -> None:
        self._fetcher = fetcher
        self._cache: dict[str, tuple[urllib.robotparser.RobotFileParser | None, bool, list[str]]] = {}
        self._lock = threading.Lock()

    def _load(self, url: str):
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        with self._lock:
            if origin in self._cache:
                return self._cache[origin]
        res = self._fetcher.get(origin + "/robots.txt", max_bytes=1024 * 1024, retries=1)
        parser: urllib.robotparser.RobotFileParser | None = None
        disallow_all = False
        sitemaps: list[str] = []
        if res.ok and res.status == 200:
            text, _ = decode_body(res.body, res.headers.get("content-type", ""))
            parser = urllib.robotparser.RobotFileParser()
            parser.parse(text.splitlines())
            sitemaps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", text)
        elif res.status >= 500:
            disallow_all = True      # server error: assume everything is disallowed
        entry = (parser, disallow_all, sitemaps)
        with self._lock:
            self._cache[origin] = entry
        return entry

    def allowed(self, url: str) -> bool:
        """May ``url`` be fetched by this crawler?"""
        parser, disallow_all, _ = self._load(url)
        if disallow_all:
            return False
        return True if parser is None else parser.can_fetch(ROBOT_TOKEN, url)

    def crawl_delay(self, url: str) -> float:
        """Requested delay between requests (seconds, capped at 10)."""
        parser, _, _ = self._load(url)
        if parser is None:
            return 0.0
        delay = parser.crawl_delay(ROBOT_TOKEN) or parser.crawl_delay("*") or 0
        return min(10.0, float(delay))

    def sitemaps(self, url: str) -> list[str]:
        """Sitemap URLs declared in robots.txt."""
        return self._load(url)[2]


# ---------------------------------------------------------------------------
# Headless browser rendering
# ---------------------------------------------------------------------------
class BrowserRenderer:
    """Renders a URL to its post-JavaScript DOM with ``<browser> --headless --dump-dom``."""

    def __init__(self, executable: str, control: JobControl, user_agent: str = USER_AGENT, proxy: str = "",
                 timeout: float = 60.0, budget_ms: int = 9000, slots: int = 2) -> None:
        self.exe = executable
        self.control = control
        self.user_agent = user_agent
        self.proxy = proxy
        self.timeout = timeout
        self.budget_ms = budget_ms
        self._slots = threading.Semaphore(slots)

    def command(self, url: str, profile: str) -> list[str]:
        """Argument vector (never a shell string)."""
        cmd = [self.exe, "--headless", "--disable-gpu", "--hide-scrollbars", "--mute-audio",
               "--no-first-run", "--disable-extensions", f"--user-agent={self.user_agent}",
               f"--user-data-dir={profile}", f"--virtual-time-budget={self.budget_ms}", "--dump-dom"]
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            cmd.append("--no-sandbox")
        if self.proxy:
            cmd.append(f"--proxy-server={self.proxy}")
        return cmd + [url]

    def render(self, url: str) -> str | None:
        """Return the rendered, script-free HTML snapshot or ``None`` if rendering failed."""
        with self._slots, tempfile.TemporaryDirectory(prefix="cud-browser-") as profile:
            proc = subprocess.Popen(self.command(url, profile), stdin=subprocess.DEVNULL,  # noqa: S603
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
            deadline = time.monotonic() + self.timeout
            out = b""
            try:
                while True:
                    try:
                        out, _ = proc.communicate(timeout=0.5)
                        break
                    except subprocess.TimeoutExpired:
                        if self.control.should_stop or time.monotonic() > deadline:
                            proc.kill()
                            proc.communicate()
                            self.control.raise_if_stopped()
                            return None
            finally:
                if proc.poll() is None:
                    proc.kill()
        html = out.decode("utf-8", "replace").strip()
        if "<html" not in html.lower():
            return None
        return snapshot(html)


def snapshot(dom: str) -> str:
    """Turn a rendered DOM into a static page: scripts are removed, their work is already in the DOM."""
    dom = re.sub(r"(?is)<script\b.*?</script\s*>", "", dom)
    dom = re.sub(r"(?is)<noscript\b.*?</noscript\s*>", "", dom)
    dom = re.sub(r"(?i)<link\b[^>]*rel\s*=\s*[\"']?(modulepreload|preload)[^>]*as\s*=\s*[\"']?script[^>]*>", "", dom)
    if not dom.lstrip().lower().startswith("<!doctype"):
        dom = "<!DOCTYPE html>\n" + dom
    return dom


# ---------------------------------------------------------------------------
# Local naming
# ---------------------------------------------------------------------------
_BAD = re.compile(r'[<>:"\\|?*\x00-\x1f\x7f]')


def _segment(seg: str) -> str:
    seg = _BAD.sub("_", unquote(seg)).strip().rstrip(". ")
    if seg in ("", ".", ".."):
        return "_"
    if len(seg.encode()) > 100:
        digest = hashlib.sha1(seg.encode()).hexdigest()[:8]
        seg = seg.encode()[:80].decode("utf-8", "ignore") + "-" + digest
    return seg


class PathMap:
    """Deterministic, collision-free mapping of URLs to relative file paths."""

    def __init__(self, main_host: str) -> None:
        self.main_host = main_host
        self._used: dict[str, str] = {}
        self._by_url: dict[str, str] = {}
        self._lock = threading.Lock()

    def preload(self, url: str, rel: str) -> None:
        with self._lock:
            self._by_url[url] = rel
            self._used[rel.lower()] = url

    def assign(self, url: str, content_type: str = "") -> str:
        """Relative POSIX path (below the site folder) for ``url``."""
        with self._lock:
            if url in self._by_url:
                return self._by_url[url]
            parts = urlsplit(url)
            prefix = [] if host_key(url) == self.main_host else ["_external", _segment(parts.netloc.replace(":", "_"))]
            path = parts.path or "/"
            segs = [s for s in path.split("/")]
            if path.endswith("/") or segs[-1] == "":
                segs = segs[:-1] + ["index"]
            segs = [_segment(s) for s in segs if s != ""] or ["index"]
            name = segs[-1]
            stem, ext = posixpath.splitext(name)
            is_html = content_type in HTML_TYPES or (not content_type and ext.lower() in (".html", ".htm"))
            if parts.query:
                stem += "__" + hashlib.sha1(parts.query.encode()).hexdigest()[:8]
            if is_html:
                if ext.lower() in _DYNAMIC_EXTS or ext == "":
                    ext = ".html"
                elif ext.lower() not in (".html", ".htm"):
                    stem, ext = stem + ext.replace(".", "_"), ".html"
            elif not ext:
                ext = mimetypes.guess_extension(content_type or "") or ".bin"
            segs[-1] = stem + ext
            rel = "/".join(prefix + segs)
            if rel.lower() in self._used and self._used[rel.lower()] != url:
                digest = hashlib.sha1(url.encode()).hexdigest()[:6]
                rel = "/".join(prefix + segs[:-1] + [f"{stem}-{digest}{ext}"])
            self._used[rel.lower()] = url
            self._by_url[url] = rel
            return rel


# ---------------------------------------------------------------------------
# Crawler
# ---------------------------------------------------------------------------
@dataclass
class CrawlConfig:
    """Everything the crawler needs; mirrors the options of the UI."""

    start_url: str
    out_dir: Path
    max_depth: int = 2
    max_pages: int = 200
    max_bytes: int = 500 * 1024 * 1024
    single_page: bool = False
    follow_external: bool = False
    render: bool = False
    delay: float = 0.15
    timeout: float = 25.0
    workers: int = 4
    limit_bps: int = 0
    proxy: str = ""
    browser: str | None = None


@dataclass
class CrawlResult:
    """Summary of a finished crawl."""

    pages: int = 0
    files: int = 0
    bytes: int = 0
    truncated: bool = False
    errors: list[str] = field(default_factory=list)
    rendered: bool = False
    requests: int = 0
    current: str = ""


@dataclass
class _Outcome:
    url: str
    entry: dict | None = None
    error: str = ""
    status: int = 0
    skipped: str = ""
    depth: int = 0


class SiteCrawler:
    """Breadth-first, budgeted crawl that writes a browsable offline copy."""

    def __init__(self, cfg: CrawlConfig, control: JobControl | None = None,
                 on_progress: Callable[[CrawlResult, str], None] | None = None,
                 fetcher: Fetcher | None = None, renderer: BrowserRenderer | None = None) -> None:
        self.cfg = cfg
        self.control = control or JobControl()
        self.on_progress = on_progress or (lambda _r, _u: None)
        start = normalize(cfg.start_url)
        if start is None:
            raise CrawlError("This is not a valid web address.")
        self.start = start
        self.main_host = host_key(start)
        self.fetcher = fetcher or Fetcher(self.control, cfg.timeout, cfg.proxy, cfg.delay,
                                          int(cfg.limit_bps / max(1, cfg.workers)) if cfg.limit_bps else 0)
        self.robots = Robots(self.fetcher)
        self.renderer = renderer
        if renderer is None and cfg.render and cfg.browser:
            self.renderer = BrowserRenderer(cfg.browser, self.control, proxy=cfg.proxy)
        self.paths = PathMap(self.main_host)
        self.entries: dict[str, dict] = {}
        self.alias: dict[str, str] = {}
        self.seen: set[str] = set()
        self.frontier: deque[tuple[str, int, bool]] = deque()
        self.lock = threading.RLock()
        self.result = CrawlResult()
        self._variants: dict[str, int] = defaultdict(int)
        self._start_error: _Outcome | None = None
        self.manifest = cfg.out_dir.parent / f".cud-crawl-{cfg.out_dir.name}.json"

    # ---- queueing --------------------------------------------------------------
    def _same_site(self, url: str) -> bool:
        return host_key(url) == self.main_host

    def _enqueue(self, raw: str, depth: int, is_page: bool, force: bool = False) -> None:
        url = normalize(raw)
        if url is None or len(url) > 2000 or is_tracker(url):
            return
        with self.lock:
            if url in self.seen or url in self.alias:
                return
            if is_page and not force:
                if self.cfg.single_page or depth > self.cfg.max_depth:
                    return
                if not self._same_site(url) and not self.cfg.follow_external:
                    return
                key = urlsplit(url)._replace(query="").geturl()
                self._variants[key] += 1
                if self._variants[key] > 25:      # calendar / faceted-search trap guard
                    return
            self.seen.add(url)
            self.frontier.append((url, depth, is_page))

    # ---- one URL -----------------------------------------------------------------
    def _write(self, rel: str, data: bytes) -> str:
        target = self.cfg.out_dir / rel
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            return rel
        except (NotADirectoryError, IsADirectoryError, FileExistsError):
            alt = f"_conflicts/{hashlib.sha1(rel.encode()).hexdigest()[:10]}{posixpath.splitext(rel)[1]}"
            (self.cfg.out_dir / alt).parent.mkdir(parents=True, exist_ok=True)
            (self.cfg.out_dir / alt).write_bytes(data)
            return alt

    def _process(self, item: tuple[str, int, bool]) -> _Outcome:
        url, depth, is_page = item
        self.control.raise_if_stopped()
        if not self.robots.allowed(url):
            log.info("robots.txt disallows %s", url)
            return _Outcome(url, skipped="robots.txt", depth=depth)
        delay = self.robots.crawl_delay(url)
        if delay > self.fetcher.min_interval:
            self.fetcher.min_interval = delay
        budget = max(1024, self.cfg.max_bytes - self.result.bytes)
        self.result.requests += 1
        self.result.current = url
        res = self.fetcher.get(url, max_bytes=min(budget, 200 * 1024 * 1024))
        if not res.ok:
            log.warning("fetch failed %s -> %s", url, res.error or res.status)
            return _Outcome(url, error=res.error or f"HTTP {res.status}", status=res.status, depth=depth)
        final = normalize(res.final_url) or url
        if final != url and not self.robots.allowed(final):
            return _Outcome(url, skipped="robots.txt", depth=depth)
        ctype = res.headers.get("content-type", "").split(";")[0].strip().lower()
        sniff = res.body[:512].lstrip().lower()
        is_html = ctype in HTML_TYPES or (not ctype and (sniff.startswith(b"<!doctype html") or sniff.startswith(b"<html")))
        body = res.body
        rendered = False
        if is_html and is_page and self.renderer is not None:
            dom = self.renderer.render(final)
            if dom:
                body, rendered = dom.encode("utf-8"), True
                ctype = "text/html"
        links: list[list] = []
        title_enc = "utf-8"
        if is_html:
            text, title_enc = decode_body(body, res.headers.get("content-type", ""))
            if rendered:
                title_enc = "utf-8"
            if is_page:
                parser = LinkParser()
                try:
                    parser.feed(text)
                except Exception:  # malformed markup must never stop the crawl
                    pass
                base = urljoin(final, parser.base) if parser.base else final
                for raw, page in parser.links:
                    absolute = normalize(urljoin(base, raw))
                    if absolute and not (parser.nofollow and page):
                        links.append([absolute, page])
        elif ctype == "text/css" or urlsplit(final).path.lower().endswith(".css"):
            text, title_enc = decode_body(body, res.headers.get("content-type", ""))
            links = [[a, False] for a in (normalize(urljoin(final, u)) for u in css_urls(text)) if a]
        with self.lock:
            existing = self.entries.get(final)
            rel = self.paths.assign(final, "text/html" if is_html else ctype)
        if existing is None:
            rel = self._write(rel, body)
        entry = {"path": rel, "ctype": "text/html" if is_html else ctype, "page": bool(is_html and is_page),
                 "depth": depth, "links": links, "final": final, "bytes": len(body), "enc": title_enc,
                 "rendered": rendered}
        return _Outcome(url, entry=entry, status=res.status, depth=depth)

    # ---- sitemaps ------------------------------------------------------------------
    def _seed_sitemaps(self) -> None:
        if self.cfg.single_page:
            return
        origin = "{0.scheme}://{0.netloc}".format(urlsplit(self.start))
        queue = list(dict.fromkeys(self.robots.sitemaps(self.start) + [origin + "/sitemap.xml"]))
        seen_maps: set[str] = set()
        added = 0
        while queue and len(seen_maps) < 12 and added < self.cfg.max_pages * 2:
            sitemap = normalize(queue.pop(0))
            if not sitemap or sitemap in seen_maps or not self._same_site(sitemap):
                continue
            seen_maps.add(sitemap)
            res = self.fetcher.get(sitemap, max_bytes=20 * 1024 * 1024, retries=0)
            if not res.ok:
                continue
            text = res.body.decode("utf-8", "replace")
            for loc in re.findall(r"(?is)<loc>\s*(?:<!\[CDATA\[)?\s*(.*?)\s*(?:\]\]>)?\s*</loc>", text):
                loc = loc.replace("&amp;", "&")
                if loc.lower().split("?")[0].endswith((".xml", ".xml.gz")):
                    queue.append(loc)
                else:
                    before = len(self.frontier)
                    self._enqueue(loc, 1, True)
                    added += len(self.frontier) - before

    # ---- manifest (resume) ---------------------------------------------------------
    def _save_manifest(self) -> None:
        with self.lock:
            data = {"entries": self.entries, "alias": self.alias, "rewritten": False}
        try:
            self.manifest.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.manifest.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(self.manifest)
        except OSError:
            pass

    def _load_manifest(self) -> bool:
        try:
            data = json.loads(self.manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if data.get("rewritten"):
            return False
        for url, entry in data.get("entries", {}).items():
            if (self.cfg.out_dir / entry["path"]).is_file():
                self.entries[url] = entry
                self.seen.add(url)
                self.paths.preload(url, entry["path"])
        self.alias.update(data.get("alias", {}))
        for url, entry in list(self.entries.items()):
            self._count(entry)
            for link, page in entry.get("links", []):
                self._enqueue(link, entry["depth"] + 1 if page else entry["depth"], page)
        return bool(self.entries)

    def _count(self, entry: dict) -> None:
        self.result.bytes += entry["bytes"]
        if entry["page"]:
            self.result.pages += 1
        else:
            self.result.files += 1

    # ---- main loop -----------------------------------------------------------------
    def run(self) -> CrawlResult:
        """Crawl, then rewrite links. Raises :class:`CrawlError` if the start page cannot be fetched."""
        self.cfg.out_dir.mkdir(parents=True, exist_ok=True)
        resumed = self._load_manifest()
        if not resumed:
            self._enqueue(self.start, 0, True, force=True)
        pool = ThreadPoolExecutor(max_workers=max(1, self.cfg.workers), thread_name_prefix="cud-crawl")
        inflight: dict = {}
        completed = 0
        last_activity = time.monotonic()
        log.info("crawl start %s depth=%s pages=%s render=%s", self.start, self.cfg.max_depth, self.cfg.max_pages, self.cfg.render)
        seeded = resumed
        try:
            while True:
                self.control.raise_if_stopped()
                while self.frontier and len(inflight) < self.cfg.workers:
                    if self.result.bytes >= self.cfg.max_bytes:
                        self.result.truncated = True
                        self.frontier.clear()
                        break
                    with self.lock:
                        url, depth, is_page = self.frontier.popleft()
                    if is_page and self.result.pages + sum(1 for i in inflight.values() if i[2]) >= self.cfg.max_pages:
                        if self.frontier:
                            self.result.truncated = True
                        continue
                    inflight[pool.submit(self._process, (url, depth, is_page))] = (url, depth, is_page)
                if not inflight:
                    break
                done, _ = wait(list(inflight), timeout=0.3, return_when=FIRST_COMPLETED)
                if done:
                    last_activity = time.monotonic()
                elif not self.entries and time.monotonic() - last_activity > 150:
                    raise CrawlError("The site did not answer for 150 seconds. It may be down, very slow, or "
                                     "blocking automated clients.", retryable=True)
                for fut in done:
                    item = inflight.pop(fut)
                    self._ingest(item, fut.result())
                    completed += 1
                    if not seeded and self.entries:
                        seeded = True
                        self._seed_sitemaps()
                    if completed % 20 == 0:
                        self._save_manifest()
                self.on_progress(self.result, item[0] if done else "")
            if self._start_error is not None and not self.entries:
                out = self._start_error
                raise CrawlError(self._explain(out), retryable=out.status in (0, 429, 500, 502, 503, 504))
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            self._save_manifest()
            raise
        pool.shutdown(wait=True)
        self.control.raise_if_stopped()
        log.info("crawl done: %s pages, %s files, %s bytes, %s errors", self.result.pages, self.result.files,
                 self.result.bytes, len(self.result.errors))
        self._rewrite_all()
        self._write_index_stub()
        try:
            self.manifest.write_text(json.dumps({"entries": {}, "rewritten": True}), encoding="utf-8")
        except OSError:
            pass
        self.result.rendered = any(e.get("rendered") for e in self.entries.values())
        return self.result

    def _explain(self, out: _Outcome) -> str:
        if out.skipped:
            return ("This site's robots.txt does not allow automated downloading of this address, "
                    "so CUD will not copy it.")
        if out.status in (401, 403):
            return (f"The site refused access (HTTP {out.status}). It needs a login or blocks automated "
                    "clients. CUD does not bypass site restrictions.")
        if out.status == 404:
            return "The page was not found (HTTP 404). Check the address."
        if out.status == 429:
            return "The site is rate-limiting requests (HTTP 429). Try again later."
        return f"The site could not be reached: {out.error}"

    def _ingest(self, item: tuple[str, int, bool], out: _Outcome) -> None:
        url, depth, _is_page = item
        if out.entry is None:
            if url == self.start:
                self._start_error = out
            elif out.error and len(self.result.errors) < 30:
                self.result.errors.append(f"{url}: {out.error}")
            return
        entry = out.entry
        final = entry["final"]
        with self.lock:
            if final not in self.entries:
                self.entries[final] = entry
                self._count(entry)
            if final != url:
                self.alias[url] = final
                self.seen.add(final)
        if entry["page"] or entry["ctype"] == "text/css":
            for link, page in entry["links"]:
                self._enqueue(link, depth + 1 if page else depth, page)

    # ---- offline rewriting -----------------------------------------------------------
    def _lookup(self, absolute: str) -> str | None:
        norm = normalize(absolute)
        if norm is None:
            return None
        norm = self.alias.get(norm, norm)
        entry = self.entries.get(norm)
        return entry["path"] if entry else None

    @staticmethod
    def _relative(target: str, source: str, fragment: str = "") -> str:
        rel = posixpath.relpath(target, posixpath.dirname(source) or ".")
        return quote(rel, safe="/@!$&'()*+,;=:") + (("#" + fragment) if fragment else "")

    def _map_url(self, raw: str, base: str, source_rel: str) -> str:
        raw_s = raw.strip()
        if not raw_s or raw_s.lower().startswith(_SKIP_PREFIXES):
            return raw
        try:
            absolute = urljoin(base, raw_s)
            fragment = urlsplit(absolute).fragment
        except ValueError:
            return raw
        target = self._lookup(absolute)
        return self._relative(target, source_rel, fragment) if target else raw

    def rewrite_css(self, text: str, base: str, source_rel: str) -> str:
        """Point url()/@import references at local files."""
        def repl_url(m: re.Match) -> str:
            value = next((g for g in m.groups() if g is not None), "")
            return f"url('{self._map_url(value, base, source_rel)}')" if value else m.group(0)

        def repl_import(m: re.Match) -> str:
            value = next(g for g in m.groups() if g)
            return f"@import '{self._map_url(value, base, source_rel)}'"

        return _CSS_IMPORT.sub(repl_import, _CSS_URL.sub(repl_url, text))

    _BLOCKS = re.compile(r"(<script\b.*?</script\s*>)|(<style\b.*?</style\s*>)|(<!--.*?-->)|(<[a-zA-Z][^>]*>)",
                         re.S | re.I)
    _ATTR = re.compile(r"""([^\s=>/"']+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s>]+))?""")
    _URL_ATTRS = {"href", "src", "poster", "data", "background", "data-src", "data-original", "data-lazy-src",
                  "data-poster", "data-bg", "data-image"}
    _SET_ATTRS = {"srcset", "data-srcset"}

    def rewrite_html(self, text: str, page_url: str, source_rel: str) -> str:
        """Rewrite links/requisites of an HTML page to relative local paths."""
        base_match = re.search(r"(?is)<base\b[^>]*\bhref\s*=\s*[\"']?([^\"'\s>]+)", text)
        base = urljoin(page_url, base_match.group(1)) if base_match else page_url

        def rewrite_tag(tag_text: str) -> str:
            m = re.match(r"<([a-zA-Z][^\s/>]*)(.*?)(/?)>$", tag_text, re.S)
            if not m:
                return tag_text
            tag, attrs_text, selfclose = m.group(1), m.group(2), m.group(3)
            if tag.lower() == "base":
                return ""
            out: list[str] = []
            is_refresh = False
            for am in self._ATTR.finditer(attrs_text):
                name, raw_val = am.group(1), am.group(2)
                lname = name.lower()
                if raw_val is None:
                    out.append(name)
                    continue
                quote_char = raw_val[0] if raw_val[:1] in "\"'" else '"'
                value = raw_val[1:-1] if raw_val[:1] in "\"'" else raw_val
                if lname in ("integrity", "crossorigin") and tag.lower() in ("link", "script"):
                    continue
                if lname == "http-equiv" and value.lower() == "refresh":
                    is_refresh = True
                if lname in self._URL_ATTRS and not (lname == "data" and tag.lower() != "object"):
                    value = self._map_url(value, base, source_rel)
                elif lname in self._SET_ATTRS:
                    parts = []
                    for cand in value.split(","):
                        bits = cand.strip().split(None, 1)
                        if bits:
                            bits[0] = self._map_url(bits[0], base, source_rel)
                            parts.append(" ".join(bits))
                    value = ", ".join(parts)
                elif lname == "style":
                    value = self.rewrite_css(value, base, source_rel)
                elif lname == "content" and is_refresh:
                    value = _META_REFRESH.sub(lambda mm: "url=" + self._map_url(mm.group(1), base, source_rel), value)
                out.append(f"{name}={quote_char}{value}{quote_char}")
            return f"<{tag} " + " ".join(out) + f"{selfclose}>" if out else f"<{tag}{selfclose}>"

        def repl(m: re.Match) -> str:
            script, style, comment, tag = m.groups()
            if comment:
                return comment
            if script:
                end = script.find(">") + 1
                return rewrite_tag(script[:end]) + script[end:]
            if style:
                end = style.find(">") + 1
                close = style.lower().rfind("</style")
                return rewrite_tag(style[:end]) + self.rewrite_css(style[end:close], base, source_rel) + style[close:]
            return rewrite_tag(tag)

        return self._BLOCKS.sub(repl, text)

    def _rewrite_all(self) -> None:
        for final, entry in list(self.entries.items()):
            if entry["ctype"] not in ("text/html", "text/css"):
                continue
            path = self.cfg.out_dir / entry["path"]
            try:
                raw = path.read_bytes()
            except OSError:
                continue
            enc = entry.get("enc", "utf-8")
            try:
                text = raw.decode(enc)
            except (LookupError, UnicodeDecodeError):
                text, enc = raw.decode("utf-8", "replace"), "utf-8"
            if entry["ctype"] == "text/html":
                text = self.rewrite_html(text, final, entry["path"])
            else:
                text = self.rewrite_css(text, final, entry["path"])
            path.write_bytes(text.encode(enc, "xmlcharrefreplace" if entry["ctype"] == "text/html" else "replace"))

    def _write_index_stub(self) -> None:
        """Make sure the copy opens from ``index.html`` even when the start page lives elsewhere."""
        start_entry = self.entries.get(self.alias.get(self.start, self.start))
        if not start_entry or start_entry["path"] == "index.html":
            return
        index = self.cfg.out_dir / "index.html"
        if not index.exists():
            target = quote(start_entry["path"], safe="/")
            index.write_text(f'<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={target}">'
                             f'<a href="{target}">Open the copy</a>', encoding="utf-8")


def count_html_pages(root: Path) -> int:
    """Number of HTML files below ``root`` (ignoring the generated redirect stub)."""
    total = 0
    for path in root.rglob("*"):
        if path.suffix.lower() in (".html", ".htm") and path.is_file():
            if path == root / "index.html" and path.stat().st_size < 400 and b"refresh" in path.read_bytes():
                continue
            total += 1
    return total


@dataclass
class SiteProbe:
    """What a quick first request tells us about a site."""

    reachable: bool = False
    final_url: str = ""
    status: int = 0
    error: str = ""
    spa: bool = False
    page_links: int = 0
    robots_ok: bool = True


def probe_site(url: str, control: JobControl | None = None, proxy: str = "", timeout: float = 20.0) -> SiteProbe:
    """Fetch the start page once to choose a download technique."""
    fetcher = Fetcher(control, timeout, proxy, min_interval=0.0)
    norm = normalize(url)
    if norm is None:
        return SiteProbe(error="invalid address")
    probe = SiteProbe(robots_ok=Robots(fetcher).allowed(norm))
    res = fetcher.get(norm, max_bytes=8 * 1024 * 1024, retries=1)
    probe.status, probe.error, probe.final_url = res.status, res.error, res.final_url or norm
    if not res.ok:
        return probe
    probe.reachable = True
    ctype = res.headers.get("content-type", "")
    if "html" in ctype or not ctype:
        text, _ = decode_body(res.body, ctype)
        probe.spa = looks_like_spa(text)
        parser = LinkParser()
        try:
            parser.feed(text)
        except Exception:
            pass
        probe.page_links = sum(
            1 for raw, page in parser.links
            if page and (n := normalize(urljoin(probe.final_url, raw))) and host_key(n) == host_key(norm))
    return probe
