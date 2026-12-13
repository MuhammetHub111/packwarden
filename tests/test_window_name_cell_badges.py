"""window.py:MainWindow._draw_name_cell - "Ad" sütununda, bir paketin
install_path_missing/extra_locations durumuna göre doğru küçük rozet
listesinin (badges) packagetable.py'nin draw_icon_and_text_cell()'ine
iletilmesi.

Gerçek cairo/Pango çizimine hiç girilmiyor - PackageTableArea'nın
yerine, çağrıyı sadece KAYDEDEN sahte bir "table" nesnesi geçiriliyor
(tıpkı test_window_launch_argv.py'deki _FakeWindow deseni gibi, UNBOUND
metod çağrısıyla). Bu, gerçek bir GTK penceresi/ekranı hiç gerektirmez.

Çalıştırma (window.py gi.repository import ettiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_window_name_cell_badges -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller import window  # noqa: E402
from bulkuninstaller.backends.base import Package  # noqa: E402


def _pkg(**overrides):
    base = dict(id="x", name="X", version="1.0", size=0, description="", source="lutris")
    base.update(overrides)
    return Package(**base)


class _Item:
    def __init__(self, pkg):
        self.pkg = pkg


class _RecordingTable:
    """draw_icon_and_text_cell()'in gerçek çizim YAPMADAN, sadece hangi
    badges listesiyle çağrıldığını kaydeden sahtesi."""

    def __init__(self):
        self.calls = []

    def draw_icon_and_text_cell(self, cr, x, y, w, h, icon_ref, text, *,
                                 selected=False, badges=None):
        self.calls.append({"icon_ref": icon_ref, "text": text, "badges": badges or []})


class _FakeWindow:
    def _icon_name_for(self, pkg):
        return ""


def _badges_for(pkg):
    table = _RecordingTable()
    window.MainWindow._draw_name_cell(
        _FakeWindow(), table, None, None, _Item(pkg), 0, 0, 200, 44, False
    )
    return table.calls[0]["badges"]


class NameCellBadgeTests(unittest.TestCase):
    def test_ordinary_package_has_no_badges(self):
        self.assertEqual(_badges_for(_pkg()), [])

    def test_missing_install_path_gets_the_warning_badge(self):
        badges = _badges_for(_pkg(install_path_missing=True))
        self.assertEqual(badges, ["dialog-warning-symbolic"])

    def test_extra_locations_get_the_info_badge(self):
        badges = _badges_for(_pkg(extra_locations=[{"name": "Among Us"}]))
        self.assertEqual(badges, ["dialog-information-symbolic"])

    def test_both_conditions_show_both_badges_in_a_stable_order(self):
        badges = _badges_for(_pkg(
            install_path_missing=True,
            extra_locations=[{"name": "Among Us"}, {"name": "Fortnite"}],
        ))
        self.assertEqual(badges, ["dialog-warning-symbolic", "dialog-information-symbolic"])

    def test_unaffected_packages_from_other_sources_also_have_no_badges(self):
        # extra_locations/install_path_missing bugune kadar sadece
        # lutris.py'de dolduruluyor ama alanlar Package'in genel bir
        # parcasi - baska bir kaynaktan gelen sıradan bir paket icin de
        # varsayilan bos/False oldugunu dogrulamak regresyon acisindan
        # faydali.
        self.assertEqual(_badges_for(_pkg(source="pacman")), [])

    def test_the_name_text_and_icon_ref_are_still_passed_through_unchanged(self):
        table = _RecordingTable()
        pkg = _pkg(name="Among Us", install_path_missing=True)
        window.MainWindow._draw_name_cell(
            _FakeWindow(), table, None, None, _Item(pkg), 0, 0, 200, 44, True
        )
        call = table.calls[0]
        self.assertEqual(call["text"], "Among Us")
        self.assertEqual(call["icon_ref"], "")


if __name__ == "__main__":
    unittest.main()
