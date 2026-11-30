"""Validated request/config model shared by the GUI and the root helper.

Everything crossing from the user to root goes through :func:`parse_request`:
the helper accepts only a strategy *name* from its own catalog, a Game Filter
mode, an autostart flag and the contents of four fixed user lists.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import ipaddress
import json
import os
from pathlib import Path
import re

USER_LISTS = (
    "list-general-user.txt",
    "list-exclude-user.txt",
    "ipset-all-user.txt",
    "ipset-exclude-user.txt",
)
MAX_LIST_BYTES = 16 * 1024 * 1024
MAX_REQUEST_BYTES = 4 * MAX_LIST_BYTES + 64 * 1024
GAME_FILTER_MODES = ("off", "all", "tcp", "udp")
DEFAULT_RANGE = "1024-65535"
DISABLED_PORT = "12"

_RANGE_RE = re.compile(r"^(\d{1,5})(?:-(\d{1,5}))?$")
_LABEL_RE = re.compile(r"^[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?$")
_REQUEST_KEYS = {"strategy", "game_filter", "autostart", "user_lists"}


class RequestError(ValueError):
    pass


def _check_range(value: object) -> str:
    match = _RANGE_RE.match(value) if isinstance(value, str) else None
    if not match:
        raise RequestError(f"invalid port range: {value!r}")
    start = int(match.group(1))
    end = int(match.group(2) or start)
    if not (1 <= start <= end <= 65535):
        raise RequestError(f"invalid port range: {value!r}")
    return value


@dataclass(frozen=True)
class GameFilter:
    mode: str = "off"
    tcp_range: str = DEFAULT_RANGE
    udp_range: str = DEFAULT_RANGE

    def __post_init__(self):
        if self.mode not in GAME_FILTER_MODES:
            raise RequestError(f"invalid game filter mode: {self.mode!r}")
        _check_range(self.tcp_range)
        _check_range(self.udp_range)

    def tcp_ports(self) -> str:
        return self.tcp_range if self.mode in ("all", "tcp") else DISABLED_PORT

    def udp_ports(self) -> str:
        return self.udp_range if self.mode in ("all", "udp") else DISABLED_PORT

    def to_dict(self) -> dict:
        return {"mode": self.mode, "tcp_range": self.tcp_range, "udp_range": self.udp_range}

    @classmethod
    def from_dict(cls, data: object) -> "GameFilter":
        if not isinstance(data, dict) or not set(data) <= {"mode", "tcp_range", "udp_range"}:
            raise RequestError("invalid game_filter")
        return cls(**data)


@dataclass(frozen=True)
class ApplyRequest:
    strategy: str
    game_filter: GameFilter
    autostart: bool
    user_lists: dict[str, str] = field(default_factory=dict)


def _normalize_domain(line: str) -> str:
    value = line.strip().lower()
    if "://" in value:
        value = value.split("://", 1)[1]
    value = value.split("/", 1)[0].split("?", 1)[0]
    if value.count(":") == 1:
        value = value.split(":", 1)[0]
    value = value.strip(".")
    try:
        value = value.encode("idna").decode("ascii")
    except UnicodeError:
        raise ValueError("invalid domain") from None
    labels = value.split(".")
    if not value or len(value) > 253 or not all(_LABEL_RE.match(label) for label in labels):
        raise ValueError("invalid domain")
    return value


def _normalize_network(line: str) -> str:
    value = line.strip()
    if "/" in value:
        return str(ipaddress.ip_network(value, strict=False))
    return str(ipaddress.ip_address(value))


def normalize_list(name: str, text: str) -> str:
    if name not in USER_LISTS:
        raise RequestError(f"unknown list: {name!r}")
    if len(text.encode("utf-8")) > MAX_LIST_BYTES:
        raise RequestError(f"{name}: list is larger than 16 MB")
    normalize = _normalize_network if name.startswith("ipset-") else _normalize_domain
    result: list[str] = []
    for number, raw in enumerate(text.lstrip("﻿").splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            result.append(normalize(line))
        except ValueError:
            raise RequestError(f"{name}: line {number}: invalid entry {raw.strip()[:80]!r}") from None
    return "".join(item + "\n" for item in result)


def _request_from_dict(data: object, strategies: list[str] | None, *, with_lists: bool) -> ApplyRequest:
    allowed = _REQUEST_KEYS if with_lists else _REQUEST_KEYS - {"user_lists"}
    if not isinstance(data, dict) or not set(data) <= allowed or not {"strategy", "game_filter", "autostart"} <= set(data):
        raise RequestError("malformed request")
    strategy = data["strategy"]
    if not isinstance(strategy, str) or (strategies is not None and strategy not in strategies):
        raise RequestError(f"unknown strategy: {strategy!r}")
    if not isinstance(data["autostart"], bool):
        raise RequestError("autostart must be true or false")
    lists = data.get("user_lists", {})
    if not isinstance(lists, dict):
        raise RequestError("user_lists must be an object")
    for name, text in lists.items():
        if name not in USER_LISTS or not isinstance(text, str):
            raise RequestError(f"unknown list: {name!r}")
        if len(text.encode("utf-8")) > MAX_LIST_BYTES:
            raise RequestError(f"{name}: list is larger than 16 MB")
    return ApplyRequest(strategy, GameFilter.from_dict(data["game_filter"]), data["autostart"], dict(lists))


def parse_request(raw: bytes, *, strategies: list[str]) -> ApplyRequest:
    if len(raw) > MAX_REQUEST_BYTES:
        raise RequestError("request is too large")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RequestError("request is not valid JSON") from None
    return _request_from_dict(data, strategies, with_lists=True)


def _to_dict(req: ApplyRequest, *, with_lists: bool) -> dict:
    data = {"strategy": req.strategy, "game_filter": req.game_filter.to_dict(), "autostart": req.autostart}
    if with_lists:
        data["user_lists"] = req.user_lists
    return data


def request_to_json(req: ApplyRequest) -> bytes:
    return json.dumps(_to_dict(req, with_lists=True), ensure_ascii=False).encode("utf-8")


def save_config(req: ApplyRequest, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(_to_dict(req, with_lists=False), indent=2), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def load_config(path: Path) -> ApplyRequest:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RequestError(f"cannot read config: {exc}") from None
    return _request_from_dict(data, None, with_lists=False)
