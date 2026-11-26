"""unused.py: last_used_map() - find_package_leftovers()'ın paket başına
AYRI AYRI çağrılmasından kaynaklanan gereksiz, tekrarlı disk okumasını
doğrular ve giderir.

Bu dosyanın VAR OLMA SEBEBİ: kod denetimi sırasında bulunan bir
performans sorunu - last_used(pkg) her çağrıldığında
find_package_leftovers([pkg]) çağrılıyor, bu da LEFTOVER_CATEGORIES'
teki (~/.config, ~/.cache, ~/.local/share, ~/.local/state) birkaç
SABİT dizini os.listdir() ile yeniden listeliyor - bu dizinlerin
içeriği hangi paketin sorgulandığından TAMAMEN BAĞIMSIZ, yani N paket
için N kez aynı listeleme tekrarlanıyordu. last_used_map(), bir
dizin-listesi önbelleğini tüm paketler arasında paylaşarak bu
tekrarı ortadan kaldırıyor - DAVRANIŞ (hangi kalıntılar bulunduğu,
hangi zaman damgasının döndüğü) birebir AYNI kalmalı.

Gerçek kullanıcı dizinine HİÇ dokunulmaz - `os.path.expanduser` sahte
bir ev dizinine yönlendirilir.

Çalıştırma:
    PYTHONPATH=src python3 -m unittest tests.test_unused_last_used_batching -v
"""

import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller import unused  # noqa: E402
from bulkuninstaller.backends.base import Package  # noqa: E402

_real_expanduser = os.path.expanduser
_real_listdir = os.listdir


def _fake_expanduser(fake_home):
    def expand(path):
        if path == "~":
            return fake_home
        if path.startswith("~/"):
            return os.path.join(fake_home, path[2:])
        return _real_expanduser(path)
    return expand


def _pkg(source, name):
    return Package(
        id=name, name=name, version="1.0", size=0, description="", source=source,
    )


class LastUsedMapMatchesPerPackageResultsTests(unittest.TestCase):
    """Toplu hesaplamanın, tekil last_used() çağrılarıyla BİREBİR aynı
    sonucu verdiğini doğrular - performans düzeltmesi davranışı
    değiştirmemeli."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        for sub in (".config", ".cache", ".local/share", ".local/state"):
            os.makedirs(os.path.join(self.home, sub), exist_ok=True)
        # "foo" paketi için ~/.config/foo var, belirli bir mtime'a sahip.
        self.foo_dir = os.path.join(self.home, ".config", "foo")
        os.makedirs(self.foo_dir)
        self.foo_mtime = time.time() - 1000
        os.utime(self.foo_dir, (self.foo_mtime, self.foo_mtime))
        # "bar" paketinin hiçbir kalıntısı yok.
        self.patcher = mock.patch(
            "os.path.expanduser", side_effect=_fake_expanduser(self.home)
        )
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def test_batched_and_individual_results_are_identical(self):
        packages = [_pkg("pacman", "foo"), _pkg("pacman", "bar")]

        individual = {
            id(pkg): unused.last_used(pkg) for pkg in packages
        }
        batched = unused.last_used_map(packages)

        self.assertEqual(batched, individual)
        self.assertIsNotNone(batched[id(packages[0])])
        self.assertAlmostEqual(
            batched[id(packages[0])], self.foo_mtime, delta=2
        )
        self.assertIsNone(batched[id(packages[1])])


class LastUsedMapAvoidsRedundantDirectoryListingsTests(unittest.TestCase):
    """Asıl performans iddiası: last_used_map(), sabit kategori
    dizinlerini paket sayısı kadar değil, bir kez listelemeli."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        for sub in (".config", ".cache", ".local/share", ".local/state"):
            os.makedirs(os.path.join(self.home, sub), exist_ok=True)
        self.patcher = mock.patch(
            "os.path.expanduser", side_effect=_fake_expanduser(self.home)
        )
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def _count_listdir_calls(self, func):
        calls = {"n": 0}

        def counting_listdir(path):
            calls["n"] += 1
            return _real_listdir(path)

        with mock.patch("os.listdir", side_effect=counting_listdir):
            func()
        return calls["n"]

    def test_batch_path_lists_each_category_directory_only_once(self):
        packages = [_pkg("pacman", f"pkg{i}") for i in range(10)]

        batched_calls = self._count_listdir_calls(
            lambda: unused.last_used_map(packages)
        )
        individual_calls = self._count_listdir_calls(
            lambda: [unused.last_used(pkg) for pkg in packages]
        )

        # 4 sabit kategori dizini var (LEFTOVER_CATEGORIES) - toplu
        # hesaplama bunları TOPLAM bir kez listelemeli (paket sayısından
        # bağımsız); tekil çağrı yöntemi ise paket başına tekrar eder.
        self.assertEqual(batched_calls, 4)
        self.assertEqual(individual_calls, 4 * len(packages))
        self.assertLess(batched_calls, individual_calls)


if __name__ == "__main__":
    unittest.main()
