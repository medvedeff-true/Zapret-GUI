"""Translate Flowseal-style ``general*.bat`` strategies into nfqws arguments.

Only the new strategy format is supported: ``general.bat`` and
``general (….bat`` which start ``winws.exe`` via ``start``.  ``--wf-tcp`` and
``--wf-udp`` select the traffic WinDivert intercepts; on Linux they become the
nftables port sets, so they are returned separately and never passed to nfqws.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import shlex

WINDOWS_ONLY_OPTIONS = ("--wf-", "--ssid-filter", "--nlm-filter")
_SEGMENT_SEPARATOR = "--new"


class StrategyParseError(ValueError):
    pass


@dataclass(frozen=True)
class Strategy:
    name: str
    wf_tcp: str
    wf_udp: str
    segments: tuple[tuple[str, ...], ...]


def list_strategies(core_dir: Path) -> list[str]:
    core_dir = Path(core_dir)
    names = sorted(p.stem for p in core_dir.glob("general (*).bat") if p.is_file())
    if (core_dir / "general.bat").is_file():
        names.insert(0, "general")
    return names


def _command_line(text: str) -> str:
    logical: list[str] = []
    current = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.endswith("^"):
            current += line[:-1] + " "
            continue
        logical.append(current + line)
        current = ""
    if current:
        logical.append(current)
    for line in logical:
        marker = line.find('winws.exe"')
        if marker >= 0:
            return line[marker + len('winws.exe"'):]
    raise StrategyParseError("no winws.exe command found")


def parse_strategy(path: Path, *, bin_dir: Path, lists_dir: Path, game_tcp: str, game_udp: str) -> Strategy:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise StrategyParseError(f"{path.name}: {exc}") from exc
    try:
        command = _command_line(text)
    except StrategyParseError as exc:
        raise StrategyParseError(f"{path.name}: {exc}") from None

    replacements = {
        "%BIN%": str(bin_dir).rstrip("/") + "/",
        "%LISTS%": str(lists_dir).rstrip("/") + "/",
        "%GameFilterTCP%": game_tcp,
        "%GameFilterUDP%": game_udp,
        "%GameFilter%": game_tcp,
    }
    for key, value in replacements.items():
        command = command.replace(key, value)
    if "%" in command:
        raise StrategyParseError(f"{path.name}: unresolved variable in command")
    command = re.sub(r"\^(.)", r"\1", command)  # cmd.exe escape, e.g. ^! -> !
    command = command.replace("\\", "/")
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError as exc:
        raise StrategyParseError(f"{path.name}: {exc}") from None
    # bin/lists directories end with "/" so "%BIN%x" expands to "/b//x" only if
    # the bat wrote "%BIN%/x"; normalise duplicate slashes in option values.
    tokens = [token.replace("//", "/") for token in tokens]

    wf_tcp = wf_udp = ""
    segments: list[tuple[str, ...]] = []
    current: list[str] = []
    for token in tokens:
        if token.startswith("--wf-tcp="):
            wf_tcp = token.split("=", 1)[1]
            continue
        if token.startswith("--wf-udp="):
            wf_udp = token.split("=", 1)[1]
            continue
        if token.startswith(WINDOWS_ONLY_OPTIONS):
            continue
        if token == _SEGMENT_SEPARATOR:
            if current:
                segments.append(tuple(current))
            current = []
            continue
        current.append(token)
    if current:
        segments.append(tuple(current))
    if not segments:
        raise StrategyParseError(f"{path.name}: no strategy segments")
    if not (wf_tcp or wf_udp):
        raise StrategyParseError(f"{path.name}: no --wf-tcp/--wf-udp ports")
    return Strategy(name=path.stem, wf_tcp=wf_tcp, wf_udp=wf_udp, segments=tuple(segments))
