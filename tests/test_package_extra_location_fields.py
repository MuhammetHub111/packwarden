"""backends/base.py:Package - Faz 2'de eklenen `extra_locations` ve
`install_path_missing` alanlarının geriye uyumluluğu.

Bu iki alan, Wine içinde çalışan bir yükleyicinin (ör. Epic Games
Launcher) kendi defterine göre tespit edilen ek bilgiyi taşır - hiçbir
mevcut Package tüketicisini (packagetable.py, window.py, removal.py,
diğer backend'ler) bozmamalı, çünkü HEPSİ varsayılanlı ve dataclass'ın
SONUNA eklendi. Bu dosya, projedeki TÜM `Package(...)` çağrı
yerlerinin (grep ile doğrulandı) anahtar kelime argümanı kullandığını,
bu yüzden pozisyonel argüman sırasının hiç bozulmadığını varsayımdan
çıkarıp test ediyor.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_package_extra_location_fields -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.backends.base import Package  # noqa: E402


def _pkg(**overrides):
    base = dict(id="x", name="X", version="1.0", size=0, description="", source="test")
    base.update(overrides)
    return Package(**base)


class DefaultValueTests(unittest.TestCase):
    def test_extra_locations_defaults_to_an_empty_list(self):
        self.assertEqual(_pkg().extra_locations, [])

    def test_install_path_missing_defaults_to_false(self):
        self.assertFalse(_pkg().install_path_missing)

    def test_default_extra_locations_lists_are_not_shared_between_instances(self):
        # field(default_factory=list) olmadan tüm Package'lar AYNI listeyi
        # paylaşırdı - biri değiştirince hepsi değişirdi.
        a, b = _pkg(), _pkg()
        a.extra_locations.append({"name": "x"})
        self.assertEqual(b.extra_locations, [])


class BackwardCompatibilityTests(unittest.TestCase):
    def test_existing_keyword_only_construction_is_unaffected(self):
        # Projedeki HER gerçek Package(...) çağrısı keyword argümanlarla
        # kuruluyor (games/lutris.py, heroic.py, steam.py, backends/*.py) -
        # yeni alanlar hiçbirini etkilemez.
        pkg = Package(
            id="1", name="Test", version="1.0", size=100,
            description="", source="pacman", publisher="Someone",
        )
        self.assertEqual(pkg.extra_locations, [])
        self.assertFalse(pkg.install_path_missing)

    def test_equality_between_two_otherwise_identical_packages_still_holds(self):
        self.assertEqual(_pkg(), _pkg())

    def test_str_field_normalization_is_unaffected_by_the_new_fields(self):
        # __post_init__'in _STR_FIELDS listesi değişmedi - yeni alanlar
        # orada DEĞİL, bu yüzden normalize edilmemeliler (zaten list/bool).
        pkg = _pkg(extra_locations=[{"name": "A"}], install_path_missing=True)
        self.assertEqual(pkg.extra_locations, [{"name": "A"}])
        self.assertTrue(pkg.install_path_missing)


if __name__ == "__main__":
    unittest.main()
