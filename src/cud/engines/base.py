# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Engine adapter base classes and shared subprocess handling."""

from __future__ import annotations

import abc
import logging
import os
import queue
import shutil
import signal
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from cud.core.models import DownloadOptions, DownloadRecord, EngineId
from cud.core.security import redact_args, redact_text
from cud.core.settings import Settings

log = logging.getLogger(__name__)


class EngineError(Exception):
    """A failure with a human-readable message. ``retryable`` marks transient errors."""

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


class EngineMissingError(EngineError):
    """The engine's executable or library is not installed."""

    def __init__(self, name: str, hint: str) -> None:
        super().__init__(f"{name} is not installed. {hint}", retryable=False)


class Paused(Exception):
    """Raised by engines when the job was paused (partial data is kept)."""


class Cancelled(Exception):
    """Raised by engines when the job was cancelled."""


@dataclass
class Progress:
    """A progress snapshot reported by an engine."""

    downloaded: int = 0
    total: int | None = None
    speed: float | None = None
    eta: int | None = None
    title: str | None = None
    activity: str | None = None      # live status text shown under the name
    percent: float | None = None   # overrides downloaded/total when set (0..1)

    def fraction(self) -> float:
        """Progress as 0..1 (0 if unknown)."""
        if self.percent is not None:
            return max(0.0, min(1.0, self.percent))
        if self.total:
            return max(0.0, min(1.0, self.downloaded / self.total))
        return 0.0


class JobControl:
    """Thread-safe pause/cancel flags shared between the queue and an engine."""

    def __init__(self) -> None:
        self._pause = threading.Event()
        self._cancel = threading.Event()
        self._wake = threading.Event()

    def request_pause(self) -> None:
        """Ask the engine to stop and keep partial data."""
        self._pause.set()
        self._wake.set()

    def request_cancel(self) -> None:
        """Ask the engine to stop and discard the job."""
        self._cancel.set()
        self._wake.set()

    @property
    def should_stop(self) -> bool:
        """True if a pause or cancel was requested."""
        return self._pause.is_set() or self._cancel.is_set()

    def raise_if_stopped(self) -> None:
        """Raise :class:`Cancelled` or :class:`Paused` if requested."""
        if self._cancel.is_set():
            raise Cancelled()
        if self._pause.is_set():
            raise Paused()

    def sleep(self, seconds: float) -> None:
        """Sleep up to ``seconds``, waking early on pause/cancel, then raise if stopped."""
        self._wake.wait(seconds)
        self.raise_if_stopped()


@dataclass
class EngineContext:
    """Everything an engine needs to run one job."""

    record: DownloadRecord
    options: DownloadOptions
    work_dir: Path
    settings: Settings
    control: JobControl
    report: Callable[[Progress], None]
    data_dir: Path = field(default_factory=lambda: Path.home() / ".local" / "share" / "cud")

    def proxy_env(self) -> dict[str, str]:
        """Proxy environment variables (keeps credentials out of argv)."""
        proxy = self.settings.proxy_url_with_auth()
        if not proxy:
            return {}
        return {k: proxy for k in ("http_proxy", "https_proxy", "all_proxy",
                                    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")}

    def speed_limit_bytes(self) -> int:
        """Effective download limit in bytes/s (per-job limit wins over the global one)."""
        kbps = self.options.speed_limit_kbps or int(self.settings.get("speed_limit_kbps") or 0)
        return kbps * 1024


class Engine(abc.ABC):
    """Base class of all engine adapters."""

    id: EngineId
    name: str
    install_hint: str = ""

    @abc.abstractmethod
    def executable(self) -> str | None:
        """Absolute path of the executable, or ``None`` if unavailable."""

    def is_available(self) -> bool:
        """True if the engine can be used."""
        return self.executable() is not None

    def version(self) -> str | None:
        """Installed version string, if it can be determined."""
        exe = self.executable()
        if not exe:
            return None
        try:
            out = subprocess.run([exe, "--version"], capture_output=True, text=True,
                                 timeout=10, check=False).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        return (out.strip().splitlines() or [""])[0] or None

    def estimate_size(self, url: str, options: DownloadOptions) -> int | None:
        """Best-effort size estimate in bytes (blocking; call off the UI thread)."""
        return None

    @abc.abstractmethod
    def run(self, ctx: EngineContext) -> None:
        """Run the job to completion, writing into ``ctx.work_dir``.

        Must raise :class:`Paused` / :class:`Cancelled` when ``ctx.control`` says so and
        :class:`EngineError` on failure. Must not touch the GTK main loop.
        """

    def require(self) -> str:
        """Return the executable path or raise :class:`EngineMissingError`."""
        exe = self.executable()
        if not exe:
            raise EngineMissingError(self.name, self.install_hint)
        return exe


def find_executable(*names: str) -> str | None:
    """First of ``names`` found on PATH."""
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def run_process(
    cmd: Sequence[str],
    on_line: Callable[[str], None],
    control: JobControl,
    *,
    env: dict[str, str] | None = None,
    cwd: str | os.PathLike[str] | None = None,
    tail_lines: int = 15,
    tick: Callable[[], None] | None = None,
) -> tuple[int, list[str]]:
    """Run ``cmd`` (never through a shell), streaming merged output line by line.

    Returns ``(returncode, last_lines)``. On pause/cancel the process group is
    terminated and :class:`Paused`/:class:`Cancelled` is raised.
    """
    full_env = dict(os.environ)
    full_env.update(env or {})
    log.info("Running: %s", " ".join(redact_args(cmd)))
    proc = subprocess.Popen(  # noqa: S603
        list(cmd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        text=True, errors="replace", env=full_env, cwd=cwd, start_new_session=True, bufsize=1,
    )
    lines: queue.Queue[str | None] = queue.Queue()

    def reader() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.put(line.rstrip("\r\n"))
        lines.put(None)

    threading.Thread(target=reader, daemon=True).start()
    tail: deque[str] = deque(maxlen=tail_lines)
    finished = False
    try:
        while not finished:
            if control.should_stop:
                _terminate(proc)
                control.raise_if_stopped()
            if tick is not None:
                tick()                      # may raise EngineError (stall watchdog)
            try:
                line = lines.get(timeout=0.25)
            except queue.Empty:
                continue
            if line is None:
                finished = True
                break
            tail.append(redact_text(line))
            on_line(line)
        proc.wait()
    finally:
        if proc.poll() is None:
            _terminate(proc)
        if proc.stdout is not None:
            proc.stdout.close()
    return proc.returncode, list(tail)


def _terminate(proc: subprocess.Popen[str]) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return
    deadline = time.monotonic() + 5
    while proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.1)
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        proc.wait()
