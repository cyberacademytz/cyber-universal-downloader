# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import *  # noqa: F401,F403
from cud.core.database import Database
from cud.core.models import DownloadOptions, DownloadRecord, EngineId, Kind, Platform
from cud.core.settings import Settings
from cud.engines import default_engines
from cud.engines.aria2_engine import Aria2Engine, Aria2Rpc, Aria2RpcError
from cud.engines.base import (
    Cancelled, EngineContext, EngineError, JobControl, Paused, Progress, run_process,
)
from cud.engines.httrack_engine import HttrackEngine
from cud.engines.ytdlp_engine import YtDlpEngine


def make_ctx(url="https://example.com/a", options=None, kind=Kind.MEDIA, settings=None, reports=None):
    tmp = Path(tempfile.mkdtemp())
    rec = DownloadRecord(url=url, dest_dir=str(tmp), kind=kind, options=options or DownloadOptions())
    return EngineContext(record=rec, options=rec.options, work_dir=tmp,
                         settings=settings or Settings(Database(":memory:")), control=JobControl(),
                         report=(reports.append if reports is not None else (lambda p: None)),
                         data_dir=tmp)


class YtDlpTests(unittest.TestCase):
    def test_command_is_argv_list_with_separator(self):
        url = "https://youtu.be/x; rm -rf ~"          # hostile, must stay one argument
        ctx = make_ctx(url)
        cmd = YtDlpEngine().build_command(ctx, exe="yt-dlp")
        self.assertIsInstance(cmd, list)
        self.assertEqual(cmd[-2:], ["--", url])
        self.assertIn("--no-playlist", cmd)
        self.assertEqual(cmd[cmd.index("-P") + 1], str(ctx.work_dir))

    def test_audio_only_and_quality(self):
        ctx = make_ctx(options=DownloadOptions(audio_only=True))
        cmd = YtDlpEngine().build_command(ctx, exe="yt-dlp")
        self.assertIn("-x", cmd)
        self.assertEqual(cmd[cmd.index("--audio-format") + 1], "mp3")
        self.assertEqual(YtDlpEngine.format_selector(DownloadOptions(quality="720")),
                         "bv*[height<=720]+ba/b[height<=720]")

    def test_playlist_uses_archive_and_template_is_validated(self):
        ctx = make_ctx(options=DownloadOptions(playlist=True))
        cmd = YtDlpEngine().build_command(ctx, exe="yt-dlp")
        self.assertIn("--download-archive", cmd)
        self.assertIn("--yes-playlist", cmd)
        bad = make_ctx(options=DownloadOptions(filename_template="../../evil.%(ext)s"))
        with self.assertRaises(EngineError):
            YtDlpEngine().build_command(bad, exe="yt-dlp")

    def test_parse_progress(self):
        p = YtDlpEngine.parse_line("CUDP 500 1000 NA 250.5 2")
        self.assertIsInstance(p, Progress)
        self.assertEqual((p.downloaded, p.total, p.eta), (500, 1000, 2))
        p = YtDlpEngine.parse_line("CUDP 500 NA 2000 NA NA")
        self.assertEqual(p.total, 2000)
        self.assertEqual(YtDlpEngine.parse_line("CUDT\tMy title"), ("title", "My title"))
        self.assertIsNone(YtDlpEngine.parse_line("[youtube] extracting"))

    def test_friendly_errors(self):
        msg, retry = YtDlpEngine.friendly_error(["ERROR: Unsupported URL: https://x"])
        self.assertIn("not supported", msg)
        self.assertFalse(retry)
        msg, retry = YtDlpEngine.friendly_error(["ERROR: unable to download: Connection reset by peer"])
        self.assertTrue(retry)


class FakeAria2:
    """In-memory aria2 JSON-RPC transport."""

    def __init__(self, fail=False):
        self.calls = []
        self.polls = 0
        self.fail = fail

    def __call__(self, url, payload):
        req = json.loads(payload)
        method, params = req["method"], req["params"]
        assert params[0] == "token:sekret"
        self.calls.append(method)
        result = {"aria2.addUri": "gid1", "aria2.getVersion": {"version": "1"}}.get(method, "OK")
        if method == "aria2.tellStatus":
            self.polls += 1
            if self.fail:
                result = {"status": "error", "errorCode": "3", "errorMessage": "404"}
            elif self.polls < 3:
                result = {"status": "active", "completedLength": "50", "totalLength": "100",
                          "downloadSpeed": "10"}
            else:
                result = {"status": "complete", "completedLength": "100", "totalLength": "100",
                          "downloadSpeed": "0"}
        return json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()


class Aria2Tests(unittest.TestCase):
    def test_rpc_adds_token_and_parses(self):
        t = FakeAria2()
        rpc = Aria2Rpc("http://x", "sekret", t)
        self.assertEqual(rpc.add_uri(["https://a/b"], {"dir": "/tmp"}), "gid1")

    def test_rpc_connection_error(self):
        def boom(url, payload):
            raise OSError("refused")
        with self.assertRaises(Aria2RpcError):
            Aria2Rpc("http://x", "s", boom).call("getVersion")

    def test_run_reports_progress_until_complete(self):
        reports = []
        t = FakeAria2()
        engine = Aria2Engine(rpc=Aria2Rpc("http://x", "sekret", t), poll_interval=0.01)
        ctx = make_ctx("https://example.com/f.zip", kind=Kind.FILE, reports=reports)
        engine.run(ctx)
        self.assertIn("aria2.addUri", t.calls)
        self.assertEqual(reports[0].total, 100)
        self.assertEqual(reports[0].eta, 5)

    def test_error_state_not_retryable_for_404(self):
        engine = Aria2Engine(rpc=Aria2Rpc("http://x", "sekret", FakeAria2(fail=True)), poll_interval=0.01)
        with self.assertRaises(EngineError) as cm:
            engine.run(make_ctx("https://example.com/f.zip", kind=Kind.FILE))
        self.assertFalse(cm.exception.retryable)

    def test_pause_removes_gid_and_raises(self):
        t = FakeAria2()
        engine = Aria2Engine(rpc=Aria2Rpc("http://x", "sekret", t), poll_interval=0.01)
        ctx = make_ctx("https://example.com/f.zip", kind=Kind.FILE)
        ctx.control.request_pause()
        with self.assertRaises(Paused):
            engine.run(ctx)
        self.assertIn("aria2.forceRemove", t.calls)

    def test_options(self):
        s = Settings(Database(":memory:"))
        s.set("speed_limit_kbps", 100)
        ctx = make_ctx(options=DownloadOptions(connections=99, filename="../x?.zip"), settings=s)
        o = Aria2Engine.build_options(ctx)
        self.assertEqual(o["split"], "16")
        self.assertEqual(o["max-download-limit"], str(100 * 1024))
        self.assertNotIn("/", o["out"])
        self.assertEqual(o["continue"], "true")


class HttrackTests(unittest.TestCase):
    def test_robots_always_enforced_and_limits(self):
        opts = DownloadOptions(max_depth=3, max_pages=50, max_disk_mb=10, respect_robots=False)
        ctx = make_ctx("https://example.com/", opts, Kind.WEBSITE)
        cmd = HttrackEngine().build_command(ctx, exe="httrack")
        self.assertIn("-s2", cmd)
        self.assertIn("-r3", cmd)
        self.assertIn("-#L50", cmd)
        self.assertIn(f"-M{10 * 1024 * 1024}", cmd)
        self.assertIn("-a", cmd)
        self.assertNotIn("-e", cmd)

    def test_external_links_toggle_and_single_page(self):
        ctx = make_ctx("https://example.com/", DownloadOptions(follow_external=True, web_mode="single"),
                       Kind.WEBSITE)
        cmd = HttrackEngine().build_command(ctx, exe="httrack")
        self.assertIn("-e", cmd)
        self.assertIn("-r1", cmd)

    def test_rejects_non_http(self):
        ctx = make_ctx("ftp://example.com/", kind=Kind.WEBSITE)
        with self.assertRaises(EngineError):
            HttrackEngine().build_command(ctx, exe="httrack")


class ProcessTests(unittest.TestCase):
    def test_streams_lines_and_exit_code(self):
        lines = []
        code, tail = run_process(["/bin/sh", "-c", "echo one; echo two; exit 3"], lines.append, JobControl())
        self.assertEqual((code, lines), (3, ["one", "two"]))

    def test_no_shell_interpretation(self):
        lines = []
        run_process(["/bin/echo", "$(whoami); `id`"], lines.append, JobControl())
        self.assertEqual(lines, ["$(whoami); `id`"])

    def test_cancel_kills_process(self):
        control = JobControl()
        control.request_cancel()
        with self.assertRaises(Cancelled):
            run_process(["/bin/sleep", "30"], lambda _l: None, control)


class RegistryTests(unittest.TestCase):
    def test_default_engines(self):
        engines = default_engines()
        self.assertEqual(set(engines), set(EngineId))


if __name__ == "__main__":
    unittest.main()


class CleanFilenameTests(unittest.TestCase):
    def test_default_template_has_no_video_id(self):
        template = DownloadOptions().filename_template
        self.assertNotIn("[", template)
        self.assertNotIn("%(id)", template)
        ctx = make_ctx(options=DownloadOptions())
        cmd = YtDlpEngine().build_command(ctx, exe="yt-dlp")
        self.assertEqual(cmd[cmd.index("-o") + 1], "%(title).200B.%(ext)s")
