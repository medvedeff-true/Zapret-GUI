"""Unprivileged side: talks to the root helper (pkexec) and systemd."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess

from zapret_gui_linux.config import USER_LISTS, ApplyRequest, request_to_json
from zapret_gui_linux.paths import InstallPaths

PKEXEC_CANCEL_CODES = (126, 127)


@dataclass(frozen=True)
class Result:
    ok: bool
    cancelled: bool
    message: str


class ServiceClient:
    def __init__(self, paths: InstallPaths, *, run=subprocess.run):
        self.paths = paths
        self._run = run

    def _pkexec(self, *args: str, data: bytes | None = None) -> Result:
        try:
            result = self._run(["pkexec", str(self.paths.helper), *args], input=data,
                               capture_output=True, timeout=60)
        except FileNotFoundError:
            return Result(False, False, "pkexec not found: install polkit")
        except subprocess.TimeoutExpired:
            return Result(False, False, "timeout")
        if result.returncode in PKEXEC_CANCEL_CODES:
            return Result(False, True, "")
        stderr = result.stderr.decode("utf-8", "replace") if isinstance(result.stderr, bytes) else (result.stderr or "")
        return Result(result.returncode == 0, False, "" if result.returncode == 0 else stderr.strip())

    def apply(self, req: ApplyRequest) -> Result:
        return self._pkexec("apply", data=request_to_json(req))

    def stop(self) -> Result:
        return self._pkexec("stop")

    def is_active(self) -> bool:
        try:
            return self._run(["systemctl", "is-active", "--quiet", self.paths.unit],
                             capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def status(self) -> dict:
        try:
            result = self._run([str(self.paths.helper), "status"], capture_output=True, text=True, timeout=15)
            return json.loads(result.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return {"active": False, "strategy": None, "log": []}

    def helper_installed(self) -> bool:
        return self.paths.helper.is_file()


def user_lists_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "zapret-gui" / "lists"


def read_user_lists() -> dict[str, str]:
    directory = user_lists_dir()
    result = {}
    for name in USER_LISTS:
        try:
            result[name] = (directory / name).read_text(encoding="utf-8")
        except OSError:
            result[name] = ""
    return result


def write_user_list(name: str, text: str) -> None:
    if name not in USER_LISTS:
        raise ValueError(f"unknown list: {name}")
    directory = user_lists_dir()
    directory.mkdir(parents=True, exist_ok=True)
    tmp = directory / (name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, directory / name)
