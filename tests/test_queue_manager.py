# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

import unittest
from pathlib import Path

from tests.helpers import FakeEngine, make_env, wait_for
from cud.core.models import EngineId, Platform, Status
from cud.core.paths import PathError
from cud.core.queue_manager import NeedsChoiceError
from cud.core.router import InvalidUrlError


class QueueTests(unittest.TestCase):
    def _env(self, mode="ok"):
        self.engine = FakeEngine(mode=mode)
        self.tmp, self.db, self.settings, self.m = make_env(self.engine)
        self.dest = Path(self.tmp.name) / "dest"
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.m.shutdown)

    def status(self, i):
        return self.db.get(i).status

    def test_complete_and_collision_suffix(self):
        self._env()
        self.m.start()
        a = self.m.add("https://example.com/a.zip", self.dest)
        self.assertTrue(wait_for(lambda: self.status(a.id) is Status.COMPLETED))
        b = self.m.add("https://example.com/b.zip", self.dest)
        self.assertTrue(wait_for(lambda: self.status(b.id) is Status.COMPLETED))
        names = sorted(p.name for p in self.dest.iterdir())
        self.assertEqual(names, ["file (1).bin", "file.bin"])
        self.assertFalse(any((Path(self.tmp.name) / "work").iterdir()))   # temp cleaned

    def test_failure_records_message(self):
        self._env("fail")
        self.m.start()
        r = self.m.add("https://example.com/a.zip", self.dest)
        self.assertTrue(wait_for(lambda: self.status(r.id) is Status.FAILED))
        self.assertEqual(self.db.get(r.id).error, "boom")
        self.m.retry(r.id)
        self.assertTrue(wait_for(lambda: self.engine.calls >= 2))

    def test_retries_transient_errors(self):
        self._env("flaky")
        self.m.start()
        r = self.m.add("https://example.com/a.zip", self.dest)
        self.assertTrue(wait_for(lambda: self.status(r.id) is Status.COMPLETED))
        self.assertEqual(self.db.get(r.id).retries, 2)

    def test_pause_resume_cancel(self):
        self._env("slow")
        self.m.start()
        r = self.m.add("https://example.com/a.zip", self.dest)
        self.assertTrue(wait_for(lambda: self.status(r.id) is Status.RUNNING))
        self.m.pause(r.id)
        self.assertTrue(wait_for(lambda: self.status(r.id) is Status.PAUSED))
        self.m.resume(r.id)
        self.assertTrue(wait_for(lambda: self.status(r.id) is Status.RUNNING))
        self.m.cancel(r.id)
        self.assertTrue(wait_for(lambda: self.status(r.id) is Status.CANCELED))
        self.assertFalse(any(self.dest.iterdir()))

    def test_limit_of_simultaneous_downloads(self):
        self._env("slow")
        self.settings.set("max_simultaneous", 1)
        self.m.start()
        a = self.m.add("https://example.com/a.zip", self.dest)
        b = self.m.add("https://example.com/b.zip", self.dest)
        self.assertTrue(wait_for(lambda: self.status(a.id) is Status.RUNNING))
        import time; time.sleep(0.4)
        self.assertIs(self.status(b.id), Status.QUEUED)

    def test_input_validation(self):
        self._env()
        with self.assertRaises(InvalidUrlError):
            self.m.add("not a url", self.dest)
        with self.assertRaises(PathError):
            self.m.add("https://example.com/a.zip", "/etc")
        with self.assertRaises(NeedsChoiceError):
            self.m.add("https://example.com/page", self.dest)

    def test_state_survives_restart(self):
        self._env()
        r = self.m.add("https://example.com/a.zip", self.dest)       # scheduler not started
        self.db.claim(r.id, 999999999)                               # simulate a crashed owner
        self.m.start()
        self.assertTrue(wait_for(lambda: self.status(r.id) is Status.COMPLETED))

    def test_cross_process_pause_command(self):
        self._env("slow")
        self.m.start()
        r = self.m.add("https://example.com/a.zip", self.dest)
        self.assertTrue(wait_for(lambda: self.status(r.id) is Status.RUNNING))
        self.db.set_command(r.id, "pause")      # what another process would do
        self.assertTrue(wait_for(lambda: self.status(r.id) is Status.PAUSED))

    def test_url_credentials_not_stored(self):
        self._env()
        r = self.m.add("https://bob:pw@example.com/a.zip", self.dest, start=False)
        self.assertNotIn("pw", r.url)
        self.assertNotIn("bob", r.url)

    def test_remove_deletes_record(self):
        self._env()
        self.m.start()
        r = self.m.add("https://example.com/a.zip", self.dest)
        self.assertTrue(wait_for(lambda: self.status(r.id) is Status.COMPLETED))
        self.m.remove(r.id, delete_files=True)
        self.assertIsNone(self.db.get(r.id))
        self.assertFalse((self.dest / "file.bin").exists())


if __name__ == "__main__":
    unittest.main()


class ClearRecordsTests(unittest.TestCase):
    def test_clear_finished_keeps_files_and_active_jobs(self):
        engine = FakeEngine()
        tmp, db, settings, m = make_env(engine)
        self.addCleanup(tmp.cleanup)
        self.addCleanup(m.shutdown)
        dest = Path(tmp.name) / "dest"
        m.start()
        done = m.add("https://example.com/a.zip", dest)
        self.assertTrue(wait_for(lambda: db.get(done.id).status is Status.COMPLETED))
        queued = m.add("https://example.com/b.zip", dest, start=False)
        self.assertEqual(m.clear_finished(), 1)
        self.assertIsNone(db.get(done.id))
        self.assertIsNotNone(db.get(queued.id))
        self.assertTrue((dest / "file.bin").exists())
