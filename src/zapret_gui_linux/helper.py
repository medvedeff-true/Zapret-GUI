"""Root helper: the only privileged component of the Linux edition.

Invoked two ways:

* through ``pkexec`` by the GUI (``apply``, ``stop``, plus the AppImage
  component installer) — input is untrusted and fully validated;
* by systemd (``run``, ``cleanup``) — builds the nfqws command from the
  root-owned strategy catalog and config, installs the nft table and execs
  nfqws so systemd supervises it directly.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from zapret_gui_linux import config as cfg
from zapret_gui_linux.engine import build_argv
from zapret_gui_linux.firewall import build_ruleset, delete_command
from zapret_gui_linux.paths import InstallPaths
from zapret_gui_linux.strategy import StrategyParseError, list_strategies, parse_strategy

PKEXEC_COMMANDS = {"apply", "stop", "install-system", "uninstall-system"}
EXIT_OK, EXIT_REQUEST, EXIT_SYSTEM = 0, 2, 3


def _err(message: str) -> None:
    print(message, file=sys.stderr)


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _systemctl(run, *args: str) -> subprocess.CompletedProcess:
    return run(["systemctl", *args], capture_output=True, text=True)


def _apply(paths: InstallPaths, stdin, run) -> int:
    try:
        req = cfg.parse_request(stdin.read(cfg.MAX_REQUEST_BYTES + 1), strategies=list_strategies(paths.core_dir))
        lists = {name: cfg.normalize_list(name, text) for name, text in req.user_lists.items()}
    except cfg.RequestError as exc:
        _err(str(exc))
        return EXIT_REQUEST
    for name, text in lists.items():
        _write_atomic(paths.lists_dir / name, text)
    cfg.save_config(req, paths.config_file)
    for args in (("restart", paths.unit), ("enable" if req.autostart else "disable", paths.unit)):
        result = _systemctl(run, *args)
        if result.returncode != 0:
            _err(result.stderr.strip() or f"systemctl {args[0]} failed")
            return EXIT_SYSTEM
    return EXIT_OK


def _stop(paths: InstallPaths, run) -> int:
    commands = [("stop", paths.unit)]
    try:
        if not cfg.load_config(paths.config_file).autostart:
            commands.append(("disable", paths.unit))
    except cfg.RequestError:
        commands.append(("disable", paths.unit))
    for args in commands:
        result = _systemctl(run, *args)
        if result.returncode != 0:
            _err(result.stderr.strip() or f"systemctl {args[0]} failed")
            return EXIT_SYSTEM
    return EXIT_OK


def _status(paths: InstallPaths, run) -> int:
    active = _systemctl(run, "is-active", "--quiet", paths.unit).returncode == 0
    try:
        strategy = cfg.load_config(paths.config_file).strategy
    except cfg.RequestError:
        strategy = None
    log = run(["journalctl", "-u", paths.unit, "-n", "15", "-o", "cat", "--no-pager"],
              capture_output=True, text=True)
    lines = log.stdout.splitlines() if log.returncode == 0 else []
    print(json.dumps({"active": active, "strategy": strategy, "log": lines}, ensure_ascii=False))
    return EXIT_OK


def _prepare_lists(paths: InstallPaths) -> None:
    paths.lists_dir.mkdir(mode=0o755, parents=True, exist_ok=True)
    for source in sorted((paths.core_dir / "lists").glob("*.txt")):
        if source.name.endswith("-user.txt"):
            continue
        target = paths.lists_dir / source.name
        shutil.copyfile(source, target)
        os.chmod(target, 0o644)
    for name in cfg.USER_LISTS:
        target = paths.lists_dir / name
        if not target.exists():
            _write_atomic(target, "")


def _run(paths: InstallPaths, run, execv) -> int:
    try:
        conf = cfg.load_config(paths.config_file)
        gf = conf.game_filter
        strategy = parse_strategy(paths.core_dir / f"{conf.strategy}.bat", bin_dir=paths.bin_dir,
                                  lists_dir=paths.lists_dir, game_tcp=gf.tcp_ports(), game_udp=gf.udp_ports())
    except (cfg.RequestError, StrategyParseError) as exc:
        _err(str(exc))
        return EXIT_REQUEST
    if conf.strategy not in list_strategies(paths.core_dir):
        _err(f"unknown strategy: {conf.strategy}")
        return EXIT_REQUEST
    _prepare_lists(paths)
    run(delete_command(), capture_output=True, text=True)
    result = run(["nft", "-f", "-"], input=build_ruleset(strategy.wf_tcp, strategy.wf_udp),
                 capture_output=True, text=True)
    if result.returncode != 0:
        _err("nft: " + result.stderr.strip())
        return EXIT_SYSTEM
    argv = build_argv(paths.nfqws, strategy)
    print("starting: " + " ".join(argv), flush=True)
    execv(argv[0], argv)
    return EXIT_OK


def _cleanup(run) -> int:
    run(delete_command(), capture_output=True, text=True)
    return EXIT_OK


def main(argv: list[str], *, paths: InstallPaths | None = None, stdin=None, run=subprocess.run,
         execv=os.execv) -> int:
    if not argv:
        _err("usage: zapret-gui-helper {apply|stop|status|run|cleanup}")
        return EXIT_REQUEST
    command = argv[0]
    if paths is None:
        paths = InstallPaths.for_helper(Path(sys.argv[0]).resolve())
    if os.environ.get("PKEXEC_UID") and command not in PKEXEC_COMMANDS:
        _err(f"{command} is not allowed through pkexec")
        return EXIT_REQUEST
    if command == "apply":
        return _apply(paths, stdin if stdin is not None else sys.stdin.buffer, run)
    if command == "stop":
        return _stop(paths, run)
    if command == "status":
        return _status(paths, run)
    if command == "run":
        if not os.environ.get("INVOCATION_ID"):
            _err("run is only started by systemd")
            return EXIT_REQUEST
        return _run(paths, run, execv)
    if command == "cleanup":
        return _cleanup(run)
    _err(f"unknown command: {command}")
    return EXIT_REQUEST


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
