"""Faz 6B - "lutris-epic" kaynaklı paketlerin, window.py'nin mevcut,
JENERİK sınıflandırma/gösterim mantığıyla (hiçbir kod değişikliği
gerekmeden) doğru çalıştığının doğrulanması: ikon, "uygulama" filtresi,
kategori, ve Özellikler penceresinde "Bildirilen boyut" satırı.

Gerçek GTK penceresi kurulmadan, sadece bu metodların UNBOUND
çağrılmasıyla test ediliyor (test_window_name_cell_badges.py ile aynı
desen).

Çalıştırma (window.py gi.repository import ettiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_lutris_epic_ui_integration -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller import window  # noqa: E402
from bulkuninstaller.backends.base import Package  # noqa: E402
from bulkuninstaller.i18n import _  # noqa: E402


def _epic_pkg(**overrides):
    base = dict(
        id="1:app-amongus", name="Among Us", version="", size=0,
        description="", source="lutris-epic", install_path="/mnt/D/123/AmongUs",
        publisher="Epic Games Store (Lutris)",
    )
    base.update(overrides)
    return Package(**base)


class _BareFakeWindow:
    """Bu üç fonksiyon için "lutris"-önekli kaynaklar hiçbir ek
    özniteliğe dokunmadan erken dönüyor - bu yüzden fake'in BOŞ
    olabildiğini kanıtlamak bilinçli bir seçim (jenerik mantığın
    gerçekten "lutris-epic" için hiç özelleştirme gerektirmediğini
    doğruluyor)."""


class IconAppFilterCategoryTests(unittest.TestCase):
    def test_icon_is_the_generic_games_icon(self):
        pkg = _epic_pkg()
        self.assertEqual(
            window.MainWindow._icon_name_for(_BareFakeWindow(), pkg),
            "applications-games",
        )

    def test_counts_as_an_app_for_the_apps_only_filter(self):
        pkg = _epic_pkg()
        self.assertTrue(window.MainWindow._is_app(_BareFakeWindow(), pkg))

    def test_category_is_game(self):
        pkg = _epic_pkg()
        self.assertEqual(
            window.MainWindow._category_for(_BareFakeWindow(), pkg), _("Game")
        )


class _FakePropertiesWindow:
    _INSTALL_REASON_LABELS = {}

    def _category_for(self, _pkg):
        return _("Game")


class PropertiesReportedSizeRowTests(unittest.TestCase):
    def _body(self, pkg):
        return window.MainWindow._properties_body(_FakePropertiesWindow(), pkg, "")

    def test_reported_size_appears_clearly_labeled_not_as_plain_size(self):
        pkg = _epic_pkg(size=0, reported_size=1170142844)
        body = self._body(pkg)
        self.assertIn(
            _("Reported size (from Epic Games Launcher, not measured)"), body
        )
        self.assertIn("1.2 GB", body)  # format_size(1170142844)

    def test_the_plain_size_row_is_absent_when_size_is_zero(self):
        pkg = _epic_pkg(size=0, reported_size=1170142844)
        body = self._body(pkg)
        # "Size:" satırı (ciplak, etiketsiz) hic gorunmemeli - sadece
        # acikca etiketlenmis "Bildirilen boyut" satiri olmali.
        self.assertNotIn(f"{_('Size')}:  ", body)

    def test_ordinary_packages_are_unaffected_by_the_new_row(self):
        pkg = Package(
            id="pkg", name="Normal Paket", version="1.0", size=1024,
            description="", source="pacman",
        )
        body = self._body(pkg)
        self.assertNotIn(
            _("Reported size (from Epic Games Launcher, not measured)"), body
        )
        self.assertIn(f"{_('Size')}:  1.0 KB", body)


class BackwardCompatibleDefaultsTests(unittest.TestCase):
    def test_reported_size_defaults_to_none(self):
        pkg = Package(
            id="x", name="X", version="1.0", size=0, description="", source="test",
        )
        self.assertIsNone(pkg.reported_size)

    def test_existing_keyword_construction_is_unaffected(self):
        pkg = Package(
            id="1", name="Test", version="1.0", size=100,
            description="", source="pacman", publisher="Someone",
        )
        self.assertIsNone(pkg.reported_size)
        self.assertEqual(pkg.extra_locations, [])
        self.assertFalse(pkg.install_path_missing)


if __name__ == "__main__":
    unittest.main()
