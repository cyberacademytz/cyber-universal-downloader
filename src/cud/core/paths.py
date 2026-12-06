# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Filesystem helpers: sanitizing names, collision-free paths, safe destinations."""

from __future__ import annotations

import os
import re
import shutil
import unicodedata
from collections.abc import Iterable
from pathlib import Path

from cud.core.models import ConflictPolicy


class PathError(ValueError):
    """Raised when a path or filename is unsafe or unusable."""


_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}
_FORBIDDEN_ROOTS = ("/proc", "/sys", "/dev", "/boot", "/etc", "/bin", "/sbin",
                    "/usr", "/lib", "/lib64", "/run")


def _truncate_bytes(text: str, limit: int) -> str:
    while len(text.encode("utf-8")) > limit and text:
        text = text[:-1]
    return text


def sanitize_filename(name: str, max_bytes: int = 200, default: str = "download") -> str:
    """Turn arbitrary text into a safe single path component.

    Removes path separators and control characters, neutralizes ``.``/``..``
    and reserved names, and truncates to ``max_bytes`` while keeping the extension.
    """
    name = unicodedata.normalize("NFC", name or "")
    name = _INVALID_CHARS.sub("_", name)
    name = re.sub(r"\s+", " ", name).strip().rstrip(". ")
    if name.startswith("."):
        name = "_" + name.lstrip(".")
    if not name or set(name) <= {"_"}:
        return default
    stem, ext = os.path.splitext(name)
    ext = _truncate_bytes(ext, 20)
    if stem.upper() in _RESERVED:
        stem = "_" + stem
    stem = _truncate_bytes(stem, max_bytes - len(ext.encode("utf-8")))
    return (stem.rstrip(". ") or default) + ext


def unique_path(path: Path) -> Path:
    """Return ``path`` or, if it exists, ``name (1).ext``, ``name (2).ext``…"""
    path = Path(path)
    if not path.exists() and not path.is_symlink():
        return path
    name = path.name
    for compound in (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst"):
        if name.lower().endswith(compound):
            stem, ext = name[: -len(compound)], name[-len(compound):]
            break
    else:
        stem, ext = path.stem, path.suffix
    counter = 1
    while True:
        candidate = path.with_name(f"{stem} ({counter}){ext}")
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
        counter += 1


def validate_dest_dir(raw: str | os.PathLike[str], create: bool = True) -> Path:
    """Validate and normalize a destination directory.

    Expands ``~``, resolves to an absolute path, refuses system directories,
    creates it if needed, and checks that it is writable.
    """
    text = os.fspath(raw)
    if not text.strip() or "\x00" in text:
        raise PathError("Please choose a destination folder.")
    path = Path(text).expanduser()
    path = Path(os.path.abspath(path)).resolve()
    for root in _FORBIDDEN_ROOTS:
        if path == Path(root) or Path(root) in path.parents:
            raise PathError(f"Downloads cannot be saved inside {root}.")
    if path.exists() and not path.is_dir():
        raise PathError(f"{path} is not a folder.")
    if create:
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise PathError(f"Cannot create folder {path}: {exc.strerror}") from exc
    if path.exists() and not os.access(path, os.W_OK):
        raise PathError(f"You do not have permission to write to {path}.")
    return path


def safe_join(base: Path, *parts: str) -> Path:
    """Join ``parts`` onto ``base`` and guarantee the result stays inside ``base``."""
    base = Path(base).resolve()
    target = base.joinpath(*parts).resolve()
    if target != base and base not in target.parents:
        raise PathError("Path escapes the destination folder.")
    return target


def validate_output_template(template: str) -> str:
    """Reject output templates that could write outside the work directory."""
    if not template or "\x00" in template:
        raise PathError("The filename template is empty.")
    if template.startswith(("/", "~")) or ".." in Path(template).parts:
        raise PathError("The filename template must be a relative path without '..'.")
    return template


def move_outputs(
    work_dir: Path,
    dest_dir: Path,
    policy: ConflictPolicy = ConflictPolicy.RENAME,
    ignore_suffixes: Iterable[str] = (".aria2", ".part", ".ytdl", ".tmp"),
) -> list[Path]:
    """Move finished top-level entries of ``work_dir`` into ``dest_dir``.

    Applies the collision ``policy`` and returns the final paths.
    """
    ignore = tuple(ignore_suffixes)
    moved: list[Path] = []
    for entry in sorted(Path(work_dir).iterdir()):
        if entry.name.endswith(ignore) or entry.name.startswith(".cud-"):
            continue
        target = Path(dest_dir) / sanitize_filename(entry.name, default=entry.name)
        if target.exists() or target.is_symlink():
            if policy is ConflictPolicy.SKIP:
                moved.append(target)
                continue
            if policy is ConflictPolicy.OVERWRITE:
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            else:
                target = unique_path(target)
        shutil.move(str(entry), str(target))
        moved.append(target)
    return moved


def folder_to_open(path: str, fallback: str = "") -> tuple[Path | None, Path | None]:
    """Decide which folder a "show in folder" action should open.

    Returns ``(folder, item_to_select)``: for a file, its parent folder plus the file; for a folder
    (e.g. a website copy), the folder itself; if the item is gone, the nearest existing parent.
    """
    for candidate in (path, fallback):
        if not candidate:
            continue
        p = Path(candidate).expanduser()
        if p.is_file():
            return p.parent, p
        if p.is_dir():
            return p, None
        for parent in p.parents:
            if parent.is_dir():
                return parent, None
    return None, None


def app_data_dir() -> Path:
    """Directory for the database, work files and logs (XDG data home)."""
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    path = Path(base) / "cud"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_db_path() -> Path:
    """Default SQLite database location."""
    return app_data_dir() / "cud.sqlite3"
