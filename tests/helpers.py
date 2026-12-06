# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Shared test helpers: fake engine and a temporary application environment."""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cud.core.database import Database  # noqa: E402
from cud.core.models import EngineId  # noqa: E402
from cud.core.queue_manager import QueueManager  # noqa: E402
from cud.core.settings import Settings  # noqa: E402
from cud.engines.base import Engine, EngineError, Progress  # noqa: E402


class FakeEngine(Engine):
    """Writes a file into the work dir; behaviour controlled by ``mode``."""

    name = "fake"

    def __init__(self, engine_id: EngineId = EngineId.ARIA2, mode: str = "ok") -> None:
        self.id = engine_id
        self.mode = mode
        self.calls = 0

    def executable(self) -> str | None:
        return "/bin/true"

    def run(self, ctx) -> None:
        self.calls += 1
        if self.mode == "fail":
            raise EngineError("boom", retryable=False)
        if self.mode == "flaky" and self.calls < 3:
            raise EngineError("Network problem", retryable=True)
        if self.mode == "slow":
            for i in range(200):
                ctx.report(Progress(downloaded=i, total=200, title="slow"))
                ctx.control.sleep(0.05)
        (ctx.work_dir / "file.bin").write_bytes(b"x" * 10)
        ctx.report(Progress(downloaded=10, total=10, title="file.bin"))


def make_env(engine: Engine | None = None):
    """Return ``(tmpdir, db, settings, manager)`` with a fake engine registered."""
    tmp = tempfile.TemporaryDirectory()
    db = Database(":memory:")
    settings = Settings(db)
    engine = engine or FakeEngine()
    manager = QueueManager(db, settings, {engine.id: engine}, work_root=Path(tmp.name) / "work",
                           poll_interval=0.05, backoff=lambda n: 0.01)
    return tmp, db, settings, manager


def wait_for(predicate, timeout: float = 5.0) -> bool:
    """Poll ``predicate`` until it is true or ``timeout`` expires."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False
