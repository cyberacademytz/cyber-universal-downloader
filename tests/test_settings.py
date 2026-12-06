# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

import unittest

from tests.helpers import *  # noqa: F401,F403
from cud.core.database import Database
from cud.core.settings import DEFAULTS, Settings, SettingsError


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.s = Settings(self.db)

    def test_defaults_and_roundtrip(self):
        self.assertEqual(self.s.get("max_simultaneous"), DEFAULTS["max_simultaneous"])
        self.s.set("max_simultaneous", "5")
        self.assertEqual(self.s.get("max_simultaneous"), 5)
        self.s.set("theme", "dark")
        self.assertEqual(self.s.get("theme"), "dark")

    def test_validation(self):
        for key, bad in [("max_simultaneous", 0), ("max_simultaneous", "x"), ("theme", "neon"),
                         ("quality", "9999"), ("speed_limit_kbps", -1), ("nope", 1),
                         ("proxy_url", "ftp://p:1"), ("proxy_url", "http://u:p@proxy:8080")]:
            with self.assertRaises(SettingsError, msg=f"{key}={bad}"):
                self.s.set(key, bad)

    def test_proxy_password_never_in_database(self):
        self.s.set("proxy_url", "http://proxy.local:3128")
        self.s.set("proxy_username", "alice")
        self.s.set_proxy_password("hunter2")
        dump = str(self.db.get_setting("proxy_url")) + str(self.db.get_setting("proxy_username"))
        rows = self.db._conn.execute("SELECT key, value FROM settings").fetchall()
        self.assertNotIn("hunter2", dump + str([tuple(r) for r in rows]))
        self.assertIn("hunter2", self.s.proxy_url_with_auth())

    def test_persists_across_instances(self):
        self.s.set("theme", "light")
        self.assertEqual(Settings(self.db).get("theme"), "light")


if __name__ == "__main__":
    unittest.main()
