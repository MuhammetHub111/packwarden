"""window.py:MainWindow._properties_body - "Özellikler" penceresinde
eksik kurulum yolu uyarısının ve Epic manifestinden tespit edilen ek
oyun konumlarının metne eklenmesi.

Gerçek bir Adw.AlertDialog/GTK penceresi hiç kurulmuyor - saf metin
üreten `_properties_body()`, sadece `_category_for()` ihtiyacını
karşılayan hafif bir sahte "self" ile UNBOUND çağrılıyor (tıpkı
test_window_launch_argv.py'deki desen).

Beklenen metinler `i18n._()` ÜZERİNDEN karşılaştırılıyor (çıplak
İngilizce literal DEĞİL) - bu makinenin ortam dili Türkçe olduğunda
(bkz. i18n.py:_detect_lang) gerçek çıktı Türkçe oluyor; `_()` ile
sarmalamak testi dilden bağımsız, gerçek çalışma zamanı davranışına
sadık tutuyor (bkz. tests/test_removal_on_done_messages.py'deki aynı
desen).

Çalıştırma (window.py gi.repository import ettiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_properties_extra_locations -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller import window  # noqa: E402
from bulkuninstaller.backends.base import Package  # noqa: E402
from bulkuninstaller.i18n import _  # noqa: E402


def _pkg(**overrides):
    base = dict(
        id="1", name="Epic Games Store", version="", size=0, description="",
        source="lutris", install_path="/home/user/Games/epic-games-store",
    )
    base.update(overrides)
    return Package(**base)


class _FakeWindow:
    _INSTALL_REASON_LABELS = {}

    def _category_for(self, _pkg):
        return "Game"


def _body(pkg, license_display=""):
    return window.MainWindow._properties_body(_FakeWindow(), pkg, license_display)


_MISSING_PATH_TEXT = _(
    "The recorded install directory was not found. The game "
    "may have been moved or deleted."
)
_EXTRA_LOCATIONS_HEADING = _("Additional game locations detected")
_SOURCE_NOTE = _(
    "This information comes from the Epic Games Launcher "
    "manifest, not a real disk scan."
)
_REPORTED_SIZE_LABEL = _("Reported size")


class NoExtraInformationTests(unittest.TestCase):
    def test_an_ordinary_package_s_body_has_no_extra_blocks(self):
        body = _body(_pkg())
        self.assertNotIn(_EXTRA_LOCATIONS_HEADING, body)
        self.assertNotIn(_MISSING_PATH_TEXT, body)


class MissingPathWarningTests(unittest.TestCase):
    def test_the_exact_required_warning_sentence_is_present(self):
        body = _body(_pkg(install_path_missing=True))
        self.assertIn(_MISSING_PATH_TEXT, body)

    def test_warning_is_absent_when_the_path_is_not_missing(self):
        body = _body(_pkg(install_path_missing=False))
        self.assertNotIn(_MISSING_PATH_TEXT, body)


class ExtraLocationsTests(unittest.TestCase):
    def test_a_single_epic_game_is_listed_with_name_path_and_reported_size(self):
        pkg = _pkg(extra_locations=[{
            "name": "Among Us",
            "path": "/mnt/D/123/AmongUs",
            "exists": True,
            "classification": "external",
            "reported_size": 1170142844,
            "source": "epic-manifest",
        }])
        body = _body(pkg)
        self.assertIn(_EXTRA_LOCATIONS_HEADING, body)
        self.assertIn("Among Us", body)
        self.assertIn("/mnt/D/123/AmongUs", body)
        self.assertIn("1.2 GB", body)  # format_size(1170142844)
        # Epic'in bildirdigi deger GERCEK disk boyutuymus gibi
        # ETIKETLENMEMELI - "Bildirilen boyut" etiketi kullanilmali.
        self.assertIn(_REPORTED_SIZE_LABEL, body)
        self.assertIn(_SOURCE_NOTE, body)

    def test_multiple_epic_games_are_all_listed(self):
        pkg = _pkg(extra_locations=[
            {"name": "Among Us", "path": "/mnt/D/AmongUs", "reported_size": 100},
            {"name": "Fortnite", "path": "/mnt/D/Fortnite", "reported_size": 200},
        ])
        body = _body(pkg)
        self.assertIn("Among Us", body)
        self.assertIn("Fortnite", body)
        self.assertIn("/mnt/D/AmongUs", body)
        self.assertIn("/mnt/D/Fortnite", body)

    def test_both_missing_path_and_extra_locations_appear_together(self):
        pkg = _pkg(
            install_path_missing=True,
            extra_locations=[{"name": "Among Us", "path": "/mnt/D/AmongUs",
                               "reported_size": 100}],
        )
        body = _body(pkg)
        self.assertIn(_MISSING_PATH_TEXT, body)
        self.assertIn("Among Us", body)
        self.assertIn(_EXTRA_LOCATIONS_HEADING, body)

    def test_a_missing_reported_size_shows_a_dash_not_zero_or_a_crash(self):
        pkg = _pkg(extra_locations=[{"name": "X", "path": "/mnt/X", "reported_size": None}])
        body = _body(pkg)
        self.assertIn("—", body)

    def test_long_name_and_deep_path_are_preserved_verbatim(self):
        long_name = "Çok Uzun Bir Oyun Adı " * 6
        long_path = "/mnt/D/" + "/".join(["çok", "derin", "bir", "klasör"] * 10)
        pkg = _pkg(extra_locations=[{
            "name": long_name, "path": long_path, "reported_size": 5,
        }])
        body = _body(pkg)
        self.assertIn(long_name, body)
        self.assertIn(long_path, body)


if __name__ == "__main__":
    unittest.main()
