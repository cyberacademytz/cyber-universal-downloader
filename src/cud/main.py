# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Shared application bootstrap (logging, database, settings, manager)."""

from __future__ import annotations

import faulthandler
import logging
import os
import sys
import time
import traceback
from logging.handlers import RotatingFileHandler

from cud import __version__
from cud.core.database import Database
from cud.core.paths import app_data_dir, default_db_path
from cud.core.queue_manager import QueueManager
from cud.core.security import RedactingFilter
from cud.core.settings import Settings


def setup_logging(verbose: bool = False) -> None:
    """Configure file logging with credential redaction."""
    handler = RotatingFileHandler(app_data_dir() / "cud.log", maxBytes=1_000_000, backupCount=2,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.DEBUG if verbose else logging.INFO)


def bootstrap(db_path: str | None = None) -> tuple[Database, Settings, QueueManager]:
    """Create the database, settings and (not yet started) queue manager."""
    db = Database(db_path or default_db_path())
    settings = Settings(db)
    return db, settings, QueueManager(db, settings)


def _capture_output() -> None:
    """When started from a menu (no terminal), send stdout/stderr and crashes to ``gui.log``."""
    log = open(app_data_dir() / "gui.log", "a", buffering=1, encoding="utf-8")  # noqa: SIM115
    log.write(f"\n--- CUD {__version__} starting {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
    faulthandler.enable(file=log)
    if not (sys.stderr and sys.stderr.isatty()):
        os.dup2(log.fileno(), 1)
        os.dup2(log.fileno(), 2)
        sys.stdout = sys.stderr = log


def run_gui() -> int:
    """Start the GTK application (errors are written to ``~/.local/share/cud/gui.log``)."""
    setup_logging()
    _capture_output()
    try:
        from cud.gui.app import CudApplication  # imported lazily: GTK is optional for the CLI

        return CudApplication().run(None)
    except BaseException:
        traceback.print_exc()
        logging.getLogger(__name__).exception("GUI failed to start")
        return 1
