# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Optional ArchiveBox adapter: archive a page as HTML, PDF, screenshot, WARC, text."""

from __future__ import annotations

from urllib.parse import urlsplit

from cud.core.models import EngineId
from cud.engines.base import (
    Engine, EngineContext, EngineError, Progress, find_executable, run_process,
)


class ArchiveBoxEngine(Engine):
    """Snapshots a URL with ``archivebox add`` into a per-job data directory."""

    id = EngineId.ARCHIVEBOX
    name = "ArchiveBox"
    install_hint = "Install ArchiveBox (https://archivebox.io) to use archive snapshots."

    def __init__(self, executable: str | None = None) -> None:
        self._exe = executable

    def executable(self) -> str | None:
        return self._exe or find_executable("archivebox")

    def init_command(self, exe: str) -> list[str]:
        """Command that initializes the per-job ArchiveBox collection."""
        return [exe, "init", "--setup"]

    def add_command(self, ctx: EngineContext, exe: str) -> list[str]:
        """Command that archives the single URL (depth 0)."""
        if urlsplit(ctx.record.url).scheme not in ("http", "https"):
            raise EngineError("Archive snapshots need an http or https link.")
        return [exe, "add", "--depth=0", "--", ctx.record.url]

    def run(self, ctx: EngineContext) -> None:
        exe = self.require()
        data = ctx.work_dir / "archive"
        data.mkdir(parents=True, exist_ok=True)
        env = {**ctx.proxy_env(), "OUTPUT_DIR": str(data)}
        for cmd in (self.init_command(exe), self.add_command(ctx, exe)):
            ctx.report(Progress(title="Archiving " + (urlsplit(ctx.record.url).hostname or "page")))
            code, tail = run_process(cmd, lambda _l: None, ctx.control, env=env, cwd=data)
            if code != 0:
                raise EngineError(f"ArchiveBox failed: {tail[-1] if tail else 'unknown error'}")
        ctx.report(Progress(percent=1.0))
