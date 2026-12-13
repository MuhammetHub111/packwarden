"""games/lutris_epic.py:launch_argv() - Lutris Epic oyunlarının artık
başlatılabilir olması.

Kök neden (düzeltmeden önce): window.py:_launch_argv()'ta `lutris-epic`
kaynağı için HİÇ özel bir dal yoktu - jenerik `.desktop` tabanlı geri
dönüşe düşüyordu. Ama Lutris, bu oyunlar için (paylaşımlı bir Wine
öneğinin İÇİNDEN tespit edildikleri, kendi kütüphanesinde AYRI bir
kayıt olmadıkları için) HİÇBİR ZAMAN kendi `.desktop` kısayolunu
oluşturmaz - jenerik arama bu yüzden her zaman "bulunamadı" (None) ile
sonuçlanıp oyun hiç açılmıyordu.

Çözüm: backends/wine.py:launch_argv() ile BİREBİR AYNI, basit
`WINEPREFIX=<önek> wine <exe>` deseni (TEKRAR YAZILMADI) - exe,
manifestin KENDİ `LaunchExecutable`'ı ve `is_within()` güvenlik
kontrolüyle belirleniyor (kaldırmadaki AYNI ilke).

Gerçek Lutris kurulumuna/kullanıcı dosyalarına hiç dokunulmaz - geçici,
kendi oluşturduğumuz pga.db ve Wine öneği/manifest/exe dosyaları
TAMAMEN tempfile altında.

Çalıştırma:
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_lutris_epic_launch -v
"""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import lutris_epic  # noqa: E402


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


def _write_manifest(prefix: str, filename: str, payload: dict) -> str:
    manifests_dir = os.path.join(
        prefix, "drive_c", "ProgramData", "Epic", "EpicGamesLauncher", "Data", "Manifests"
    )
    os.makedirs(manifests_dir, exist_ok=True)
    path = os.path.join(manifests_dir, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    return path


def _link_drive(prefix: str, letter: str, target: str) -> None:
    os.symlink(target, os.path.join(prefix, "dosdevices", f"{letter}:"))


class LutrisEpicLaunchTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "pga.db")
        self.patcher = mock.patch(
            "bulkuninstaller.games.lutris._db_path", return_value=self.db_path
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)


class SuccessfulLaunchResolutionTests(LutrisEpicLaunchTestBase):
    def test_real_game_resolves_to_wineprefix_and_exe(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "123", "AmongUs")
        os.makedirs(game_dir)
        exe_path = os.path.join(game_dir, "Among Us.exe")
        with open(exe_path, "w") as f:
            f.write("sahte exe")
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\D\\123\\AmongUs",
            "AppName": "app-amongus", "LaunchExecutable": "Among Us.exe",
        })

        argv = lutris_epic.launch_argv("1:app-amongus")

        self.assertEqual(argv, ["env", f"WINEPREFIX={prefix}", "wine", exe_path])

    def test_two_games_in_the_same_prefix_each_resolve_to_their_own_exe(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        dir1 = os.path.join(external, "D", "Game1")
        dir2 = os.path.join(external, "D", "Game2")
        os.makedirs(dir1)
        os.makedirs(dir2)
        open(os.path.join(dir1, "G1.exe"), "w").close()
        open(os.path.join(dir2, "G2.exe"), "w").close()
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "g1.item", {
            "DisplayName": "Game1", "InstallLocation": "W:\\D\\Game1",
            "AppName": "g1", "LaunchExecutable": "G1.exe",
        })
        _write_manifest(prefix, "g2.item", {
            "DisplayName": "Game2", "InstallLocation": "W:\\D\\Game2",
            "AppName": "g2", "LaunchExecutable": "G2.exe",
        })

        argv1 = lutris_epic.launch_argv("1:g1")
        argv2 = lutris_epic.launch_argv("1:g2")

        self.assertEqual(argv1[-1], os.path.join(dir1, "G1.exe"))
        self.assertEqual(argv2[-1], os.path.join(dir2, "G2.exe"))
        self.assertNotEqual(argv1, argv2)


class CannotResolveReturnsNoneTests(LutrisEpicLaunchTestBase):
    def test_missing_launch_executable_field_returns_none_not_a_guess(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "Game")
        os.makedirs(game_dir)
        open(os.path.join(game_dir, "SomeOther.exe"), "w").close()  # "ilk .exe" tahmin edilmemeli
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "g.item", {
            "DisplayName": "Game", "InstallLocation": "W:\\D\\Game", "AppName": "g",
        })  # LaunchExecutable YOK

        self.assertIsNone(lutris_epic.launch_argv("1:g"))

    def test_missing_install_directory_returns_none(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(external)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "g.item", {
            "DisplayName": "Game", "InstallLocation": "W:\\D\\Game",
            "AppName": "g", "LaunchExecutable": "Game.exe",
        })  # klasor hic yok

        self.assertIsNone(lutris_epic.launch_argv("1:g"))

    def test_exe_file_missing_even_though_directory_exists_returns_none(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "Game")
        os.makedirs(game_dir)  # .exe YOK, dizin bos
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "g.item", {
            "DisplayName": "Game", "InstallLocation": "W:\\D\\Game",
            "AppName": "g", "LaunchExecutable": "Game.exe",
        })

        self.assertIsNone(lutris_epic.launch_argv("1:g"))

    def test_unknown_lutris_row_id_returns_none(self):
        _make_db(self.db_path, [])
        self.assertIsNone(lutris_epic.launch_argv("999:app-ghost"))

    def test_unknown_app_name_within_a_real_prefix_returns_none(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        self.assertIsNone(lutris_epic.launch_argv("1:does-not-exist"))

    def test_malformed_package_id_without_colon_returns_none(self):
        self.assertIsNone(lutris_epic.launch_argv("no-colon-here"))

    def test_path_traversal_launch_executable_is_rejected(self):
        """Manifestteki `LaunchExecutable` güvenilmeyen bir kaynaktan
        geliyor - host_path'in dışına çıkmaya çalışırsa (ör. "..\\..\\
        bin\\something") ÇALIŞTIRILMAK ÜZERE asla kabul edilmemeli."""
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "Game")
        os.makedirs(game_dir)
        outside_marker = os.path.join(external, "D", "evil.exe")
        open(outside_marker, "w").close()
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "g.item", {
            "DisplayName": "Game", "InstallLocation": "W:\\D\\Game",
            "AppName": "g", "LaunchExecutable": "..\\evil.exe",
        })

        self.assertIsNone(lutris_epic.launch_argv("1:g"))


if __name__ == "__main__":
    unittest.main()
