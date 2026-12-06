# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

import unittest

from tests.helpers import *  # noqa: F401,F403
from cud.cli import build_download_parser, build_queue_parser, options_from_args


class CliParserTests(unittest.TestCase):
    def test_examples_from_spec(self):
        p = build_download_parser()
        a = p.parse_args(["https://example.com/file.zip"])
        self.assertEqual(a.platform, "auto")
        a = p.parse_args(["--platform", "youtube", "--dest", "~/Downloads/Videos", "https://youtu.be/x"])
        self.assertEqual(a.platform, "youtube")
        a = p.parse_args(["--audio-only", "--dest", "~/Music", "https://youtu.be/x"])
        self.assertTrue(options_from_args(a, "best").audio_only)
        a = p.parse_args(["--website", "--mode", "mirror", "--max-depth", "2", "--dest", "~/Sites",
                          "https://example.com"])
        opts = options_from_args(a, "best")
        self.assertEqual((a.website, opts.web_mode, opts.max_depth), (True, "mirror", 2))
        self.assertTrue(opts.respect_robots)

    def test_queue_commands(self):
        q = build_queue_parser()
        self.assertEqual(q.parse_args(["list"]).action, "list")
        for action in ("pause", "resume", "cancel"):
            a = q.parse_args([action, "7"])
            self.assertEqual((a.action, a.id), (action, 7))


if __name__ == "__main__":
    unittest.main()


class GuiLaunchTests(unittest.TestCase):
    """`cud gui` must release the terminal by launching a detached child."""

    def test_gui_is_detached_by_default(self):
        import os
        import sys
        import types
        from unittest import mock

        from cud import cli

        fake_gi = types.ModuleType("gi")
        fake_gi.require_version = lambda *_a: None
        with mock.patch.dict(sys.modules, {"gi": fake_gi}), \
                mock.patch.dict(os.environ, {"DISPLAY": ":0", "XDG_DATA_HOME": __import__("tempfile").mkdtemp()}), \
                mock.patch("cud.cli._preflight_import", return_value=True), \
                mock.patch("cud.cli.time.sleep"), \
                mock.patch("cud.cli.subprocess.Popen") as popen:
            popen.return_value.poll.return_value = None          # child stays alive
            self.assertEqual(cli.cmd_gui([]), 0)
        args, kwargs = popen.call_args
        self.assertIn("--foreground", args[0])
        self.assertTrue(kwargs["start_new_session"])
        import subprocess
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_foreground_flag_runs_in_process(self):
        from unittest import mock

        from cud import cli
        with mock.patch("cud.main.run_gui", return_value=0) as run:
            self.assertEqual(cli.cmd_gui(["--foreground"]), 0)
        run.assert_called_once()

    def test_no_display_gives_friendly_error(self):
        import os
        import sys
        import types
        from unittest import mock

        from cud import cli
        fake_gi = types.ModuleType("gi")
        fake_gi.require_version = lambda *_a: None
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        with mock.patch.dict(sys.modules, {"gi": fake_gi}), mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(cli.cmd_gui([]), 1)


    def test_early_child_exit_is_reported(self):
        import os
        import sys
        import tempfile
        import types
        from unittest import mock

        from cud import cli
        fake_gi = types.ModuleType("gi")
        fake_gi.require_version = lambda *_a: None
        with mock.patch.dict(sys.modules, {"gi": fake_gi}), \
                mock.patch.dict(os.environ, {"DISPLAY": ":0", "XDG_DATA_HOME": tempfile.mkdtemp()}), \
                mock.patch("cud.cli._preflight_import", return_value=True), \
                mock.patch("cud.cli.time.sleep"), \
                mock.patch("cud.cli.subprocess.Popen") as popen:
            popen.return_value.poll.return_value = 1             # child crashed
            self.assertEqual(cli.cmd_gui([]), 1)
