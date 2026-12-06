#!/usr/bin/env python3
# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT
"""Idempotently add the standard author / licence header to every source file."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINES = [
    "Cyber Universal Downloader (CUD)",
    "Author:    www.tca.ac.tz  <https://www.tca.ac.tz>",
    "Copyright: (c) 2026 www.tca.ac.tz",
    "License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT",
]
STYLES = {".py": "#", ".sh": "#", ".yml": "#", ".sql": "--"}
SKIP_DIRS = {"__pycache__", ".git", "dist", ".venv", "build"}


def header(prefix: str) -> str:
    return "".join(f"{prefix} {line}\n" for line in LINES)


def process(path: Path) -> bool:
    prefix = STYLES[path.suffix]
    text = path.read_text(encoding="utf-8")
    if "Author:    www.tca.ac.tz" in text:
        return False
    # drop an older two-line header if present
    text = text.replace("# SPDX-License-Identifier: MIT\n# Copyright (c) 2026 www.tca.ac.tz\n", "")
    lines = text.splitlines(keepends=True)
    shebang = lines[0] if lines and lines[0].startswith("#!") else ""
    body = "".join(lines[1:] if shebang else lines)
    sep = "\n" if path.suffix in (".py", ".sql", ".sh") else ""
    path.write_text(shebang + header(prefix) + sep + body.lstrip("\n"), encoding="utf-8")
    return True


def main() -> None:
    changed = 0
    for path in sorted(ROOT.rglob("*")):
        if path.is_file() and path.suffix in STYLES and not (SKIP_DIRS & set(path.parts)):
            if path.name == "__init__.py" and path.stat().st_size == 0:
                pass
            changed += process(path)
    print(f"headers added to {changed} files")


if __name__ == "__main__":
    main()
