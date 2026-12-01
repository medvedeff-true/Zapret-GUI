"""Build a release with the current platform's packaging configuration."""

from pathlib import Path
import runpy


if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parent / "tools" / "build_release.py"), run_name="__main__")
