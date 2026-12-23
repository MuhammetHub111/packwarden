"""window.py:MainWindow._launch_argv() - paket kaynağına göre doğru
başlatma komutunun seçilmesi, özellikle pacman/Flatpak AYNI desktop
ID'yi paylaşırken doğru dosyanın seçilmesi.

Gerçek bir kullanıcı raporunda doğrulandı: pacman'dan kurulu Heroic
Games Launcher ile Flatpak (beta) kurulumu AYNI desktop ID'yi
("com.heroicgameslauncher.hgl") paylaşıyordu — eski `["gtk-launch", id]`
komutu, `$XDG_DATA_DIRS` sırasında Flatpak'in dışa aktarma klasörü
/usr/share'den ÖNCE geldiği için HER ZAMAN Flatpak'i açıyordu, pacman
satırından bile (canlı `Gio.DesktopAppInfo` ile doğrulandı). Düzeltme:
pacman'ın sahipliğini doğruladığı `.desktop` dosyasının MUTLAK yolu
varsa (appicons.py:build_maps()'in 4. dönüş değeri, `launcher_paths`),
`gtk-launch <id>` yerine `gio launch <tam-yol>` kullanılıyor — bu, ID
çözümlemesi hiç yapmadan DOĞRUDAN o dosyayı okur.

`MainWindow`'un GERÇEK GTK pencere kurulumuna hiç gerek yok —
`_launch_argv()` sadece `self._launcher_map`/`self._launcher_paths`
sözlüklerine bakıyor, bu yüzden gerçek bir `MainWindow` örneklemek
yerine bu iki niteliği taşıyan hafif, sahte bir "self" nesnesiyle
UNBOUND metod çağrılıyor.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_window_launch_argv -v
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller import window  # noqa: E402
from bulkuninstaller.backends.base import Package  # noqa: E402


def _pkg(source, pkg_id, name=None):
    return Package(
        id=pkg_id, name=name or pkg_id, version="1.0", size=0,
        description="", source=source,
    )


class _FakeWindow:
    """`_launch_argv()`'in ihtiyaç duyduğu TEK iki nitelik - gerçek
    pencere kurulumuna hiç gerek yok."""

    def __init__(self, launcher_map=None, launcher_paths=None):
        self._launcher_map = launcher_map or {}
        self._launcher_paths = launcher_paths or {}


def _launch_argv(fake_self, pkg):
    return window.MainWindow._launch_argv(fake_self, pkg)


class VerifiedPacmanPathIsUsedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_pacman_record_uses_gio_launch_with_the_verified_absolute_path(self):
        desktop_path = os.path.join(
            self.tmp.name, "com.heroicgameslauncher.hgl.desktop"
        )
        with open(desktop_path, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\n")
        pkg = _pkg("pacman", "heroic-games-launcher")
        fake = _FakeWindow(
            launcher_map={"heroic-games-launcher": "com.heroicgameslauncher.hgl"},
            launcher_paths={"heroic-games-launcher": desktop_path},
        )
        self.assertEqual(_launch_argv(fake, pkg), ["gio", "launch", desktop_path])

    def test_same_shared_desktop_id_does_not_leak_a_different_package_s_path(self):
        # Heroic senaryosunun tam simülasyonu: pacman'in KENDİ, gerçek
        # dosyasının yolu kullanılmalı - çıplak kimlik aynı olsa bile
        # (Flatpak'ınkiyle), _launch_argv() SADECE kendi pkg.id'siyle
        # anahtarlanmış launcher_paths girdisine bakıyor.
        pacman_desktop = os.path.join(self.tmp.name, "pacman-owned.desktop")
        with open(pacman_desktop, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\n")
        pkg = _pkg("pacman", "heroic-games-launcher")
        fake = _FakeWindow(
            launcher_map={"heroic-games-launcher": "com.heroicgameslauncher.hgl"},
            launcher_paths={"heroic-games-launcher": pacman_desktop},
        )
        argv = _launch_argv(fake, pkg)
        self.assertEqual(argv, ["gio", "launch", pacman_desktop])
        self.assertNotIn("gtk-launch", argv)

    def test_path_with_spaces_is_passed_as_a_single_argv_element(self):
        spaced_dir = os.path.join(self.tmp.name, "folder with spaces")
        os.makedirs(spaced_dir)
        desktop_path = os.path.join(spaced_dir, "some app.desktop")
        with open(desktop_path, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\n")
        pkg = _pkg("pacman", "some-pkg")
        fake = _FakeWindow(launcher_paths={"some-pkg": desktop_path})
        argv = _launch_argv(fake, pkg)
        self.assertEqual(argv, ["gio", "launch", desktop_path])
        self.assertEqual(len(argv), 3)  # shell'den geçmiyor, tek bir argv elemanı


class FallbackToGtkLaunchTests(unittest.TestCase):
    """Doğrulanmış bir yol yoksa ya da artık yoksa, mevcut güvenli
    `gtk-launch` davranışı BİREBİR korunmalı."""

    def test_missing_launcher_paths_entry_falls_back_to_gtk_launch(self):
        pkg = _pkg("pacman", "some-pkg")
        fake = _FakeWindow(launcher_map={"some-pkg": "some-pkg-id"})
        self.assertEqual(_launch_argv(fake, pkg), ["gtk-launch", "some-pkg-id"])

    def test_deleted_file_falls_back_to_gtk_launch(self):
        # launcher_paths bir yol taşıyor ama dosya artık yok (tarama ile
        # çalıştırma arasında silinmiş/taşınmış olabilir) - sessizce
        # çökmek yerine mevcut güvenli gtk-launch yoluna düşmeli.
        pkg = _pkg("pacman", "some-pkg")
        fake = _FakeWindow(
            launcher_map={"some-pkg": "some-pkg-id"},
            launcher_paths={"some-pkg": "/this/path/does/not/exist.desktop"},
        )
        self.assertEqual(_launch_argv(fake, pkg), ["gtk-launch", "some-pkg-id"])

    def test_no_launcher_info_at_all_returns_none(self):
        pkg = _pkg("pacman", "unknown-pkg")
        fake = _FakeWindow()
        self.assertIsNone(_launch_argv(fake, pkg))


class ExistingSpecialLaunchBranchesAreUnaffectedTests(unittest.TestCase):
    """Flatpak/Snap/AppImage için özel dallar `_launcher_paths`'e hiç
    bakmıyor - bu testler, `launcher_paths` DOLU olsa bile bu dalların
    kendi özel davranışını koruduğunu kanıtlıyor."""

    def test_flatpak_still_uses_flatpak_run_even_if_launcher_paths_has_an_entry(self):
        pkg = _pkg("flatpak", "com.heroicgameslauncher.hgl", name="Heroic")
        fake = _FakeWindow(
            launcher_paths={
                "com.heroicgameslauncher.hgl": "/some/pacman-owned.desktop"
            },
        )
        self.assertEqual(
            _launch_argv(fake, pkg),
            ["flatpak", "run", "com.heroicgameslauncher.hgl"],
        )

    def test_snap_is_unaffected(self):
        pkg = _pkg("snap", "some-snap")
        fake = _FakeWindow()
        self.assertEqual(_launch_argv(fake, pkg), ["snap", "run", "some-snap"])

    def test_appimage_is_unaffected(self):
        pkg = _pkg("appimage", "/home/user/App.AppImage")
        fake = _FakeWindow()
        self.assertEqual(_launch_argv(fake, pkg), ["/home/user/App.AppImage"])


if __name__ == "__main__":
    unittest.main()
