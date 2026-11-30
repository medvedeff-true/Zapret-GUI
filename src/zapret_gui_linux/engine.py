"""nfqws command line and validation."""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile

from zapret_gui_linux.config import USER_LISTS
from zapret_gui_linux.strategy import Strategy, StrategyParseError, parse_strategy

QNUM = 200
FWMARK = 0x40000000


def build_argv(nfqws: Path, strategy: Strategy, *, qnum: int = QNUM, fwmark: int = FWMARK,
               user: str = "nobody") -> list[str]:
    argv = [str(nfqws), f"--qnum={qnum}", f"--dpi-desync-fwmark={fwmark:#x}", f"--user={user}"]
    for index, segment in enumerate(strategy.segments):
        if index:
            argv.append("--new")
        argv.extend(segment)
    return argv


def dry_run(argv: list[str], *, runner=subprocess.run) -> tuple[bool, str]:
    try:
        result = runner(argv + ["--dry-run"], capture_output=True, text=True, timeout=10)
    except subprocess.TimeoutExpired:
        return False, "timeout"
    except OSError as exc:
        return False, str(exc)
    output = ((result.stderr or "") + (result.stdout or "")).splitlines()
    return result.returncode == 0, "\n".join(output[-20:])


def check_strategies(nfqws: Path, core_dir: Path, names: list[str], *, runner=subprocess.run) -> dict[str, str]:
    """Dry-run each strategy unprivileged; return {name: reason} for those nfqws rejects."""
    failures: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="zapret-gui-check-") as tmp:
        lists_dir = Path(tmp)
        for source in Path(core_dir, "lists").glob("*.txt"):
            shutil.copyfile(source, lists_dir / source.name)
        for name in USER_LISTS:
            (lists_dir / name).touch()
        for name in names:
            try:
                strategy = parse_strategy(Path(core_dir) / f"{name}.bat", bin_dir=Path(core_dir) / "bin",
                                          lists_dir=lists_dir, game_tcp="1024-65535", game_udp="1024-65535")
            except StrategyParseError as exc:
                failures[name] = str(exc)
                continue
            argv = [a for a in build_argv(nfqws, strategy) if not a.startswith("--user=")]
            ok, message = dry_run(argv, runner=runner)
            if not ok:
                failures[name] = message
    return failures
