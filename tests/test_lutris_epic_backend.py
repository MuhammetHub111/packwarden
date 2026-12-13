"""games/lutris_epic.py - Faz 6B: Lutris'in Wine öneklerinde tespit
edilen Epic Games Launcher oyunlarının, ana paket listesinde BAĞIMSIZ
`Package` girdileri olarak üretilmesi.

Gerçek Lutris kurulumuna hiç dokunulmaz - geçici, kendi oluşturduğumuz
bir SQLite dosyası `lutris._db_path()` yerine geçiriliyor (mock.patch),
Wine önekleri/dosdevices bağları/manifest dosyaları tamamen tempfile
altında. Mevcut `_launcher_manifests.resolve_epic_games()` TEKRAR
YAZILMADI - bu backend onu olduğu gibi kullanıyor; burada test edilen
SADECE "hangi Lutris satırları taranır" ve "sonuç nasıl Package'a
çevrilir" mantığı.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_lutris_epic_backend -v
"""

import base64
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import lutris, lutris_epic  # noqa: E402


def _make_db(path: str, rows: list[tuple]) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE games (id INTEGER PRIMARY KEY, name TEXT, directory TEXT, "
        "lastplayed INTEGER, slug TEXT, service TEXT, installed INTEGER)"
    )
    conn.executemany(
        "INSERT INTO games (id, name, directory, lastplayed, slug, service, installed) "
        "VALUES (?, ?, ?, ?, ?, ?, 1)",
        rows,
    )
    conn.commit()
    conn.close()


def _make_prefix(root: str, name: str) -> str:
    prefix = os.path.join(root, name)
    os.makedirs(os.path.join(prefix, "dosdevices"))
    os.makedirs(os.path.join(prefix, "drive_c"))
    return prefix


def _write_manifest(prefix: str, filename: str, payload) -> str:
    manifests_dir = os.path.join(
        prefix, "drive_c", "ProgramData", "Epic", "EpicGamesLauncher", "Data", "Manifests"
    )
    os.makedirs(manifests_dir, exist_ok=True)
    path = os.path.join(manifests_dir, filename)
    with open(path, "w", encoding="utf-8") as f:
        if isinstance(payload, str):
            f.write(payload)
        else:
            json.dump(payload, f)
    return path


def _link_drive(prefix: str, letter: str, target: str) -> None:
    os.symlink(target, os.path.join(prefix, "dosdevices", f"{letter}:"))


def _write_catalog_cache(prefix: str, entries: list) -> str:
    """Epic Games Launcher'ın kendi, GERÇEK biçimiyle (base64 ile
    kodlanmış bir JSON listesi) katalog önbelleğini oluşturur - bu
    makinede `catcache.bin`'in canlı biçimi incelenerek doğrulandı."""
    catalog_dir = os.path.join(
        prefix, "drive_c", "ProgramData", "Epic", "EpicGamesLauncher",
        "Data", "Catalog",
    )
    os.makedirs(catalog_dir, exist_ok=True)
    path = os.path.join(catalog_dir, "catcache.bin")
    raw = json.dumps(entries).encode("utf-8")
    with open(path, "wb") as f:
        f.write(base64.b64encode(raw))
    return path


class LutrisEpicBackendTestsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "pga.db")
        self.patcher = mock.patch.object(
            lutris, "_db_path", return_value=self.db_path
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        lutris_epic._warned_missing_app_name.clear()
        self.addCleanup(lutris_epic._warned_missing_app_name.clear)

    def _list(self):
        return lutris_epic.LutrisEpicBackend().list_packages()


class BasicDetectionTests(LutrisEpicBackendTestsBase):
    def test_multiple_epic_games_in_one_prefix_become_separate_packages(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        os.makedirs(os.path.join(external, "MinutesTillDawn"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1170142844, "AppName": "app-amongus",
        })
        _write_manifest(prefix, "b.item", {
            "DisplayName": "20 Minutes Till Dawn", "InstallLocation": "W:\\MinutesTillDawn",
            "InstallSize": 133450712, "AppName": "app-minutes",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        packages = self._list()
        self.assertEqual(len(packages), 2)
        names = {pkg.name for pkg in packages}
        self.assertEqual(names, {"Among Us", "20 Minutes Till Dawn"})
        for pkg in packages:
            self.assertEqual(pkg.source, "lutris-epic")

    def test_a_non_wine_lutris_entry_contributes_no_epic_packages(self):
        native_dir = os.path.join(self.tmp.name, "native-game")
        os.makedirs(native_dir)
        _make_db(self.db_path, [(1, "Native Oyun", native_dir, 0, "native", "")])
        self.assertEqual(self._list(), [])

    def test_no_lutris_database_returns_empty_list(self):
        with mock.patch.object(lutris, "_db_path", return_value=None):
            self.assertEqual(lutris_epic.LutrisEpicBackend().list_packages(), [])


class PackageIdentityTests(LutrisEpicBackendTestsBase):
    def test_package_id_combines_lutris_row_id_and_app_name(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
        })
        _make_db(self.db_path, [(7, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        packages = self._list()
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].id, "7:app-amongus")

    def test_id_is_stable_across_repeated_scans(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        first = self._list()[0].id
        second = self._list()[0].id  # ikinci, bagimsiz bir tarama (yenileme simulasyonu)
        self.assertEqual(first, second)

    def test_same_app_name_in_two_different_prefixes_does_not_collide(self):
        prefix_a = _make_prefix(self.tmp.name, "prefix-a")
        prefix_b = _make_prefix(self.tmp.name, "prefix-b")
        external_a = os.path.join(self.tmp.name, "disk_a")
        external_b = os.path.join(self.tmp.name, "disk_b")
        os.makedirs(os.path.join(external_a, "Game"))
        os.makedirs(os.path.join(external_b, "Game"))
        _link_drive(prefix_a, "w", external_a)
        _link_drive(prefix_b, "w", external_b)
        # KASITLI olarak AYNI AppName - iki farkli, bagimsiz Wine onegi.
        _write_manifest(prefix_a, "a.item", {
            "DisplayName": "Some Game (A)", "InstallLocation": "W:\\Game",
            "InstallSize": 1, "AppName": "same-app-name",
        })
        _write_manifest(prefix_b, "b.item", {
            "DisplayName": "Some Game (B)", "InstallLocation": "W:\\Game",
            "InstallSize": 1, "AppName": "same-app-name",
        })
        _make_db(self.db_path, [
            (1, "Prefix A", prefix_a, 0, "prefix-a", ""),
            (2, "Prefix B", prefix_b, 0, "prefix-b", ""),
        ])

        packages = self._list()
        self.assertEqual(len(packages), 2)
        ids = {pkg.id for pkg in packages}
        self.assertEqual(ids, {"1:same-app-name", "2:same-app-name"})

    def test_missing_app_name_is_safely_skipped_not_guessed(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "NoAppName"))
        _link_drive(prefix, "w", external)
        manifest_path = _write_manifest(prefix, "a.item", {
            "DisplayName": "No AppName Game", "InstallLocation": "W:\\NoAppName",
            "InstallSize": 1,
            # AppName kasitli olarak YOK.
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        buf = io.StringIO()
        with redirect_stderr(buf):
            packages = self._list()
        self.assertEqual(packages, [])  # tahmini/çakışabilecek bir kimlik ASLA üretilmedi
        self.assertIn(manifest_path, buf.getvalue())

    def test_missing_app_name_warning_is_not_repeated_on_a_second_scan(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "NoAppName"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "No AppName Game", "InstallLocation": "W:\\NoAppName",
            "InstallSize": 1,
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        buf1 = io.StringIO()
        with redirect_stderr(buf1):
            self._list()
        buf2 = io.StringIO()
        with redirect_stderr(buf2):
            self._list()
        self.assertNotEqual(buf1.getvalue(), "")
        self.assertEqual(buf2.getvalue(), "")


class MultiplePrefixIsolationTests(LutrisEpicBackendTestsBase):
    def test_two_independent_prefixes_are_both_scanned_in_one_call(self):
        prefix_a = _make_prefix(self.tmp.name, "prefix-a")
        prefix_b = _make_prefix(self.tmp.name, "prefix-b")
        external_a = os.path.join(self.tmp.name, "disk_a")
        external_b = os.path.join(self.tmp.name, "disk_b")
        os.makedirs(os.path.join(external_a, "GameA"))
        os.makedirs(os.path.join(external_b, "GameB"))
        _link_drive(prefix_a, "w", external_a)
        _link_drive(prefix_b, "w", external_b)
        _write_manifest(prefix_a, "a.item", {
            "DisplayName": "Game A", "InstallLocation": "W:\\GameA",
            "InstallSize": 100, "AppName": "app-a",
        })
        _write_manifest(prefix_b, "b.item", {
            "DisplayName": "Game B", "InstallLocation": "W:\\GameB",
            "InstallSize": 200, "AppName": "app-b",
        })
        _make_db(self.db_path, [
            (1, "Prefix A", prefix_a, 0, "prefix-a", ""),
            (2, "Prefix B", prefix_b, 0, "prefix-b", ""),
        ])

        packages = self._list()
        self.assertEqual(len(packages), 2)
        by_name = {pkg.name: pkg for pkg in packages}
        self.assertEqual(by_name["Game A"].install_path, os.path.normpath(os.path.join(external_a, "GameA")))
        self.assertEqual(by_name["Game B"].install_path, os.path.normpath(os.path.join(external_b, "GameB")))

    def test_a_broken_manifest_in_one_prefix_does_not_affect_the_other(self):
        prefix_a = _make_prefix(self.tmp.name, "prefix-a")
        prefix_b = _make_prefix(self.tmp.name, "prefix-b")
        external_b = os.path.join(self.tmp.name, "disk_b")
        os.makedirs(os.path.join(external_b, "GameB"))
        _write_manifest(prefix_a, "broken.item", "{ gecersiz json ]")
        _link_drive(prefix_b, "w", external_b)
        _write_manifest(prefix_b, "b.item", {
            "DisplayName": "Game B", "InstallLocation": "W:\\GameB",
            "InstallSize": 1, "AppName": "app-b",
        })
        _make_db(self.db_path, [
            (1, "Prefix A", prefix_a, 0, "prefix-a", ""),
            (2, "Prefix B", prefix_b, 0, "prefix-b", ""),
        ])

        packages = self._list()  # cokmemeli
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].name, "Game B")


class MissingOrInaccessiblePathTests(LutrisEpicBackendTestsBase):
    def test_game_whose_folder_no_longer_exists_is_marked_missing(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(external)  # "AmongUs" KASITLI olarak olusturulmadi
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        packages = self._list()
        self.assertEqual(len(packages), 1)
        self.assertTrue(packages[0].install_path_missing)

    def test_inaccessible_prefix_returns_empty_list_without_raising(self):
        missing_prefix = os.path.join(self.tmp.name, "does", "not", "exist")
        _make_db(self.db_path, [(1, "Hayalet", missing_prefix, 0, "hayalet", "")])
        self.assertEqual(self._list(), [])  # cokmemeli


class SizeHonestyTests(LutrisEpicBackendTestsBase):
    """Faz 6H: `size`, GERÇEKTEN ÖLÇÜLÜR (lutris.py:_dir_size() ile,
    TEKRAR YAZILMADAN yeniden kullanılır) - ama Epic'in `InstallSize`
    (reported_size) değeriyle ASLA karıştırılmaz, iki alan BİLEREK
    FARKLI kalabilir (biri gerçek dosya sistemi, diğeri Epic'in
    bildirdiği, güncel olmayabilecek değer)."""

    def test_real_measured_size_is_used_not_the_reported_manifest_size(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "AmongUs")
        os.makedirs(game_dir)
        with open(os.path.join(game_dir, "data.bin"), "wb") as f:
            f.write(b"x" * 12345)  # GERCEK, bilinen bir boyut
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            # KASITLI olarak YANLIS/eski bir InstallSize - gercek olcum
            # buna GUVENMEMELI.
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1170142844, "AppName": "app-amongus",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        pkg = self._list()[0]
        self.assertEqual(pkg.size, 12345)  # GERCEK, OLCULMUS boyut
        self.assertEqual(pkg.reported_size, 1170142844)  # Epic'in bildirdigi, AYRI, degismeden
        self.assertNotEqual(pkg.size, pkg.reported_size)

    def test_missing_install_path_is_not_measured_size_stays_zero(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(external)  # "AmongUs" KASITLI olusturulmadi
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1170142844, "AppName": "app-amongus",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        pkg = self._list()[0]
        self.assertTrue(pkg.install_path_missing)
        self.assertEqual(pkg.size, 0)  # olcum hic denenmedi
        self.assertEqual(pkg.reported_size, 1170142844)  # yine de ayrica korunuyor

    def test_a_measurement_error_does_not_crash_the_scan(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        with mock.patch.object(
            lutris_epic, "_dir_size", side_effect=Exception("beklenmedik hata")
        ):
            packages = self._list()  # cokmemeli
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].size, 0)

    def test_size_measurement_does_not_interfere_with_removal(self):
        # Olcum SADECE OKUMA yapiyor (os.walk/os.lstat) - bir boyut
        # taramasi (list_packages) sonrasinda aynı oyunun normal şekilde
        # kaldırılabildiğini doğrular (Faz 6I: kaldırma artık
        # destekleniyor - bkz. tests/test_lutris_epic_removal.py).
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        pkg = self._list()[0]  # bu cagri zaten gercek boyutu olcer
        result = lutris_epic.LutrisEpicBackend().remove([pkg.id])
        self.assertTrue(result.ok)
        self.assertFalse(os.path.isdir(os.path.join(external, "AmongUs")))


class VersionTests(LutrisEpicBackendTestsBase):
    """Faz 6H: `Package.version`, manifestteki `AppVersionString`'den
    (yoksa yedek olarak `CompleteVersion`'dan) geliyor - tahmin
    edilmiyor, yoksa boş kalıyor."""

    def test_app_version_string_is_used(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
            "AppVersionString": "7793",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])
        self.assertEqual(self._list()[0].version, "7793")

    def test_second_game_gets_its_own_distinct_version(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "Minutes"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "20 Minutes Till Dawn", "InstallLocation": "W:\\Minutes",
            "InstallSize": 1, "AppName": "app-minutes",
            "AppVersionString": "1.0-win",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])
        self.assertEqual(self._list()[0].version, "1.0-win")

    def test_falls_back_to_complete_version_if_app_version_string_missing(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
            "CompleteVersion": "yedek-surum",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])
        self.assertEqual(self._list()[0].version, "yedek-surum")

    def test_no_version_field_at_all_leaves_version_blank_not_guessed(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])
        self.assertEqual(self._list()[0].version, "")


class PublisherFromCatalogCacheTests(LutrisEpicBackendTestsBase):
    """Faz 6D: `publisher`, Epic Games Launcher'ın KENDİ, zaten diskte
    duran katalog önbelleğinden (catcache.bin) doğrulanıyor - asla
    "Epic Games Store" (bir dağıtım platformu, oyunun yayıncısı
    DEĞİL) gibi genel bir değere düşürülmüyor, doğrulanamazsa boş
    kalıyor. Hiçbir ağ isteği yapılmıyor - dosya tamamen yerel/tempfile."""

    def _write_amongus_like(self, prefix, external, *, catalog_item_id="cat-amongus"):
        game_dir = os.path.join(external, "AmongUs")
        os.makedirs(game_dir, exist_ok=True)
        _link_drive(prefix, "w", external)
        payload = {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1170142844, "AppName": "app-amongus",
        }
        if catalog_item_id is not None:
            payload["CatalogItemId"] = catalog_item_id
        _write_manifest(prefix, "a.item", payload)

    def test_real_developer_is_used_as_publisher(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        self._write_amongus_like(prefix, external, catalog_item_id="cat-amongus")
        _write_catalog_cache(prefix, [
            {"id": "cat-amongus", "title": "Among Us", "developer": "Innersloth"},
        ])
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        pkg = self._list()[0]
        self.assertEqual(pkg.publisher, "Innersloth")

    def test_epic_games_store_is_never_used_as_a_publisher_value(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        self._write_amongus_like(prefix, external, catalog_item_id="cat-amongus")
        _write_catalog_cache(prefix, [
            {"id": "cat-amongus", "title": "Among Us", "developer": "Innersloth"},
        ])
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        pkg = self._list()[0]
        self.assertNotIn("Epic Games Store", pkg.publisher)
        self.assertNotEqual(pkg.publisher, "Lutris")

    def test_missing_catalog_cache_leaves_publisher_blank_not_guessed(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        self._write_amongus_like(prefix, external)
        # catcache.bin KASITLI olarak hic yazilmadi.
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        pkg = self._list()[0]
        self.assertEqual(pkg.publisher, "")

    def test_corrupt_catalog_cache_does_not_crash_and_leaves_publisher_blank(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        self._write_amongus_like(prefix, external, catalog_item_id="cat-amongus")
        catalog_dir = os.path.join(
            prefix, "drive_c", "ProgramData", "Epic", "EpicGamesLauncher",
            "Data", "Catalog",
        )
        os.makedirs(catalog_dir, exist_ok=True)
        with open(os.path.join(catalog_dir, "catcache.bin"), "wb") as f:
            f.write(b"bu ne gecerli base64 ne de JSON - cop veri")
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        packages = self._list()  # cokmemeli
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].publisher, "")

    def test_catalog_entry_missing_developer_field_leaves_publisher_blank(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        self._write_amongus_like(prefix, external, catalog_item_id="cat-amongus")
        _write_catalog_cache(prefix, [
            {"id": "cat-amongus", "title": "Among Us"},  # "developer" YOK
        ])
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        pkg = self._list()[0]
        self.assertEqual(pkg.publisher, "")

    def test_no_catalog_item_id_in_manifest_leaves_publisher_blank(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        self._write_amongus_like(prefix, external, catalog_item_id=None)
        _write_catalog_cache(prefix, [
            {"id": "cat-amongus", "title": "Among Us", "developer": "Innersloth"},
        ])
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        pkg = self._list()[0]
        self.assertEqual(pkg.publisher, "")

    def test_two_games_each_get_their_own_publisher_not_each_others(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        os.makedirs(os.path.join(external, "MinutesTillDawn"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
            "CatalogItemId": "cat-amongus",
        })
        _write_manifest(prefix, "b.item", {
            "DisplayName": "20 Minutes Till Dawn", "InstallLocation": "W:\\MinutesTillDawn",
            "InstallSize": 1, "AppName": "app-minutes",
            "CatalogItemId": "cat-minutes",
        })
        _write_catalog_cache(prefix, [
            {"id": "cat-amongus", "title": "Among Us", "developer": "Innersloth"},
            {"id": "cat-minutes", "title": "20 Minutes Till Dawn", "developer": "flanne"},
        ])
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        by_name = {pkg.name: pkg for pkg in self._list()}
        self.assertEqual(by_name["Among Us"].publisher, "Innersloth")
        self.assertEqual(by_name["20 Minutes Till Dawn"].publisher, "flanne")
        # Capraz kopyalama YOK - birinin yayincisi digerine gecmedi.
        self.assertNotEqual(
            by_name["Among Us"].publisher, by_name["20 Minutes Till Dawn"].publisher
        )


class IconFallbackTests(LutrisEpicBackendTestsBase):
    """Faz 6D/6H: bu sınıftaki testler `LaunchExecutable` HİÇ
    belirtilmeyen senaryoları kapsıyor - bu durumda 1. katman (EXE
    ikonu) kendi içinde `if not launch_executable: return ""` ile
    HEMEN atlanır (icoutils kurulu olsun ya da olmasın, test makinesine
    bağımlı değil); 2. katman (Heroic kataloğu) da bu testlerdeki
    hayali AppName'lerle hiç eşleşmediği için boş kalır - sonuç olarak
    `icon_path` boş kalıp mevcut, güvenli genel simge davranışına
    düşülüyor. EXE ikonu çıkarımının KENDİSİ ayrı bir test dosyasında
    (test_lutris_epic_exe_icons.py) mock'lanarak test ediliyor."""

    def test_icon_path_is_left_empty_not_guessed(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        pkg = self._list()[0]
        self.assertEqual(pkg.icon_path, "")

    def test_no_crash_when_no_icon_source_is_available(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])
        self._list()  # cokmemeli


class BackendRegistrationTests(unittest.TestCase):
    def test_backend_is_registered_in_game_backends(self):
        from bulkuninstaller.games import GAME_BACKENDS
        self.assertIn(lutris_epic.LutrisEpicBackend, GAME_BACKENDS)

    def test_backend_declares_removal_supported(self):
        # Faz 6I: tespit mekanizması birkaç fazda sağlamlaştırıldıktan
        # sonra kaldırma bilinçli olarak etkinleştirildi (bkz.
        # lutris_epic.py'nin modül docstring'i ve
        # tests/test_lutris_epic_removal.py).
        self.assertTrue(lutris_epic.LutrisEpicBackend.supports_removal)

    def test_backend_does_not_require_root(self):
        self.assertFalse(lutris_epic.LutrisEpicBackend.needs_root)


if __name__ == "__main__":
    unittest.main()
