# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Tests for the adaptive website engine and the built-in crawler (against a local test server)."""
import gzip
import stat
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tests.helpers import *  # noqa: F401,F403
from cud.core.database import Database
from cud.core.models import DownloadOptions, DownloadRecord, Kind
from cud.core.settings import Settings
from cud.engines.base import EngineContext, EngineError, JobControl, Paused
from cud.engines.httrack_engine import HttrackEngine
from cud.engines.webcrawler import (
    BrowserRenderer, CrawlConfig, CrawlError, PathMap, SiteCrawler, css_urls, looks_like_spa,
    normalize, parse_srcset, probe_site, snapshot,
)
from cud.engines.website_engine import WebsiteEngine

LOREM = "Lorem ipsum dolor sit amet, consectetur adipiscing elit. " * 8


class _Server:
    def __init__(self, routes_fn):
        self.hits: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.hits.append(self.path)
                routes = outer.routes
                item = routes.get(self.path) or routes.get(self.path.split("?")[0])
                if item is None:
                    self.send_response(404); self.end_headers(); return
                status, headers, body = item
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.routes = {}
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def base(self):
        return f"http://127.0.0.1:{self.port}"

    @property
    def alias(self):          # a different *host name* for the same machine = an "external" site
        return f"http://localhost:{self.port}"

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def html(body, head=""):
    return 200, {"Content-Type": "text/html; charset=utf-8"}, f"<!DOCTYPE html><html><head>{head}</head><body>{body}</body></html>".encode()


def build_site(main: _Server, ext: _Server):
    css = lambda text: (200, {"Content-Type": "text/css"}, text.encode())
    png = (200, {"Content-Type": "image/png"}, b"\x89PNG\r\n\x1a\nxx")
    main.routes = {
        "/": html(f"<h1>Home</h1><p>{LOREM}</p>"
                  '<a href="about.html">About</a> <a href="/blog/">Blog</a> <a href="/private/secret.html">Secret</a> '
                  '<a href="/search?q=a&x=1">Search</a> <a href="/redirect">Redir</a>'
                  '<img src="/img/logo.png" srcset="/img/logo.png 1x, /img/logo@2x.png 2x" data-src="/img/lazy.png">'
                  f'<img src="{ext.alias}/ext.png"> <a href="{ext.alias}/page.html">ext page</a>'
                  '<div style="background:url(\'/img/bg2.png\')"></div>',
                  '<link rel="stylesheet" href="/css/site.css" integrity="sha384-x" crossorigin="anonymous">'
                  '<script src="/js/app.js"></script><base href="/">'),
        "/about.html": html(f"<h2>About</h2><p>{LOREM}</p><a href='/'>home</a>"),
        "/blog/": html(f"<h2>Blog</h2><p>{LOREM}</p><a href='post-1'>Post</a> <a href='/gz.html'>gz</a>"),
        "/blog/post-1": html(f"<h2>Post</h2><p>{LOREM}</p>"),
        "/search?q=a&x=1": html(f"<h2>Search</h2><p>{LOREM}</p>"),
        "/redirect": (302, {"Location": "/about.html"}, b""),
        "/hidden-in-sitemap.html": html(f"<h2>Hidden</h2><p>{LOREM}</p>"),
        "/private/secret.html": html("secret"),
        "/private/x.html": html("secret"),
        "/gz.html": (200, {"Content-Type": "text/html", "Content-Encoding": "gzip"},
                     gzip.compress(f"<html><body><h2>Zipped</h2><p>{LOREM}</p></body></html>".encode())),
        "/css/site.css": css("body{background:url(../img/bg.png)} @font-face{src:url(/fonts/f.woff2)} @import 'extra.css';"),
        "/css/extra.css": css("p{color:red}"),
        "/js/app.js": (200, {"Content-Type": "application/javascript"}, b"console.log(1)"),
        "/img/bg.png": png, "/img/bg2.png": png, "/img/logo.png": png, "/img/logo@2x.png": png, "/img/lazy.png": png,
        "/fonts/f.woff2": (200, {"Content-Type": "font/woff2"}, b"wOF2"),
        "/robots.txt": (200, {"Content-Type": "text/plain"},
                        f"User-agent: *\nDisallow: /private/\nSitemap: {main.base}/sitemap.xml\n".encode()),
        "/sitemap.xml": (200, {"Content-Type": "application/xml"},
                         f"<urlset><url><loc>{main.base}/hidden-in-sitemap.html</loc></url>"
                         f"<url><loc>{main.base}/private/x.html</loc></url></urlset>".encode()),
    }
    ext.routes = {"/ext.png": png, "/page.html": html(f"<p>{LOREM}</p>")}


class WebsiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main, cls.ext = _Server(None), _Server(None)

    @classmethod
    def tearDownClass(cls):
        cls.main.stop(); cls.ext.stop()

    def setUp(self):
        build_site(self.main, self.ext)
        self.main.hits.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "site"

    def crawl(self, **kw):
        cfg = CrawlConfig(start_url=kw.pop("url", self.main.base + "/"), out_dir=self.out, delay=0.0, **kw)
        control = kw.get("control") or JobControl()
        return SiteCrawler(cfg, control)

    # ---- crawling ---------------------------------------------------------------
    def test_full_mirror_structure(self):
        result = self.crawl(max_depth=2, max_pages=50).run()
        for rel in ("index.html", "about.html", "blog/index.html", "blog/post-1.html", "css/site.css",
                    "css/extra.css", "js/app.js", "img/bg.png", "img/bg2.png", "img/logo@2x.png", "img/lazy.png",
                    "fonts/f.woff2", "hidden-in-sitemap.html"):
            self.assertTrue((self.out / rel).is_file(), rel)
        ext_files = list((self.out / "_external").rglob("ext.png"))
        self.assertEqual(len(ext_files), 1)
        self.assertTrue(any(p.name.startswith("search__") for p in self.out.glob("search__*.html")))
        self.assertGreaterEqual(result.pages, 6)
        self.assertIn("Zipped", next(p for p in self.out.glob("gz*.html")).read_text())

    def test_robots_txt_is_respected(self):
        self.crawl(max_depth=2).run()
        self.assertFalse((self.out / "private").exists())
        self.assertFalse(any(h.startswith("/private/") for h in self.main.hits))

    def test_redirect_saved_once(self):
        self.crawl(max_depth=1).run()
        self.assertEqual(len(list(self.out.glob("about*.html"))), 1)

    def test_links_are_rewritten_for_offline_use(self):
        self.crawl(max_depth=2).run()
        index = (self.out / "index.html").read_text()
        self.assertIn('href="about.html"', index)
        self.assertIn('href="blog/index.html"', index)
        self.assertIn('href="css/site.css"', index)
        self.assertIn('src="js/app.js"', index)
        self.assertIn("img/logo@2x.png 2x", index)
        self.assertIn("url('img/bg2.png')", index)
        self.assertNotIn("integrity", index)
        self.assertNotIn("<base", index)
        self.assertNotIn(self.main.base, index)
        self.assertIn("_external/", index)                       # external image points to local copy
        self.assertIn(f'href="{self.ext.alias}/page.html"', index)  # external page not downloaded: link kept
        css = (self.out / "css/site.css").read_text()
        self.assertIn("url('../img/bg.png')", css)
        self.assertIn("url('../fonts/f.woff2')", css)
        self.assertIn("@import 'extra.css'", css)
        blog = (self.out / "blog/index.html").read_text()
        self.assertIn("href='post-1.html'", blog)       # original quote style is preserved
        self.assertIn("href='../gz.html'", blog)

    def test_depth_zero_gets_only_start_page_and_requisites(self):
        self.crawl(max_depth=0).run()
        self.assertFalse((self.out / "about.html").exists())
        self.assertTrue((self.out / "css/site.css").exists())

    def test_single_page_mode(self):
        self.crawl(single_page=True).run()
        self.assertFalse((self.out / "blog").exists())
        self.assertTrue((self.out / "img/logo.png").exists())

    def test_page_limit(self):
        crawler = self.crawl(max_depth=3, max_pages=2)
        result = crawler.run()
        self.assertLessEqual(result.pages, 2)
        self.assertTrue(result.truncated)

    def test_disk_limit(self):
        result = self.crawl(max_depth=3, max_pages=50, max_bytes=3000).run()
        self.assertTrue(result.truncated)

    def test_follow_external_pages(self):
        self.crawl(max_depth=1, follow_external=True).run()
        self.assertTrue(any((self.out / "_external").rglob("page.html")))

    def test_start_page_forbidden_gives_clear_error(self):
        self.main.routes["/"] = (403, {}, b"no")
        with self.assertRaises(CrawlError) as cm:
            self.crawl().run()
        self.assertIn("refused", cm.exception.message)
        self.assertFalse(cm.exception.retryable)

    def test_robots_disallow_all_blocks_crawl(self):
        self.main.routes["/robots.txt"] = (200, {}, b"User-agent: *\nDisallow: /\n")
        with self.assertRaises(CrawlError) as cm:
            self.crawl().run()
        self.assertIn("robots.txt", cm.exception.message)

    def test_unreachable_site_is_retryable(self):
        cfg = CrawlConfig(start_url="http://127.0.0.1:9/", out_dir=self.out, delay=0.0, timeout=2)
        with self.assertRaises(CrawlError) as cm:
            SiteCrawler(cfg).run()
        self.assertTrue(cm.exception.retryable)

    def test_resume_after_pause_does_not_refetch(self):
        control = JobControl()
        cfg = CrawlConfig(start_url=self.main.base + "/", out_dir=self.out, delay=0.0, max_depth=2)
        first = SiteCrawler(cfg, control, on_progress=lambda *_: control.request_pause())
        with self.assertRaises(Paused):
            first.run()
        before = self.main.hits.count("/")
        SiteCrawler(cfg).run()
        self.assertEqual(self.main.hits.count("/"), before)          # start page not downloaded again
        self.assertTrue((self.out / "about.html").exists())

    def test_probe_site(self):
        probe = probe_site(self.main.base + "/")
        self.assertTrue(probe.reachable and probe.robots_ok and not probe.spa)
        self.assertGreaterEqual(probe.page_links, 4)

    # ---- JavaScript rendering ------------------------------------------------------
    def _fake_browser(self):
        script = Path(self.tmp.name) / "fakebrowser"
        script.write_text("#!/bin/sh\ncat <<'EOF'\n<html><head><title>R</title></head><body><h1>Rendered content</h1>"
                          "<a href=\"/about.html\">About</a><script>bad()</script></body></html>\nEOF\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        return str(script)

    def test_renderer_returns_static_snapshot(self):
        r = BrowserRenderer(self._fake_browser(), JobControl())
        out = r.render("http://example.invalid/")
        self.assertTrue(out.startswith("<!DOCTYPE html>"))
        self.assertIn("Rendered content", out)
        self.assertNotIn("<script", out)

    def test_spa_is_crawled_through_renderer(self):
        self.main.routes["/"] = html('<div id="root"></div>', '<script src="/js/app.js"></script>')
        control = JobControl()
        cfg = CrawlConfig(start_url=self.main.base + "/", out_dir=self.out, delay=0.0, render=True, max_depth=1)
        crawler = SiteCrawler(cfg, control, renderer=BrowserRenderer(self._fake_browser(), control))
        result = crawler.run()
        self.assertTrue(result.rendered)
        index = (self.out / "index.html").read_text()
        self.assertIn("Rendered content", index)
        self.assertNotIn("<script", index)
        self.assertTrue((self.out / "about.html").exists())      # link found only in the rendered DOM
        self.assertIn('href="about.html"', index)

    # ---- orchestrator -------------------------------------------------------------------
    def _ctx(self, url, **opts):
        db = Database(":memory:")
        work = Path(self.tmp.name) / "work"
        work.mkdir(exist_ok=True)
        rec = DownloadRecord(url=url, dest_dir=str(work), kind=Kind.WEBSITE, options=DownloadOptions(**opts))
        self.reports = []
        return EngineContext(record=rec, options=rec.options, work_dir=work, settings=Settings(db),
                             control=JobControl(), report=self.reports.append)

    def test_engine_falls_back_to_builtin_when_httrack_missing(self):
        engine = WebsiteEngine(HttrackEngine(executable="/nonexistent/httrack"), browser=None)
        engine.httrack.is_available = lambda: False
        ctx = self._ctx(self.main.base + "/", max_depth=2, max_pages=30)
        engine.run(ctx)
        site = ctx.work_dir / "127.0.0.1"
        self.assertTrue((site / "index.html").exists() and (site / "about.html").exists())
        self.assertFalse((ctx.work_dir / ".cud-attempts").exists())

    def test_engine_plan(self):
        engine = WebsiteEngine(HttrackEngine(), browser="/usr/bin/fake-browser")
        engine.httrack.is_available = lambda: True
        from cud.engines.webcrawler import SiteProbe
        plain, spa = SiteProbe(reachable=True), SiteProbe(reachable=True, spa=True)
        self.assertEqual(engine.plan("auto", False, plain), ["httrack", "builtin", "browser"])
        self.assertEqual(engine.plan("auto", False, spa), ["browser", "builtin"])
        self.assertEqual(engine.plan("auto", True, plain), ["builtin", "browser"])
        self.assertEqual(engine.plan("builtin", False, plain), ["builtin"])
        engine._browser = None
        import cud.engines.website_engine as we
        orig, we.find_browser = we.find_browser, lambda: None
        try:
            self.assertEqual(engine.plan("browser", False, plain), ["builtin"])
            self.assertEqual(engine.plan("auto", False, spa), ["builtin"])
        finally:
            we.find_browser = orig

    def test_engine_reports_blocked_site_clearly(self):
        self.main.routes["/"] = (403, {}, b"blocked")
        engine = WebsiteEngine(browser=None)
        with self.assertRaises(EngineError) as cm:
            engine.run(self._ctx(self.main.base + "/"))
        self.assertIn("does not bypass", cm.exception.message)

    def test_engine_spa_uses_browser(self):
        self.main.routes["/"] = html('<div id="root"></div>')
        engine = WebsiteEngine(browser=self._fake_browser())
        engine.httrack.is_available = lambda: True
        ctx = self._ctx(self.main.base + "/", max_depth=1)
        engine.run(ctx)
        self.assertIn("Rendered content", (ctx.work_dir / "127.0.0.1" / "index.html").read_text())


class HttrackWatchdogTests(unittest.TestCase):
    """HTTrack must never be allowed to hang the whole job."""

    @classmethod
    def setUpClass(cls):
        cls.main, cls.ext = _Server(None), _Server(None)
        import cud.engines.httrack_engine as he
        cls._orig = (he.STALL_NO_PAGES, he.STALL_WITH_PAGES)
        he.STALL_NO_PAGES = he.STALL_WITH_PAGES = 2

    @classmethod
    def tearDownClass(cls):
        import cud.engines.httrack_engine as he
        he.STALL_NO_PAGES, he.STALL_WITH_PAGES = cls._orig
        cls.main.stop(); cls.ext.stop()

    def setUp(self):
        build_site(self.main, self.ext)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _script(self, body):
        path = Path(self.tmp.name) / "fake-httrack"
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
        return str(path)

    def _ctx(self, url, **opts):
        work = Path(self.tmp.name) / "work"
        work.mkdir(exist_ok=True)
        rec = DownloadRecord(url=url, dest_dir=str(work), kind=Kind.WEBSITE, options=DownloadOptions(**opts))
        self.reports = []
        return EngineContext(record=rec, options=rec.options, work_dir=work, settings=Settings(Database(":memory:")),
                             control=JobControl(), report=self.reports.append)

    def test_stalled_httrack_is_aborted(self):
        engine = HttrackEngine(executable=self._script("sleep 60\n"))
        ctx = self._ctx(self.main.base + "/")
        started = time.monotonic()
        with self.assertRaises(EngineError) as cm:
            engine.run_to(ctx, ctx.work_dir / "site")
        self.assertIn("no progress", cm.exception.message)
        self.assertLess(time.monotonic() - started, 20)

    def test_httrack_progress_reports_pages(self):
        script = self._script('while [ $# -gt 0 ]; do [ "$1" = "-O" ] && D="$2"; shift; done\n'
                              'mkdir -p "$D"; echo "<html>x</html>" > "$D/index.html"; sleep 1; exit 0\n')
        engine = HttrackEngine(executable=script)
        ctx = self._ctx(self.main.base + "/")
        engine.run_to(ctx, ctx.work_dir / "site")
        self.assertTrue(any(r.activity and "1 pages" in r.activity for r in self.reports))

    def test_orchestrator_falls_back_when_httrack_stalls(self):
        engine = WebsiteEngine(HttrackEngine(executable=self._script("sleep 60\n")), browser=None)
        ctx = self._ctx(self.main.base + "/", max_depth=1, max_pages=20)
        engine.run(ctx)
        self.assertTrue((ctx.work_dir / "127.0.0.1" / "about.html").exists())


class HelperTests(unittest.TestCase):
    def test_spa_detection(self):
        self.assertTrue(looks_like_spa('<html><body><div id="root"></div><script src="a.js"></script></body></html>'))
        self.assertTrue(looks_like_spa("<body><noscript>You need to enable JavaScript to run this app.</noscript></body>"))
        self.assertFalse(looks_like_spa(f"<html><body><h1>Hi</h1><p>{LOREM}</p></body></html>"))

    def test_css_and_srcset_parsing(self):
        css = "a{background:url(a.png)} b{background:url( 'b.png' )} @import url(c.css); @import 'd.css'; i{x:url(data:image/png;base64,AA)}"
        self.assertEqual(sorted(css_urls(css)), sorted(["a.png", "b.png", "c.css", "d.css", "data:image/png;base64,AA"]))
        self.assertEqual(parse_srcset("a.png 1x, b.png 2x,c.png"), ["a.png", "b.png", "c.png"])

    def test_normalize(self):
        self.assertEqual(normalize("HTTP://Example.COM:80/a#frag"), "http://example.com/a")
        self.assertEqual(normalize("https://example.com"), "https://example.com/")
        self.assertIsNone(normalize("ftp://example.com/"))
        self.assertIsNone(normalize("javascript:alert(1)"))

    def test_path_map_is_safe_and_collision_free(self):
        pm = PathMap("example.com")
        a = pm.assign("https://example.com/Page", "text/html")
        b = pm.assign("https://example.com/page", "text/html")          # differs only by case
        self.assertNotEqual(a.lower(), b.lower())
        self.assertEqual(pm.assign("https://example.com/", "text/html"), "index.html")
        self.assertEqual(pm.assign("https://example.com/x.php?id=1", "text/html").split("__")[0], "x")
        self.assertTrue(pm.assign("https://example.com/x.php?id=1", "text/html").endswith(".html"))
        self.assertNotEqual(pm.assign("https://example.com/s?q=1", "text/html"), pm.assign("https://example.com/s?q=2", "text/html"))
        evil = pm.assign("https://example.com/a/%2e%2e/%2e%2e/etc/passwd", "text/plain")
        self.assertNotIn("..", evil.split("/"))
        long = pm.assign("https://example.com/" + "é" * 300 + ".png", "image/png")
        self.assertTrue(all(len(s.encode()) <= 120 for s in long.split("/")))
        ext = pm.assign("https://cdn.other.com/lib.js", "application/javascript")
        self.assertTrue(ext.startswith("_external/cdn.other.com/"))
        self.assertTrue(pm.assign("https://example.com/noext", "image/png").endswith(".png"))

    def test_snapshot_strips_scripts(self):
        out = snapshot("<html><body><p>x</p><script>1</script><noscript>n</noscript></body></html>")
        self.assertNotIn("script", out.lower())
        self.assertTrue(out.startswith("<!DOCTYPE html>"))


if __name__ == "__main__":
    unittest.main()
