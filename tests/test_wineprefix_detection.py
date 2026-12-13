"""games/_wineprefix.py - Wine öneklerindeki dosdevices/ sürücü harfi
bağlarının okunması ve sınıflandırılması.

Hiçbir gerçek Wine önekine ya da gerçek kullanıcı verisine dokunulmaz -
tüm önekler/sembolik bağlar geçici (tempfile) dizinlerde bu testler
tarafından kurulur ve temizlenir. `os.stat` sadece "farklı disk/bölüm"
senaryosunu (ör. /mnt vs /mnt/D) sahte st_dev değerleriyle simüle etmek
için seçici olarak taklit edilir - gerçek bir ikinci disk gerekmez.

Çalıştırma (paket __init__.py zinciri üzerinden geldiği için ana
sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_wineprefix_detection -v
"""

import os
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import _wineprefix  # noqa: E402
from bulkuninstaller.games._wineprefix import MappingKind  # noqa: E402


def _make_prefix(root: str) -> str:
    """root altında dosdevices/ ve drive_c/ bulunan minimal, gerçek
    bir Wine öneki iskeleti kurar, öneğin kendi yolunu döner."""
    prefix = os.path.join(root, "prefix")
    os.makedirs(os.path.join(prefix, "dosdevices"))
    os.makedirs(os.path.join(prefix, "drive_c"))
    return prefix


class IsWinePrefixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_real_prefix_skeleton_is_recognized(self):
        prefix = _make_prefix(self.tmp.name)
        self.assertTrue(_wineprefix.is_wine_prefix(prefix))

    def test_a_plain_directory_is_not_a_prefix(self):
        plain = os.path.join(self.tmp.name, "plain")
        os.makedirs(plain)
        self.assertFalse(_wineprefix.is_wine_prefix(plain))

    def test_missing_directory_is_not_a_prefix(self):
        self.assertFalse(
            _wineprefix.is_wine_prefix(os.path.join(self.tmp.name, "nope"))
        )


class OwnDeviceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_existing_path_returns_real_path_and_a_device_id(self):
        result = _wineprefix._own_device(self.tmp.name)
        self.assertIsNotNone(result)
        real, dev = result
        self.assertEqual(real, os.path.realpath(self.tmp.name))
        self.assertIsInstance(dev, int)

    def test_missing_path_returns_none_instead_of_raising(self):
        missing = os.path.join(self.tmp.name, "does", "not", "exist")
        self.assertIsNone(_wineprefix._own_device(missing))


class ResolveSymlinkTargetTests(unittest.TestCase):
    """_resolve_symlink_target()'in göreli hedefleri CWD'ye değil,
    bağın KENDİ dizinine göre çözdüğünü kanıtlayan testler - CWD'yi
    değiştiren her test, sonucu ne olursa olsun eski CWD'yi geri
    yükler (addCleanup ile, assert'ler patlasa bile çalışır)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._original_cwd = os.getcwd()
        self.addCleanup(os.chdir, self._original_cwd)

    def test_relative_target_resolved_against_dosdevices_dir_not_cwd(self):
        prefix = _make_prefix(self.tmp.name)
        link_path = os.path.join(prefix, "dosdevices", "c:")
        os.symlink(os.path.join("..", "drive_c"), link_path)

        unrelated = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, unrelated, ignore_errors=True)
        os.chdir(unrelated)  # dosdevices'tan TAMAMEN farklı bir dizin

        resolved = _wineprefix._resolve_symlink_target(link_path)
        self.assertEqual(resolved, os.path.normpath(os.path.join(prefix, "drive_c")))

    def test_absolute_target_is_returned_unchanged(self):
        prefix = _make_prefix(self.tmp.name)
        target_dir = os.path.join(self.tmp.name, "elsewhere")
        os.makedirs(target_dir)
        link_path = os.path.join(prefix, "dosdevices", "x:")
        os.symlink(target_dir, link_path)
        self.assertEqual(_wineprefix._resolve_symlink_target(link_path), target_dir)


class ListDriveMappingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_relative_and_absolute_links_are_both_resolved(self):
        prefix = _make_prefix(self.tmp.name)
        dosdevices = os.path.join(prefix, "dosdevices")
        os.symlink(os.path.join("..", "drive_c"), os.path.join(dosdevices, "c:"))
        other = os.path.join(self.tmp.name, "other_disk")
        os.makedirs(other)
        os.symlink(other, os.path.join(dosdevices, "w:"))

        mappings = _wineprefix.list_drive_mappings(prefix)
        self.assertEqual(mappings["c:"], os.path.realpath(os.path.join(prefix, "drive_c")))
        self.assertEqual(mappings["w:"], os.path.realpath(other))

    def test_non_symlink_entries_are_skipped(self):
        prefix = _make_prefix(self.tmp.name)
        dosdevices = os.path.join(prefix, "dosdevices")
        with open(os.path.join(dosdevices, ".lock"), "w", encoding="utf-8") as f:
            f.write("")
        mappings = _wineprefix.list_drive_mappings(prefix)
        self.assertNotIn(".lock", mappings)

    def test_broken_symlink_is_still_resolved_best_effort_not_skipped(self):
        # os.path.realpath varsayılan olarak var olmayan bir hedefi de
        # çözer (strict=False) - list_drive_mappings() bunu FİLTRELEMEZ,
        # "var mı" sorusunu bilerek classify_path()'e bırakır.
        prefix = _make_prefix(self.tmp.name)
        dosdevices = os.path.join(prefix, "dosdevices")
        os.symlink(
            os.path.join(self.tmp.name, "hic-var-olmayan-hedef"),
            os.path.join(dosdevices, "b:"),
        )
        mappings = _wineprefix.list_drive_mappings(prefix)
        self.assertIn("b:", mappings)
        self.assertFalse(os.path.exists(mappings["b:"]))

    def test_self_referential_symlink_cycle_does_not_hang_or_crash(self):
        prefix = _make_prefix(self.tmp.name)
        dosdevices = os.path.join(prefix, "dosdevices")
        loop_path = os.path.join(dosdevices, "loop:")
        os.symlink("loop:", loop_path)  # kendi kendine döngü
        try:
            mappings = _wineprefix.list_drive_mappings(prefix)
        except OSError:
            self.fail("döngüsel sembolik bağ list_drive_mappings()'i çökertmemeli")
        # Sonuç içeriği realpath'in döngü-durdurma davranışının detayı -
        # burada tek önemli şey, fonksiyonun hiç çökmeden/asılmadan dönmesi.
        self.assertIsInstance(mappings, dict)

    def test_missing_dosdevices_directory_returns_empty_dict(self):
        plain = os.path.join(self.tmp.name, "not-a-prefix")
        os.makedirs(plain)
        self.assertEqual(_wineprefix.list_drive_mappings(plain), {})


class ClassifyPathOrderingTests(unittest.TestCase):
    """Madde 4: kritik dizin ve kök eşlemesi istisnası, st_dev
    karşılaştırmasından ÖNCE uygulanmalı - bu testler os.stat'ı
    "çağrılırsa test patlasın" şeklinde taklit ederek sırayı kanıtlar."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_root_is_classified_without_ever_calling_stat(self):
        with mock.patch("os.stat", side_effect=AssertionError("stat çağrılmamalıydı")):
            self.assertEqual(_wineprefix.classify_path(0, "/"), MappingKind.ROOT)

    def test_critical_home_directory_wins_even_if_device_would_differ(self):
        fake_home = os.path.join(self.tmp.name, "fake-home")
        os.makedirs(fake_home)
        with mock.patch.dict(os.environ, {"HOME": fake_home}):
            with mock.patch(
                "os.stat", side_effect=AssertionError("stat çağrılmamalıydı")
            ):
                result = _wineprefix.classify_path(0, fake_home)
        self.assertEqual(result, MappingKind.CRITICAL)

    def test_missing_path_is_reported_without_raising(self):
        missing = os.path.join(self.tmp.name, "yok", "boyle-bir-sey")
        self.assertEqual(_wineprefix.classify_path(0, missing), MappingKind.MISSING)

    def test_relative_chain_that_resolves_to_root_is_still_excluded(self):
        prefix = _make_prefix(self.tmp.name)
        dosdevices = os.path.join(prefix, "dosdevices")
        # "z: -> /" senaryosunun göreli biçimi: dosdevices'tan köke kadar
        # ".."lerle çıkan bir hedef.
        depth = len(os.path.normpath(dosdevices).strip(os.sep).split(os.sep))
        relative_to_root = os.path.join(*([".."] * depth)) if depth else "."
        os.symlink(relative_to_root, os.path.join(dosdevices, "z:"))

        mappings = _wineprefix.list_drive_mappings(prefix)
        self.assertEqual(mappings["z:"], os.path.sep)
        self.assertEqual(_wineprefix.classify_path(0, mappings["z:"]), MappingKind.ROOT)


class ClassifyPathDeviceComparisonTests(unittest.TestCase):
    """Madde 1/2: sınıflandırma sürücü haritasının KÖKÜNE değil, asıl
    ilgilenilen nihai (leaf) yola göre yapılmalı - "/mnt" prefix ile
    aynı cihazda olsa bile, onun ALTINDAKİ "/mnt/D" ayrı bir gerçek
    bağlama noktası (mount) olabilir ve bu, somut leaf path üzerinden
    ayrı değerlendirilmelidir."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _fake_mount_topology(self):
        # Gerçek bir ikinci disk KURMADAN, /mnt ve /mnt/D benzeri iki
        # gerçek (tempdir altında) dizin oluşturup os.stat'ı sadece bu
        # ikisi için sahte st_dev değerleriyle taklit ediyoruz - var
        # olma/realpath mekaniği gerçek kalıyor, sadece "hangi cihazda"
        # sorusunun cevabı taklit ediliyor.
        prefix = _make_prefix(self.tmp.name)
        mnt = os.path.join(self.tmp.name, "mnt")
        mnt_d = os.path.join(mnt, "D")
        os.makedirs(mnt_d)
        game_dir = os.path.join(mnt_d, "Fortnite")
        os.makedirs(game_dir)

        real_stat = os.stat
        dev_map = {
            os.path.realpath(prefix): 1,
            os.path.realpath(mnt): 1,  # /mnt KENDİSİ prefix ile AYNI cihaz
            os.path.realpath(mnt_d): 2,  # /mnt/D AYRI bir mount - FARKLI cihaz
            os.path.realpath(game_dir): 2,  # onun altındaki her şey miras alır
        }

        def fake_stat(path, *args, **kwargs):
            real = os.path.realpath(path)
            if real in dev_map:
                return SimpleNamespace(st_dev=dev_map[real])
            return real_stat(path, *args, **kwargs)

        return prefix, mnt, mnt_d, game_dir, fake_stat

    def test_leaf_under_a_nested_different_mount_is_external(self):
        prefix, mnt, mnt_d, game_dir, fake_stat = self._fake_mount_topology()
        with mock.patch("os.stat", side_effect=fake_stat):
            _real, prefix_dev = _wineprefix._own_device(prefix)
            result = _wineprefix.classify_path(prefix_dev, game_dir)
        self.assertEqual(result, MappingKind.EXTERNAL)

    def test_the_drive_roots_own_classification_is_not_reused_for_the_leaf(self):
        # Sürücü kökünün ("/mnt") KENDİ sınıflandırması SAME_DEVICE olsa
        # bile, bu sonuç leaf path ("/mnt/D/Fortnite") için asla
        # ödünç alınmamalı - ikisi ayrı ayrı sınıflandırılmalı.
        prefix, mnt, mnt_d, game_dir, fake_stat = self._fake_mount_topology()
        with mock.patch("os.stat", side_effect=fake_stat):
            _real, prefix_dev = _wineprefix._own_device(prefix)
            drive_root_result = _wineprefix.classify_path(prefix_dev, mnt)
            leaf_result = _wineprefix.classify_path(prefix_dev, game_dir)
        self.assertEqual(drive_root_result, MappingKind.SAME_DEVICE)
        self.assertEqual(leaf_result, MappingKind.EXTERNAL)
        self.assertNotEqual(drive_root_result, leaf_result)

    def test_same_device_path_is_classified_as_same_device(self):
        prefix, mnt, mnt_d, game_dir, fake_stat = self._fake_mount_topology()
        with mock.patch("os.stat", side_effect=fake_stat):
            _real, prefix_dev = _wineprefix._own_device(prefix)
            result = _wineprefix.classify_path(prefix_dev, mnt)
        self.assertEqual(result, MappingKind.SAME_DEVICE)


class RmtreeToctouSafetyTests(unittest.TestCase):
    def test_reports_true_when_the_platform_implementation_is_safe(self):
        with mock.patch.object(shutil.rmtree, "avoids_symlink_attacks", True):
            self.assertTrue(_wineprefix.rmtree_is_toctou_safe())

    def test_reports_false_when_the_platform_implementation_is_unsafe(self):
        with mock.patch.object(shutil.rmtree, "avoids_symlink_attacks", False):
            self.assertFalse(_wineprefix.rmtree_is_toctou_safe())

    def test_reflects_the_real_value_on_this_machine_without_hardcoding(self):
        # Gercek, mock'lanmamis deger - bu gelistirme makinesinde (Linux,
        # dir_fd destekli) dogrulandi ama fonksiyonun KENDISI platforma
        # gore degisen gercek degeri birebir yansitiyor, sabit degil.
        self.assertEqual(
            _wineprefix.rmtree_is_toctou_safe(), shutil.rmtree.avoids_symlink_attacks
        )


if __name__ == "__main__":
    unittest.main()
