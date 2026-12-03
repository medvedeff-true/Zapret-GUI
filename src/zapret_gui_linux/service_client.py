"""Unprivileged side: talks to the root helper (pkexec) and systemd."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from zapret_gui_linux.config import USER_LISTS, ApplyRequest, request_to_json
from zapret_gui_linux.paths import InstallPaths

PKEXEC_DISMISSED = 126
STAGE_ROOT = Path("/var/tmp")


@dataclass(frozen=True)
class Result:
    ok: bool
    cancelled: bool
    message: str


_BOOTSTRAP = ("import sys; sys.path[:0] = [{share!r} + '/vendor', {share!r}]; "
              "from zapret_gui_linux.helper import main; sys.exit(main(sys.argv[1:]))")


class ServiceClient:
    def __init__(self, paths: InstallPaths, *, run=subprocess.run, appdir: Path | None = None,
                 popen=subprocess.Popen):
        self.paths = paths
        self.appdir = appdir
        self._run = run
        self._popen = popen
        self._test_proc = None

    @classmethod
    def for_runtime(cls) -> "ServiceClient":
        """Package components win; an AppImage without them manages its own copy in /opt."""
        system = InstallPaths.system()
        appdir = os.environ.get("ZAPRET_GUI_APPDIR")
        if system.helper.is_file() or not appdir:
            return cls(system)
        return cls(InstallPaths.appimage(), appdir=Path(appdir))

    @property
    def is_appimage(self) -> bool:
        return self.appdir is not None

    def _pkexec(self, *args: str, data: bytes | None = None) -> Result:
        return self._call(["pkexec", str(self.paths.helper), *args], data, timeout=60)

    def _call(self, argv: list[str], data: bytes | None = None, *, timeout: int = 300) -> Result:
        try:
            result = self._run(argv, input=data, capture_output=True, timeout=timeout)
        except FileNotFoundError:
            return Result(False, False, "pkexec not found: install polkit")
        except subprocess.TimeoutExpired:
            return Result(False, False, "timeout")
        if result.returncode == PKEXEC_DISMISSED:
            return Result(False, True, "")
        stderr = result.stderr.decode("utf-8", "replace") if isinstance(result.stderr, bytes) else (result.stderr or "")
        if result.returncode == 0:
            return Result(True, False, "")
        if result.returncode == 127 and not stderr.strip():
            stderr = "authorization failed or the program could not be started (pkexec 127)"
        return Result(False, False, stderr.strip())

    def install_system(self, *, stage_root: Path = STAGE_ROOT) -> Result:
        """Root cannot read the user's FUSE mount, so stage the needed parts in a private dir first."""
        stage = Path(tempfile.mkdtemp(prefix="zapret-gui-stage-", dir=stage_root))
        try:
            os.chmod(stage, 0o700)
            for rel, ignore in (("usr/python", None),
                                ("usr/share/zapret-gui", shutil.ignore_patterns("PyQt6*", "flags")),
                                ("usr/libexec/zapret-gui", None)):
                shutil.copytree(self.appdir / rel, stage / rel, symlinks=True, ignore=ignore)
            share = str(stage / "usr/share/zapret-gui")
            python = str(stage / "usr/python/bin/python3")
            return self._call(["pkexec", python, "-IB", "-c", _BOOTSTRAP.format(share=share),
                               "install-system", str(stage)])
        except OSError as exc:
            return Result(False, False, str(exc))
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def uninstall_system(self) -> Result:
        return self._call(["pkexec", str(self.paths.helper), "uninstall-system"])

    def apply(self, req: ApplyRequest) -> Result:
        return self._pkexec("apply", data=request_to_json(req))

    def stop(self) -> Result:
        return self._pkexec("stop")

    def test_strategies(self, names: list[str], on_event, *, dpi: bool = False,
                        dpi_suite: list[dict] | None = None) -> Result:
        """Run the helper's strategy test; on_event(dict) per JSON line. message = best strategy."""
        try:
            proc = self._popen(["pkexec", str(self.paths.helper), "test-strategies"], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        except FileNotFoundError:
            return Result(False, False, "pkexec not found: install polkit")
        self._test_proc = proc
        best = ""
        try:
            request = {"strategies": names, "dpi": dpi}
            if dpi_suite:
                request["dpi_suite"] = dpi_suite
            proc.stdin.write(json.dumps(request))
            proc.stdin.close()
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                if event.get("event") == "done":
                    best = event.get("best") or ""
                on_event(event)
        except (OSError, ValueError):
            pass  # cancelled: stdout closed by cancel_test()
        finally:
            self._test_proc = None
        code = proc.wait()
        if code == PKEXEC_DISMISSED:
            return Result(False, True, "")
        if code != 0:
            return Result(False, False, (proc.stderr.read() or "").strip() or f"exit {code}")
        return Result(True, False, best)

    def cancel_test(self) -> None:
        """Closing our end makes the helper's next write fail; it then restores everything."""
        proc = self._test_proc
        if proc is not None:
            try:
                proc.stdout.close()
            except OSError:
                pass

    def ai_dns_apply(self, bundle: str) -> Result:
        return self._pkexec("ai-dns-apply", data=bundle.encode("utf-8"))

    def ai_dns_remove(self) -> Result:
        return self._pkexec("ai-dns-remove")

    @staticmethod
    def ai_dns_active(hosts_file: Path = Path("/etc/hosts")) -> bool:
        from zapret_gui_linux.hosts import BEGIN
        try:
            return BEGIN in hosts_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False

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
