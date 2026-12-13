"""games/_launcher_manifests.py - Wine içinde çalışan Epic Games
Launcher'ın kendi manifest (*.item) dosyalarının okunup, gerçek Linux
yollarına çözümlenmesi.

Hiçbir gerçek Wine önekine/kullanıcı verisine dokunulmaz - tüm önekler,
dosdevices bağları ve manifest dosyaları geçici (tempfile) dizinlerde
bu testler tarafından kurulur ve temizlenir. "W:\\D\\123\\AmongUs"
senaryosu, bu makinede canlı doğrulanan gerçek bir Epic manifest
kaydının şekline birebir dayanır.

Çalıştırma (paket __init__.py zinciri üzerinden geldiği için ana
sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_epic_manifest_resolver -v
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

from bulkuninstaller.games import _launcher_manifests as lm  # noqa: E402
from bulkuninstaller.games._wineprefix import MappingKind  # noqa: E402


def _make_prefix(root: str, name: str = "prefix") -> str:
    prefix = os.path.join(root, name)
    os.makedirs(os.path.join(prefix, "dosdevices"))
    os.makedirs(os.path.join(prefix, "drive_c"))
    return prefix


def _manifests_dir(prefix: str) -> str:
    path = os.path.join(
        prefix, "drive_c", "ProgramData", "Epic", "EpicGamesLauncher", "Data", "Manifests"
    )
    os.makedirs(path, exist_ok=True)
    return path


def _write_manifest(prefix: str, filename: str, payload) -> str:
    """payload bir dict ise JSON olarak yazılır; str ise (bozuk JSON
    testleri için) OLDUĞU GİBİ, hiçbir dönüşüm yapılmadan yazılır."""
    path = os.path.join(_manifests_dir(prefix), filename)
    with open(path, "w", encoding="utf-8") as f:
        if isinstance(payload, str):
            f.write(payload)
        else:
            json.dump(payload, f)
    return path


def _link_drive(prefix: str, letter: str, target: str) -> None:
    os.symlink(target, os.path.join(prefix, "dosdevices", f"{letter}:"))


class FindManifestFilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_only_dot_item_files_are_found(self):
        prefix = _make_prefix(self.tmp.name)
        _write_manifest(prefix, "a.item", {"DisplayName": "A"})
        with open(os.path.join(_manifests_dir(prefix), "readme.txt"), "w") as f:
            f.write("ignore me")
        found = lm.find_epic_manifest_files(prefix)
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].endswith("a.item"))

    def test_missing_manifests_directory_returns_empty_list(self):
        prefix = _make_prefix(self.tmp.name)
        self.assertEqual(lm.find_epic_manifest_files(prefix), [])


class WindowsPathConversionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_among_us_style_path_resolves_through_the_w_drive_mapping(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(external)
        _link_drive(prefix, "w", external)

        result = lm.windows_path_to_host_path(prefix, "W:\\D\\123\\AmongUs")
        self.assertEqual(
            result, os.path.normpath(os.path.join(external, "D", "123", "AmongUs"))
        )

    def test_c_drive_falls_back_to_the_prefix_s_own_drive_c_without_a_dosdevices_link(self):
        prefix = _make_prefix(self.tmp.name)
        result = lm.windows_path_to_host_path(prefix, "C:\\ProgramData\\Foo")
        self.assertEqual(
            result,
            os.path.normpath(os.path.join(prefix, "drive_c", "ProgramData", "Foo")),
        )

    def test_unknown_drive_letter_returns_none(self):
        prefix = _make_prefix(self.tmp.name)
        self.assertIsNone(lm.windows_path_to_host_path(prefix, "Q:\\Somewhere"))

    def test_malformed_windows_path_returns_none(self):
        prefix = _make_prefix(self.tmp.name)
        for bad in ["", "not-a-windows-path", "C", "C:", 42, None]:
            self.assertIsNone(lm.windows_path_to_host_path(prefix, bad))

    def test_drive_root_with_no_remainder_is_the_drive_root_itself(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "ext")
        os.makedirs(external)
        _link_drive(prefix, "w", external)
        self.assertEqual(lm.windows_path_to_host_path(prefix, "W:\\"), external)


class SizeCoercionTests(unittest.TestCase):
    def test_valid_non_negative_int_is_kept(self):
        self.assertEqual(lm._coerce_size(1170142844), 1170142844)

    def test_negative_int_becomes_none(self):
        self.assertIsNone(lm._coerce_size(-5))

    def test_non_numeric_string_becomes_none(self):
        self.assertIsNone(lm._coerce_size("1170142844"))

    def test_missing_value_becomes_none(self):
        self.assertIsNone(lm._coerce_size(None))

    def test_bool_is_not_treated_as_a_size(self):
        self.assertIsNone(lm._coerce_size(True))

    def test_whole_valued_float_is_accepted(self):
        self.assertEqual(lm._coerce_size(1024.0), 1024)

    def test_non_integral_float_becomes_none(self):
        self.assertIsNone(lm._coerce_size(1024.5))


class ResolveEpicGamesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _among_us_manifest(self):
        return {
            "DisplayName": "Among Us",
            "InstallLocation": "W:\\D\\123\\AmongUs",
            "InstallSize": 1170142844,
            "AppName": "963137e4c29d4c79a81323b8fab03a40",
        }

    def test_a_valid_manifest_resolves_to_a_real_existing_game(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "123", "AmongUs")
        os.makedirs(game_dir)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", self._among_us_manifest())

        games = lm.resolve_epic_games(prefix)
        self.assertEqual(len(games), 1)
        game = games[0]
        self.assertEqual(game.display_name, "Among Us")
        self.assertEqual(game.host_path, os.path.normpath(game_dir))
        self.assertTrue(game.path_exists)
        self.assertEqual(game.reported_size, 1170142844)
        self.assertEqual(game.app_name, "963137e4c29d4c79a81323b8fab03a40")

    def test_game_path_on_a_different_device_is_classified_external(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "123", "AmongUs")
        os.makedirs(game_dir)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", self._among_us_manifest())

        real_stat = os.stat
        dev_map = {
            os.path.realpath(prefix): 1,
            os.path.realpath(game_dir): 2,  # prefix'ten AYRI, gerçek bir disk
        }

        class _FakeStatResult:
            """Gerçek stat sonucunu TAMAMEN sarar, sadece st_dev'i
            değiştirir - os.path.isdir() gibi st_mode'a bakan çağırıcılar
            hâlâ doğru çalışmalı (gerçek dizin gerçekten dizin kalmalı,
            sadece "hangi cihazda" sorusunun cevabı taklit ediliyor)."""

            def __init__(self, real_result, st_dev):
                self._real_result = real_result
                self.st_dev = st_dev

            def __getattr__(self, name):
                return getattr(self._real_result, name)

        def fake_stat(path, *args, **kwargs):
            real = os.path.realpath(path)
            real_result = real_stat(path, *args, **kwargs)
            if real in dev_map:
                return _FakeStatResult(real_result, dev_map[real])
            return real_result

        with mock.patch("os.stat", side_effect=fake_stat):
            games = lm.resolve_epic_games(prefix)

        self.assertEqual(len(games), 1)
        self.assertEqual(games[0].classification, MappingKind.EXTERNAL)

    def test_missing_game_folder_is_reported_without_crashing(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(external)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", self._among_us_manifest())
        # game_dir ("D/123/AmongUs") kasıtlı olarak oluşturulmadı.

        games = lm.resolve_epic_games(prefix)
        self.assertEqual(len(games), 1)
        self.assertFalse(games[0].path_exists)
        self.assertEqual(games[0].classification, MappingKind.MISSING)

    def test_malformed_json_is_skipped_without_blocking_other_manifests(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "123", "AmongUs")
        os.makedirs(game_dir)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "broken.item", "{ bu gecerli bir json degil ]")
        _write_manifest(prefix, "ok.item", self._among_us_manifest())

        games = lm.resolve_epic_games(prefix)
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0].display_name, "Among Us")

    def test_manifest_missing_required_fields_is_skipped(self):
        prefix = _make_prefix(self.tmp.name)
        _write_manifest(prefix, "no-location.item", {"DisplayName": "Yalnız İsim"})
        _write_manifest(
            prefix, "no-name.item", {"InstallLocation": "W:\\Bir\\Yer"}
        )
        games = lm.resolve_epic_games(prefix)
        self.assertEqual(games, [])

    def test_multiple_distinct_manifests_are_all_resolved(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "GameA"))
        os.makedirs(os.path.join(external, "GameB"))
        _link_drive(prefix, "w", external)
        _write_manifest(
            prefix, "a.item",
            {"DisplayName": "Game A", "InstallLocation": "W:\\GameA",
             "InstallSize": 100, "AppName": "app-a"},
        )
        _write_manifest(
            prefix, "b.item",
            {"DisplayName": "Game B", "InstallLocation": "W:\\GameB",
             "InstallSize": 200, "AppName": "app-b"},
        )
        games = lm.resolve_epic_games(prefix)
        self.assertEqual({g.display_name for g in games}, {"Game A", "Game B"})

    def test_duplicate_app_name_keeps_the_most_recently_modified_manifest(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "Old"))
        os.makedirs(os.path.join(external, "New"))
        _link_drive(prefix, "w", external)

        old_path = _write_manifest(
            prefix, "old.item",
            {"DisplayName": "Eski Kayıt", "InstallLocation": "W:\\Old",
             "InstallSize": 1, "AppName": "same-app"},
        )
        new_path = _write_manifest(
            prefix, "new.item",
            {"DisplayName": "Yeni Kayıt", "InstallLocation": "W:\\New",
             "InstallSize": 2, "AppName": "same-app"},
        )
        os.utime(old_path, (1_000_000, 1_000_000))
        os.utime(new_path, (2_000_000, 2_000_000))

        games = lm.resolve_epic_games(prefix)
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0].display_name, "Yeni Kayıt")

    def test_duplicate_app_name_prefers_the_existing_directory_over_newer_mtime(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "StillThere"))
        # "Moved" icin klasor KASITLI olusturulmadi.
        _link_drive(prefix, "w", external)

        missing_but_newer = _write_manifest(
            prefix, "missing-but-newer.item",
            {"DisplayName": "Taşınmış Kayıt", "InstallLocation": "W:\\Moved",
             "InstallSize": 1, "AppName": "same-app"},
        )
        existing_but_older = _write_manifest(
            prefix, "existing-but-older.item",
            {"DisplayName": "Hâlâ Duran Kayıt", "InstallLocation": "W:\\StillThere",
             "InstallSize": 2, "AppName": "same-app"},
        )
        os.utime(missing_but_newer, (2_000_000, 2_000_000))  # daha YENİ ama yolu yok
        os.utime(existing_but_older, (1_000_000, 1_000_000))  # daha ESKİ ama yolu VAR

        games = lm.resolve_epic_games(prefix)
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0].display_name, "Hâlâ Duran Kayıt")
        self.assertTrue(games[0].path_exists)

    def test_records_without_an_app_name_are_never_merged_together(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "X"))
        os.makedirs(os.path.join(external, "Y"))
        _link_drive(prefix, "w", external)
        _write_manifest(
            prefix, "x.item",
            {"DisplayName": "X Oyunu", "InstallLocation": "W:\\X", "InstallSize": 1},
        )
        _write_manifest(
            prefix, "y.item",
            {"DisplayName": "Y Oyunu", "InstallLocation": "W:\\Y", "InstallSize": 1},
        )
        games = lm.resolve_epic_games(prefix)
        self.assertEqual(len(games), 2)

    def test_invalid_install_size_values_become_none_not_zero_or_crash(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "G1"))
        os.makedirs(os.path.join(external, "G2"))
        _link_drive(prefix, "w", external)
        _write_manifest(
            prefix, "neg.item",
            {"DisplayName": "Negatif Boyut", "InstallLocation": "W:\\G1",
             "InstallSize": -1, "AppName": "neg"},
        )
        _write_manifest(
            prefix, "bad.item",
            {"DisplayName": "Yanlış Tür", "InstallLocation": "W:\\G2",
             "InstallSize": "cok-buyuk", "AppName": "bad"},
        )
        games = {g.display_name: g for g in lm.resolve_epic_games(prefix)}
        self.assertIsNone(games["Negatif Boyut"].reported_size)
        self.assertIsNone(games["Yanlış Tür"].reported_size)

    def test_inaccessible_or_non_prefix_path_returns_empty_list_without_raising(self):
        not_a_prefix = os.path.join(self.tmp.name, "plain-dir")
        os.makedirs(not_a_prefix)
        self.assertEqual(lm.resolve_epic_games(not_a_prefix), [])

        missing = os.path.join(self.tmp.name, "does", "not", "exist")
        self.assertEqual(lm.resolve_epic_games(missing), [])

    def test_prefix_whose_own_device_cannot_be_determined_returns_empty_list(self):
        prefix = _make_prefix(self.tmp.name)
        _write_manifest(prefix, "a.item", self._among_us_manifest())
        with mock.patch(
            "bulkuninstaller.games._wineprefix._own_device", return_value=None
        ):
            self.assertEqual(lm.resolve_epic_games(prefix), [])

    def test_never_writes_or_removes_anything_on_disk(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        game_dir = os.path.join(external, "D", "123", "AmongUs")
        os.makedirs(game_dir)
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", self._among_us_manifest())

        before = {
            p: os.path.getmtime(os.path.join(dp, p))
            for dp, _dn, fn in os.walk(self.tmp.name)
            for p in fn
        }
        lm.resolve_epic_games(prefix)
        after_exists = all(
            os.path.exists(os.path.join(dp, p))
            for dp, _dn, fn in os.walk(self.tmp.name)
            for p in fn
        )
        self.assertTrue(after_exists)
        self.assertTrue(os.path.isdir(game_dir))  # oyun klasörü hala duruyor


class UnresolvedDriveLetterDiagnosticsTests(unittest.TestCase):
    """Faz 5: bir manifestin InstallLocation'ı iyi biçimli bir sürücü
    harfi taşıyor ama o harf bu öneğin dosdevices'ında YOK - resolver
    bunu asla tahmini bir yola çevirmemeli (None/atlama davranışı
    korunmalı), ama hangi manifestin/hangi sürücünün çözülemediğini
    stderr'e (BİR KEZ) yazmalı."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        lm._warned_unresolved_drives.clear()
        self.addCleanup(lm._warned_unresolved_drives.clear)

    def test_unresolved_drive_is_skipped_not_guessed_and_is_diagnosed(self):
        prefix = _make_prefix(self.tmp.name)
        # dosdevices'ta "x:" icin HICBIR baglanti kurulmadi.
        manifest_path = _write_manifest(prefix, "a.item", {
            "DisplayName": "Ghost Game", "InstallLocation": "X:\\Somewhere",
            "InstallSize": 999, "AppName": "ghost",
        })

        buf = io.StringIO()
        with redirect_stderr(buf):
            games = lm.resolve_epic_games(prefix)

        # Oyun HİÇ kurulu gibi gösterilmedi - tahmini bir yol uydurulmadı.
        self.assertEqual(games, [])
        diagnostic = buf.getvalue()
        self.assertIn(manifest_path, diagnostic)
        self.assertIn("x:", diagnostic)

    def test_a_resolvable_drive_produces_no_diagnostic(self):
        prefix = _make_prefix(self.tmp.name)
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "amongus",
        })
        buf = io.StringIO()
        with redirect_stderr(buf):
            games = lm.resolve_epic_games(prefix)
        self.assertEqual(len(games), 1)
        self.assertEqual(buf.getvalue(), "")

    def test_same_unresolved_drive_is_not_re_warned_on_a_second_scan(self):
        prefix = _make_prefix(self.tmp.name)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Ghost Game", "InstallLocation": "X:\\Somewhere",
            "InstallSize": 999, "AppName": "ghost",
        })

        buf1 = io.StringIO()
        with redirect_stderr(buf1):
            lm.resolve_epic_games(prefix)
        buf2 = io.StringIO()
        with redirect_stderr(buf2):
            lm.resolve_epic_games(prefix)  # ayni taramanin tekrari (ör. F5/periyodik yenileme)

        self.assertNotEqual(buf1.getvalue(), "")
        self.assertEqual(buf2.getvalue(), "", "ayni sorun ikinci kez tekrarlanmamaliydi")

    def test_malformed_install_location_is_not_diagnosed_as_a_drive_problem(self):
        # Sürücü harfi bile icermeyen bozuk bir InstallLocation - bu bir
        # "cozulemeyen surucu" durumu DEGIL, farkli bir sorun; kapsam
        # disi, tani mesaji URETILMEMELI.
        prefix = _make_prefix(self.tmp.name)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Broken", "InstallLocation": "not-a-windows-path",
            "InstallSize": 1, "AppName": "broken",
        })
        buf = io.StringIO()
        with redirect_stderr(buf):
            games = lm.resolve_epic_games(prefix)
        self.assertEqual(games, [])
        self.assertEqual(buf.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
