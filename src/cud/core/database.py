# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Thread-safe SQLite persistence for downloads, resume metadata and settings."""

from __future__ import annotations

import enum
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from cud.core.models import DownloadRecord, Status
from cud.core.security import redact_url

_SCHEMA = Path(__file__).with_name("schema.sql")

_COLUMNS = {
    "url", "platform", "engine", "kind", "status", "title", "dest_dir",
    "output_path", "tmp_dir", "progress", "downloaded_bytes", "total_bytes",
    "speed", "eta", "retries", "error", "activity", "owner_pid", "pending_command",
    "finished_at",
}


class Database:
    """SQLite wrapper. One connection guarded by a lock, WAL mode for multi-process use."""

    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            if self.path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(_SCHEMA.read_text(encoding="utf-8"))
            columns = {r["name"] for r in self._conn.execute("PRAGMA table_info(downloads)")}
            if "activity" not in columns:      # databases created by earlier versions
                self._conn.execute("ALTER TABLE downloads ADD COLUMN activity TEXT NOT NULL DEFAULT ''")
            self._conn.commit()

    def close(self) -> None:
        """Close the connection."""
        with self._lock:
            self._conn.close()

    # ---- downloads -------------------------------------------------------
    def add_download(self, rec: DownloadRecord) -> DownloadRecord:
        """Insert ``rec`` (credentials stripped from the URL) and return it with its id."""
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO downloads (url, platform, engine, kind, status, title,
                   dest_dir, options_json, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (redact_url(rec.url), rec.platform.value, rec.engine.value, rec.kind.value,
                 rec.status.value, rec.title, rec.dest_dir, rec.options.to_json(), now, now),
            )
            self._conn.commit()
            return self.get(int(cur.lastrowid))  # type: ignore[arg-type,return-value]

    def get(self, download_id: int) -> DownloadRecord | None:
        """Return one record or ``None``."""
        with self._lock:
            row = self._conn.execute("SELECT * FROM downloads WHERE id=?", (download_id,)).fetchone()
        return DownloadRecord.from_row(row) if row else None

    def update(self, download_id: int, **fields: Any) -> DownloadRecord | None:
        """Update columns of a record (``options=`` accepts a DownloadOptions)."""
        sets, vals = [], []
        for key, value in fields.items():
            if key == "options":
                key, value = "options_json", value.to_json()
            elif key not in _COLUMNS:
                raise KeyError(f"unknown column {key!r}")
            if isinstance(value, enum.Enum):
                value = value.value
            sets.append(f"{key}=?")
            vals.append(value)
        sets.append("updated_at=?")
        vals.extend([time.time(), download_id])
        with self._lock:
            self._conn.execute(f"UPDATE downloads SET {', '.join(sets)} WHERE id=?", vals)  # noqa: S608
            self._conn.commit()
        return self.get(download_id)

    def list_downloads(
        self,
        statuses: list[Status] | None = None,
        *,
        search: str = "",
        platform: str = "",
        kind: str = "",
        folder: str = "",
        since: float | None = None,
        newest_first: bool = False,
        limit: int = 1000,
    ) -> list[DownloadRecord]:
        """List records with optional filters (used by the queue and library pages)."""
        where, args = [], []
        if statuses:
            where.append(f"status IN ({','.join('?' * len(statuses))})")
            args.extend(s.value for s in statuses)
        if search:
            like = f"%{search.replace('%', '').replace('_', '')}%"
            where.append("(title LIKE ? OR url LIKE ? OR output_path LIKE ?)")
            args.extend([like, like, like])
        if platform:
            where.append("platform=?")
            args.append(platform)
        if kind:
            where.append("kind=?")
            args.append(kind)
        if folder:
            where.append("dest_dir LIKE ?")
            args.append(f"%{folder.replace('%', '')}%")
        if since is not None:
            where.append("created_at>=?")
            args.append(since)
        sql = "SELECT * FROM downloads"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += f" ORDER BY id {'DESC' if newest_first else 'ASC'} LIMIT ?"  # noqa: S608
        args.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [DownloadRecord.from_row(r) for r in rows]

    def signature(self) -> tuple[int, float, float]:
        """Cheap change detector ``(row count, newest update, newest finish)`` for UI polling."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*), COALESCE(MAX(updated_at), 0), COALESCE(MAX(finished_at), 0) FROM downloads"
            ).fetchone()
        return int(row[0]), float(row[1]), float(row[2])

    def delete(self, download_id: int) -> None:
        """Delete a record (and its resume metadata)."""
        with self._lock:
            self._conn.execute("DELETE FROM downloads WHERE id=?", (download_id,))
            self._conn.commit()

    def claim(self, download_id: int, pid: int) -> bool:
        """Atomically move a QUEUED download to RUNNING for ``pid``."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE downloads SET status='running', owner_pid=?, pending_command=NULL,"
                " updated_at=? WHERE id=? AND status='queued'",
                (pid, time.time(), download_id),
            )
            self._conn.commit()
            return cur.rowcount == 1

    def set_command(self, download_id: int, command: str | None) -> None:
        """Ask the process that owns a running download to ``pause`` or ``cancel`` it."""
        self.update(download_id, pending_command=command)

    # ---- resume metadata -------------------------------------------------
    def set_resume(self, download_id: int, key: str, value: str) -> None:
        """Store an engine-specific resume value."""
        with self._lock:
            self._conn.execute(
                "INSERT INTO resume_metadata (download_id, key, value) VALUES (?,?,?)"
                " ON CONFLICT(download_id, key) DO UPDATE SET value=excluded.value",
                (download_id, key, value),
            )
            self._conn.commit()

    def get_resume(self, download_id: int) -> dict[str, str]:
        """Return all resume metadata of a download."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT key, value FROM resume_metadata WHERE download_id=?", (download_id,)
            ).fetchall()
        return {r["key"]: r["value"] for r in rows}

    # ---- settings --------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        """Read a JSON-encoded setting."""
        with self._lock:
            row = self._conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except ValueError:
            return default

    def set_setting(self, key: str, value: Any) -> None:
        """Write a JSON-encoded setting."""
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings (key, value) VALUES (?,?)"
                " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)),
            )
            self._conn.commit()
