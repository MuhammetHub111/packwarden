"""games/heroic.py:HeroicEpicBackend - sürüm okuma ve EXE-öncelikli ikon
çözümlemesi (Lutris Epic'teki Faz 6H mekanizmasının games/_icons.py
üzerinden paylaşılması).

Kök neden (düzeltmeden önce):
- `version` HER ZAMAN "" idi - installed.json'daki gerçek `version`
  alanı hiç okunmuyordu (ör. GTA V Enhanced -> "1.0.1158.16_v2").
- İkon SADECE Heroic/Epic katalog görseliydi (`art_square`, gerçekte
  1200x1600 dikey poster) - Lutris Epic'teki EXE-gömülü-ikon katmanı
  (daha iyi, kare kaynak) hiç kullanılmıyordu, aynı girdiler
  (`install_path`+`executable`) installed.json'da zaten mevcut olsa
  bile.

Gerçek Heroic kurulumuna hiç dokunulmaz - `heroic._load_json`,
`heroic._epic_library_map`, `heroic._extract_exe_icon` taklit edilir.
`heroic._config_roots()` da TEK, sahte bir köke sabitlenir (bkz.
`_SINGLE_ROOT_PATCH`) - bu makinenin GERÇEK Heroic kurulumlarından
(native + Flatpak, ikisi de bu makinede fiilen var) tamamen izole,
tekrarlanabilir bir ortamda çalışması için; çoklu-kök senaryoları
`tests/test_heroic_multi_root.py`'de ayrıca test ediliyor.

Çalıştırma:
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_heroic_epic_backend -v
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import heroic  # noqa: E402

_FAKE_ROOT = "/fake/heroic-root"


def _patch_installed(data):
    return mock.patch.object(heroic, "_load_json", return_value=data)


def _single_root_patch():
    return mock.patch.object(heroic, "_config_roots", return_value=[("native", _FAKE_ROOT)])


class VersionFieldTests(unittest.TestCase):
    """installed.json'daki `version` alanının okunması."""

    def setUp(self):
        self.root_patcher = _single_root_patch()
        self.root_patcher.start()
        self.addCleanup(self.root_patcher.stop)
        self.epic_library_patcher = mock.patch.object(
            heroic, "_epic_library_map", return_value={}
        )
        self.epic_library_patcher.start()
        self.addCleanup(self.epic_library_patcher.stop)
        self.icon_patcher = mock.patch.object(heroic, "_extract_exe_icon", return_value="")
        self.icon_patcher.start()
        self.addCleanup(self.icon_patcher.stop)

    def test_real_version_string_is_used(self):
        data = {
            "app1": {
                "title": "Grand Theft Auto V Enhanced",
                "install_path": "",
                "version": "1.0.1158.16_v2",
            },
        }
        with _patch_installed(data):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].version, "1.0.1158.16_v2")

    def test_missing_version_field_leaves_it_blank(self):
        data = {"app1": {"title": "X", "install_path": ""}}
        with _patch_installed(data):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].version, "")

    def test_none_version_leaves_it_blank(self):
        data = {"app1": {"title": "X", "install_path": "", "version": None}}
        with _patch_installed(data):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].version, "")

    def test_empty_string_version_leaves_it_blank(self):
        data = {"app1": {"title": "X", "install_path": "", "version": ""}}
        with _patch_installed(data):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].version, "")

    def test_unexpected_type_does_not_crash_and_leaves_it_blank(self):
        for bad_value in (5, 3.14, ["1.0"], {"v": "1.0"}, True):
            with self.subTest(bad_value=bad_value):
                data = {"app1": {"title": "X", "install_path": "", "version": bad_value}}
                with _patch_installed(data):
                    packages = heroic.HeroicEpicBackend().list_packages()
                self.assertEqual(packages[0].version, "")

    def test_two_games_each_get_their_own_distinct_version(self):
        data = {
            "app1": {"title": "Game One", "install_path": "", "version": "1.9.8b"},
            "app2": {"title": "Game Two", "install_path": "", "version": "2.0.0"},
        }
        with _patch_installed(data):
            packages = heroic.HeroicEpicBackend().list_packages()
        by_title = {p.name: p.version for p in packages}
        self.assertEqual(by_title["Game One"], "1.9.8b")
        self.assertEqual(by_title["Game Two"], "2.0.0")


class ExeIconPriorityTests(unittest.TestCase):
    """EXE-gömülü ikon ÖNCE denenir, başarısız olursa katalog görseline
    (art_square) düşülür - Lutris Epic'teki AYNI öncelik sırası."""

    def setUp(self):
        self.root_patcher = _single_root_patch()
        self.root_patcher.start()
        self.addCleanup(self.root_patcher.stop)
        self.epic_library_patcher = mock.patch.object(
            heroic, "_epic_library_map",
            return_value={"app1": {"art_square": "https://cdn/x.jpg", "developer": "Dev"}},
        )
        self.epic_library_patcher.start()
        self.addCleanup(self.epic_library_patcher.stop)

    def test_exe_icon_is_used_when_available(self):
        data = {
            "app1": {
                "title": "Grand Theft Auto V Enhanced",
                "install_path": "/home/user/Games/Heroic/GTAVEnhanced",
                "executable": "PlayGTAV.exe",
            },
        }
        with _patch_installed(data), \
             mock.patch.object(
                 heroic, "_extract_exe_icon", return_value="/cache/exe-icon.png"
             ) as mocked_exe, \
             mock.patch.object(heroic, "cached_icon") as mocked_catalog:
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].icon_path, "/cache/exe-icon.png")
        mocked_exe.assert_called_once_with(
            "/home/user/Games/Heroic/GTAVEnhanced", "PlayGTAV.exe"
        )
        mocked_catalog.assert_not_called()  # 1. katman basarili oldugu icin 2.ye hic inilmedi

    def test_falls_back_to_catalog_icon_when_exe_icon_unavailable(self):
        data = {
            "app1": {
                "title": "Grand Theft Auto V Enhanced",
                "install_path": "/home/user/Games/Heroic/GTAVEnhanced",
                "executable": "PlayGTAV.exe",
            },
        }
        with _patch_installed(data), \
             mock.patch.object(heroic, "_extract_exe_icon", return_value=""), \
             mock.patch.object(
                 heroic, "cached_icon", return_value="/cache/catalog.jpg"
             ) as mocked_catalog:
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].icon_path, "/cache/catalog.jpg")
        mocked_catalog.assert_called_once_with("https://cdn/x.jpg")

    def test_missing_executable_field_skips_exe_tier_without_calling_it(self):
        data = {
            "app1": {
                "title": "Grand Theft Auto V Enhanced",
                "install_path": "/home/user/Games/Heroic/GTAVEnhanced",
            },
        }
        with _patch_installed(data), \
             mock.patch.object(
                 heroic, "_extract_exe_icon", return_value=""
             ) as mocked_exe, \
             mock.patch.object(heroic, "cached_icon", return_value="/cache/catalog.jpg"):
            packages = heroic.HeroicEpicBackend().list_packages()
        mocked_exe.assert_called_once_with(
            "/home/user/Games/Heroic/GTAVEnhanced", None
        )
        self.assertEqual(packages[0].icon_path, "/cache/catalog.jpg")

    def test_missing_install_path_skips_exe_tier_entirely(self):
        data = {
            "app1": {
                "title": "Grand Theft Auto V Enhanced",
                "install_path": "",
                "executable": "PlayGTAV.exe",
            },
        }
        with _patch_installed(data), \
             mock.patch.object(heroic, "_extract_exe_icon") as mocked_exe, \
             mock.patch.object(heroic, "cached_icon", return_value="/cache/catalog.jpg"):
            packages = heroic.HeroicEpicBackend().list_packages()
        mocked_exe.assert_not_called()
        self.assertEqual(packages[0].icon_path, "/cache/catalog.jpg")

    def test_exe_icon_error_falls_back_to_catalog_without_crashing(self):
        data = {
            "app1": {
                "title": "Grand Theft Auto V Enhanced",
                "install_path": "/home/user/Games/Heroic/GTAVEnhanced",
                "executable": "PlayGTAV.exe",
            },
        }
        with _patch_installed(data), \
             mock.patch.object(heroic, "_extract_exe_icon", side_effect=RuntimeError("boom")), \
             mock.patch.object(heroic, "cached_icon", return_value="/cache/catalog.jpg"):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].icon_path, "/cache/catalog.jpg")

    def test_neither_tier_available_leaves_icon_blank(self):
        data = {
            "app1": {
                "title": "Grand Theft Auto V Enhanced",
                "install_path": "/home/user/Games/Heroic/GTAVEnhanced",
                "executable": "PlayGTAV.exe",
            },
        }
        with _patch_installed(data), \
             mock.patch.object(heroic, "_extract_exe_icon", return_value=""), \
             mock.patch.object(heroic, "cached_icon", return_value=None):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].icon_path, "")


class RealExeIconExtractionSecurityTests(unittest.TestCase):
    """`_extract_exe_icon()` paylaşılan fonksiyonun KENDİSİ zaten
    tests/test_lutris_epic_exe_icons.py'de ayrıntılı test ediliyor
    (yol güvenliği, exe hiç çalıştırılmaz, vb.) - burada yalnızca
    Heroic'in bu fonksiyona GERÇEKTEN (mock'lanmadan) ulaştığını ve
    installed.json'ın güvenilmeyen `executable` alanının kurulum
    dizini dışına çıkmasının reddedildiğini doğruluyoruz."""

    def setUp(self):
        self.root_patcher = _single_root_patch()
        self.root_patcher.start()
        self.addCleanup(self.root_patcher.stop)
        self.epic_library_patcher = mock.patch.object(
            heroic, "_epic_library_map", return_value={}
        )
        self.epic_library_patcher.start()
        self.addCleanup(self.epic_library_patcher.stop)

    def test_path_traversal_executable_is_rejected_without_calling_subprocess(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            data = {
                "app1": {
                    "title": "X", "install_path": tmp,
                    "executable": "../../../etc/passwd",
                },
            }
            with _patch_installed(data), \
                 mock.patch.object(heroic, "cached_icon", return_value=""), \
                 mock.patch("subprocess.run") as mocked_run:
                packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].icon_path, "")
        mocked_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
