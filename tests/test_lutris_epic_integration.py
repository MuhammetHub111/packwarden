"""games/lutris.py - Faz 2: Wine öneği olan bir Lutris kaydı için Epic
Games Launcher manifestlerinin taranıp Package.extra_locations'a
eklenmesi, ve pga.db'de kayıtlı dizinin diskte artık bulunmaması
durumunda install_path_missing işaretlenmesi.

Gerçek Lutris/Heroic kurulumuna hiç dokunulmaz - geçici, kendi
oluşturduğumuz bir SQLite dosyası `lutris._db_path()` yerine geçiriliyor
(mock.patch), Wine önekleri/dosdevices bağları/manifest dosyaları
tamamen tempfile altında.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_lutris_epic_integration -v
"""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import lutris  # noqa: E402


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


def _make_prefix(root: str, name: str = "epic-games-store") -> str:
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


class LutrisEpicIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "pga.db")
        self.patcher = mock.patch(
            "bulkuninstaller.games.lutris._db_path", return_value=self.db_path
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def _list(self):
        return lutris.LutrisGameBackend().list_packages()

    def test_a_single_epic_game_is_added_as_an_extra_location(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "123", "AmongUs")
        os.makedirs(game_dir)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\D\\123\\AmongUs",
            "InstallSize": 1170142844, "AppName": "app-amongus",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        packages = self._list()
        self.assertEqual(len(packages), 1)
        pkg = packages[0]
        self.assertFalse(pkg.install_path_missing)
        self.assertEqual(len(pkg.extra_locations), 1)
        extra = pkg.extra_locations[0]
        self.assertEqual(extra["name"], "Among Us")
        self.assertEqual(extra["path"], os.path.normpath(game_dir))
        self.assertEqual(extra["reported_size"], 1170142844)
        self.assertEqual(extra["source"], "epic-manifest")
        # install_path/size KENDİ Wine öneği bilgisidir - Epic oyunuyla
        # ASLA ezilmemeli.
        self.assertEqual(pkg.install_path, prefix)

    def test_multiple_epic_games_under_the_same_prefix_are_all_listed(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "GameA"))
        os.makedirs(os.path.join(external, "GameB"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Game A", "InstallLocation": "W:\\GameA",
            "InstallSize": 100, "AppName": "app-a",
        })
        _write_manifest(prefix, "b.item", {
            "DisplayName": "Game B", "InstallLocation": "W:\\GameB",
            "InstallSize": 200, "AppName": "app-b",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        packages = self._list()
        self.assertEqual(len(packages), 1)
        names = {e["name"] for e in packages[0].extra_locations}
        self.assertEqual(names, {"Game A", "Game B"})

    def test_no_epic_games_found_leaves_extra_locations_empty(self):
        prefix = _make_prefix(self.tmp.name)  # dosdevices/drive_c var ama manifest yok
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        packages = self._list()
        self.assertEqual(packages[0].extra_locations, [])
        self.assertFalse(packages[0].install_path_missing)

    def test_a_broken_manifest_does_not_crash_and_the_valid_one_still_appears(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "GameA"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "broken.item", "{ bu gecerli json degil ]")
        _write_manifest(prefix, "ok.item", {
            "DisplayName": "Game A", "InstallLocation": "W:\\GameA",
            "InstallSize": 100, "AppName": "app-a",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        packages = self._list()
        self.assertEqual(len(packages), 1)
        self.assertEqual(len(packages[0].extra_locations), 1)
        self.assertEqual(packages[0].extra_locations[0]["name"], "Game A")

    def test_a_plain_non_wine_game_directory_has_no_extra_locations(self):
        # Yerel (native Linux) bir Lutris oyunu - dosdevices/drive_c YOK.
        plain_dir = os.path.join(self.tmp.name, "native-game")
        os.makedirs(plain_dir)
        _make_db(self.db_path, [(1, "Native Oyun", plain_dir, 0, "native-oyun", "")])

        packages = self._list()
        self.assertEqual(packages[0].extra_locations, [])
        self.assertFalse(packages[0].install_path_missing)

    def test_missing_recorded_directory_sets_install_path_missing(self):
        missing_dir = os.path.join(self.tmp.name, "does", "not", "exist")
        _make_db(self.db_path, [(1, "Taşınmış Oyun", missing_dir, 0, "tasinmis", "")])

        packages = self._list()
        self.assertEqual(len(packages), 1)
        pkg = packages[0]
        self.assertTrue(pkg.install_path_missing)
        self.assertEqual(pkg.size, 0)
        self.assertEqual(pkg.extra_locations, [])
        self.assertEqual(pkg.install_path, missing_dir)  # kayıt yine gösteriliyor

    def test_empty_directory_value_is_not_treated_as_missing(self):
        # pga.db'de HİÇ bir dizin kaydedilmemişse (manuel eklenmiş bir
        # kısayol gibi), bu "taşınmış/silinmiş" değildir - hiç veri yok.
        _make_db(self.db_path, [(1, "Dizini Olmayan", "", 0, "dizinsiz", "")])

        packages = self._list()
        self.assertFalse(packages[0].install_path_missing)
        self.assertEqual(packages[0].extra_locations, [])


class MultipleIndependentWinePrefixesTests(unittest.TestCase):
    """Faz 5: AYNI list_packages() çağrısında, İKİ farklı Lutris kaydı
    (iki tamamen bağımsız Wine öneği) - her ikisi de KASITLI olarak
    aynı sürücü harfini ("w:") kullanıyor ama FARKLI harici hedeflere
    bağlanıyor. Bu, bir öneğin dosdevices eşlemesinin diğerine
    "sızmadığını" ve oyunların yanlış Lutris kaydına bağlanmadığını
    doğrudan kanıtlıyor - paylaşılan/önbelleklenmiş global durum yok,
    her satır _epic_extra_locations(directory) ile kendi 'directory'si
    üzerinden tamamen bağımsız işleniyor.

    (Kendi setUp/_list'i var - LutrisEpicIntegrationTests'ten KASITLI
    olarak türetilmiyor, aksi halde unittest o sınıfın TÜM testlerini
    bu alt sınıf altında da tekrar çalıştırırdı.)"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "pga.db")
        self.patcher = mock.patch(
            "bulkuninstaller.games.lutris._db_path", return_value=self.db_path
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def _list(self):
        return lutris.LutrisGameBackend().list_packages()

    def test_two_wine_prefixes_each_resolve_only_their_own_manifests(self):
        prefix_a = _make_prefix(self.tmp.name, "lutris-prefix-a")
        prefix_b = _make_prefix(self.tmp.name, "lutris-prefix-b")

        external_a = os.path.join(self.tmp.name, "external_disk_a")
        external_b = os.path.join(self.tmp.name, "external_disk_b")
        game_a_dir = os.path.join(external_a, "GameA")
        game_b_dir = os.path.join(external_b, "GameB")
        os.makedirs(game_a_dir)
        os.makedirs(game_b_dir)

        # Her İKİ önek de AYNI harfi ("w:") kullanıyor - KASITLI, "sürücü
        # harfi bir önekten digerine tasinir mi" riskini dogrudan test
        # etmek icin.
        _link_drive(prefix_a, "w", external_a)
        _link_drive(prefix_b, "w", external_b)

        _write_manifest(prefix_a, "a.item", {
            "DisplayName": "Game A", "InstallLocation": "W:\\GameA",
            "InstallSize": 111, "AppName": "app-a",
        })
        _write_manifest(prefix_b, "b.item", {
            "DisplayName": "Game B", "InstallLocation": "W:\\GameB",
            "InstallSize": 222, "AppName": "app-b",
        })

        _make_db(self.db_path, [
            (1, "Lutris Prefix A", prefix_a, 0, "prefix-a", ""),
            (2, "Lutris Prefix B", prefix_b, 0, "prefix-b", ""),
        ])

        packages = self._list()
        self.assertEqual(len(packages), 2)
        by_id = {pkg.id: pkg for pkg in packages}

        # Her kayit SADECE kendi onegindeki manifesti gormeli.
        self.assertEqual(len(by_id["1"].extra_locations), 1)
        self.assertEqual(len(by_id["2"].extra_locations), 1)
        self.assertEqual(by_id["1"].extra_locations[0]["name"], "Game A")
        self.assertEqual(by_id["2"].extra_locations[0]["name"], "Game B")

        # "w:" harfi HER onek icin KENDI hedefine cozulmeli - digerine
        # sizmamali (ayni harf, farkli hedefler).
        self.assertEqual(
            by_id["1"].extra_locations[0]["path"], os.path.normpath(game_a_dir)
        )
        self.assertEqual(
            by_id["2"].extra_locations[0]["path"], os.path.normpath(game_b_dir)
        )
        # Capraz sizinti YOK: A'nin sonucunda B'nin yolu/adi hic gecmiyor.
        self.assertNotIn(game_b_dir, by_id["1"].extra_locations[0]["path"])
        self.assertNotIn(game_a_dir, by_id["2"].extra_locations[0]["path"])
        self.assertNotEqual(
            by_id["1"].extra_locations[0]["name"], by_id["2"].extra_locations[0]["name"]
        )

    def test_a_broken_manifest_in_one_prefix_does_not_affect_the_other_prefix(self):
        prefix_a = _make_prefix(self.tmp.name, "lutris-prefix-a")
        prefix_b = _make_prefix(self.tmp.name, "lutris-prefix-b")
        external_b = os.path.join(self.tmp.name, "external_disk_b")
        game_b_dir = os.path.join(external_b, "GameB")
        os.makedirs(game_b_dir)

        _write_manifest(prefix_a, "broken.item", "{ bu gecerli json degil ]")
        _link_drive(prefix_b, "w", external_b)
        _write_manifest(prefix_b, "b.item", {
            "DisplayName": "Game B", "InstallLocation": "W:\\GameB",
            "InstallSize": 1, "AppName": "app-b",
        })

        _make_db(self.db_path, [
            (1, "Lutris Prefix A", prefix_a, 0, "prefix-a", ""),
            (2, "Lutris Prefix B", prefix_b, 0, "prefix-b", ""),
        ])

        packages = self._list()
        self.assertEqual(len(packages), 2)
        by_id = {pkg.id: pkg for pkg in packages}
        self.assertEqual(by_id["1"].extra_locations, [])
        self.assertEqual(len(by_id["2"].extra_locations), 1)
        self.assertEqual(by_id["2"].extra_locations[0]["name"], "Game B")


if __name__ == "__main__":
    unittest.main()
