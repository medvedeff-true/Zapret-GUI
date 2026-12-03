import tempfile
import unittest
from pathlib import Path

from zapret_gui_linux.helper import install_system, uninstall_system

FILES = Path(__file__).resolve().parents[2] / "packaging" / "linux" / "files"


class Run:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kwargs):
        import subprocess
        self.calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, "", "")


def make_appdir(base: Path) -> Path:
    appdir = base / "mnt" / ".mount_ZapretX"
    share = appdir / "usr/share/zapret-gui"
    (share / "zapret_gui_linux").mkdir(parents=True)
    (share / "zapret_gui_linux/__init__.py").write_text("")
    (share / "templates").mkdir()
    for name in ("zapret-gui-helper.in", "zapret-gui.service.in", "org.zapretgui.helper.policy.in"):
        (share / "templates" / name).write_text((FILES / name).read_text())
    (appdir / "usr/python/bin").mkdir(parents=True)
    (appdir / "usr/python/bin/python3").write_text("#!/bin/sh\n")
    libexec = appdir / "usr/libexec/zapret-gui"
    (libexec / "lib").mkdir(parents=True)
    (libexec / "nfqws").write_text("ELF")
    (libexec / "lib/libmnl.so.0").write_text("so")
    return appdir


class AppImageInstallTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = self.base / "root"
        self.root.mkdir()
        self.appdir = make_appdir(self.base)
        self.allowed = (str(self.base / "mnt" / ".mount_"),)

    def tearDown(self):
        self._tmp.cleanup()

    def install(self, **kw):
        run = Run()
        code = install_system(self.appdir, root=self.root, run=run, allowed_sources=self.allowed, **kw)
        return code, run

    def test_install_system_lays_out_opt_unit_and_policy(self):
        code, run = self.install()
        self.assertEqual(code, 0)
        opt = self.root / "opt/zapret-gui-appimage"
        self.assertTrue((opt / "libexec/nfqws").is_file())
        self.assertTrue((opt / "libexec/lib/libmnl.so.0").is_file())
        self.assertTrue((opt / "share/zapret_gui_linux/__init__.py").is_file())
        helper = (opt / "libexec/zapret-gui-helper").read_text()
        self.assertTrue(helper.startswith("#!/opt/zapret-gui-appimage/python/bin/python3 -IB\n"))
        self.assertIn('"/opt/zapret-gui-appimage/share"', helper)
        unit = (self.root / "etc/systemd/system/zapret-gui-appimage.service").read_text()
        self.assertIn("ExecStart=/opt/zapret-gui-appimage/libexec/zapret-gui-helper run", unit)
        policy = (self.root / "usr/share/polkit-1/actions/org.zapretgui.appimage.helper.policy").read_text()
        self.assertIn('id="org.zapretgui.appimage.helper"', policy)
        self.assertIn(["systemctl", "daemon-reload"], run.calls)

    def test_install_system_refused_when_package_present(self):
        pkg = self.root / "usr/libexec/zapret-gui/zapret-gui-helper"
        pkg.parent.mkdir(parents=True)
        pkg.write_text("")
        code, run = self.install()
        self.assertEqual(code, 2)
        self.assertFalse((self.root / "opt").exists())

    def test_default_sources_include_gui_staging_dir(self):
        from zapret_gui_linux.helper import APPIMAGE_SOURCES
        self.assertIn("/var/tmp/zapret-gui-stage-", APPIMAGE_SOURCES)

    def test_install_system_rejects_non_mount_source(self):
        run = Run()
        self.assertEqual(install_system(self.appdir, root=self.root, run=run), 2)
        self.assertFalse((self.root / "opt").exists())

    def test_uninstall_removes_unit_policy_and_dirs(self):
        self.install()
        for d in ("etc/zapret-gui-appimage", "var/lib/zapret-gui-appimage/lists"):
            (self.root / d).mkdir(parents=True)
        run = Run()
        self.assertEqual(uninstall_system(root=self.root, run=run), 0)
        for path in ("opt/zapret-gui-appimage", "etc/systemd/system/zapret-gui-appimage.service",
                     "usr/share/polkit-1/actions/org.zapretgui.appimage.helper.policy",
                     "etc/zapret-gui-appimage", "var/lib/zapret-gui-appimage"):
            self.assertFalse((self.root / path).exists(), path)
        self.assertIn(["systemctl", "disable", "--now", "zapret-gui-appimage.service"], run.calls)
        self.assertIn(["nft", "delete", "table", "inet", "zapretgui"], run.calls)


if __name__ == "__main__":
    unittest.main()


class MissingToolsInstallTests(AppImageInstallTests):
    def test_uninstall_without_systemctl_still_removes_files(self):
        self.install()
        def missing(argv, **kwargs):
            raise FileNotFoundError(2, "No such file", argv[0])
        self.assertEqual(uninstall_system(root=self.root, run=missing), 0)
        self.assertFalse((self.root / "opt/zapret-gui-appimage").exists())

    def test_install_without_systemctl_reports_error(self):
        def missing(argv, **kwargs):
            raise FileNotFoundError(2, "No such file", argv[0])
        code = install_system(self.appdir, root=self.root, run=missing, allowed_sources=self.allowed)
        self.assertEqual(code, 3)
