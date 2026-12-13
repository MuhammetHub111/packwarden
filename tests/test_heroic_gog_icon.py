"""games/heroic.py:HeroicGogBackend - gerçek kare ikon kaynağı kullanımı.

Kök neden (düzeltmeden önce): `_gog_library_map()` yalnızca "art_square"
alanını okuyordu - canlı doğrulandı: "Beneath a Steel Sky (1994)" için
bu alan GERÇEKTE 923x1300 (dikey poster), GOG'un kataloğundaki AYRI
"art_icon" alanı ise GERÇEKTEN kare (720x720) - ama hiç okunmuyordu.
Bu makinedeki GOG kütüphanesinin 41 oyunundan 40'ında "art_icon" dolu -
tek bir oyuna özgü bir durum değil, genel bir eksiklik.

Ayrıca Heroic Epic'teki EXE-gömülü-ikon katmanı (games/_icons.py'den
paylaşılan, TEKRAR YAZILMAYAN fonksiyon) artık GOG için de deneniyor -
`installed.json`'ın `executable` alanı doluysa.

Gerçek Heroic kurulumuna hiç dokunulmaz.

Çalıştırma:
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_heroic_gog_icon -v
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import heroic  # noqa: E402


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


class HeroicGogIconTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "heroic")
        os.makedirs(self.root, exist_ok=True)
        self.roots_patcher = mock.patch.object(
            heroic, "_config_roots", return_value=[("native", self.root)]
        )
        self.roots_patcher.start()
        self.addCleanup(self.roots_patcher.stop)

    def _installed(self, entries):
        _write_json(os.path.join(self.root, "gog_store", "installed.json"), {"installed": entries})

    def _catalog(self, entries):
        """entries: {app_name: {"art_square":..., "art_icon":...}}"""
        games = [
            {"app_name": name, "title": name, "developer": "", **fields}
            for name, fields in entries.items()
        ]
        _write_json(
            os.path.join(self.root, "store_cache", "gog_library.json"), {"games": games}
        )


class ArtIconPreferredOverArtSquareTests(HeroicGogIconTestBase):
    def test_art_icon_is_used_when_present(self):
        self._installed([{"appName": "g1", "install_path": "/games/g1", "install_size": "1 GiB"}])
        self._catalog({"g1": {"art_square": "https://cdn/poster.jpg", "art_icon": "https://cdn/icon.jpg"}})
        with mock.patch.object(heroic, "_extract_exe_icon", return_value=""), \
             mock.patch.object(heroic, "cached_icon", return_value="/cache/icon.png") as mocked:
            packages = heroic.HeroicGogBackend().list_packages()
        self.assertEqual(packages[0].icon_path, "/cache/icon.png")
        mocked.assert_called_once_with("https://cdn/icon.jpg")

    def test_falls_back_to_art_square_when_art_icon_missing(self):
        self._installed([{"appName": "g1", "install_path": "/games/g1", "install_size": "1 GiB"}])
        self._catalog({"g1": {"art_square": "https://cdn/poster.jpg", "art_icon": ""}})
        with mock.patch.object(heroic, "_extract_exe_icon", return_value=""), \
             mock.patch.object(heroic, "cached_icon", return_value="/cache/poster.jpg") as mocked:
            packages = heroic.HeroicGogBackend().list_packages()
        self.assertEqual(packages[0].icon_path, "/cache/poster.jpg")
        mocked.assert_called_once_with("https://cdn/poster.jpg")

    def test_neither_present_leaves_icon_blank(self):
        self._installed([{"appName": "g1", "install_path": "/games/g1", "install_size": "1 GiB"}])
        self._catalog({"g1": {"art_square": "", "art_icon": ""}})
        with mock.patch.object(heroic, "_extract_exe_icon", return_value=""), \
             mock.patch.object(heroic, "cached_icon", return_value=None):
            packages = heroic.HeroicGogBackend().list_packages()
        self.assertEqual(packages[0].icon_path, "")


class ExeIconTierForGogTests(HeroicGogIconTestBase):
    def test_exe_icon_is_tried_first_when_executable_is_present(self):
        self._installed([{
            "appName": "g1", "install_path": "/games/g1",
            "executable": "Game.exe", "install_size": "1 GiB",
        }])
        self._catalog({"g1": {"art_square": "", "art_icon": "https://cdn/icon.jpg"}})
        with mock.patch.object(
            heroic, "_extract_exe_icon", return_value="/cache/exe-icon.png"
        ) as mocked_exe, mock.patch.object(heroic, "cached_icon") as mocked_catalog:
            packages = heroic.HeroicGogBackend().list_packages()
        self.assertEqual(packages[0].icon_path, "/cache/exe-icon.png")
        mocked_exe.assert_called_once_with("/games/g1", "Game.exe")
        mocked_catalog.assert_not_called()

    def test_empty_executable_field_skips_exe_tier_without_calling_it(self):
        """Canlı doğrulanan gerçek durum: GOG'un installed.json kaydında
        `executable` sık sık boş dize - tahmin edilmeden katman atlanır."""
        self._installed([{
            "appName": "g1", "install_path": "/games/g1",
            "executable": "", "install_size": "1 GiB",
        }])
        self._catalog({"g1": {"art_square": "", "art_icon": "https://cdn/icon.jpg"}})
        with mock.patch.object(heroic, "_extract_exe_icon") as mocked_exe, \
             mock.patch.object(heroic, "cached_icon", return_value="/cache/icon.png"):
            packages = heroic.HeroicGogBackend().list_packages()
        mocked_exe.assert_not_called()
        self.assertEqual(packages[0].icon_path, "/cache/icon.png")

    def test_exe_icon_failure_falls_back_to_art_icon(self):
        self._installed([{
            "appName": "g1", "install_path": "/games/g1",
            "executable": "Game.exe", "install_size": "1 GiB",
        }])
        self._catalog({"g1": {"art_square": "", "art_icon": "https://cdn/icon.jpg"}})
        with mock.patch.object(heroic, "_extract_exe_icon", return_value=""), \
             mock.patch.object(heroic, "cached_icon", return_value="/cache/icon.png") as mocked:
            packages = heroic.HeroicGogBackend().list_packages()
        self.assertEqual(packages[0].icon_path, "/cache/icon.png")
        mocked.assert_called_once_with("https://cdn/icon.jpg")


if __name__ == "__main__":
    unittest.main()
