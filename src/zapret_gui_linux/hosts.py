"""Managed AI DNS block inside /etc/hosts."""
from __future__ import annotations

import os
from pathlib import Path

HOSTS_FILE = Path("/etc/hosts")
BEGIN = "# BEGIN zapret-gui ai-dns"
END = "# END zapret-gui ai-dns"


def _split(text: str) -> tuple[list[str], list[str], list[str]]:
    lines = text.splitlines()
    try:
        start = lines.index(BEGIN)
    except ValueError:
        return lines, [], []
    try:
        end = lines.index(END, start + 1)
    except ValueError:
        end = len(lines)  # unterminated block: everything after BEGIN is ours
    return lines[:start], lines[start + 1:end], lines[end + 1:]


def strip_block(text: str) -> str:
    before, _, after = _split(text)
    lines = before + after
    return "".join(line + "\n" for line in lines)


def current_block(text: str) -> str:
    return "".join(line + "\n" for line in _split(text)[1])


def with_block(text: str, body: str) -> str:
    base = strip_block(text)
    return base + BEGIN + "\n" + body + ("" if body.endswith("\n") or not body else "\n") + END + "\n"


def write_in_place(path: Path, text: str) -> None:
    """Rewrite without replacing the inode, so ownership, mode and SELinux label stay."""
    with open(path, "r+", encoding="utf-8") as handle:
        handle.seek(0)
        handle.write(text)
        handle.truncate()
        handle.flush()
        os.fsync(handle.fileno())
