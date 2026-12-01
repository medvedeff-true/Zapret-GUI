"""Linux process supervision, XDG paths, and privileged hosts publication."""

from __future__ import annotations

import os
from pathlib import Path
import re
import selectors
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading


def xdg_directory(variable: str, fallback: str) -> Path:
    value = Path(os.environ.get(variable, ""))
    return value if value.is_absolute() else Path.home() / fallback


def external_environment() -> dict[str, str]:
    environment = os.environ.copy()
    if getattr(sys, "frozen", False):
        environment.pop("LD_LIBRARY_PATH", None)
        original = environment.get("LD_LIBRARY_PATH_ORIG")
        if original:
            environment["LD_LIBRARY_PATH"] = original
    return environment


def nfqws_arguments(command: str) -> tuple[str, str, list[str]]:
    """Translate a rendered WinDivert profile without executing the BAT."""
    ports = {"tcp": "", "udp": ""}
    arguments = []
    for argument in shlex.split(command)[1:]:
        option, _, value = argument.partition("=")
        if option in ("--wf-tcp", "--wf-udp"):
            if not re.fullmatch(r"[0-9]+(?:-[0-9]+)?(?:,[0-9]+(?:-[0-9]+)?)*", value):
                raise ValueError(f"Unsupported port filter: {argument}")
            ports[option.removeprefix("--wf-")] = value
        elif option in {
            "--new", "--skip", "--comment", "--hostlist", "--hostlist-domains",
            "--hostlist-exclude", "--hostlist-exclude-domains", "--ipset", "--ipset-ip",
            "--ipset-exclude", "--ipset-exclude-ip", "--ip-id",
        } or option.startswith(("--dpi-desync", "--filter-", "--orig-", "--dup-")):
            arguments.append(argument)
        else:
            raise ValueError(f"Unsupported Linux profile option: {option}")
    if not any(ports.values()) or not arguments:
        raise ValueError("The profile does not define any NFQUEUE traffic")
    return ports["tcp"], ports["udp"], arguments


def desktop_autostart(enabled: bool, app_dir: str) -> None:
    entry = xdg_directory("XDG_CONFIG_HOME", ".config") / "autostart" / "ZapretGUI.desktop"
    if not enabled:
        entry.unlink(missing_ok=True)
        return

    def quote(argument: str) -> str:
        argument = argument.replace("%", "%%").replace("\\", r"\\\\")
        for character in ('"', "`", "$"):
            argument = argument.replace(character, r"\\" + character)
        return f'"{argument}"'

    command = " ".join(quote(part) for part in (sys.executable, f"--app-dir={app_dir}", "--autostart"))
    entry.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=entry.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write("[Desktop Entry]\nType=Application\nName=ZapretGUI\n"
                         f"Exec={command}\nTerminal=false\n")
            stream.close()
            temporary.replace(entry)
        finally:
            temporary.unlink(missing_ok=True)


def pkexec_command(*arguments: str) -> list[str]:
    if os.geteuid() == 0:
        return list(arguments)
    pkexec = shutil.which("pkexec")
    if not pkexec:
        raise RuntimeError("pkexec (Polkit) is required to manage NFQUEUE or /etc/hosts.")
    return [pkexec, "--disable-internal-agent", *arguments]


def publish_hosts(content: str, expected_hash: str) -> None:
    if not re.fullmatch("[a-f0-9]{64}", expected_hash):
        raise ValueError("Invalid hosts checksum")
    # Keep all paths and operations fixed. The GUI supplies only replacement
    # bytes and a checksum so a concurrent edit cannot be overwritten.
    script = """
set -eu
umask 077
exec 9>/run/zapret-gui-hosts.lock
flock 9
target=$(readlink -f /etc/hosts)
tmp=$(mktemp -- "$(dirname -- "$target")/.zapret-hosts.XXXXXXXX")
trap 'rm -f -- "$tmp"' EXIT
cat > "$tmp"
cp --attributes-only --preserve=mode,ownership,xattr -- "$target" "$tmp"
old=$(sha256sum -- "$target")
[ "${old%% *}" = "$1" ] || { echo "The hosts file changed. Retry the operation." >&2; exit 1; }
mv -fT -- "$tmp" "$target"
"""
    reply = subprocess.run(
        pkexec_command("/bin/bash", "-c", script, "zapret-gui-hosts", expected_hash),
        input=content.encode("utf-8"), capture_output=True, timeout=120,
        env=external_environment(),
    )
    if reply.returncode:
        raise RuntimeError(reply.stderr.decode("utf-8", errors="replace").strip()
                           or f"Could not update /etc/hosts ({reply.returncode}).")


class LinuxBypass:
    """An open stdin pipe owns the privileged wrapper's lifetime."""

    pipe = None

    def __init__(self):
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._log = None

    def ensure(self, helper, core_bin) -> None:
        binary = Path(core_bin).parent / "linux" / "nfqws"
        if not binary.is_file() or not os.access(binary, os.X_OK):
            raise RuntimeError(f"nfqws is missing or not executable: {binary}")
        pkexec_command("/bin/bash")

    def snapshot(self) -> dict:
        with self._lock:
            if self._log is None:
                return {}
            size = os.fstat(self._log.fileno()).st_size
            log = os.pread(self._log.fileno(), 4096, max(0, size - 4096)).decode(errors="replace")
            return {"log": log.strip()}

    def running(self) -> bool:
        with self._lock:
            return self._process is not None and self._process.poll() is None

    def start(self, command, core_bin, helper):
        self.ensure(helper, core_bin)
        tcp_ports, udp_ports, arguments = nfqws_arguments(command)
        linux_dir = Path(core_bin).parent / "linux"
        environment = external_environment()
        validation = [str(linux_dir / "nfqws"), "--dry-run", "--qnum=200"]
        if os.geteuid() == 0:
            owner = linux_dir.parent.stat()
            uid = environment.get("ZAPRET_NFQWS_UID") or f"{owner.st_uid}:{owner.st_gid}"
            validation.append(f"--uid={uid}")
        checked = subprocess.run(
            [*validation, *arguments],
            capture_output=True, env=environment, text=True, errors="replace", timeout=30,
        )
        if checked.returncode:
            raise RuntimeError((checked.stderr or checked.stdout)[-4096:].strip())

        with self._lock:
            if self._process is not None and self._process.poll() is None:
                raise RuntimeError("nfqws is already starting or running.")
            if self._log is not None:
                self._log.close()
            self._log = tempfile.TemporaryFile()
            process = subprocess.Popen(
                pkexec_command("/bin/bash", str(linux_dir / "run.sh"), tcp_ports, udp_ports, *arguments),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._log,
                env=environment, start_new_session=True,
            )
            self._process = process
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                if selector.select(timeout=120) and process.stdout.readline() == b"READY\n":
                    return process
            raise RuntimeError(self.snapshot().get("log") or "nfqws did not start.")
        except BaseException:
            self.stop()
            raise
        finally:
            process.stdout.close()

    def stop(self, timeout: float = 8) -> None:
        with self._lock:
            process = self._process
            if process is None:
                return
            process.stdin.close()
        if timeout:
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired as error:
                raise RuntimeError("Timed out waiting for nfqws and its firewall rules to stop.") from error

    def close(self, *, timeout=None) -> bool:
        try:
            self.stop(8 if timeout is None else timeout)
        except RuntimeError:
            return False
        return True
