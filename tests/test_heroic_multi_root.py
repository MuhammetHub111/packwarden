"""games/heroic.py - çoklu Heroic kurulumu (native + Flatpak) desteği.

Kök neden (düzeltmeden önce): `CONFIG_DIR` TEK, sabit bir yola
(`~/.config/heroic`) bağlıydı. Gerçek bir kullanıcı raporunda, aynı
makinede native (pacman) Heroic VE Flatpak Heroic (`com.heroic...hgl`)
AYNI ANDA kuruluyken, Flatpak'ın (sandbox'lı, `~/.var/app/...` altındaki)
TAMAMEN GEÇERLİ `installed.json` kaydındaki iki oyun (Fortnite, ABZÛ)
PackWarden'da hiç görünmüyordu - eski kod o dizine hiç bakmıyordu.

Bu dosya TAMAMEN izole, geçici dizinlerle çalışır - gerçek
`~/.config/heroic` veya `~/.var/app/...`'a HİÇ dokunulmaz;
`heroic._config_roots()` her testte sahte köklere sabitlenir.

Fortnite/ABZÛ'nun GERÇEK kayıt yapısını temsil eden KONTROLLÜ test
verileri kullanılır (gerçek kullanıcı dosyalarına bağımlı DEĞİL).

Çalıştırma:
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_heroic_multi_root -v
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import heroic  # noqa: E402


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


class MultiRootTestBase(unittest.TestCase):
    """Her test kendi gerçek (ama geçici) dizin ağacını kurar - gerçek
    dosya G/Ç'si ile, yalnızca `_config_roots()` hangi köklerin "var"
    sayılacağını belirler. Bu, path-birleştirme mantığını (ör.
    `os.path.join(root, "legendaryConfig", ...)`) da GERÇEKTEN
    sınıyor, sadece `_load_json`'ı mock'layıp atlamıyor."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.native = os.path.join(self.tmp.name, "native-heroic")
        self.flatpak = os.path.join(self.tmp.name, "flatpak-heroic")
        # EXE-ikon/ağ katmanına hiç girilmesin - bu dosyanın konusu
        # değil (bkz. test_heroic_epic_backend.py / test_lutris_epic_
        # exe_icons.py).
        self.icon_patcher = mock.patch.object(heroic, "_extract_exe_icon", return_value="")
        self.icon_patcher.start()
        self.addCleanup(self.icon_patcher.stop)
        self.cached_icon_patcher = mock.patch.object(heroic, "cached_icon", return_value="")
        self.cached_icon_patcher.start()
        self.addCleanup(self.cached_icon_patcher.stop)
        # remove_matching_shortcuts() gercek ~/Masaustu'nu tarar - kaldirma
        # testleri bundan TAMAMEN izole olmali (bkz. modul docstring'i).
        self.shortcuts_patcher = mock.patch.object(heroic, "remove_matching_shortcuts")
        self.shortcuts_patcher.start()
        self.addCleanup(self.shortcuts_patcher.stop)

    def _roots(self, *, native=True, flatpak=True):
        roots = []
        if native:
            os.makedirs(self.native, exist_ok=True)
            roots.append(("native", self.native))
        if flatpak:
            os.makedirs(self.flatpak, exist_ok=True)
            roots.append(("flatpak", self.flatpak))
        return mock.patch.object(heroic, "_config_roots", return_value=roots)

    def _epic_installed(self, root, data):
        _write_json(
            os.path.join(root, "legendaryConfig", "legendary", "installed.json"), data
        )

    def _gog_installed(self, root, entries):
        _write_json(
            os.path.join(root, "gog_store", "installed.json"), {"installed": entries}
        )

    def _nile_installed(self, root, entries):
        _write_json(os.path.join(root, "nile_config", "nile", "installed.json"), entries)


class EpicDetectionAcrossRootsTests(MultiRootTestBase):
    def test_only_native_root_present_with_data(self):
        self._epic_installed(self.native, {"GTA5": {"title": "GTA V", "install_path": "/a"}})
        with self._roots(native=True, flatpak=False):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual([p.id for p in packages], ["GTA5"])

    def test_only_flatpak_root_present_with_data(self):
        self._epic_installed(self.flatpak, {"Curry": {"title": "ABZU", "install_path": "/b"}})
        with self._roots(native=False, flatpak=True):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual([p.id for p in packages], ["Curry"])

    def test_both_roots_present_with_different_games_both_appear(self):
        self._epic_installed(self.native, {"GTA5": {"title": "GTA V", "install_path": "/a"}})
        self._epic_installed(self.flatpak, {"Curry": {"title": "ABZU", "install_path": "/b"}})
        with self._roots():
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual({p.id for p in packages}, {"GTA5", "Curry"})
        # ikisi de hala eski, çıplak id biçiminde - tek kökte bulunan
        # bir oyunun id'si hiç değişmedi (geriye dönük uyumluluk).
        for p in packages:
            self.assertNotIn(":", p.id)

    def test_fortnite_and_abzu_shaped_fixture_both_detected_from_flatpak_root_only(self):
        """Gerçek kullanıcı raporunun yapısını TEMSİL EDEN, kontrollü
        bir sabit veri - gerçek kullanıcı dosyalarına bağımlı DEĞİL."""
        self._epic_installed(self.flatpak, {
            "Fortnite": {
                "title": "Fortnite",
                "install_path": "/mnt/D/Fortnite",
                "executable": "FortniteGame/Binaries/Win64/FortniteBootstrapper.exe",
                "version": "++Fortnite+Release-44.00-CL-61384392-Windows",
            },
            "Curry": {
                "title": "ABZU",
                "install_path": "/home/user/Games/Heroic/ABZU",
                "executable": "AbzuGame.exe",
                "version": "1.0",
            },
        })
        # Native kök var ama bu iki oyunu hiç bilmiyor (gerçek rapordaki
        # durum tam olarak buydu).
        self._epic_installed(self.native, {
            "8769e240": {"title": "GTA V Enhanced", "install_path": "/native/gta"},
        })
        with self._roots():
            packages = heroic.HeroicEpicBackend().list_packages()
        by_id = {p.id: p for p in packages}
        self.assertIn("Fortnite", by_id)
        self.assertIn("Curry", by_id)
        self.assertEqual(by_id["Curry"].name, "ABZU")
        self.assertEqual(by_id["Fortnite"].version, "++Fortnite+Release-44.00-CL-61384392-Windows")
        self.assertEqual(by_id["Curry"].install_path, "/home/user/Games/Heroic/ABZU")

    def test_missing_root_directory_does_not_block_the_other_root(self):
        # flatpak dizini _roots() tarafından hiç OLUŞTURULMUYOR - "kurulu
        # değil" senaryosu.
        self._epic_installed(self.native, {"GTA5": {"title": "GTA V", "install_path": "/a"}})
        with mock.patch.object(heroic, "_config_roots", return_value=[("native", self.native)]):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual([p.id for p in packages], ["GTA5"])

    def test_corrupt_json_in_one_root_does_not_lose_the_other_roots_games(self):
        os.makedirs(self.flatpak, exist_ok=True)
        corrupt_path = os.path.join(
            self.flatpak, "legendaryConfig", "legendary", "installed.json"
        )
        os.makedirs(os.path.dirname(corrupt_path), exist_ok=True)
        with open(corrupt_path, "w", encoding="utf-8") as f:
            f.write("{bozuk json degil")
        self._epic_installed(self.native, {"GTA5": {"title": "GTA V", "install_path": "/a"}})
        with self._roots():
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual([p.id for p in packages], ["GTA5"])

    def test_missing_fields_in_a_record_do_not_crash(self):
        self._epic_installed(self.native, {"X": {}})  # title/install_path yok
        with self._roots(native=True, flatpak=False):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].install_path, "")

    def test_no_roots_at_all_returns_empty_without_crashing(self):
        with mock.patch.object(heroic, "_config_roots", return_value=[]):
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(packages, [])


class DuplicatePhysicalInstallTests(MultiRootTestBase):
    """Aynı app_name, birden fazla kökte - fiziksel olarak AYNI mı,
    yoksa GERÇEKTEN ayrı iki kurulum mu olduğuna göre farklı davranış."""

    def test_same_app_name_same_install_path_collapses_to_one_package(self):
        entry = {"title": "GTA V", "install_path": "/shared/gta"}
        self._epic_installed(self.native, {"GTA5": entry})
        self._epic_installed(self.flatpak, {"GTA5": dict(entry)})
        with self._roots():
            buf = io.StringIO()
            with redirect_stderr(buf):
                packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].id, "GTA5")  # eski, çıplak id - tekillestirildi
        self.assertIn("yinelenen kayıt", buf.getvalue())

    def test_same_app_name_different_install_path_keeps_both_disambiguated(self):
        self._epic_installed(self.native, {
            "Curry": {"title": "ABZU", "install_path": "/native/ABZU"},
        })
        self._epic_installed(self.flatpak, {
            "Curry": {"title": "ABZU", "install_path": "/flatpak/ABZU"},
        })
        with self._roots():
            packages = heroic.HeroicEpicBackend().list_packages()
        self.assertEqual(len(packages), 2)  # KORLEMESINE birlestirilmedi
        ids = {p.id for p in packages}
        self.assertEqual(ids, {"native:Curry", "flatpak:Curry"})
        by_id = {p.id: p for p in packages}
        # Her kaydın kurulum yolu KENDİ kökünden - hiçbiri karışmadı.
        self.assertEqual(by_id["native:Curry"].install_path, "/native/ABZU")
        self.assertEqual(by_id["flatpak:Curry"].install_path, "/flatpak/ABZU")
        # Kullanıcıya hangi kaynaktan geldiği belli olsun (gereksiz
        # karmaşıklık değil, sadece bu AMBİGÜ durumda).
        self.assertTrue(by_id["native:Curry"].description)
        self.assertTrue(by_id["flatpak:Curry"].description)


class EpicRemovalTargetingTests(MultiRootTestBase):
    """En kritik güvenlik testleri: kaldırma, HER ZAMAN doğru köke
    gitmeli - yanlış dizine ya da yanlış kayda ASLA dokunmamalı."""

    def _backend_with_binary(self):
        return mock.patch.object(heroic, "_bin_path", return_value="/usr/bin/legendary")

    def test_bare_id_resolves_to_the_single_root_that_actually_has_it(self):
        self._epic_installed(self.flatpak, {"Curry": {"title": "ABZU", "install_path": "/b"}})
        with self._roots(native=True, flatpak=True), self._backend_with_binary(), \
             mock.patch.object(heroic, "_run_uninstall") as mocked_run:
            mocked_run.return_value = heroic.RemoveResult(True, "")
            heroic.HeroicEpicBackend().remove(["Curry"])
        env = mocked_run.call_args.kwargs["env_overrides"]
        self.assertEqual(
            env["LEGENDARY_CONFIG_PATH"],
            os.path.join(self.flatpak, "legendaryConfig", "legendary"),
        )

    def test_tagged_id_targets_only_its_own_root_not_the_other(self):
        # Her İKİ kökte de "Curry" var ama FARKLI kurulum yollarıyla -
        # disambiguation senaryosu (bkz. DuplicatePhysicalInstallTests).
        self._epic_installed(self.native, {"Curry": {"title": "A", "install_path": "/n"}})
        self._epic_installed(self.flatpak, {"Curry": {"title": "A", "install_path": "/f"}})
        with self._roots(), self._backend_with_binary(), \
             mock.patch.object(heroic, "_run_uninstall") as mocked_run:
            mocked_run.return_value = heroic.RemoveResult(True, "")
            heroic.HeroicEpicBackend().remove(["flatpak:Curry"])
        # SADECE flatpak kökü için çağrıldı - native'e hiç dokunulmadı.
        self.assertEqual(mocked_run.call_count, 1)
        env = mocked_run.call_args.kwargs["env_overrides"]
        self.assertEqual(
            env["LEGENDARY_CONFIG_PATH"],
            os.path.join(self.flatpak, "legendaryConfig", "legendary"),
        )

    def test_unresolvable_id_fails_gracefully_without_crashing(self):
        with self._roots(native=True, flatpak=False), self._backend_with_binary():
            result = heroic.HeroicEpicBackend().remove(["bilinmeyen-oyun"])
        self.assertFalse(result.ok)
        self.assertIn("bilinmeyen-oyun", result.failed_ids)

    def test_missing_binary_fails_cleanly_for_all_ids(self):
        with self._roots(), mock.patch.object(heroic, "_bin_path", return_value=None):
            result = heroic.HeroicEpicBackend().remove(["Curry", "GTA5"])
        self.assertFalse(result.ok)
        self.assertEqual(set(result.failed_ids), {"Curry", "GTA5"})


class IsAvailableBroadenedTests(MultiRootTestBase):
    """Flatpak-only bir kurulumda (native binary YOK, ikili sandbox
    icinde) is_available() artık True olmalı - aksi halde listeleme
    hic calismaz (JSON okumasi ikiliye bagli degil)."""

    def test_epic_available_from_flatpak_root_without_any_binary(self):
        with self._roots(native=False, flatpak=True), \
             mock.patch.object(heroic, "_bin_path", return_value=None):
            self.assertTrue(heroic.HeroicEpicBackend().is_available())

    def test_gog_available_from_flatpak_root_without_any_binary(self):
        with self._roots(native=False, flatpak=True), \
             mock.patch.object(heroic, "_bin_path", return_value=None):
            self.assertTrue(heroic.HeroicGogBackend().is_available())

    def test_amazon_available_from_flatpak_root_without_any_binary(self):
        with self._roots(native=False, flatpak=True), \
             mock.patch.object(heroic, "_bin_path", return_value=None):
            self.assertTrue(heroic.HeroicAmazonBackend().is_available())

    def test_not_available_when_no_root_and_no_binary(self):
        with mock.patch.object(heroic, "_config_roots", return_value=[]), \
             mock.patch.object(heroic, "_bin_path", return_value=None):
            self.assertFalse(heroic.HeroicEpicBackend().is_available())


class GogMultiRootTests(MultiRootTestBase):
    def test_both_roots_detected_and_distinct_games_both_appear(self):
        self._gog_installed(self.native, [
            {"appName": "g1", "install_path": "/n/g1", "install_size": "1 GiB"},
        ])
        self._gog_installed(self.flatpak, [
            {"appName": "g2", "install_path": "/f/g2", "install_size": "2 GiB"},
        ])
        with self._roots():
            packages = heroic.HeroicGogBackend().list_packages()
        self.assertEqual({p.id for p in packages}, {"g1", "g2"})

    def test_same_game_different_path_in_each_root_kept_separate(self):
        self._gog_installed(self.native, [
            {"appName": "g1", "install_path": "/n/g1", "install_size": "1 GiB"},
        ])
        self._gog_installed(self.flatpak, [
            {"appName": "g1", "install_path": "/f/g1", "install_size": "1 GiB"},
        ])
        with self._roots():
            packages = heroic.HeroicGogBackend().list_packages()
        self.assertEqual({p.id for p in packages}, {"native:g1", "flatpak:g1"})

    def test_removal_only_touches_its_own_root_installed_json(self):
        self._gog_installed(self.native, [
            {"appName": "g1", "install_path": "/n/g1", "install_size": "1 GiB"},
        ])
        self._gog_installed(self.flatpak, [
            {"appName": "g1", "install_path": "/f/g1", "install_size": "1 GiB"},
        ])
        with self._roots(), \
             mock.patch.object(heroic, "_bin_path", return_value="/usr/bin/gogdl"), \
             mock.patch("os.path.isdir", return_value=False):  # kurulum yolu yok -> rmtree denenmez
            result = heroic.HeroicGogBackend().remove(["flatpak:g1"])
        self.assertTrue(result.ok)
        # native tarafın installed.json'ı HİÇ değişmemiş olmalı.
        with open(os.path.join(self.native, "gog_store", "installed.json")) as f:
            native_data = json.load(f)
        self.assertEqual(len(native_data["installed"]), 1)
        with open(os.path.join(self.flatpak, "gog_store", "installed.json")) as f:
            flatpak_data = json.load(f)
        self.assertEqual(flatpak_data["installed"], [])

    def test_unsafe_install_path_is_still_rejected_in_multi_root_remove(self):
        """Mevcut _safety.py:is_safe_game_directory kontrolü, çoklu-kök
        kaldırma yolunda da ATLANMAMALI."""
        self._gog_installed(self.flatpak, [
            {"appName": "g1", "install_path": os.path.expanduser("~"), "install_size": "1 GiB"},
        ])
        with self._roots(native=False, flatpak=True), \
             mock.patch.object(heroic, "_bin_path", return_value="/usr/bin/gogdl"), \
             mock.patch.object(heroic, "is_safe_game_directory", return_value=False) as mocked_safe, \
             mock.patch("shutil.rmtree") as mocked_rmtree, \
             mock.patch("os.path.isdir", return_value=True):
            result = heroic.HeroicGogBackend().remove(["g1"])
        mocked_safe.assert_called_once()
        mocked_rmtree.assert_not_called()
        self.assertTrue(result.ok)  # klasor silinmedi ama kayit yine de listeden cikti


class AmazonMultiRootTests(MultiRootTestBase):
    def test_both_roots_detected(self):
        self._nile_installed(self.native, [{"id": "a1", "path": "/n/a1", "size": "1", "version": "1.0"}])
        self._nile_installed(self.flatpak, [{"id": "a2", "path": "/f/a2", "size": "2", "version": "1.0"}])
        with self._roots():
            packages = heroic.HeroicAmazonBackend().list_packages()
        self.assertEqual({p.id for p in packages}, {"a1", "a2"})

    def test_same_app_name_same_path_deduplicated(self):
        self._nile_installed(self.native, [{"id": "a1", "path": "/same", "size": "1", "version": "1.0"}])
        self._nile_installed(self.flatpak, [{"id": "a1", "path": "/same", "size": "1", "version": "1.0"}])
        with self._roots():
            packages = heroic.HeroicAmazonBackend().list_packages()
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].id, "a1")


if __name__ == "__main__":
    unittest.main()
