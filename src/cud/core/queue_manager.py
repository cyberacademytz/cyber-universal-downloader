# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Download queue: scheduling, worker threads, pause/resume/cancel/retry, persistence.

The manager owns no GTK objects. Listeners receive ``(event, record)`` callbacks
from worker threads; the GUI marshals them to the main loop with ``GLib.idle_add``.
Several processes (GUI, ``cud daemon``, ``cud`` CLI) may share one database:
jobs are claimed atomically and cross-process pause/cancel is delivered through
the ``pending_command`` column.
"""

from __future__ import annotations

import logging
import os
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path

from cud.core.database import Database
from cud.core.models import (
    ConflictPolicy, DownloadOptions, DownloadRecord, EngineId, Platform, Route, Status,
)
from cud.core.paths import PathError, app_data_dir, move_outputs, validate_dest_dir
from cud.core.router import route as route_url
from cud.core.security import redact_text
from cud.core.settings import Settings
from cud.engines import default_engines
from cud.engines.base import (
    Cancelled, Engine, EngineContext, EngineError, JobControl, Paused, Progress,
)

log = logging.getLogger(__name__)

Listener = Callable[[str, DownloadRecord], None]


class NeedsChoiceError(Exception):
    """The URL could not be classified; the caller must ask the user for a platform."""


def pid_alive(pid: int | None) -> bool:
    """True if a process with ``pid`` exists."""
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class QueueManager:
    """Schedules downloads on worker threads and persists their state."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        engines: dict[EngineId, Engine] | None = None,
        work_root: Path | None = None,
        poll_interval: float = 0.5,
        backoff: Callable[[int], float] = lambda attempt: min(30.0, 2.0 ** attempt),
    ) -> None:
        self.db = db
        self.settings = settings
        self.engines = engines if engines is not None else default_engines()
        self.work_root = Path(work_root) if work_root else app_data_dir() / "work"
        self._poll = poll_interval
        self._backoff = backoff
        self._controls: dict[int, JobControl] = {}
        self._threads: dict[int, threading.Thread] = {}
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._listeners: list[Listener] = []

    # ---- lifecycle -------------------------------------------------------
    def start(self) -> None:
        """Recover interrupted jobs and start the scheduler thread."""
        self._recover()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="cud-scheduler", daemon=True)
        self._thread.start()

    def shutdown(self, wait: float = 8.0) -> None:
        """Pause running jobs (partial data is kept) and stop the scheduler."""
        self._stop.set()
        self._wake.set()
        with self._lock:
            controls = list(self._controls.values())
            threads = list(self._threads.values())
        for control in controls:
            control.request_pause()
        deadline = time.monotonic() + wait
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        if self._thread:
            self._thread.join(2)

    def _recover(self) -> None:
        """Jobs left RUNNING by a dead process go back to the queue."""
        for rec in self.db.list_downloads([Status.RUNNING]):
            if rec.owner_pid != os.getpid() and not pid_alive(rec.owner_pid):
                self.db.update(rec.id, status=Status.QUEUED, owner_pid=None, pending_command=None, speed=0)

    # ---- listeners ---------------------------------------------------------
    def subscribe(self, listener: Listener) -> None:
        """Register a callback for ``added``/``progress``/``status``/``removed`` events."""
        self._listeners.append(listener)

    def unsubscribe(self, listener: Listener) -> None:
        """Remove a callback."""
        if listener in self._listeners:
            self._listeners.remove(listener)

    def _notify(self, event: str, rec: DownloadRecord | None) -> None:
        if rec is None:
            return
        for listener in list(self._listeners):
            try:
                listener(event, rec)
            except Exception:  # a broken listener must never kill a worker
                log.exception("listener failed")

    # ---- public API ----------------------------------------------------------
    def resolve_route(self, url: str, platform: Platform = Platform.AUTO,
                      options: DownloadOptions | None = None, probe=None) -> Route:
        """Route a URL (may block if ``probe`` does network I/O)."""
        mode = (options or DownloadOptions()).web_mode
        return route_url(url, platform, mode, probe)

    def add(
        self,
        url: str,
        dest_dir: str | os.PathLike[str],
        platform: Platform = Platform.AUTO,
        options: DownloadOptions | None = None,
        route: Route | None = None,
        start: bool = True,
    ) -> DownloadRecord:
        """Validate input and enqueue a download.

        Raises :class:`~cud.core.router.InvalidUrlError`, :class:`PathError` or
        :class:`NeedsChoiceError`.
        """
        options = options or DownloadOptions()
        options.respect_robots = True
        dest = validate_dest_dir(dest_dir)
        resolved = route or self.resolve_route(url, platform, options)
        if resolved.needs_user_choice:
            raise NeedsChoiceError(resolved.reason)
        rec = DownloadRecord(url=url.strip(), dest_dir=str(dest), platform=resolved.platform,
                             engine=resolved.engine, kind=resolved.kind, options=options)
        rec = self.db.add_download(rec)
        self._notify("added", rec)
        if start:
            self._wake.set()
        return rec

    def pause(self, download_id: int) -> None:
        """Pause a queued or running download (partial data is kept)."""
        rec = self.db.get(download_id)
        if rec is None:
            return
        control = self._controls.get(download_id)
        if control is not None:
            control.request_pause()
        elif rec.status is Status.RUNNING:
            self.db.set_command(download_id, "pause")
        elif rec.status is Status.QUEUED:
            self._notify("status", self.db.update(download_id, status=Status.PAUSED))

    def resume(self, download_id: int) -> None:
        """Put a paused download back in the queue."""
        rec = self.db.get(download_id)
        if rec and rec.status is Status.PAUSED:
            self._notify("status", self.db.update(download_id, status=Status.QUEUED, error=""))
            self._wake.set()
        elif rec and rec.status is Status.RUNNING and rec.pending_command == "pause":
            self.db.set_command(download_id, None)

    def cancel(self, download_id: int) -> None:
        """Cancel a download and discard its partial data."""
        rec = self.db.get(download_id)
        if rec is None or rec.status.is_final:
            return
        control = self._controls.get(download_id)
        if control is not None:
            control.request_cancel()
        elif rec.status is Status.RUNNING:
            self.db.set_command(download_id, "cancel")
        else:
            self._discard_tmp(rec)
            self._notify("status", self.db.update(download_id, status=Status.CANCELED,
                                                  finished_at=time.time(), speed=0))

    def retry(self, download_id: int) -> None:
        """Re-queue a failed or canceled download."""
        rec = self.db.get(download_id)
        if rec and rec.status in (Status.FAILED, Status.CANCELED):
            self._notify("status", self.db.update(
                download_id, status=Status.QUEUED, retries=0, error="", finished_at=None,
                progress=0, speed=0))
            self._wake.set()

    def redownload(self, download_id: int) -> DownloadRecord | None:
        """Create a fresh queue entry from an existing record."""
        rec = self.db.get(download_id)
        if rec is None:
            return None
        new = DownloadRecord(url=rec.url, dest_dir=rec.dest_dir, platform=rec.platform,
                             engine=rec.engine, kind=rec.kind, options=rec.options)
        new = self.db.add_download(new)
        self._notify("added", new)
        self._wake.set()
        return new

    def remove(self, download_id: int, delete_files: bool = False) -> None:
        """Remove a record (cancelling it first). Optionally delete the downloaded files."""
        rec = self.db.get(download_id)
        if rec is None:
            return
        if not rec.status.is_final:
            self.cancel(download_id)
            thread = self._threads.get(download_id)
            if thread:
                thread.join(6)
        self._discard_tmp(rec)
        if delete_files and rec.output_path:
            self._delete_output(rec)
        self.db.delete(download_id)
        self._notify("removed", rec)

    def clear_finished(self, statuses: tuple[Status, ...] = (Status.COMPLETED, Status.FAILED, Status.CANCELED)) -> int:
        """Delete the records of finished downloads (files on disk are kept). Returns how many."""
        count = 0
        for rec in self.db.list_downloads([s for s in statuses if s.is_final]):
            self._discard_tmp(rec)
            self.db.delete(rec.id)
            self._notify("removed", rec)
            count += 1
        return count

    def _delete_output(self, rec: DownloadRecord) -> None:
        target = Path(rec.output_path)
        try:
            dest = Path(rec.dest_dir).resolve()
            resolved = target.resolve()
            if dest not in resolved.parents:   # never delete outside the destination folder
                return
            if resolved.is_dir():
                shutil.rmtree(resolved, ignore_errors=True)
            else:
                resolved.unlink(missing_ok=True)
        except OSError:
            log.warning("could not delete %s", target)

    def _discard_tmp(self, rec: DownloadRecord) -> None:
        if rec.tmp_dir:
            tmp = Path(rec.tmp_dir)
            if self.work_root.resolve() in tmp.resolve().parents:
                shutil.rmtree(tmp, ignore_errors=True)

    # ---- scheduler ----------------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(self._poll)
            self._wake.clear()
            if self._stop.is_set():
                break
            try:
                self._apply_commands()
                self._schedule()
            except Exception:
                log.exception("scheduler error")

    def _apply_commands(self) -> None:
        for rec in self.db.list_downloads([Status.RUNNING]):
            control = self._controls.get(rec.id)
            if rec.pending_command and control is not None:
                (control.request_pause if rec.pending_command == "pause" else control.request_cancel)()
                self.db.set_command(rec.id, None)

    def _schedule(self) -> None:
        limit = int(self.settings.get("max_simultaneous"))
        with self._lock:
            slots = limit - len(self._controls)
            if slots <= 0:
                return
            for rec in self.db.list_downloads([Status.QUEUED]):
                if slots <= 0:
                    break
                if self.db.claim(rec.id, os.getpid()):
                    control = JobControl()
                    self._controls[rec.id] = control
                    thread = threading.Thread(target=self._run_job, args=(rec.id, control),
                                              name=f"cud-job-{rec.id}", daemon=True)
                    self._threads[rec.id] = thread
                    thread.start()
                    slots -= 1

    # ---- worker -------------------------------------------------------------
    def _make_reporter(self, download_id: int) -> Callable[[Progress], None]:
        last = [0.0]

        def report(p: Progress) -> None:
            now = time.monotonic()
            if now - last[0] < 0.4 and p.title is None and p.activity is None:
                return
            last[0] = now
            fields: dict[str, object] = {"downloaded_bytes": p.downloaded, "speed": p.speed or 0.0,
                                         "eta": p.eta, "total_bytes": p.total or 0,
                                         "progress": p.fraction()}
            if p.title:
                fields["title"] = p.title[:300]
            if p.activity is not None:
                fields["activity"] = p.activity[:200]
            self._notify("progress", self.db.update(download_id, **fields))

        return report

    def _run_job(self, download_id: int, control: JobControl) -> None:
        try:
            self._execute(download_id, control)
        except Exception as exc:  # last-resort safety net
            log.exception("unexpected job failure")
            self._finish(download_id, Status.FAILED, error=f"Unexpected error: {redact_text(str(exc))}")
        finally:
            with self._lock:
                self._controls.pop(download_id, None)
                self._threads.pop(download_id, None)
            self.db.update(download_id, owner_pid=None, speed=0)
            self._wake.set()

    def _paused_status(self) -> Status:
        """Jobs interrupted by app shutdown return to the queue so they resume on restart."""
        return Status.QUEUED if self._stop.is_set() else Status.PAUSED

    def _finish(self, download_id: int, status: Status, **fields: object) -> None:
        self._notify("status", self.db.update(
            download_id, status=status, speed=0, eta=None, owner_pid=None,
            finished_at=time.time() if status.is_final else None, **fields))

    def _execute(self, download_id: int, control: JobControl) -> None:
        rec = self.db.get(download_id)
        if rec is None:
            return
        self._notify("status", rec)
        engine = self.engines.get(rec.engine)
        if engine is None or not engine.is_available():
            hint = engine.install_hint if engine else ""
            name = engine.name if engine else rec.engine.value
            self._finish(download_id, Status.FAILED, error=f"{name} is not installed. {hint}".strip())
            return
        work_dir = Path(rec.tmp_dir) if rec.tmp_dir else self.work_root / f"job-{download_id}"
        work_dir.mkdir(parents=True, exist_ok=True)
        self.db.update(download_id, tmp_dir=str(work_dir), activity="")
        ctx = EngineContext(record=rec, options=rec.options, work_dir=work_dir, settings=self.settings,
                            control=control, report=self._make_reporter(download_id),
                            data_dir=app_data_dir())
        max_retries = int(self.settings.get("max_retries"))
        attempt = rec.retries
        while True:
            try:
                engine.run(ctx)
                break
            except Paused:
                self._finish(download_id, self._paused_status())
                return
            except Cancelled:
                self._discard_tmp(self.db.get(download_id) or rec)
                self._finish(download_id, Status.CANCELED, tmp_dir="")
                return
            except EngineError as exc:
                message = redact_text(exc.message)
                if exc.retryable and attempt < max_retries:
                    attempt += 1
                    self._notify("progress", self.db.update(
                        download_id, retries=attempt, error=f"{message} — retrying ({attempt}/{max_retries})"))
                    try:
                        control.sleep(self._backoff(attempt))
                    except Paused:
                        self._finish(download_id, self._paused_status())
                        return
                    except Cancelled:
                        self._discard_tmp(rec)
                        self._finish(download_id, Status.CANCELED, tmp_dir="")
                        return
                    continue
                self._finish(download_id, Status.FAILED, error=message, retries=attempt)
                return
        self._complete(download_id, rec, work_dir)

    def _complete(self, download_id: int, rec: DownloadRecord, work_dir: Path) -> None:
        try:
            policy = ConflictPolicy(rec.options.conflict_policy)
        except ValueError:
            policy = ConflictPolicy.RENAME
        try:
            outputs = move_outputs(work_dir, Path(rec.dest_dir), policy)
        except (OSError, PathError) as exc:
            self._finish(download_id, Status.FAILED, error=f"Could not save the file: {exc}")
            return
        shutil.rmtree(work_dir, ignore_errors=True)
        note = "" if outputs else "Nothing new to download (already saved earlier)."
        final = self.db.get(download_id)
        self._finish(
            download_id, Status.COMPLETED, error=note, tmp_dir="", progress=1.0,
            output_path=str(outputs[0]) if outputs else "",
            total_bytes=final.total_bytes if final and final.total_bytes else (final.downloaded_bytes if final else 0),
        )
