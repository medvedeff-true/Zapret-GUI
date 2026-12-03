"""Install locations for the distro packages and the AppImage system components."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

APPIMAGE_ROOT = Path("/opt/zapret-gui-appimage")


@dataclass(frozen=True)
class InstallPaths:
    share_dir: Path
    libexec_dir: Path
    etc_dir: Path
    state_dir: Path
    unit: str
    polkit_action: str

    @property
    def core_dir(self) -> Path:
        return self.share_dir / "core"

    @property
    def bin_dir(self) -> Path:
        return self.core_dir / "bin"

    @property
    def nfqws(self) -> Path:
        return self.libexec_dir / "nfqws"

    @property
    def helper(self) -> Path:
        return self.libexec_dir / "zapret-gui-helper"

    @property
    def config_file(self) -> Path:
        return self.etc_dir / "config.json"

    @property
    def lists_dir(self) -> Path:
        return self.state_dir / "lists"

    @classmethod
    def system(cls) -> "InstallPaths":
        return cls(
            share_dir=Path("/usr/share/zapret-gui"),
            libexec_dir=Path("/usr/libexec/zapret-gui"),
            etc_dir=Path("/etc/zapret-gui"),
            state_dir=Path("/var/lib/zapret-gui"),
            unit="zapret-gui.service",
            polkit_action="org.zapretgui.helper",
        )

    @classmethod
    def appimage(cls) -> "InstallPaths":
        return cls(
            share_dir=APPIMAGE_ROOT / "share",
            libexec_dir=APPIMAGE_ROOT / "libexec",
            etc_dir=Path("/etc/zapret-gui-appimage"),
            state_dir=Path("/var/lib/zapret-gui-appimage"),
            unit="zapret-gui-appimage.service",
            polkit_action="org.zapretgui.appimage.helper",
        )

    @classmethod
    def for_helper(cls, helper_file: Path) -> "InstallPaths":
        if Path(helper_file).is_relative_to(APPIMAGE_ROOT):
            return cls.appimage()
        return cls.system()
