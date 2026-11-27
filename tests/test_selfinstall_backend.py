"""backends/selfinstall.py: SelfInstallBackend.list_packages()'ın sürüm
dosyasını okuma davranışı.

PackWarden güvenlik denetimi bulgusu (E3): `__init__.py` dosyası
`with` olmadan açılıp okunuyordu - CPython'da çöp toplayıcıya
güveniyordu. Bu testler hem okuma davranışının (sürüm numarasının
doğru ayrıştırılması, dosya eksikse sessizce boş kalınması) hem de
dosyanın artık `with` ile GARANTİ kapandığının kanıtı.

Gerçek ~/.local/share/packwarden'a HİÇ dokunulmaz - INSTALL_DIR her
testte geçici bir dizine yönlendirilir (mock.patch).

Çalıştırma:
    PYTHONPATH=src python3 -m unittest tests.test_selfinstall_backend -v
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.backends import selfinstall  # noqa: E402

_real_expanduser = os.path.expanduser


def _fake_expanduser(fake_home):
    def expand(path):
        if path == "~":
            return fake_home
        if path.startswith("~/"):
            return os.path.join(fake_home, path[2:])
        return _real_expanduser(path)
    return expand


def _write_fake_install(base, version):
    pkg_dir = os.path.join(base, "src", "bulkuninstaller")
    os.makedirs(pkg_dir, exist_ok=True)
    with open(os.path.join(pkg_dir, "__init__.py"), "w", encoding="utf-8") as f:
        f.write(f'VERSION = "{version}"\n')


class _FakeHomeFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        self.install_dir = os.path.join(self.home, ".local", "share", "packwarden")
        self.patcher = mock.patch(
            "os.path.expanduser", side_effect=_fake_expanduser(self.home)
        )
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()


class VersionReadingTests(_FakeHomeFixture):
    def test_version_is_parsed_from_the_real_init_file(self):
        _write_fake_install(self.install_dir, "0.99.9")
        backend = selfinstall.SelfInstallBackend()
        packages = backend.list_packages()
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].version, "0.99.9")

    def test_missing_init_file_leaves_version_empty_without_raising(self):
        os.makedirs(self.install_dir, exist_ok=True)  # __init__.py hiç yok
        backend = selfinstall.SelfInstallBackend()
        packages = backend.list_packages()
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].version, "")


class FileIsClosedTests(_FakeHomeFixture):
    """Dosyanın `with` ile açılıp GERÇEKTEN kapandığının kanıtı -
    sadece doğru okunduğunu değil, kapanma garantisinin de var
    olduğunu doğrular."""

    def test_init_file_handle_is_closed_after_reading(self):
        _write_fake_install(self.install_dir, "0.99.9")
        init_path = os.path.join(
            self.install_dir, "src", "bulkuninstaller", "__init__.py"
        )
        real_open = open
        opened_handles = []

        def spying_open(path, *args, **kwargs):
            handle = real_open(path, *args, **kwargs)
            if os.path.normpath(path) == os.path.normpath(init_path):
                opened_handles.append(handle)
            return handle

        with mock.patch(
            "bulkuninstaller.backends.selfinstall.open",
            side_effect=spying_open,
            create=True,
        ):
            selfinstall.SelfInstallBackend().list_packages()

        self.assertEqual(len(opened_handles), 1)
        self.assertTrue(
            opened_handles[0].closed,
            "__init__.py dosya tanıtıcısı okuma bitince kapatılmış olmalı",
        )


if __name__ == "__main__":
    unittest.main()
