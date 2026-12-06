# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

import unittest

from tests.helpers import *  # noqa: F401,F403
from cud.core.models import EngineId, Platform
from cud.core.router import InvalidUrlError, detect_platform, route, validate_url


class RouterTests(unittest.TestCase):
    def test_platform_detection(self):
        cases = {
            "https://www.youtube.com/watch?v=abc": Platform.YOUTUBE,
            "https://youtu.be/abc": Platform.YOUTUBE,
            "https://www.instagram.com/reel/x/": Platform.INSTAGRAM,
            "https://vm.tiktok.com/abc": Platform.TIKTOK,
            "https://twitter.com/a/status/1": Platform.X,
            "https://x.com/a/status/1": Platform.X,
            "https://old.reddit.com/r/a/comments/1": Platform.REDDIT,
            "https://vimeo.com/123": Platform.VIMEO,
            "https://example.com/file.zip": Platform.DIRECT,
            "https://example.com/a.torrent": Platform.TORRENT,
            "magnet:?xt=urn:btih:abcdef": Platform.TORRENT,
            "https://example.com/blog": Platform.AUTO,
            "https://notyoutube.com/x": Platform.AUTO,
            "https://imgur.com/a/xyz": Platform.IMGUR,
            "https://www.twitch.tv/videos/1": Platform.TWITCH,
            "https://soundcloud.com/a/b": Platform.SOUNDCLOUD,
            "https://archive.org/details/x": Platform.ARCHIVE,
            "https://archive.org/download/x/file.zip": Platform.DIRECT,
        }
        for url, expected in cases.items():
            self.assertEqual(detect_platform(url), expected, url)

    def test_engine_routing(self):
        self.assertEqual(route("https://youtu.be/a").engine, EngineId.YTDLP)
        self.assertEqual(route("https://example.com/f.iso").engine, EngineId.ARIA2)
        self.assertEqual(route("magnet:?xt=urn:btih:abc").engine, EngineId.ARIA2)
        self.assertEqual(route("https://imgur.com/a/x").engine, EngineId.GALLERYDL)
        self.assertEqual(route("https://example.com/", Platform.WEBSITE).engine, EngineId.WEBSITE)
        self.assertEqual(route("https://example.com/", Platform.WEBSITE, "archive").engine,
                         EngineId.ARCHIVEBOX)

    def test_explicit_platform_overrides_detection(self):
        r = route("https://example.com/video", Platform.YOUTUBE)
        self.assertEqual(r.engine, EngineId.YTDLP)

    def test_unknown_url_probes_for_direct_file(self):
        r = route("https://example.com/download?id=3", probe=lambda u: "application/zip")
        self.assertEqual(r.engine, EngineId.ARIA2)
        self.assertFalse(r.needs_user_choice)

    def test_unknown_html_needs_choice(self):
        r = route("https://example.com/page", probe=lambda u: "text/html")
        self.assertTrue(r.needs_user_choice)
        r = route("https://example.com/page")
        self.assertTrue(r.needs_user_choice)

    def test_validation(self):
        for bad in ["", "  ", "file:///etc/passwd", "javascript:alert(1)", "-o /tmp/x",
                    "http://", "https://exa mple.com", "magnet:?dn=nohash", "ftp:///x"]:
            with self.assertRaises(InvalidUrlError, msg=bad):
                validate_url(bad)
        self.assertEqual(validate_url("  https://a.com/x "), "https://a.com/x")


if __name__ == "__main__":
    unittest.main()
