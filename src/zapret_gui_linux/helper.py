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
import time

from zapret_gui_linux import config as cfg
from zapret_gui_linux.engine import build_argv, dry_run
from zapret_gui_linux.firewall import build_ruleset, delete_command
from zapret_gui_linux import hosts as hosts_block
from zapret_gui_linux.paths import APPIMAGE_ROOT, InstallPaths
from zapret_gui_linux.strategy import StrategyParseError, list_strategies, parse_strategy

PKEXEC_COMMANDS = {"apply", "stop", "install-system", "uninstall-system", "ai-dns-apply", "ai-dns-remove",
                   "test-strategies"}
EXIT_OK, EXIT_REQUEST, EXIT_SYSTEM = 0, 2, 3
APPIMAGE_SOURCES = ("/var/tmp/zapret-gui-stage-", "/tmp/appimage_extracted_")
SYSTEMD_ETC = Path("/etc/systemd/system")
POLKIT_ACTIONS = Path("/usr/share/polkit-1/actions")


def _err(message: str) -> None:
    print(message, file=sys.stderr)


def _guarded(run):
    """Turn a missing tool (no systemctl/nft/journalctl) into a failed result, not a traceback."""
    def call(argv, **kwargs):
        try:
            return run(argv, **kwargs)
        except OSError as exc:
            return subprocess.CompletedProcess(argv, 127, "", f"{argv[0]}: {exc.strerror or exc}")
    return call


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
    # Quick successive applies must not trip systemd's start rate limit.
    _systemctl(run, "reset-failed", paths.unit)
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
    argv = build_argv(paths.nfqws, strategy)
    ok, message = dry_run(argv, runner=run)
    if not ok:
        _err(f"nfqws --dry-run rejected strategy {conf.strategy}:\n{message}")
        return EXIT_REQUEST
    run(delete_command(), capture_output=True, text=True)
    result = run(["nft", "-f", "-"], input=build_ruleset(strategy.wf_tcp, strategy.wf_udp),
                 capture_output=True, text=True)
    if result.returncode != 0:
        _err("nft: " + result.stderr.strip())
        return EXIT_SYSTEM
    print("starting: " + " ".join(argv), flush=True)
    execv(argv[0], argv)
    return EXIT_OK


def _cleanup(run) -> int:
    run(delete_command(), capture_output=True, text=True)
    return EXIT_OK


STRATEGY_START_DELAY = 1.0


def _test_strategies(paths: InstallPaths, stdin, run, popen, prober, sleep, out, dpi_prober=None) -> int:
    """Try strategies one by one with a temporary nfqws; stream JSON lines; always clean up."""
    from zapret_gui_linux.probe import load_dpi_suite, load_targets, probe_dpi, probe_targets, rank

    catalog = list_strategies(paths.core_dir)
    try:
        data = json.loads(stdin.read(64 * 1024).decode("utf-8") or "{}")
        names = data.get("strategies") or catalog
        if not isinstance(names, list) or not all(isinstance(n, str) and n in catalog for n in names):
            raise ValueError("unknown strategy")
        dpi = data.get("dpi") is True
        fresh_suite = data.get("dpi_suite")
        if fresh_suite is not None and not isinstance(fresh_suite, list):
            raise ValueError("dpi_suite must be a list")
    except (ValueError, AttributeError, UnicodeDecodeError) as exc:
        _err(f"invalid request: {exc}")
        return EXIT_REQUEST
    targets = load_targets(paths.core_dir / "utils" / "targets.txt")
    if not targets:
        _err("no test targets")
        return EXIT_REQUEST
    try:
        gf = cfg.load_config(paths.config_file).game_filter
    except cfg.RequestError:
        gf = cfg.GameFilter()
    prober = prober or (lambda urls: probe_targets(urls))
    dpi_prober = dpi_prober or (lambda entries: probe_dpi(entries))
    suite: list[dict] = []
    if dpi:
        # Hostnames only (validated); the GUI may pass a fresher copy of the public suite.
        suite = load_dpi_suite(json.dumps(fresh_suite)) if fresh_suite else []
        if not suite:
            try:
                suite = load_dpi_suite((paths.core_dir / "utils" / "dpi-suite.json").read_text(encoding="utf-8"))
            except OSError:
                suite = []

    def emit(event: dict) -> None:
        out.write(json.dumps(event, ensure_ascii=False) + "\n")
        out.flush()

    was_active = _systemctl(run, "is-active", "--quiet", paths.unit).returncode == 0
    _systemctl(run, "stop", paths.unit)
    _prepare_lists(paths)
    results: list[dict] = []
    proc = None
    try:
        for index, name in enumerate(names):
            emit({"event": "start", "strategy": name, "index": index, "count": len(names)})
            result = {"event": "result", "strategy": name}
            try:
                strategy = parse_strategy(paths.core_dir / f"{name}.bat", bin_dir=paths.bin_dir,
                                          lists_dir=paths.lists_dir, game_tcp=gf.tcp_ports(), game_udp=gf.udp_ports())
                argv = build_argv(paths.nfqws, strategy)
                ok, message = dry_run(argv, runner=run)
                if not ok:
                    raise RuntimeError(message.splitlines()[-1] if message else "dry-run failed")
                run(delete_command(), capture_output=True, text=True)
                loaded = run(["nft", "-f", "-"], input=build_ruleset(strategy.wf_tcp, strategy.wf_udp),
                             capture_output=True, text=True)
                if loaded.returncode != 0:
                    raise RuntimeError("nft: " + loaded.stderr.strip())
                proc = popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                sleep(STRATEGY_START_DELAY)
                if proc.poll() is not None:
                    raise RuntimeError("nfqws exited")
                result.update(prober(targets))
                if suite:
                    result.update(dpi_prober(suite))
            except (StrategyParseError, RuntimeError, OSError) as exc:
                result["error"] = str(exc)
            finally:
                if proc is not None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    proc = None
                run(delete_command(), capture_output=True, text=True)
            results.append(result)
            emit(result)
        best = rank(results)
        emit({"event": "done", "best": best[0]["strategy"] if best else None})
    except BrokenPipeError:
        pass  # the GUI closed the dialog: stop testing
    finally:
        if proc is not None:
            proc.kill()
        run(delete_command(), capture_output=True, text=True)
        if was_active:
            _systemctl(run, "start", paths.unit)
    return EXIT_OK


def _flush_resolver(run) -> None:
    # systemd-resolved re-reads /etc/hosts lazily; drop cached answers now. Absent resolved is fine.
    run(["resolvectl", "flush-caches"], capture_output=True, text=True)


def _ai_dns_apply(paths: InstallPaths, stdin, hosts_file: Path, run) -> int:
    from zapret_gui.ai_dns import MAX_BUNDLE_BYTES, parse_bundle

    raw = stdin.read(MAX_BUNDLE_BYTES + 1)
    try:
        mappings = parse_bundle(raw.decode("utf-8"))  # only public IPs and AI-service hosts survive
    except (UnicodeDecodeError, ValueError) as exc:
        _err(f"invalid AI DNS bundle: {exc}")
        return EXIT_REQUEST
    raw_lines = [line for line in raw.decode("utf-8").splitlines() if line.split("#", 1)[0].strip()]
    if not mappings or len(raw_lines) != sum(len(v) for v in mappings.values()):
        _err("AI DNS bundle contains entries outside the AI service catalog")
        return EXIT_REQUEST
    body = "".join(f"{ips[0]} {host}\n" for host, ips in sorted(mappings.items()))
    text = hosts_file.read_text(encoding="utf-8")
    backup = paths.state_dir / "hosts.before-ai-dns"
    if not backup.exists():
        _write_atomic(backup, hosts_block.strip_block(text))
    hosts_block.write_in_place(hosts_file, hosts_block.with_block(text, body))
    _flush_resolver(run)
    return EXIT_OK


def _ai_dns_remove(hosts_file: Path, run) -> int:
    try:
        text = hosts_file.read_text(encoding="utf-8")
    except OSError as exc:
        _err(str(exc))
        return EXIT_SYSTEM
    if hosts_block.BEGIN in text:
        hosts_block.write_in_place(hosts_file, hosts_block.strip_block(text))
    _flush_resolver(run)
    return EXIT_OK


def _rebase(root: Path, path: Path) -> Path:
    return Path(root) / Path(path).relative_to("/")


def _render(template: Path, values: dict[str, str]) -> str:
    text = template.read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace(f"@{key}@", value)
    return text


def _write_file(path: Path, text: str, mode: int) -> None:
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.chmod(path, mode)


def install_system(appdir: Path, *, root: Path = Path("/"), run=subprocess.run,
                   allowed_sources: tuple[str, ...] = APPIMAGE_SOURCES) -> int:
    """Copy the AppImage's engine, helper and Python into /opt and register them."""
    p = InstallPaths.appimage()
    run = _guarded(run)
    if _rebase(root, InstallPaths.system().helper).exists():
        _err("Zapret GUI package is installed; the AppImage uses its components")
        return EXIT_REQUEST
    appdir = Path(appdir).resolve()
    if not str(appdir).startswith(allowed_sources):
        _err(f"not an AppImage mount: {appdir}")
        return EXIT_REQUEST
    share = appdir / "usr/share/zapret-gui"
    python = appdir / "usr/python"
    libexec = appdir / "usr/libexec/zapret-gui"
    for required in (share / "templates", python / "bin/python3", libexec / "nfqws"):
        if not required.exists():
            _err(f"missing {required}")
            return EXIT_REQUEST
    opt = _rebase(root, APPIMAGE_ROOT)
    if opt.exists():
        shutil.rmtree(opt)
    # The root helper never imports Qt: leave the GUI toolkit out of /opt.
    shutil.copytree(share, opt / "share", symlinks=True, ignore=shutil.ignore_patterns("PyQt6*", "flags"))
    shutil.copytree(python, opt / "python", symlinks=True)
    (opt / "libexec").mkdir(parents=True)
    shutil.copy2(libexec / "nfqws", opt / "libexec/nfqws")
    if (libexec / "lib").is_dir():
        shutil.copytree(libexec / "lib", opt / "libexec/lib")
    for path in [opt, *opt.rglob("*")]:
        if not path.is_symlink():
            os.chmod(path, (path.stat().st_mode | 0o444 | (0o111 if path.is_dir() else 0)) & ~0o022)
    templates = share / "templates"
    values = {
        "PYTHON": str(APPIMAGE_ROOT / "python/bin/python3"),
        "SHAREDIR": str(p.share_dir),
        "HELPER": str(p.helper),
        "ACTION_ID": p.polkit_action,
    }
    _write_file(_rebase(root, p.helper), _render(templates / "zapret-gui-helper.in", values), 0o755)
    _write_file(_rebase(root, SYSTEMD_ETC / p.unit), _render(templates / "zapret-gui.service.in", values), 0o644)
    _write_file(_rebase(root, POLKIT_ACTIONS / f"{p.polkit_action}.policy"),
                _render(templates / "org.zapretgui.helper.policy.in", values), 0o644)
    result = run(["systemctl", "daemon-reload"], capture_output=True, text=True)
    if result.returncode != 0:
        _err(result.stderr.strip() or "systemctl daemon-reload failed")
        return EXIT_SYSTEM
    return EXIT_OK


def uninstall_system(*, root: Path = Path("/"), run=subprocess.run) -> int:
    p = InstallPaths.appimage()
    run = _guarded(run)
    run(["systemctl", "disable", "--now", p.unit], capture_output=True, text=True)
    if root == Path("/"):
        _ai_dns_remove(hosts_block.HOSTS_FILE, run)
    run(delete_command(), capture_output=True, text=True)
    for path in (SYSTEMD_ETC / p.unit, POLKIT_ACTIONS / f"{p.polkit_action}.policy"):
        _rebase(root, path).unlink(missing_ok=True)
    for path in (APPIMAGE_ROOT, p.etc_dir, p.state_dir):
        shutil.rmtree(_rebase(root, path), ignore_errors=True)
    run(["systemctl", "daemon-reload"], capture_output=True, text=True)
    return EXIT_OK


def main(argv: list[str], *, paths: InstallPaths | None = None, stdin=None, run=subprocess.run,
         execv=os.execv, entry: str | None = None, hosts_file: Path = hosts_block.HOSTS_FILE,
         popen=subprocess.Popen, prober=None, sleep=time.sleep, out=None, dpi_prober=None) -> int:
    if not argv:
        _err("usage: zapret-gui-helper {apply|stop|status|run|cleanup}")
        return EXIT_REQUEST
    command = argv[0]
    run = _guarded(run)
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
    if command == "test-strategies":
        return _test_strategies(paths, stdin if stdin is not None else sys.stdin.buffer, run, popen, prober,
                                sleep, out if out is not None else sys.stdout, dpi_prober)
    if command == "ai-dns-apply":
        return _ai_dns_apply(paths, stdin if stdin is not None else sys.stdin.buffer, hosts_file, run)
    if command == "ai-dns-remove":
        return _ai_dns_remove(hosts_file, run)
    if command == "install-system":
        # Only the GUI's one-off bootstrap (python -c) may install; the installed helper
        # must never replace itself from a user-supplied directory.
        if (entry if entry is not None else sys.argv[0]) != "-c":
            _err("install-system is only available from the AppImage bootstrap")
            return EXIT_REQUEST
        if len(argv) != 2:
            _err("usage: install-system <appdir>")
            return EXIT_REQUEST
        return install_system(Path(argv[1]), run=run)
    if command == "uninstall-system":
        return uninstall_system(run=run)
    _err(f"unknown command: {command}")
    return EXIT_REQUEST


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
