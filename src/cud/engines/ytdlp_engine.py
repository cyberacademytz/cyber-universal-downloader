# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""yt-dlp adapter for video/audio platforms."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from cud.core.models import DownloadOptions
from cud.core.paths import PathError, validate_output_template
from cud.engines.base import (
    Engine, EngineContext, EngineError, Progress, find_executable, run_process,
)
from cud.core.models import EngineId

_PROGRESS_PREFIX = "CUDP"
_FILE_PREFIX = "CUDF"
_TITLE_PREFIX = "CUDT"
_NETWORK_HINTS = ("timed out", "connection", "temporary failure", "http error 5",
                  "http error 429", "unable to download", "network is unreachable",
                  "incomplete read", "reset by peer")


def _num(token: str) -> float | None:
    try:
        return float(token)
    except ValueError:
        return None


class YtDlpEngine(Engine):
    """Downloads media via the ``yt-dlp`` command line tool."""

    id = EngineId.YTDLP
    name = "yt-dlp"
    install_hint = "Install it with your package manager or `pipx install yt-dlp`."

    def __init__(self, executable: str | None = None, archive_path: Path | None = None) -> None:
        self._exe = executable
        self._archive = archive_path

    def executable(self) -> str | None:
        return self._exe or find_executable("yt-dlp", "yt_dlp")

    # ---- command ---------------------------------------------------------
    @staticmethod
    def format_selector(options: DownloadOptions) -> str:
        """Build the ``-f`` selector from quality options."""
        if options.audio_only:
            return "bestaudio/best"
        if options.quality == "best":
            return "bv*+ba/b"
        height = int(options.quality)
        return f"bv*[height<={height}]+ba/b[height<={height}]"

    def build_command(self, ctx: EngineContext, exe: str | None = None) -> list[str]:
        """Return the full argument vector (no shell)."""
        opts = ctx.options
        try:
            template = validate_output_template(opts.filename_template or DownloadOptions().filename_template)
        except PathError as exc:
            raise EngineError(str(exc)) from exc
        cmd = [
            exe or self.require(), "--ignore-config", "--newline", "--no-colors", "--progress",
            "--progress-template",
            f"download:{_PROGRESS_PREFIX} %(progress.downloaded_bytes)s %(progress.total_bytes)s "
            "%(progress.total_bytes_estimate)s %(progress.speed)s %(progress.eta)s",
            "--print", f"before_dl:{_TITLE_PREFIX}\t%(title)s",
            "--print", f"after_move:{_FILE_PREFIX}\t%(filepath)s",
            "--continue", "--retries", "3", "--fragment-retries", "3",
            "-P", str(ctx.work_dir), "-o", template,
            "-f", self.format_selector(opts),
            "--yes-playlist" if opts.playlist else "--no-playlist",
        ]
        if opts.audio_only:
            cmd += ["-x", "--audio-format", opts.audio_format or "mp3", "--audio-quality", "0"]
        else:
            cmd += ["--merge-output-format", opts.container or "mp4"]
        if opts.subtitles:
            cmd += ["--write-subs", "--write-auto-subs", "--sub-langs", "en.*,en"]
        limit = ctx.speed_limit_bytes()
        if limit:
            cmd += ["--limit-rate", str(limit)]
        if opts.playlist:  # skip items already fetched by earlier playlist runs
            archive = self._archive or (ctx.data_dir / "yt-dlp-archive.txt")
            cmd += ["--download-archive", str(archive)]
        cmd += ["--", ctx.record.url]
        return cmd

    # ---- parsing ---------------------------------------------------------
    @staticmethod
    def parse_line(line: str) -> Progress | tuple[str, str] | None:
        """Parse one output line into a Progress, ``("title"|"file", value)`` or None."""
        if line.startswith(_PROGRESS_PREFIX + " "):
            tokens = line.split()[1:]
            if len(tokens) < 5:
                return None
            done, total, estimate, speed, eta = (_num(t) for t in tokens[:5])
            return Progress(
                downloaded=int(done or 0),
                total=int(total or estimate or 0) or None,
                speed=speed, eta=int(eta) if eta is not None else None,
            )
        if line.startswith(_TITLE_PREFIX + "\t"):
            return ("title", line.split("\t", 1)[1])
        if line.startswith(_FILE_PREFIX + "\t"):
            return ("file", line.split("\t", 1)[1])
        return None

    @staticmethod
    def friendly_error(tail: list[str]) -> tuple[str, bool]:
        """Translate yt-dlp's last output lines into ``(message, retryable)``."""
        text = "\n".join(tail)
        lowered = text.lower()
        errors = [ln for ln in tail if ln.startswith("ERROR")]
        detail = errors[-1][6:].strip() if errors else (tail[-1] if tail else "unknown error")
        if "unsupported url" in lowered:
            return "This link is not supported. Try the Website or Direct file option.", False
        if "private" in lowered or "sign in" in lowered or "login" in lowered:
            return ("This content requires you to sign in or is private, so it cannot be "
                    "downloaded."), False
        if "video unavailable" in lowered or "not available" in lowered:
            return "This video is unavailable.", False
        if any(h in lowered for h in _NETWORK_HINTS):
            return f"Network problem: {detail}", True
        return detail, False

    # ---- run -------------------------------------------------------------
    def run(self, ctx: EngineContext) -> None:
        cmd = self.build_command(ctx)

        def on_line(line: str) -> None:
            parsed = self.parse_line(line)
            if isinstance(parsed, Progress):
                ctx.report(parsed)
            elif isinstance(parsed, tuple) and parsed[0] == "title":
                ctx.report(Progress(title=parsed[1]))

        code, tail = run_process(cmd, on_line, ctx.control, env=ctx.proxy_env())
        if code != 0:
            message, retryable = self.friendly_error(tail)
            raise EngineError(message, retryable)

    # ---- estimate ----------------------------------------------------------
    def estimate_size(self, url: str, options: DownloadOptions) -> int | None:
        exe = self.executable()
        if not exe:
            return None
        cmd = [exe, "--ignore-config", "--no-playlist", "--skip-download", "-J",
               "-f", self.format_selector(options), "--", url]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=45, check=False)  # noqa: S603
            data = json.loads(out.stdout)
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
        formats = data.get("requested_formats") or [data]
        total = sum(int(f.get("filesize") or f.get("filesize_approx") or 0) for f in formats)
        return total or None
