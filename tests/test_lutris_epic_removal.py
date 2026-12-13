"""games/lutris_epic.py:LutrisEpicBackend.remove() - Faz 6I: artık
etkinleştirilmiş GÜVENLİ kaldırma mekaniği.

Bu dosya `tests/test_lutris_epic_removal_safety.py`'den FARKLI bir
şeyi test ediyor: o dosya arayüz/yönlendirme katmanını (artık
removable olduğunu, "lutris" backend'inin hiçbir Epic id'si
görmediğini) doğruluyor; BU dosya backend'in KENDİ kaldırma
MEKANİĞİNİ - hangi yolun güvenli/güvensiz sayıldığını, manifest
temizliğini, paylaşımlı Wine öneğinin korunduğunu, kısmi başarısızlık
raporlamasını.

Gerçek Lutris/Heroic kurulumuna hiç dokunulmaz - geçici, kendi
oluşturduğumuz bir SQLite dosyası `lutris._db_path()` yerine geçiriliyor,
Wine önekleri/dosdevices bağları/manifest dosyaları/oyun klasörleri
TAMAMEN tempfile altında, gerçek dosyalarla (mock değil) çalışılıyor.

Çalıştırma:
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_lutris_epic_removal -v
"""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import lutris, lutris_epic  # noqa: E402
from bulkuninstaller.games.lutris_epic import LutrisEpicBackend  # noqa: E402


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


class LutrisEpicRemovalTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "pga.db")
        self.patcher = mock.patch(
            "bulkuninstaller.games.lutris._db_path", return_value=self.db_path
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def _game_db_snapshot(self):
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute("SELECT id, directory, installed FROM games").fetchall()
        conn.close()
        return rows


class SafeRemovalSucceedsTests(LutrisEpicRemovalTestBase):
    def test_a_verified_safe_install_directory_is_actually_removed(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "123", "AmongUs")
        os.makedirs(game_dir)
        with open(os.path.join(game_dir, "Among Us.exe"), "w") as f:
            f.write("sahte exe")
        _link_drive(prefix, "w", external)
        manifest_path = _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\D\\123\\AmongUs",
            "AppName": "app-amongus", "InstallSize": 123,
        })

        result = LutrisEpicBackend().remove(["1:app-amongus"])

        self.assertTrue(result.ok)
        self.assertFalse(os.path.isdir(game_dir), "oyun klasoru silinmeliydi")
        self.assertFalse(os.path.isfile(manifest_path), "manifest de silinmeliydi")
        # Wine oneginin KENDISI dokunulmadan kalmali.
        self.assertTrue(os.path.isdir(prefix))
        self.assertTrue(os.path.isdir(os.path.join(prefix, "drive_c")))

    def test_missing_install_directory_still_cleans_up_the_stale_manifest(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(external)
        _link_drive(prefix, "w", external)
        # Oyun klasoru HIC yok - oyun manuel/baska bir yolla silinmis.
        manifest_path = _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\D\\123\\AmongUs",
            "AppName": "app-amongus",
        })

        result = LutrisEpicBackend().remove(["1:app-amongus"])

        self.assertTrue(result.ok)
        self.assertFalse(os.path.isfile(manifest_path))

    def test_lutris_database_is_never_written_during_removal(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "123", "AmongUs")
        os.makedirs(game_dir)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\D\\123\\AmongUs",
            "AppName": "app-amongus",
        })
        before = self._game_db_snapshot()

        LutrisEpicBackend().remove(["1:app-amongus"])

        after = self._game_db_snapshot()
        self.assertEqual(before, after)  # pga.db HIC degismedi (installed=1 kaldi)

    def test_removed_game_no_longer_appears_on_a_subsequent_scan(self):
        """Lutris'in kendisinden kaldirmayla tutarlilik: Epic'in kendi
        launcher'i da ayni sekilde "artik kurulu degil" gorecek."""
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "123", "AmongUs")
        os.makedirs(game_dir)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\D\\123\\AmongUs",
            "AppName": "app-amongus",
        })

        LutrisEpicBackend().remove(["1:app-amongus"])
        packages = LutrisEpicBackend().list_packages()
        self.assertEqual([p for p in packages if p.id == "1:app-amongus"], [])


class SharedPrefixAndMultiGameSafetyTests(LutrisEpicRemovalTestBase):
    def test_removing_one_game_leaves_a_sibling_games_files_untouched(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        among_us_dir = os.path.join(external, "D", "123", "AmongUs")
        minutes_dir = os.path.join(external, "D", "123", "MinutesTillDawn")
        os.makedirs(among_us_dir)
        os.makedirs(minutes_dir)
        marker = os.path.join(minutes_dir, "savegame.dat")
        with open(marker, "w") as f:
            f.write("onemli oyun verisi")
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\D\\123\\AmongUs",
            "AppName": "app-amongus",
        })
        _write_manifest(prefix, "b.item", {
            "DisplayName": "20 Minutes Till Dawn",
            "InstallLocation": "W:\\D\\123\\MinutesTillDawn",
            "AppName": "app-minutes",
        })

        result = LutrisEpicBackend().remove(["1:app-amongus"])

        self.assertTrue(result.ok)
        self.assertFalse(os.path.isdir(among_us_dir))
        # Diger oyun TAMAMEN etkilenmemis olmali.
        self.assertTrue(os.path.isdir(minutes_dir))
        self.assertTrue(os.path.isfile(marker))
        with open(marker) as f:
            self.assertEqual(f.read(), "onemli oyun verisi")
        remaining = LutrisEpicBackend().list_packages()
        self.assertEqual([p.id for p in remaining], ["1:app-minutes"])

    def test_the_shared_wine_prefix_itself_is_never_deleted(self):
        """Bozuk bir manifestin InstallLocation'i prefix'in KENDISINI
        (drive_c) gosterse bile, rmtree bu kritik kokte CAGRILMAMALI."""
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        _write_manifest(prefix, "evil.item", {
            "DisplayName": "Evil", "InstallLocation": "C:\\",
            "AppName": "app-evil",
        })

        result = LutrisEpicBackend().remove(["1:app-evil"])

        self.assertFalse(result.ok)
        self.assertTrue(os.path.isdir(prefix))
        self.assertTrue(os.path.isdir(os.path.join(prefix, "drive_c")))

    def test_a_drive_letter_root_itself_is_never_deleted(self):
        """"W:\\" gibi bir KOK bildiren bozuk bir manifest, o surucunun
        isaret ettigi TUM diski/klasoru silmeye calismamali."""
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(external)
        marker = os.path.join(external, "unrelated_other_data.txt")
        with open(marker, "w") as f:
            f.write("bu diskte baska seyler de var")
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "evil.item", {
            "DisplayName": "Evil", "InstallLocation": "W:\\",
            "AppName": "app-evil",
        })

        result = LutrisEpicBackend().remove(["1:app-evil"])

        self.assertFalse(result.ok)
        self.assertTrue(os.path.isdir(external))
        self.assertTrue(os.path.isfile(marker))


class UnsafeOrMissingTargetsAreRejectedTests(LutrisEpicRemovalTestBase):
    def test_install_location_resolving_into_home_directory_is_rejected(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        fake_home = os.path.join(self.tmp.name, "home", "user")
        os.makedirs(fake_home)
        _link_drive(prefix, "w", fake_home)
        _write_manifest(prefix, "evil.item", {
            "DisplayName": "Evil", "InstallLocation": "W:\\",
            "AppName": "app-evil",
        })
        with mock.patch("os.path.expanduser", side_effect=lambda p: p.replace("~", fake_home)):
            result = LutrisEpicBackend().remove(["1:app-evil"])
        self.assertFalse(result.ok)
        self.assertTrue(os.path.isdir(fake_home))

    def test_unknown_lutris_row_id_fails_cleanly(self):
        _make_db(self.db_path, [])
        result = LutrisEpicBackend().remove(["999:app-ghost"])
        self.assertFalse(result.ok)
        self.assertEqual(result.failed_ids, ["999:app-ghost"])

    def test_unknown_app_name_within_a_real_prefix_fails_cleanly(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        result = LutrisEpicBackend().remove(["1:app-does-not-exist"])
        self.assertFalse(result.ok)
        self.assertEqual(result.failed_ids, ["1:app-does-not-exist"])

    def test_malformed_package_id_without_a_colon_fails_cleanly(self):
        result = LutrisEpicBackend().remove(["no-colon-here"])
        self.assertFalse(result.ok)
        self.assertEqual(result.failed_ids, ["no-colon-here"])

    def test_rmtree_raising_oserror_is_reported_as_failure_not_silent_success(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "123", "AmongUs")
        os.makedirs(game_dir)
        _link_drive(prefix, "w", external)
        manifest_path = _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\D\\123\\AmongUs",
            "AppName": "app-amongus",
        })
        with mock.patch.object(
            lutris_epic.shutil, "rmtree", side_effect=OSError(13, "Permission denied")
        ):
            result = LutrisEpicBackend().remove(["1:app-amongus"])
        self.assertFalse(result.ok)
        self.assertEqual(result.failed_ids, ["1:app-amongus"])
        # Basarisiz silme sonrasi manifest KORUNMALI (tutarsiz durum olmasin).
        self.assertTrue(os.path.isfile(manifest_path))


class PartialFailureAcrossMultipleIdsTests(LutrisEpicRemovalTestBase):
    def test_one_unsafe_id_does_not_prevent_the_other_safe_ones_from_succeeding(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        good_dir = os.path.join(external, "D", "GoodGame")
        os.makedirs(good_dir)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "good.item", {
            "DisplayName": "Good Game", "InstallLocation": "W:\\D\\GoodGame",
            "AppName": "app-good",
        })
        _write_manifest(prefix, "evil.item", {
            "DisplayName": "Evil", "InstallLocation": "C:\\",
            "AppName": "app-evil",
        })

        result = LutrisEpicBackend().remove(["1:app-good", "1:app-evil"])

        self.assertFalse(result.ok)  # genel sonuc basarisiz (biri basarisiz oldu icin)
        self.assertEqual(result.failed_ids, ["1:app-evil"])
        self.assertFalse(os.path.isdir(good_dir))  # ama GERCEKTEN guvenli olan silindi
        self.assertTrue(os.path.isdir(prefix))

    def test_both_succeeding_reports_overall_success(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        dir1 = os.path.join(external, "D", "Game1")
        dir2 = os.path.join(external, "D", "Game2")
        os.makedirs(dir1)
        os.makedirs(dir2)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "g1.item", {
            "DisplayName": "Game1", "InstallLocation": "W:\\D\\Game1", "AppName": "g1",
        })
        _write_manifest(prefix, "g2.item", {
            "DisplayName": "Game2", "InstallLocation": "W:\\D\\Game2", "AppName": "g2",
        })

        result = LutrisEpicBackend().remove(["1:g1", "1:g2"])

        self.assertTrue(result.ok)
        self.assertEqual(result.failed_ids, [])
        self.assertFalse(os.path.isdir(dir1))
        self.assertFalse(os.path.isdir(dir2))


class ManifestCleanupFailureIsNonFatalTests(LutrisEpicRemovalTestBase):
    def test_manifest_deletion_failure_does_not_undo_the_already_successful_file_removal(self):
        prefix = _make_prefix(self.tmp.name)
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "egs", None)])
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "Game")
        os.makedirs(game_dir)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "g.item", {
            "DisplayName": "Game", "InstallLocation": "W:\\D\\Game", "AppName": "g",
        })
        with mock.patch.object(lutris_epic.os, "remove", side_effect=OSError("izin yok")):
            result = LutrisEpicBackend().remove(["1:g"])
        # Riskli islem (dosya silme) basariyla tamamlandi - ikincil bir
        # temizlik adiminin basarisiz olmasi GENEL sonucu bozmamali.
        self.assertTrue(result.ok)
        self.assertFalse(os.path.isdir(game_dir))


if __name__ == "__main__":
    unittest.main()
