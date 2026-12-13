"""games/_safety.py:is_safe_game_directory() ve bunu kullanan Lutris/GOG
`remove()` entegrasyonu - sabit bir kütüphane kökü OLMAYAN kaynaklardan
(pga.db, installed.json) gelen bozuk/kurcalanmış bir kurulum yolunun
`shutil.rmtree()`'ye hiç ulaşmadığını doğrular.

Kök neden (düzeltmeden önce): hem Lutris hem GOG, silme öncesi yalnızca
`is_critical()` (ev dizini + bilinen kullanıcı klasörleri kara listesi)
kontrolü yapıyordu - göreli bir yol, boş bir yol, ya da kara listede
OLMAYAN sıradan bir klasör (başka bir diskteki bir klasör dahil)
engellenmeden siliniyordu. `is_safe_game_directory()` buna iki ek
biçimsel kontrol katıyor: mutlak yol zorunluluğu ve "bir diskin/bölümün
TAM KÖKÜ olmama" (os.path.ismount) kontrolü.

Gerçek Lutris/Heroic kurulumuna hiç dokunulmaz - sahte, geçici SQLite/
JSON dosyaları ve izole fonksiyon çağrılarıyla çalışılır.

Çalıştırma:
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_games_path_safety -v
"""

import inspect
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stderr

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games._safety import is_safe_game_directory  # noqa: E402
from bulkuninstaller.games import lutris, heroic  # noqa: E402


class IsSafeGameDirectoryTests(unittest.TestCase):
    """Saf fonksiyon seviyesinde - gerçek dosya sistemi, gerçek dizinler
    (geçici, kendi oluşturduğumuz) ama hiç gerçek kullanıcı verisi yok."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_normal_nested_directory_is_safe(self):
        real_game_dir = os.path.join(self.tmp.name, "Games", "SomeGame")
        os.makedirs(real_game_dir)
        self.assertTrue(is_safe_game_directory(real_game_dir))

    def test_empty_path_is_unsafe(self):
        self.assertFalse(is_safe_game_directory(""))
        self.assertFalse(is_safe_game_directory(None))

    def test_relative_path_is_unsafe(self):
        self.assertFalse(is_safe_game_directory("Games/SomeGame"))
        self.assertFalse(is_safe_game_directory("../SomeGame"))

    def test_home_directory_itself_is_unsafe(self):
        home = os.path.expanduser("~")
        self.assertFalse(is_safe_game_directory(home))

    def test_known_user_folder_is_unsafe(self):
        documents = os.path.join(os.path.expanduser("~"), "Documents")
        self.assertFalse(is_safe_game_directory(documents))

    def test_mount_point_itself_is_unsafe(self):
        # Gercek bir bagli dosya sistemi gerektirmeden, os.path.ismount'u
        # taklit ederek "baska bir disk/bolumun TAM KOKU" senaryosunu
        # izole bicimde dogruluyoruz - tam da denetimde tespit edilen
        # "baska bir diskteki klasorun TAMAMEN silinmesi" riski.
        from unittest import mock
        fake_disk_root = os.path.join(self.tmp.name, "fake_mount")
        os.makedirs(fake_disk_root)
        with mock.patch("os.path.ismount", return_value=True):
            self.assertFalse(is_safe_game_directory(fake_disk_root))

    def test_nested_directory_on_a_mounted_disk_is_still_safe(self):
        # ismount SADECE path'in KENDISI icin True donerse reddedilmeli -
        # o diskin ALTINDAKI gercek bir oyun klasoru (ismount=False)
        # etkilenmemeli.
        from unittest import mock
        nested = os.path.join(self.tmp.name, "fake_mount", "Games", "Game")
        os.makedirs(nested)
        real_ismount = os.path.ismount
        def fake_ismount(p):
            return os.path.realpath(p) == os.path.realpath(
                os.path.join(self.tmp.name, "fake_mount")
            )
        with mock.patch("os.path.ismount", side_effect=fake_ismount):
            self.assertTrue(is_safe_game_directory(nested))

    def test_cyclic_symlink_does_not_hang_and_is_not_treated_as_safe(self):
        # path'in kendisi degil, bir ATA bileseni kendi kendine donen
        # bir sembolik bag cifti (a -> b -> a) - os.path.realpath()
        # en-iyi-caba ile cozup SONSUZ DONGUYE GIRMEMELI, ama sonucu da
        # "guvenli" SAYMAMALI (hedefi belirsiz/dogrulanamiyor).
        loop_a = os.path.join(self.tmp.name, "loop_a")
        loop_b = os.path.join(self.tmp.name, "loop_b")
        os.symlink(loop_b, loop_a)
        os.symlink(loop_a, loop_b)
        game_path = os.path.join(loop_a, "SomeGame")

        try:
            result = is_safe_game_directory(game_path)
        except OSError:
            self.fail("dongusel sembolik bag is_safe_game_directory()'i cokertmemeliydi")
        self.assertFalse(result)

    def test_broken_symlink_target_is_not_treated_as_safe(self):
        # Hedefi hic var olmayan bir sembolik bag - dogrulanamayan bir
        # yol, varsayilan olarak guvensiz sayilmali.
        broken = os.path.join(self.tmp.name, "broken_link")
        os.symlink(os.path.join(self.tmp.name, "hic-var-olmayan-hedef"), broken)
        self.assertFalse(is_safe_game_directory(broken))


def _write_lutris_db(path, rows):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE games (id INTEGER, name TEXT, directory TEXT, "
        "lastplayed INTEGER, slug TEXT, service TEXT, installed INTEGER)"
    )
    for row in rows:
        conn.execute(
            "INSERT INTO games (id, name, directory, lastplayed, slug, "
            "service, installed) VALUES (?, ?, ?, ?, ?, ?, 1)",
            row,
        )
    conn.commit()
    conn.close()


class LutrisRemoveRejectsUnsafeDirectoriesTests(unittest.TestCase):
    """Madde: bozuk veritabanı yolu, göreli yol, beklenmeyen harici
    dizin, geçerli kurulum yolu - gerçek LutrisGameBackend.remove()
    uçtan uca."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "pga.db")
        self.patcher = unittest_mock_patch_db_path(self.db_path)
        self.addCleanup(self.patcher.stop)
        self.patcher.start()

    def test_relative_directory_is_rejected_and_not_deleted(self):
        # "relative/path" CWD'ye gore GERCEKTEN var olmali ki
        # os.path.isdir() kontrolunu gecip guvenlik kontrolune (is_safe_
        # game_directory -> isabs reddi) ulassin - aksi halde isdir()
        # zaten False dondurup hic rmtree denemesi yapilmaz (ayrica
        # guvenli, ama bu testin amacini dogrulamaz).
        old_cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, old_cwd)
        marker_dir = os.path.join(self.tmp.name, "relative", "path")
        os.makedirs(marker_dir)
        marker = os.path.join(marker_dir, "precious.txt")
        with open(marker, "w") as f:
            f.write("onemli")

        _write_lutris_db(self.db_path, [(1, "Game", "relative/path", 0, "g", "")])
        backend = lutris.LutrisGameBackend()
        buf = io.StringIO()
        with redirect_stderr(buf):
            result = backend.remove(["1"])
        self.assertTrue(result.ok)
        self.assertIn("güvenlik nedeniyle silinmedi", buf.getvalue())
        self.assertTrue(os.path.isfile(marker), "goreli yol SILINMEMELIYDI")

    def test_directory_that_is_itself_a_mount_point_is_rejected(self):
        # Denetimde tespit edilen asil senaryo: "directory" BASKA BIR
        # DISKIN/BOLUMUN TAM KOKUNE isaret ediyorsa (os.path.ismount),
        # o butun diskin icerigi SILINMEMELI - sade, harici (ama
        # baglama noktasi OLMAYAN) bir klasor hala silinebilir kalmali
        # (Lutris'in gercek kurulum ozgurlugunu bozmamak icin KASITLI).
        from unittest import mock
        fake_disk_root = os.path.join(self.tmp.name, "fake_disk")
        os.makedirs(fake_disk_root)
        marker = os.path.join(fake_disk_root, "precious.txt")
        with open(marker, "w") as f:
            f.write("onemli")
        _write_lutris_db(self.db_path, [(1, "Game", fake_disk_root, 0, "g", "")])
        backend = lutris.LutrisGameBackend()
        buf = io.StringIO()
        with mock.patch("os.path.ismount", return_value=True), redirect_stderr(buf):
            result = backend.remove(["1"])
        self.assertTrue(result.ok)
        self.assertIn("güvenlik nedeniyle silinmedi", buf.getvalue())
        self.assertTrue(os.path.isfile(marker), "disk kokü SILINMEMELIYDI")

    def test_ordinary_external_directory_not_itself_a_mount_point_is_still_removable(self):
        # Lutris'in SABIT bir kutuphane koku yok - kullanicinin GERCEKTEN
        # herhangi bir sade klasore kurdugu bir oyun (baglama noktasinin
        # KENDISI olmayan) yanlislikla engellenmemeli.
        outside = os.path.join(self.tmp.name, "outside_everything", "MyGame")
        os.makedirs(outside)
        _write_lutris_db(self.db_path, [(1, "Game", outside, 0, "g", "")])
        backend = lutris.LutrisGameBackend()
        result = backend.remove(["1"])
        self.assertTrue(result.ok)
        self.assertFalse(os.path.isdir(outside), "gercek bir oyun klasoru silinebilmeliydi")

    def test_valid_nested_install_directory_is_actually_removed(self):
        valid = os.path.join(self.tmp.name, "Games", "RealGame")
        os.makedirs(valid)
        _write_lutris_db(self.db_path, [(1, "Game", valid, 0, "g", "")])
        backend = lutris.LutrisGameBackend()
        result = backend.remove(["1"])
        self.assertTrue(result.ok)
        self.assertFalse(os.path.isdir(valid), "gecerli kurulum SILINMELIYDI")

    def test_empty_directory_field_does_not_crash(self):
        _write_lutris_db(self.db_path, [(1, "Game", "", 0, "g", "")])
        backend = lutris.LutrisGameBackend()
        result = backend.remove(["1"])
        self.assertTrue(result.ok)

    def test_directory_whose_final_component_is_itself_a_symlink_is_safely_rejected(self):
        # pga.db'deki "directory" KAYDININ KENDİSİ (son bileşeni) bir
        # sembolik bağ olabilir (ör. kullanıcı elle `ln -s` yapmış).
        # shutil.rmtree(), verilen argümanın KENDİSİ bir sembolik bağsa
        # açıkça reddediyor (CPython'ın kendi, sürümden bağımsız
        # davranışı) - bu test bunun LutrisGameBackend.remove() uçtan
        # uca akışında gerçekten çalıştığını kanıtlıyor: ne bağın
        # kendisi ne hedefi silinmeli, işlem güvenli şekilde
        # BAŞARISIZ/atlanmış olmalı, pga.db kaydı DEĞİŞMEMELİ.
        real_target = os.path.join(self.tmp.name, "RealGameData")
        os.makedirs(real_target)
        marker = os.path.join(real_target, "savegame.dat")
        with open(marker, "w", encoding="utf-8") as f:
            f.write("onemli oyun verisi")

        symlinked_dir = os.path.join(self.tmp.name, "Games", "SymlinkedGame")
        os.makedirs(os.path.dirname(symlinked_dir))
        os.symlink(real_target, symlinked_dir)

        _write_lutris_db(self.db_path, [(1, "Game", symlinked_dir, 0, "g", "")])
        backend = lutris.LutrisGameBackend()
        result = backend.remove(["1"])

        self.assertFalse(result.ok)
        self.assertEqual(result.failed_ids, ["1"])
        self.assertTrue(os.path.islink(symlinked_dir), "sembolik bagin KENDISI korunmaliydi")
        self.assertTrue(os.path.isdir(real_target), "hedef dizin korunmaliydi")
        self.assertTrue(os.path.isfile(marker))
        with open(marker, encoding="utf-8") as f:
            self.assertEqual(f.read(), "onemli oyun verisi")

        conn = sqlite3.connect(self.db_path)
        installed = conn.execute(
            "SELECT installed FROM games WHERE id = 1"
        ).fetchone()[0]
        conn.close()
        self.assertEqual(installed, 1, "basarisiz silme sonrasi kayit degismemeliydi")


def unittest_mock_patch_db_path(db_path):
    from unittest import mock
    return mock.patch.object(lutris, "_db_path", return_value=db_path)


class LutrisSqliteErrorDiagnosticsTests(unittest.TestCase):
    """Madde: bağlantı/sorgu hatalarında çökme olmaması VE tanı mesajı
    - hassas oyun verisi (satır içerikleri) sızdırılmadan."""

    def test_list_packages_connection_error_prints_diagnostic_not_crash(self):
        bad_path = "/this/path/does/not/exist/pga.db"
        from unittest import mock
        with mock.patch.object(lutris, "_db_path", return_value=bad_path):
            buf = io.StringIO()
            with redirect_stderr(buf):
                result = lutris.LutrisGameBackend().list_packages()
        self.assertEqual(result, [])
        self.assertIn("Lutris veritabanı", buf.getvalue())

    def test_remove_connection_error_prints_diagnostic_and_fails_safely(self):
        bad_path = "/this/path/also/does/not/exist/pga.db"
        from unittest import mock
        with mock.patch.object(lutris, "_db_path", return_value=bad_path):
            buf = io.StringIO()
            with redirect_stderr(buf):
                result = lutris.LutrisGameBackend().remove(["1"])
        self.assertFalse(result.ok)


class LutrisMultiIdMixedOutcomeTests(unittest.TestCase):
    """Madde B4 (takip): GERÇEK LutrisGameBackend.remove() - TEK çağrıda
    birden fazla oyun verildiğinde, biri gerçekten başarısız olurken
    diğerinin gerçekten başarılı olması doğru ayrıştırılıyor mu, VE
    başarısız olanın verisi (klasörü) korunuyor mu?"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "pga.db")
        self.patcher = unittest_mock_patch_db_path(self.db_path)
        self.addCleanup(self.patcher.stop)
        self.patcher.start()

    def test_one_genuine_failure_does_not_hide_the_other_real_success(self):
        from unittest import mock
        good_dir = os.path.join(self.tmp.name, "Games", "GoodGame")
        bad_dir = os.path.join(self.tmp.name, "Games", "BadGame")
        os.makedirs(good_dir)
        os.makedirs(bad_dir)
        marker = os.path.join(bad_dir, "savegame.dat")
        with open(marker, "w", encoding="utf-8") as f:
            f.write("onemli oyun verisi")

        _write_lutris_db(self.db_path, [
            (1, "Good Game", good_dir, 0, "good", ""),
            (2, "Bad Game", bad_dir, 0, "bad", ""),
        ])

        real_rmtree = shutil.rmtree

        def flaky_rmtree(path, *a, **kw):
            if os.path.realpath(path) == os.path.realpath(bad_dir):
                raise OSError(13, "Permission denied")
            return real_rmtree(path, *a, **kw)

        backend = lutris.LutrisGameBackend()
        with mock.patch.object(lutris.shutil, "rmtree", side_effect=flaky_rmtree):
            result = backend.remove(["1", "2"])

        self.assertFalse(result.ok)
        self.assertEqual(result.failed_ids, ["2"])

        # Basarili oyunun klasoru GERCEKTEN silindi.
        self.assertFalse(os.path.isdir(good_dir))
        # Basarisiz oyunun klasoru/verisi KORUNDU - silme denendi ama
        # basarisiz oldu, kismen de degil hic silinmedi.
        self.assertTrue(os.path.isdir(bad_dir))
        self.assertTrue(os.path.isfile(marker))

        # Veritabani gercekligi yansitiyor: basarili oyun artik "kurulu
        # degil", basarisiz olan HALA "kurulu" olarak isaretli.
        conn = sqlite3.connect(self.db_path)
        rows = dict(conn.execute("SELECT id, installed FROM games").fetchall())
        conn.close()
        self.assertEqual(rows[1], 0)
        self.assertEqual(rows[2], 1)

    def test_a_db_commit_failure_right_after_a_successful_delete_is_reported_as_failed(self):
        """Lutris'in KENDİ remove() döngüsünde rmtree ile ardından gelen
        DB güncellemesi AYNI try bloğu içinde - rmtree BAŞARILI olduktan
        SONRA DB commit'i başarısız olursa bu id yine de `failed`
        sayılır, HÂLBUKİ klasör gerçekte zaten silinmiştir (bkz.
        games/lutris.py:remove()). Bu PackWarden'ın removal.py
        düzeltmesinin bir hatası DEĞİL - Lutris backend'inin kendi,
        önceden var olan, dar bir sınır durumu; burada yalnızca
        KARAKTERİZE ediliyor (fark edilmeden değişmesin diye), bu
        görevin kapsamındaki bir düzeltme değil."""
        from unittest import mock
        game_dir = os.path.join(self.tmp.name, "Games", "SomeGame")
        os.makedirs(game_dir)
        _write_lutris_db(self.db_path, [(1, "Some Game", game_dir, 0, "g", "")])

        backend = lutris.LutrisGameBackend()

        class _FlakyConnWrapper:
            """sqlite3.Connection C-uzantısı türü doğrudan monkeypatch
            edilemiyor ('immutable type') - gerçek bağlantıyı saran,
            sadece UPDATE'i başarısız kılan ince bir vekil."""

            def __init__(self, real_conn):
                self._real = real_conn

            def execute(self, sql, *args, **kwargs):
                if sql.strip().startswith("UPDATE"):
                    raise sqlite3.OperationalError("database is locked")
                return self._real.execute(sql, *args, **kwargs)

            def __getattr__(self, name):
                return getattr(self._real, name)

        real_connect = sqlite3.connect
        with mock.patch.object(
            lutris.sqlite3, "connect",
            side_effect=lambda path: _FlakyConnWrapper(real_connect(path)),
        ):
            result = backend.remove(["1"])

        self.assertFalse(result.ok)
        self.assertEqual(result.failed_ids, ["1"])
        # Klasor GERCEKTEN silindi - ama DB guncellemesi basarisiz oldugu
        # icin item "basarisiz" sayiliyor (bilinen, dar bir sinir durumu).
        self.assertFalse(os.path.isdir(game_dir))


class LutrisWinePrefixExternalLocationSafetyTests(unittest.TestCase):
    """Faz 4, Bulgu 4/5: gerçek LutrisGameBackend.remove() - bir Wine
    öneğinin (ör. Lutris'in Epic Games Store kaydı) kaldırılması,
    dosdevices/ sembolik bağları üzerinden erişilen, önekin TAMAMEN
    dışındaki bir oyun klasörünü etkilememeli; Epic manifestinden
    tespit edilen extra_locations da bu silmeye hiçbir şekilde
    karışmamalı (ne hedef olarak, ne başka türlü)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "pga.db")
        self.patcher = unittest_mock_patch_db_path(self.db_path)
        self.addCleanup(self.patcher.stop)
        self.patcher.start()

    def test_removing_a_wine_prefix_does_not_touch_an_externally_linked_game_folder(self):
        prefix = os.path.join(self.tmp.name, "Games", "epic-games-store")
        os.makedirs(os.path.join(prefix, "drive_c"))
        os.makedirs(os.path.join(prefix, "dosdevices"))
        with open(os.path.join(prefix, "drive_c", "some_wine_file.txt"), "w") as f:
            f.write("wine onegi verisi")

        external_disk = os.path.join(self.tmp.name, "external_disk")
        game_dir = os.path.join(external_disk, "Games", "Fortnite")
        os.makedirs(game_dir)
        marker = os.path.join(game_dir, "FortniteGame.pak")
        with open(marker, "w", encoding="utf-8") as f:
            f.write("gercek oyun verisi")

        os.symlink(external_disk, os.path.join(prefix, "dosdevices", "w:"))

        _write_lutris_db(
            self.db_path,
            [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")],
        )
        backend = lutris.LutrisGameBackend()
        result = backend.remove(["1"])

        self.assertTrue(result.ok)
        self.assertFalse(os.path.isdir(prefix), "Wine oneginin KENDISI silinmeliydi")
        self.assertTrue(os.path.isdir(game_dir), "disaridaki oyun klasoru KORUNMALIYDI")
        self.assertTrue(os.path.isfile(marker))
        with open(marker, encoding="utf-8") as f:
            self.assertEqual(f.read(), "gercek oyun verisi")

        conn = sqlite3.connect(self.db_path)
        installed = conn.execute(
            "SELECT installed FROM games WHERE id = 1"
        ).fetchone()[0]
        conn.close()
        self.assertEqual(installed, 0)

    def test_epic_manifest_extra_locations_survive_prefix_removal_untouched(self):
        # Yapisal kanit: remove() imzasi SADECE bir id listesi aliyor -
        # Package/extra_locations gibi zengin nesneler ona hic
        # gecirilemez (silme hedefi olarak kullanilmasi mumkun degil).
        sig = inspect.signature(lutris.LutrisGameBackend.remove)
        self.assertEqual(list(sig.parameters), ["self", "ids"])

        prefix = os.path.join(self.tmp.name, "Games", "epic-games-store")
        os.makedirs(os.path.join(prefix, "drive_c"))
        os.makedirs(os.path.join(prefix, "dosdevices"))
        manifests_dir = os.path.join(
            prefix, "drive_c", "ProgramData", "Epic",
            "EpicGamesLauncher", "Data", "Manifests",
        )
        os.makedirs(manifests_dir)

        external_disk = os.path.join(self.tmp.name, "external_disk")
        game_dir = os.path.join(external_disk, "AmongUs")
        os.makedirs(game_dir)
        exe_path = os.path.join(game_dir, "AmongUs.exe")
        with open(exe_path, "w", encoding="utf-8") as f:
            f.write("gercek oyun")
        os.symlink(external_disk, os.path.join(prefix, "dosdevices", "w:"))

        with open(os.path.join(manifests_dir, "a.item"), "w", encoding="utf-8") as f:
            json.dump({
                "DisplayName": "Among Us", "InstallLocation": "W:\\AmongUs",
                "InstallSize": 12345, "AppName": "app-amongus",
            }, f)

        _write_lutris_db(
            self.db_path,
            [(1, "Epic Games Store", prefix, 0, "epic-games-store", "")],
        )
        backend = lutris.LutrisGameBackend()

        # Onden: list_packages() GERCEKTEN extra_locations'i tespit
        # ediyor mu - bu, "zaten bos bir senaryo" testi olmadigini
        # kanitliyor.
        packages = backend.list_packages()
        self.assertEqual(len(packages), 1)
        self.assertEqual(len(packages[0].extra_locations), 1)
        self.assertEqual(packages[0].extra_locations[0]["name"], "Among Us")

        result = backend.remove(["1"])

        self.assertTrue(result.ok)
        self.assertFalse(os.path.isdir(prefix))
        # extra_locations'in isaret ettigi GERCEK oyun klasoru, silme
        # hedefi OLMADAN, dokunulmadan duruyor.
        self.assertTrue(os.path.isdir(game_dir))
        with open(exe_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "gercek oyun")


class GogRemoveRejectsUnsafeDirectoriesTests(unittest.TestCase):
    """Madde: bozuk JSON yolu, güvenli olmayan kurulum yolu, geçerli
    kaldırma - gerçek HeroicGogBackend.remove() uçtan uca."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config_dir = os.path.join(self.tmp.name, "heroic_config")
        os.makedirs(os.path.join(self.config_dir, "gog_store"))
        self.info_path = os.path.join(self.config_dir, "gog_store", "installed.json")
        from unittest import mock
        self.patcher = mock.patch.object(
            heroic, "_config_roots",
            return_value=[("native", self.config_dir)],
        )
        self.addCleanup(self.patcher.stop)
        self.patcher.start()

    def _write_installed(self, entries):
        with open(self.info_path, "w", encoding="utf-8") as f:
            json.dump({"installed": entries}, f)

    def test_relative_install_path_is_rejected_not_deleted(self):
        old_cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, old_cwd)
        marker_dir = os.path.join(self.tmp.name, "relative", "x")
        os.makedirs(marker_dir)
        marker = os.path.join(marker_dir, "precious.txt")
        with open(marker, "w") as f:
            f.write("onemli")

        self._write_installed([{"appName": "game1", "install_path": "relative/x"}])
        backend = heroic.HeroicGogBackend()
        buf = io.StringIO()
        with redirect_stderr(buf):
            result = backend.remove(["game1"])
        self.assertTrue(result.ok)
        self.assertIn("güvenlik nedeniyle silinmedi", buf.getvalue())
        self.assertTrue(os.path.isfile(marker), "goreli yol SILINMEMELIYDI")

    def test_directory_that_is_itself_a_mount_point_is_rejected(self):
        from unittest import mock
        fake_disk_root = os.path.join(self.tmp.name, "fake_disk")
        os.makedirs(fake_disk_root)
        marker = os.path.join(fake_disk_root, "precious.txt")
        with open(marker, "w") as f:
            f.write("onemli")
        self._write_installed([{"appName": "game1", "install_path": fake_disk_root}])
        backend = heroic.HeroicGogBackend()
        buf = io.StringIO()
        with mock.patch("os.path.ismount", return_value=True), redirect_stderr(buf):
            result = backend.remove(["game1"])
        self.assertTrue(result.ok)
        self.assertIn("güvenlik nedeniyle silinmedi", buf.getvalue())
        self.assertTrue(os.path.isfile(marker), "disk kokü SILINMEMELIYDI")

    def test_ordinary_external_directory_not_itself_a_mount_point_is_still_removable(self):
        outside = os.path.join(self.tmp.name, "random_unrelated_folder", "MyGame")
        os.makedirs(outside)
        self._write_installed([{"appName": "game1", "install_path": outside}])
        backend = heroic.HeroicGogBackend()
        result = backend.remove(["game1"])
        self.assertTrue(result.ok)
        self.assertFalse(os.path.isdir(outside), "gercek bir GOG kurulumu silinebilmeliydi")

    def test_valid_install_path_is_actually_removed(self):
        valid = os.path.join(self.tmp.name, "GOG Games", "RealGame")
        os.makedirs(valid)
        self._write_installed([{"appName": "game1", "install_path": valid}])
        backend = heroic.HeroicGogBackend()
        result = backend.remove(["game1"])
        self.assertTrue(result.ok)
        self.assertFalse(os.path.isdir(valid), "gecerli kurulum SILINMELIYDI")
        with open(self.info_path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["installed"], [])


class GogMultiIdMixedOutcomeTests(unittest.TestCase):
    """Madde B4 (takip): GERÇEK HeroicGogBackend.remove() - TEK çağrıda
    birden fazla oyun verildiğinde, biri gerçekten başarısız olurken
    diğerinin gerçekten başarılı olması doğru ayrıştırılıyor mu, VE
    başarısız olanın hem klasörü hem installed.json kaydı korunuyor mu?"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config_dir = os.path.join(self.tmp.name, "heroic_config")
        os.makedirs(os.path.join(self.config_dir, "gog_store"))
        self.info_path = os.path.join(self.config_dir, "gog_store", "installed.json")
        from unittest import mock
        self.patcher = mock.patch.object(
            heroic, "_config_roots",
            return_value=[("native", self.config_dir)],
        )
        self.addCleanup(self.patcher.stop)
        self.patcher.start()

    def _write_installed(self, entries):
        with open(self.info_path, "w", encoding="utf-8") as f:
            json.dump({"installed": entries}, f)

    def test_one_genuine_failure_does_not_hide_the_other_real_success(self):
        from unittest import mock
        good_dir = os.path.join(self.tmp.name, "GOG Games", "GoodGame")
        bad_dir = os.path.join(self.tmp.name, "GOG Games", "BadGame")
        os.makedirs(good_dir)
        os.makedirs(bad_dir)
        marker = os.path.join(bad_dir, "savegame.dat")
        with open(marker, "w", encoding="utf-8") as f:
            f.write("onemli oyun verisi")

        self._write_installed([
            {"appName": "good_game", "install_path": good_dir},
            {"appName": "bad_game", "install_path": bad_dir},
        ])

        real_rmtree = shutil.rmtree

        def flaky_rmtree(path, *a, **kw):
            if os.path.realpath(path) == os.path.realpath(bad_dir):
                raise OSError(13, "Permission denied")
            return real_rmtree(path, *a, **kw)

        backend = heroic.HeroicGogBackend()
        with mock.patch.object(heroic.shutil, "rmtree", side_effect=flaky_rmtree):
            result = backend.remove(["good_game", "bad_game"])

        self.assertFalse(result.ok)
        self.assertEqual(result.failed_ids, ["bad_game"])

        # Basarili oyunun klasoru GERCEKTEN silindi.
        self.assertFalse(os.path.isdir(good_dir))
        # Basarisiz oyunun klasoru/verisi KORUNDU.
        self.assertTrue(os.path.isdir(bad_dir))
        self.assertTrue(os.path.isfile(marker))

        # installed.json gercekligi yansitiyor: basarili oyun listeden
        # cikti, basarisiz olan HALA listede ("kurulu" kaldi).
        with open(self.info_path, encoding="utf-8") as f:
            data = json.load(f)
        remaining_names = {e["appName"] for e in data["installed"]}
        self.assertEqual(remaining_names, {"bad_game"})


if __name__ == "__main__":
    unittest.main()
