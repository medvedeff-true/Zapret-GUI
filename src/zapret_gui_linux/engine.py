"""nfqws command line and validation."""
from __future__ import annotations

from pathlib import Path
import subprocess

from zapret_gui_linux.strategy import Strategy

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
