"""Build Linux packages of Zapret GUI in podman containers.

    python3 tools/build_linux.py {rpm,deb,arch,appimage,all} [...]

Packages are built from ``git archive HEAD`` (commit your changes first) and
written to ``dist/linux/``.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging" / "linux"
CONTAINERS = PACKAGING / "containers"
BUILD = ROOT / "build" / "linux"
DIST = ROOT / "dist" / "linux"
TARGETS = ("rpm", "deb", "arch", "appimage")


def version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise SystemExit("version not found in pyproject.toml")
    return match.group(1)


def sh(argv: list[str]) -> None:
    print("+", " ".join(argv), flush=True)
    subprocess.run(argv, check=True)


def source_tarball(ver: str) -> Path:
    BUILD.mkdir(parents=True, exist_ok=True)
    tarball = BUILD / f"zapret-gui-{ver}.tar.gz"
    sh(["git", "-C", str(ROOT), "archive", "--format=tar.gz", f"--prefix=zapret-gui-{ver}/",
        "-o", str(tarball), "HEAD"])
    return tarball


def image(name: str) -> str:
    tag = f"zapret-gui-{name}"
    sh(["podman", "build", "-q", "-t", tag, "-f", str(CONTAINERS / f"{name}.Containerfile"), str(CONTAINERS)])
    return tag


def run_in(tag: str, tarball: Path, script: str, *args: str) -> None:
    sh(["podman", "run", "--rm",
        "-v", f"{tarball}:/in/{tarball.name}:ro,Z",
        "-v", f"{PACKAGING}:/pkg:ro,Z",
        "-v", f"{DIST}:/out:Z",
        tag, "sh", f"/pkg/{script}", f"/in/{tarball.name}", "/out", *args])


def build(target: str, tarball: Path, ver: str) -> None:
    if target == "rpm":
        run_in(image("fedora"), tarball, "rpm/build.sh", ver, "")
        run_in(image("opensuse"), tarball, "rpm/build.sh", ver, ".suse")
    elif target == "deb":
        run_in(image("debian"), tarball, "deb/build.sh", ver)
    elif target == "arch":
        run_in(image("arch"), tarball, "arch/build.sh", ver)
    elif target == "appimage":
        run_in(image("fedora"), tarball, "appimage/build.sh", ver)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("targets", nargs="+", choices=TARGETS + ("all",))
    args = parser.parse_args(argv)
    targets = TARGETS if "all" in args.targets else tuple(dict.fromkeys(args.targets))
    ver = version()
    DIST.mkdir(parents=True, exist_ok=True)
    tarball = source_tarball(ver)
    for target in targets:
        build(target, tarball, ver)
    for path in sorted(DIST.iterdir()):
        print(path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
