"""games/lutris_epic.py - Faz 6F: Lutris Epic oyunlarının, Heroic'in
yerel Epic kütüphane önbelleğinden (bkz. heroic.py:_epic_library_map)
ve mevcut `games/_icons.py:cached_icon()` indirme/önbellekleme
mekanizmasından YARARLANARAK gerçek oyun ikonları alması.

Hiçbir gerçek ağ isteği yapılmaz - `cached_icon()` ve `_epic_library_map()`
bu testlerde TAMAMEN mock'lanıyor (gerçek davranışları zaten
test_heroic_icon_url_safety.py'de ve heroic.py'nin kendi testlerinde
ayrıca doğrulanmış durumda - burada SADECE lutris_epic.py'nin bunları
DOĞRU kullandığı test ediliyor: AppName ile eşleştirme - isim
benzerliğiyle DEĞİL -, eşleşme/URL/indirme yoksa icon_path'in boş
kalması, hiçbir koşulda çökmemesi).

Çalıştırma (GTK zinciri üzerinden geldiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_lutris_epic_icons -v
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


class LutrisEpicIconTestsBase(unittest.TestCase):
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

    def _setup_single_game(self, app_name="app-amongus", display_name="Among Us"):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "Game"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": display_name, "InstallLocation": "W:\\Game",
            "InstallSize": 1, "AppName": app_name,
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])


class RealIconResolutionTests(LutrisEpicIconTestsBase):
    def test_among_us_gets_a_real_icon_matched_by_app_name(self):
        self._setup_single_game(app_name="963137e4c29d4c79a81323b8fab03a40", display_name="Among Us")
        fake_library = {
            "963137e4c29d4c79a81323b8fab03a40": {
                "art_square": "https://cdn1.epicgames.com/amongus.jpg",
                "developer": "Innersloth",
            },
        }
        with mock.patch.object(lutris_epic, "_epic_library_map", return_value=fake_library), \
             mock.patch.object(lutris_epic, "cached_icon", return_value="/cache/amongus.jpg") as mocked:
            pkg = self._list()[0]
        self.assertEqual(pkg.icon_path, "/cache/amongus.jpg")
        mocked.assert_called_once_with("https://cdn1.epicgames.com/amongus.jpg")

    def test_20_minutes_till_dawn_gets_its_own_distinct_icon(self):
        self._setup_single_game(
            app_name="4656facc740742a39e265b026e13d075",
            display_name="20 Minutes Till Dawn",
        )
        fake_library = {
            "4656facc740742a39e265b026e13d075": {
                "art_square": "https://cdn1.epicgames.com/minutes.png",
                "developer": "flanne",
            },
        }
        with mock.patch.object(lutris_epic, "_epic_library_map", return_value=fake_library), \
             mock.patch.object(lutris_epic, "cached_icon", return_value="/cache/minutes.png") as mocked:
            pkg = self._list()[0]
        self.assertEqual(pkg.icon_path, "/cache/minutes.png")
        mocked.assert_called_once_with("https://cdn1.epicgames.com/minutes.png")

    def test_matching_is_by_app_name_not_by_display_name_similarity(self):
        # KASITLI olarak YANILTICI bir DisplayName - eslestirme SADECE
        # AppName uzerinden olmali, isim benzerligiyle DEGIL.
        self._setup_single_game(app_name="real-id-123", display_name="Totally Different Title")
        fake_library = {
            "real-id-123": {"art_square": "https://cdn1.epicgames.com/real.jpg", "developer": ""},
            # Yaniltici bir isim tasiyan, ALAKASIZ bir kayit - secilmemeli.
            "wrong-id-999": {"art_square": "https://cdn1.epicgames.com/wrong.jpg", "developer": ""},
        }
        with mock.patch.object(lutris_epic, "_epic_library_map", return_value=fake_library), \
             mock.patch.object(lutris_epic, "cached_icon", return_value="/cache/real.jpg") as mocked:
            pkg = self._list()[0]
        self.assertEqual(pkg.icon_path, "/cache/real.jpg")
        mocked.assert_called_once_with("https://cdn1.epicgames.com/real.jpg")

    def test_two_games_each_get_their_own_icon_not_each_others(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "AmongUs"))
        os.makedirs(os.path.join(external, "Minutes"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
            "InstallSize": 1, "AppName": "app-amongus",
        })
        _write_manifest(prefix, "b.item", {
            "DisplayName": "20 Minutes Till Dawn", "InstallLocation": "W:\\Minutes",
            "InstallSize": 1, "AppName": "app-minutes",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        fake_library = {
            "app-amongus": {"art_square": "https://cdn1.epicgames.com/amongus.jpg", "developer": ""},
            "app-minutes": {"art_square": "https://cdn1.epicgames.com/minutes.png", "developer": ""},
        }

        def fake_cached_icon(url):
            return {"https://cdn1.epicgames.com/amongus.jpg": "/cache/amongus.jpg",
                    "https://cdn1.epicgames.com/minutes.png": "/cache/minutes.png"}[url]

        with mock.patch.object(lutris_epic, "_epic_library_map", return_value=fake_library), \
             mock.patch.object(lutris_epic, "cached_icon", side_effect=fake_cached_icon):
            by_name = {pkg.name: pkg for pkg in self._list()}

        self.assertEqual(by_name["Among Us"].icon_path, "/cache/amongus.jpg")
        self.assertEqual(by_name["20 Minutes Till Dawn"].icon_path, "/cache/minutes.png")
        self.assertNotEqual(by_name["Among Us"].icon_path, by_name["20 Minutes Till Dawn"].icon_path)


class CachingBehaviorTests(LutrisEpicIconTestsBase):
    def test_cached_icon_is_called_exactly_once_per_game_per_scan(self):
        self._setup_single_game(app_name="app-amongus")
        fake_library = {
            "app-amongus": {"art_square": "https://cdn1.epicgames.com/amongus.jpg", "developer": ""},
        }
        with mock.patch.object(lutris_epic, "_epic_library_map", return_value=fake_library), \
             mock.patch.object(lutris_epic, "cached_icon", return_value="/cache/amongus.jpg") as mocked:
            self._list()
        self.assertEqual(mocked.call_count, 1)

    def test_a_second_scan_relies_on_cached_icon_s_own_cache_hit(self):
        # cached_icon()'un KENDİSİ zaten "dosya varsa indirme" davranışını
        # taşıyor (bkz. games/_icons.py, test_heroic_icon_url_safety.py) -
        # burada SADECE lutris_epic.py'nin onu HER taramada (bir önceki
        # sonucu kendi başına önbelleğe almadan) yeniden çağırdığı, ama
        # cached_icon()'un kendisinin ikinci çağrıda GERÇEK bir indirme
        # yapmadığı (mock çağrı sayısıyla) doğrulanıyor.
        self._setup_single_game(app_name="app-amongus")
        fake_library = {
            "app-amongus": {"art_square": "https://cdn1.epicgames.com/amongus.jpg", "developer": ""},
        }
        with mock.patch.object(lutris_epic, "_epic_library_map", return_value=fake_library), \
             mock.patch.object(lutris_epic, "cached_icon", return_value="/cache/amongus.jpg") as mocked:
            self._list()
            self._list()
        self.assertEqual(mocked.call_count, 2)  # her tarama kendi cagrisini yapar
        # ama HER cagri AYNI url ile - cached_icon() kendi ic
        # onbellegiyle gercek bir indirme tekrarlamaz (ayrica test edilmis).
        for call in mocked.call_args_list:
            self.assertEqual(call.args[0], "https://cdn1.epicgames.com/amongus.jpg")

    def test_epic_library_map_is_read_only_once_per_scan_not_per_game(self):
        prefix = _make_prefix(self.tmp.name, "epic-games-store")
        external = os.path.join(self.tmp.name, "mnt")
        os.makedirs(os.path.join(external, "A"))
        os.makedirs(os.path.join(external, "B"))
        _link_drive(prefix, "w", external)
        _write_manifest(prefix, "a.item", {
            "DisplayName": "Game A", "InstallLocation": "W:\\A",
            "InstallSize": 1, "AppName": "app-a",
        })
        _write_manifest(prefix, "b.item", {
            "DisplayName": "Game B", "InstallLocation": "W:\\B",
            "InstallSize": 1, "AppName": "app-b",
        })
        _make_db(self.db_path, [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")])

        with mock.patch.object(lutris_epic, "_epic_library_map", return_value={}) as mocked:
            self._list()
        self.assertEqual(mocked.call_count, 1)  # 2 oyun olsa da TEK cagri


class NoIconAvailableTests(LutrisEpicIconTestsBase):
    def test_game_not_in_local_heroic_catalog_leaves_icon_blank(self):
        self._setup_single_game(app_name="app-amongus")
        with mock.patch.object(lutris_epic, "_epic_library_map", return_value={}), \
             mock.patch.object(lutris_epic, "cached_icon") as mocked:
            pkg = self._list()[0]
        self.assertEqual(pkg.icon_path, "")
        mocked.assert_not_called()  # eslesme yoksa indirme HIC denenmemeli

    def test_missing_art_square_leaves_icon_blank(self):
        self._setup_single_game(app_name="app-amongus")
        fake_library = {"app-amongus": {"art_square": "", "developer": "Innersloth"}}
        with mock.patch.object(lutris_epic, "_epic_library_map", return_value=fake_library), \
             mock.patch.object(lutris_epic, "cached_icon") as mocked:
            pkg = self._list()[0]
        self.assertEqual(pkg.icon_path, "")
        mocked.assert_not_called()

    def test_download_failure_leaves_icon_blank_and_does_not_crash(self):
        # cached_icon() kendi icinde basarisiz bir indirmede None doner
        # (ag yok/zaman asimi/bozuk URL - zaten test_heroic_icon_url_
        # safety.py'de ayrica test edilmis) - burada SADECE cagiran
        # kodun bunu guvenle "" olarak ele aldigi dogrulaniyor.
        self._setup_single_game(app_name="app-amongus")
        fake_library = {
            "app-amongus": {"art_square": "https://cdn1.epicgames.com/x.jpg", "developer": ""},
        }
        with mock.patch.object(lutris_epic, "_epic_library_map", return_value=fake_library), \
             mock.patch.object(lutris_epic, "cached_icon", return_value=None):
            packages = self._list()  # cokmemeli
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].icon_path, "")

    def test_no_internet_simulated_as_an_exception_does_not_crash_the_scan(self):
        self._setup_single_game(app_name="app-amongus")
        fake_library = {
            "app-amongus": {"art_square": "https://cdn1.epicgames.com/x.jpg", "developer": ""},
        }
        with mock.patch.object(lutris_epic, "_epic_library_map", return_value=fake_library), \
             mock.patch.object(
                 lutris_epic, "cached_icon",
                 side_effect=OSError("Network is unreachable"),
             ):
            packages = self._list()  # cokmemeli
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].icon_path, "")

    def test_heroic_catalog_unavailable_entirely_does_not_crash(self):
        # Heroic hic kurulu degilse _epic_library_map() zaten {} doner
        # (heroic.py:_load_json kendi icinde OSError'u yutuyor) - burada
        # bu senaryo bir istisna firlatarak simule ediliyor, cagiran
        # kodun (lutris_epic.py'nin KENDI try/except'i) buna karsi da
        # dayanikli oldugu kanitlaniyor.
        self._setup_single_game(app_name="app-amongus")
        with mock.patch.object(
            lutris_epic, "_epic_library_map", side_effect=Exception("beklenmedik hata")
        ):
            packages = self._list()  # cokmemeli
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].icon_path, "")


class OtherLaunchersUnaffectedTests(unittest.TestCase):
    """Faz 6F sadece lutris_epic.py'yi degistirdi - Steam/Heroic/normal
    Lutris/GOG'un KENDI ikon mantigi hic dokunulmadi."""

    def test_steam_module_untouched(self):
        from bulkuninstaller.games import steam
        self.assertTrue(hasattr(steam, "_icon_path"))

    def test_heroic_epic_library_map_function_unchanged_in_shape(self):
        from bulkuninstaller.games import heroic
        result = heroic._epic_library_map()
        self.assertIsInstance(result, dict)

    def test_lutris_icon_path_function_untouched(self):
        from bulkuninstaller.games import lutris as lutris_module
        self.assertTrue(hasattr(lutris_module, "_lutris_icon_path"))


if __name__ == "__main__":
    unittest.main()
