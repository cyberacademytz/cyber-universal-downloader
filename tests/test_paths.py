# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

import os
import time
import tempfile
import unittest
from pathlib import Path

from tests.helpers import *  # noqa: F401,F403
from cud.core.models import ConflictPolicy
from cud.core.paths import (
    PathError, move_outputs, safe_join, sanitize_filename, unique_path,
    validate_dest_dir, validate_output_template,
)
from cud.core.security import redact_text, redact_url


class SanitizeTests(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(sanitize_filename("a/b\\c:d*e?.txt"), "a_b_c_d_e_.txt")
        hostile = sanitize_filename("../../etc/passwd")
        self.assertNotIn("/", hostile)
        self.assertFalse(hostile.startswith("."))
        self.assertEqual(hostile, "__._etc_passwd")

    def test_edge_cases(self):
        self.assertEqual(sanitize_filename(""), "download")
        self.assertEqual(sanitize_filename(".."), "download")
        self.assertEqual(sanitize_filename("   "), "download")
        self.assertEqual(sanitize_filename("CON.txt"), "_CON.txt")
        self.assertEqual(sanitize_filename(".hidden"), "_hidden")
        self.assertEqual(sanitize_filename("name. "), "name")
        self.assertEqual(sanitize_filename("a\x00b\n.txt"), "a_b_.txt")

    def test_length_keeps_extension(self):
        name = sanitize_filename("é" * 500 + ".mp4")
        self.assertTrue(name.endswith(".mp4"))
        self.assertLessEqual(len(name.encode()), 200)


class PathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_unique_path(self):
        f = self.root / "a.txt"
        self.assertEqual(unique_path(f), f)
        f.write_text("x")
        self.assertEqual(unique_path(f).name, "a (1).txt")
        (self.root / "a (1).txt").write_text("x")
        self.assertEqual(unique_path(f).name, "a (2).txt")
        t = self.root / "x.tar.gz"
        t.write_text("x")
        self.assertEqual(unique_path(t).name, "x (1).tar.gz")

    def test_safe_join_blocks_traversal(self):
        self.assertEqual(safe_join(self.root, "a", "b"), (self.root / "a" / "b").resolve())
        with self.assertRaises(PathError):
            safe_join(self.root, "..", "etc")
        with self.assertRaises(PathError):
            safe_join(self.root, "/etc/passwd")

    def test_validate_dest(self):
        d = validate_dest_dir(self.root / "new" / "dir")
        self.assertTrue(d.is_dir())
        for bad in ["", "/etc", "/proc/self", "/usr/local/x"]:
            with self.assertRaises(PathError, msg=bad):
                validate_dest_dir(bad)
        f = self.root / "file"
        f.write_text("x")
        with self.assertRaises(PathError):
            validate_dest_dir(f)

    def test_template(self):
        self.assertEqual(validate_output_template("%(title)s.%(ext)s"), "%(title)s.%(ext)s")
        for bad in ["../x", "/abs/x", "a/../../x", "~/x", ""]:
            with self.assertRaises(PathError, msg=bad):
                validate_output_template(bad)

    def test_move_outputs_policies(self):
        work, dest = self.root / "w", self.root / "d"
        work.mkdir(); dest.mkdir()
        (dest / "f.bin").write_text("old")
        (work / "f.bin").write_text("new")
        (work / "f.bin.aria2").write_text("ctl")
        out = move_outputs(work, dest, ConflictPolicy.RENAME)
        self.assertEqual([p.name for p in out], ["f (1).bin"])
        self.assertEqual((dest / "f.bin").read_text(), "old")
        (work / "f.bin").write_text("newer")
        move_outputs(work, dest, ConflictPolicy.OVERWRITE)
        self.assertEqual((dest / "f.bin").read_text(), "newer")
        (work / "f.bin").write_text("skipme")
        move_outputs(work, dest, ConflictPolicy.SKIP)
        self.assertEqual((dest / "f.bin").read_text(), "newer")


class RedactionTests(unittest.TestCase):
    def test_url(self):
        self.assertEqual(redact_url("https://u:p@host.com/a?token=abc&x=1"),
                         "https://host.com/a?token=REDACTED&x=1")

    def test_text(self):
        out = redact_text("GET https://bob:hunter2@h.com/ password=s3cret Authorization: Bearer abc.def")
        for secret in ("hunter2", "s3cret", "abc.def"):
            self.assertNotIn(secret, out)


if __name__ == "__main__":
    unittest.main()


class FolderToOpenTests(unittest.TestCase):
    def test_resolution(self):
        from cud.core.paths import folder_to_open
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (root / "dest").mkdir()
            f = root / "dest" / "video.mp4"
            f.write_text("x")
            site = root / "dest" / "example.com"
            site.mkdir()
            self.assertEqual(folder_to_open(str(f), str(root / "dest")), (root / "dest", f))      # file: parent + select
            self.assertEqual(folder_to_open(str(site)), (site, None))                              # folder: itself
            self.assertEqual(folder_to_open(str(root / "dest" / "gone.mp4"), "")[0], root / "dest")  # deleted: nearest parent
            self.assertEqual(folder_to_open("", str(root / "dest")), (root / "dest", None))        # fallback
            self.assertEqual(folder_to_open("", ""), (None, None))


class SignatureTests(unittest.TestCase):
    def test_signature_changes_with_database(self):
        from cud.core.database import Database
        from cud.core.models import DownloadRecord, Status
        db = Database(":memory:")
        before = db.signature()
        rec = db.add_download(DownloadRecord(url="https://e.com/a.zip", dest_dir="/tmp"))
        added = db.signature()
        self.assertNotEqual(before, added)
        time.sleep(0.01)
        db.update(rec.id, progress=0.5)
        self.assertNotEqual(added, db.signature())
