# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""aria2 adapter using its JSON-RPC interface (direct files and torrents)."""

from __future__ import annotations

import atexit
import base64
import json
import logging
import secrets
import socket
import subprocess
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from cud.core.models import DownloadOptions, EngineId, Kind
from cud.core.paths import sanitize_filename
from cud.engines.base import (
    Engine, EngineContext, EngineError, Progress, find_executable,
)

log = logging.getLogger(__name__)

Transport = Callable[[str, bytes], bytes]
_FATAL_CODES = {3, 9, 13, 24}  # not found, disk full, file exists, auth failed


class Aria2RpcError(Exception):
    """The RPC server returned an error or could not be reached."""


def _http_transport(url: str, payload: bytes) -> bytes:
    request = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=15) as resp:  # noqa: S310 (localhost only)
        return resp.read()


class Aria2Rpc:
    """Minimal aria2 JSON-RPC client. ``transport`` is injectable for tests."""

    def __init__(self, url: str, secret: str, transport: Transport | None = None) -> None:
        self.url = url
        self._secret = secret
        self._transport = transport or _http_transport
        self._ids = 0

    def call(self, method: str, *params: Any) -> Any:
        """Invoke ``aria2.<method>`` and return its result."""
        self._ids += 1
        body = {"jsonrpc": "2.0", "id": str(self._ids), "method": f"aria2.{method}",
                "params": [f"token:{self._secret}", *params]}
        try:
            raw = self._transport(self.url, json.dumps(body).encode())
            reply = json.loads(raw)
        except (OSError, ValueError) as exc:
            raise Aria2RpcError(f"aria2 is not responding: {exc}") from exc
        if "error" in reply:
            raise Aria2RpcError(str(reply["error"].get("message", reply["error"])))
        return reply["result"]

    def add_uri(self, uris: list[str], options: dict[str, str]) -> str:
        """Add a URL/magnet; returns the GID."""
        return str(self.call("addUri", uris, options))

    def add_torrent(self, data: bytes, options: dict[str, str]) -> str:
        """Add a .torrent file's bytes; returns the GID."""
        return str(self.call("addTorrent", base64.b64encode(data).decode(), [], options))

    def tell_status(self, gid: str) -> dict[str, Any]:
        """Status dictionary of a download."""
        return dict(self.call("tellStatus", gid))

    def remove(self, gid: str) -> None:
        """Forcefully remove a download from aria2 (partial data stays on disk)."""
        for method in ("forceRemove", "removeDownloadResult"):
            try:
                self.call(method, gid)
            except Aria2RpcError:
                pass


class Aria2Daemon:
    """Lazily starts one private ``aria2c --enable-rpc`` process bound to localhost."""

    def __init__(self, executable: str) -> None:
        self._exe = executable
        self._proc: subprocess.Popen[bytes] | None = None
        self._rpc: Aria2Rpc | None = None
        self._lock = threading.Lock()

    def rpc(self) -> Aria2Rpc:
        """Return a client for a running daemon, starting it if needed."""
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self._start()
            assert self._rpc is not None
            return self._rpc

    def _start(self) -> None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        secret = secrets.token_urlsafe(24)
        self._proc = subprocess.Popen(  # noqa: S603
            [self._exe, "--enable-rpc", f"--rpc-listen-port={port}", f"--rpc-secret={secret}",
             "--rpc-listen-all=false", "--no-conf=true", "--quiet=true",
             "--max-concurrent-downloads=16", "--check-integrity=false"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        atexit.register(self.stop)
        self._rpc = Aria2Rpc(f"http://127.0.0.1:{port}/jsonrpc", secret)
        for _ in range(50):
            try:
                self._rpc.call("getVersion")
                return
            except Aria2RpcError:
                time.sleep(0.1)
        self.stop()
        raise EngineError("Could not start the aria2 download service.")

    def stop(self) -> None:
        """Terminate the daemon."""
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
        self._proc = None


class Aria2Engine(Engine):
    """Direct HTTP(S)/FTP downloads and torrents through aria2."""

    id = EngineId.ARIA2
    name = "aria2"
    install_hint = "Install the `aria2` package."

    def __init__(self, executable: str | None = None, rpc: Aria2Rpc | None = None,
                 poll_interval: float = 0.5) -> None:
        self._exe = executable
        self._rpc = rpc
        self._daemon: Aria2Daemon | None = None
        self._poll = poll_interval

    def executable(self) -> str | None:
        return self._exe or find_executable("aria2c")

    def is_available(self) -> bool:
        return self._rpc is not None or super().is_available()

    def _client(self) -> Aria2Rpc:
        if self._rpc is not None:
            return self._rpc
        if self._daemon is None:
            self._daemon = Aria2Daemon(self.require())
        return self._daemon.rpc()

    # ---- options -----------------------------------------------------------
    @staticmethod
    def build_options(ctx: EngineContext) -> dict[str, str]:
        """Translate options into aria2 RPC options (all values are strings)."""
        opts = ctx.options
        connections = max(1, min(16, int(opts.connections or 1)))
        out: dict[str, str] = {
            "dir": str(ctx.work_dir),
            "continue": "true",
            "allow-overwrite": "true",
            "auto-file-renaming": "false",
            "max-connection-per-server": str(connections),
            "split": str(connections),
            "min-split-size": "1M",
            "max-tries": "3",
            "retry-wait": "3",
            "seed-time": "0",          # stop as soon as a torrent finishes downloading
        }
        if opts.filename:
            out["out"] = sanitize_filename(opts.filename)
        limit = ctx.speed_limit_bytes()
        if limit:
            out["max-download-limit"] = str(limit)
        proxy = ctx.settings.get("proxy_url")
        if proxy:
            out["all-proxy"] = proxy
            user = ctx.settings.get("proxy_username")
            if user:
                out["all-proxy-user"] = user
                out["all-proxy-passwd"] = ctx.settings.proxy_password()
        if opts.sequential:
            # aria2 has no strict sequential mode; prefer the start/end of files and
            # request pieces in order for HTTP(S).
            out["bt-prioritize-piece"] = "head=8M,tail=8M"
            out["stream-piece-selector"] = "inorder"
        return out

    # ---- run -----------------------------------------------------------------
    def run(self, ctx: EngineContext) -> None:
        rpc = self._client()
        options = self.build_options(ctx)
        url = ctx.record.url
        try:
            if ctx.record.kind is Kind.TORRENT and urlsplit(url).scheme in ("http", "https"):
                gid = rpc.add_torrent(self._fetch_torrent(url), options)
            else:
                gid = rpc.add_uri([url], options)
        except Aria2RpcError as exc:
            raise EngineError(f"Could not start the download: {exc}", retryable=True) from exc
        try:
            self._monitor(rpc, gid, ctx)
        except BaseException:
            rpc.remove(gid)
            raise

    @staticmethod
    def _fetch_torrent(url: str) -> bytes:
        request = urllib.request.Request(url, headers={"User-Agent": "cud/0.1"})
        try:
            with urllib.request.urlopen(request, timeout=30) as resp:  # noqa: S310
                data = resp.read(5 * 1024 * 1024 + 1)
        except OSError as exc:
            raise EngineError(f"Could not fetch the torrent file: {exc}", retryable=True) from exc
        if len(data) > 5 * 1024 * 1024:
            raise EngineError("The torrent file is unexpectedly large.")
        return data

    def _monitor(self, rpc: Aria2Rpc, gid: str, ctx: EngineContext) -> None:
        while True:
            ctx.control.raise_if_stopped()
            try:
                status = rpc.tell_status(gid)
            except Aria2RpcError as exc:
                raise EngineError(str(exc), retryable=True) from exc
            followed = status.get("followedBy")
            if followed:                       # magnet metadata finished; real download follows
                gid = followed[0]
                continue
            done = int(status.get("completedLength", 0))
            total = int(status.get("totalLength", 0))
            speed = float(status.get("downloadSpeed", 0))
            eta = int((total - done) / speed) if speed > 0 and total > done else None
            title = (status.get("bittorrent") or {}).get("info", {}).get("name")
            ctx.report(Progress(downloaded=done, total=total or None, speed=speed, eta=eta, title=title))
            state = status.get("status")
            if state in ("complete", "seeding"):
                return
            if state == "error":
                code = int(status.get("errorCode", 0))
                msg = status.get("errorMessage") or "download failed"
                raise EngineError(f"aria2: {msg}", retryable=code not in _FATAL_CODES)
            if state == "removed":
                raise EngineError("The download was removed unexpectedly.", retryable=True)
            ctx.control.sleep(self._poll)

    def estimate_size(self, url: str, options: DownloadOptions) -> int | None:
        from cud.core.router import probe_file_info
        return probe_file_info(url)[0]
