"""games/heroic.py:HeroicEpicBackend - Epic/DLC boyut hesaplaması.

Kök neden (düzeltmeden önce): `size`, installed.json'daki `install_size`
alanından okunuyordu - bu alan Heroic/legendary tarafında hemen hemen
HER ZAMAN "0" (canlı doğrulandı: Fortnite ve DLC'leri dahil). Gerçek
kurulum boyutu hiç hesaplanmıyordu.

Fortnite + 2 DLC'si (LEGO® Fortnite İçeriği, Fortnite Dünyayı Kurtar
İçeriği) AYNI `install_path`'i paylaşıyor (canlı doğrulandı:
"/mnt/D/Fortnite") - üçünü de bağımsız `_dir_size()` ile ölçmek AYNI
44 GB'lık klasörü üç kez göstermek olurdu. Heroic'in KENDİ katalog
verisindeki `is_dlc` ayrımı kullanılarak SADECE ana oyun ölçülüyor.

Gerçek dosya G/Ç'si ile (geçici dizinler, bilinen boyutlu dosyalar) -
gerçek kullanıcı dosyalarına HİÇ dokunulmaz.

Çalıştırma:
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_heroic_epic_sizes -v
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


def _make_dir_with_bytes(path, total_bytes):
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "data.bin"), "wb") as f:
        f.write(b"\0" * total_bytes)


class HeroicSizeTestBase(unittest.TestCase):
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
        self.icon_patcher = mock.patch.object(heroic, "_extract_exe_icon", return_value="")
        self.icon_patcher.start()
        self.addCleanup(self.icon_patcher.stop)
        self.cached_icon_patcher = mock.patch.object(heroic, "cached_icon", return_value="")
        self.cached_icon_patcher.start()
        self.addCleanup(self.cached_icon_patcher.stop)

    def _installed(self, data):
        _write_json(
            os.path.join(self.root, "legendaryConfig", "legendary", "installed.json"), data
        )

    def _catalog(self, entries):
        """entries: {app_name: is_dlc_or_None}"""
        library = [
            {
                "app_name": name, "art_square": "", "developer": "",
                "install": {} if is_dlc is None else {"is_dlc": is_dlc},
            }
            for name, is_dlc in entries.items()
        ]
        _write_json(
            os.path.join(self.root, "store_cache", "legendary_library.json"),
            {"library": library},
        )


class SingleInstallSizeTests(HeroicSizeTestBase):
    def test_real_measured_size_is_used_not_the_reported_install_size(self):
        game_dir = os.path.join(self.tmp.name, "FortniteSolo")
        _make_dir_with_bytes(game_dir, 12345)
        self._installed({
            "Fortnite": {"title": "Fortnite", "install_path": game_dir, "install_size": "0"},
        })
        self._catalog({"Fortnite": False})
        packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].size, 12345)
        self.assertIsNone(packages[0].reported_size)  # install_size "0" -> None, uydurulmadi

    def test_reported_size_is_kept_separately_when_present(self):
        game_dir = os.path.join(self.tmp.name, "Game")
        _make_dir_with_bytes(game_dir, 500)
        self._installed({
            "G1": {"title": "G1", "install_path": game_dir, "install_size": "999999"},
        })
        self._catalog({"G1": False})
        packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].size, 500)  # gercek olculen
        self.assertEqual(packages[0].reported_size, 999999)  # ayri, karistirilmadi

    def test_missing_install_path_leaves_size_zero_without_crashing(self):
        self._installed({"G1": {"title": "G1", "install_path": ""}})
        self._catalog({"G1": False})
        packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].size, 0)

    def test_deleted_or_nonexistent_install_path_leaves_size_zero(self):
        self._installed({
            "G1": {"title": "G1", "install_path": os.path.join(self.tmp.name, "yok-boyle-bir-yer")},
        })
        self._catalog({"G1": False})
        packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].size, 0)

    def test_dir_size_raising_an_exception_does_not_crash_and_leaves_size_zero(self):
        game_dir = os.path.join(self.tmp.name, "Game")
        _make_dir_with_bytes(game_dir, 500)
        self._installed({"G1": {"title": "G1", "install_path": game_dir}})
        self._catalog({"G1": False})
        with mock.patch.object(heroic, "_dir_size", side_effect=RuntimeError("disk hatasi")):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages[0].size, 0)


class SharedInstallPathDlcTests(HeroicSizeTestBase):
    """Fortnite + 2 DLC'si - canlı doğrulanan AYNI install_path senaryosu."""

    def _fortnite_fixture(self, shared_dir):
        self._installed({
            "Fortnite": {
                "title": "Fortnite", "install_path": shared_dir,
                "executable": "FortniteGame/Binaries/Win64/FortniteBootstrapper.exe",
            },
            "94bc5ec1": {"title": "LEGO® Fortnite İçeriği", "install_path": shared_dir},
            "aa31f9e9": {"title": "Fortnite Dünyayı Kurtar İçeriği", "install_path": shared_dir},
        })

    def test_only_the_non_dlc_entry_gets_the_real_measured_size(self):
        shared_dir = os.path.join(self.tmp.name, "Fortnite")
        _make_dir_with_bytes(shared_dir, 44_000)
        self._fortnite_fixture(shared_dir)
        self._catalog({"Fortnite": False, "94bc5ec1": True, "aa31f9e9": True})

        packages = heroic.HeroicEpicBackend().list_packages()
        by_id = {p.id: p for p in packages}
        self.assertEqual(by_id["Fortnite"].size, 44_000)
        self.assertEqual(by_id["94bc5ec1"].size, 0)
        self.assertEqual(by_id["aa31f9e9"].size, 0)

    def test_main_game_size_is_not_duplicated_into_dlc_rows(self):
        """Ana oyunun boyutuyla DLC boyutları birbirine karışmamalı -
        DLC satırları KENDİ (sıfır) boyutunu taşımalı, ana oyunun
        boyutunun bir KOPYASINI DEĞİL."""
        shared_dir = os.path.join(self.tmp.name, "Fortnite")
        _make_dir_with_bytes(shared_dir, 77_000)
        self._fortnite_fixture(shared_dir)
        self._catalog({"Fortnite": False, "94bc5ec1": True, "aa31f9e9": True})

        packages = heroic.HeroicEpicBackend().list_packages()
        sizes = {p.id: p.size for p in packages}
        self.assertNotEqual(sizes["94bc5ec1"], 77_000)
        self.assertNotEqual(sizes["aa31f9e9"], 77_000)
        self.assertEqual(sizes["Fortnite"], 77_000)

    def test_catalog_unavailable_for_shared_path_measures_none_of_them(self):
        """Hangisi "ana oyun" belirsizse (katalog yok/okunamıyor) -
        güvenli taraf: HİÇBİRİ ölçülmez, 0 kalır - yanlış atfedilmiş
        bir boyut göstermektense."""
        shared_dir = os.path.join(self.tmp.name, "Fortnite")
        _make_dir_with_bytes(shared_dir, 44_000)
        self._fortnite_fixture(shared_dir)
        # _catalog() HİÇ çağrılmadı - store_cache/legendary_library.json yok.

        packages = heroic.HeroicEpicBackend().list_packages()
        for p in packages:
            self.assertEqual(p.size, 0)

    def test_ambiguous_catalog_with_two_non_dlc_claims_measures_none(self):
        shared_dir = os.path.join(self.tmp.name, "Fortnite")
        _make_dir_with_bytes(shared_dir, 44_000)
        self._fortnite_fixture(shared_dir)
        # Bozuk/beklenmedik katalog verisi: HER İKİSİ de "DLC değil" diyor.
        self._catalog({"Fortnite": False, "94bc5ec1": False, "aa31f9e9": True})

        packages = heroic.HeroicEpicBackend().list_packages()
        for p in packages:
            self.assertEqual(p.size, 0)

    def test_unrelated_game_with_its_own_unique_path_is_unaffected_by_sharing_logic(self):
        shared_dir = os.path.join(self.tmp.name, "Fortnite")
        own_dir = os.path.join(self.tmp.name, "SomeOtherGame")
        _make_dir_with_bytes(shared_dir, 44_000)
        _make_dir_with_bytes(own_dir, 999)
        self._fortnite_fixture(shared_dir)
        installed_path = os.path.join(
            self.root, "legendaryConfig", "legendary", "installed.json"
        )
        with open(installed_path, encoding="utf-8") as f:
            data = json.load(f)
        data["Other"] = {"title": "Other Game", "install_path": own_dir}
        self._installed(data)
        self._catalog({"Fortnite": False, "94bc5ec1": True, "aa31f9e9": True})

        packages = heroic.HeroicEpicBackend().list_packages()
        by_id = {p.id: p for p in packages}
        self.assertEqual(by_id["Other"].size, 999)
        self.assertEqual(by_id["Fortnite"].size, 44_000)


class MultiRootSizeTests(unittest.TestCase):
    """Stable (native) ve Beta (flatpak) köklerinden gelen oyunların
    boyut hesaplaması aynı şekilde, birbirinden bağımsız çalışır."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.native = os.path.join(self.tmp.name, "native")
        self.flatpak = os.path.join(self.tmp.name, "flatpak")
        os.makedirs(self.native)
        os.makedirs(self.flatpak)
        self.icon_patcher = mock.patch.object(heroic, "_extract_exe_icon", return_value="")
        self.icon_patcher.start()
        self.addCleanup(self.icon_patcher.stop)
        self.cached_icon_patcher = mock.patch.object(heroic, "cached_icon", return_value="")
        self.cached_icon_patcher.start()
        self.addCleanup(self.cached_icon_patcher.stop)

    def test_native_and_flatpak_games_each_get_their_own_correct_size(self):
        native_dir = os.path.join(self.tmp.name, "NativeGame")
        flatpak_dir = os.path.join(self.tmp.name, "FlatpakGame")
        _make_dir_with_bytes(native_dir, 1000)
        _make_dir_with_bytes(flatpak_dir, 2000)
        _write_json(
            os.path.join(self.native, "legendaryConfig", "legendary", "installed.json"),
            {"N1": {"title": "Native Game", "install_path": native_dir}},
        )
        _write_json(
            os.path.join(self.flatpak, "legendaryConfig", "legendary", "installed.json"),
            {"F1": {"title": "Flatpak Game", "install_path": flatpak_dir}},
        )
        with mock.patch.object(
            heroic, "_config_roots",
            return_value=[("native", self.native), ("flatpak", self.flatpak)],
        ):
            packages = heroic.HeroicEpicBackend().list_packages()
        by_id = {p.id: p for p in packages}
        self.assertEqual(by_id["N1"].size, 1000)
        self.assertEqual(by_id["F1"].size, 2000)


if __name__ == "__main__":
    unittest.main()
