# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Optional gallery-dl adapter for supported image-gallery sites."""

from __future__ import annotations

from cud.core.models import EngineId
from cud.engines.base import (
    Engine, EngineContext, EngineError, Progress, find_executable, run_process,
)


class GalleryDlEngine(Engine):
    """Downloads image galleries with ``gallery-dl``."""

    id = EngineId.GALLERYDL
    name = "gallery-dl"
    install_hint = "Install it with `pipx install gallery-dl`."

    def __init__(self, executable: str | None = None) -> None:
        self._exe = executable

    def executable(self) -> str | None:
        return self._exe or find_executable("gallery-dl")

    def build_command(self, ctx: EngineContext, exe: str | None = None) -> list[str]:
        """Argument vector; config files are ignored so no stored credentials are used."""
        cmd = [exe or self.require(), "--config-ignore", "-d", str(ctx.work_dir)]
        limit = ctx.speed_limit_bytes()
        if limit:
            cmd += ["--limit-rate", str(limit)]
        proxy = ctx.settings.get("proxy_url")
        if proxy:
            cmd += ["--proxy", proxy]
        return cmd + ["--", ctx.record.url]

    def run(self, ctx: EngineContext) -> None:
        cmd = self.build_command(ctx)
        count = {"files": 0}

        def on_line(line: str) -> None:
            if line and not line.startswith(("#", "[")):
                count["files"] += 1
                ctx.report(Progress(downloaded=count["files"], title=f"{count['files']} files"))

        code, tail = run_process(cmd, on_line, ctx.control, env=ctx.proxy_env())
        if code != 0:
            raise EngineError(f"gallery-dl failed: {tail[-1] if tail else 'unknown error'}")
        if count["files"] == 0:
            raise EngineError("No images were found at this link.")
        ctx.report(Progress(percent=1.0))
