"""removal.py:RemovalWindow - Epic manifestinden tespit edilen ek oyun
konumlarının (Package.extra_locations), kaldırma onay ekranında SADECE
bilgilendirme amacıyla gösterilmesi ve kaldırma hedeflerine HİÇ
girmemesi.

Kök neden/tasarım: extra_locations için hiçbir onay kutusu (checkbox)
oluşturulmuyor ve `self._game_folder_checks`'e hiç eklenmiyor - bu
liste `_start()`'ın silme hedeflerini belirlemek için okuduğu TEK
yer (bkz. games/lutris.py Faz 2 entegrasyonu ve removal.py'nin mevcut
"Game folders to delete" bölümü). Bu testler hem görüntüleme hem de bu
ayrımın GERÇEKTEN korunduğunu doğruluyor.

Gerçek Lutris/Epic kurulumuna hiç dokunulmaz - sahte bir backend
(_ScriptedBackend) ve gerçek ama izole Package nesneleri kullanılıyor;
desen test_removal_game_folder_confirmation.py ile birebir aynı.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_removal_extra_locations_display -v
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from bulkuninstaller.backends.base import Package, RemoveResult  # noqa: E402
from bulkuninstaller import removal  # noqa: E402
from bulkuninstaller.i18n import _  # noqa: E402

_EXPANDER_TITLE = _("Additional game locations detected")


def _pkg(**overrides):
    base = dict(
        id="1", name="Epic Games Store", version="", size=0, description="",
        source="lutris", install_path="/home/user/Games/epic-games-store",
    )
    base.update(overrides)
    return Package(**base)


class _Item:
    def __init__(self, pkg):
        self.pkg = pkg


class _ImmediateThread:
    def __init__(self, target=None, daemon=None):
        self._target = target

    def start(self):
        self._target()


class _ScriptedBackend:
    def __init__(self, backend_id, display_name, result):
        self.id = backend_id
        self.display_name = display_name
        self._result = result
        self.calls = []

    def remove(self, ids):
        self.calls.append(list(ids))
        return self._result


def _make_window(pkgs, backends):
    main_win = Gtk.Window()
    main_win._backends = backends
    main_win._launcher_map = {}
    return removal.RemovalWindow(main_win, [_Item(p) for p in pkgs])


def _find_expander_with_title(win, title) -> Adw.ExpanderRow | None:
    child = win._list_box.get_first_child()
    while child is not None:
        if isinstance(child, Adw.ExpanderRow) and child.get_title() == title:
            return child
        child = child.get_next_sibling()
    return None


def _find_all_action_rows(widget) -> list:
    """Bir widget ağacını (ExpanderRow'un iç kutusu/revealer/listbox gibi
    kütüphane-içi bileşenleri DAHİL) baştan sona dolaşıp tüm
    Adw.ActionRow örneklerini bulur - get_first_child()/get_next_sibling()
    her GtkWidget için geçerli, genel bir API, ExpanderRow'un özel bir
    "satırları listele" metodu olmamasının önüne geçiyor."""
    found = []
    # Adw.ExpanderRow bu libadwaita sürümünde Adw.ActionRow'un bir alt
    # sınıfı - kendisini de saymamak için ayrıca dışlanıyor, yoksa
    # dışardaki ExpanderRow'un KENDİ başlığı da yanlışlıkla bir "satır"
    # gibi görünürdü.
    if isinstance(widget, Adw.ActionRow) and not isinstance(widget, Adw.ExpanderRow):
        found.append(widget)
    child = widget.get_first_child()
    while child is not None:
        found.extend(_find_all_action_rows(child))
        child = child.get_next_sibling()
    return found


class ExtraLocationsDisplayTestsBase(unittest.TestCase):
    def setUp(self):
        self.close_running_patcher = mock.patch(
            "bulkuninstaller.removal.usage.close_running", return_value=False
        )
        self.close_running_patcher.start()
        self.addCleanup(self.close_running_patcher.stop)

        self.thread_patcher = mock.patch(
            "bulkuninstaller.removal.threading.Thread",
            side_effect=lambda target=None, daemon=None: _ImmediateThread(target),
        )
        self.thread_patcher.start()
        self.addCleanup(self.thread_patcher.stop)

        self.idle_add_patcher = mock.patch("bulkuninstaller.removal.GLib.idle_add")
        self.idle_add_patcher.start()
        self.addCleanup(self.idle_add_patcher.stop)

    def _clear_leftover_checks(self, win):
        win._checks = []


class NoExtraLocationsTests(ExtraLocationsDisplayTestsBase):
    def test_no_expander_is_created_when_there_are_no_extra_locations(self):
        pkg = _pkg(extra_locations=[])
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])
        self.assertIsNone(
            _find_expander_with_title(win, _EXPANDER_TITLE)
        )


class SectionIsInformationalOnlyTests(ExtraLocationsDisplayTestsBase):
    def test_single_extra_location_appears_with_no_checkbox(self):
        pkg = _pkg(extra_locations=[{
            "name": "Among Us", "path": "/mnt/D/123/AmongUs",
            "reported_size": 1170142844,
        }])
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])

        expander = _find_expander_with_title(win, _EXPANDER_TITLE)
        self.assertIsNotNone(expander)
        # Bu bölümdeki HİÇBİR satır self._game_folder_checks'e eklenmedi -
        # yani _start()'ın okuduğu silme onay listesinde hiç yer almıyor.
        confirmable_names = {pkg.name for _check, pkg in win._game_folder_checks}
        self.assertNotIn("Among Us", confirmable_names)

    def test_multiple_extra_locations_are_all_listed(self):
        pkg = _pkg(extra_locations=[
            {"name": "Among Us", "path": "/mnt/D/AmongUs", "reported_size": 100},
            {"name": "Fortnite", "path": "/mnt/D/Fortnite", "reported_size": 200},
        ])
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])

        expander = _find_expander_with_title(win, _EXPANDER_TITLE)
        self.assertIsNotNone(expander)
        # Adw.ExpanderRow kendi başlığını İÇERİDE de bir ActionRow-benzeri
        # başlık satırı olarak taşıyor - gerçek alt satırları ayırmak için
        # bu kendi başlığıyla eşleşen satır dışarıda tutuluyor.
        rows = [
            row for row in _find_all_action_rows(expander)
            if row.get_title() != expander.get_title()
        ]
        titles = {row.get_title() for row in rows}
        self.assertEqual(titles, {"Among Us", "Fortnite"})
        subtitles = {row.get_subtitle() for row in rows}
        self.assertEqual(subtitles, {"/mnt/D/AmongUs", "/mnt/D/Fortnite"})

    def test_long_name_and_deep_path_do_not_crash_row_creation(self):
        long_name = "Çok Uzun Bir Oyun Adı " * 8
        long_path = "/mnt/D/" + "/".join(["çok", "derin", "klasör"] * 15)
        pkg = _pkg(extra_locations=[{
            "name": long_name, "path": long_path, "reported_size": 5,
        }])
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])  # çökmemeli
        self.assertIsNotNone(
            _find_expander_with_title(win, _EXPANDER_TITLE)
        )


class ExtraLocationsNeverReachRemovalTests(ExtraLocationsDisplayTestsBase):
    def test_extra_location_paths_never_appear_in_any_backend_remove_call(self):
        pkg = _pkg(
            id="1", name="Epic Games Store",
            install_path="/home/user/Games/epic-games-store",
            extra_locations=[{
                "name": "Among Us", "path": "/mnt/D/123/AmongUs",
                "reported_size": 1170142844,
            }],
        )
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])
        self._clear_leftover_checks(win)
        # Ana Wine öneği kurulum klasörü onay kutusu BİLEREK dokunulmadan
        # bırakılıyor (varsayılan: işaretsiz) - yine de extra_locations'ın
        # backend.remove() çağrısına HİÇ karışmadığını kanıtlamak için asıl
        # paket id'si zaten kaldırmaya gönderiliyor mu diye bakıyoruz.
        win._start(backup_base=None)

        for call_ids in backend.calls:
            for extra in pkg.extra_locations:
                self.assertNotIn(extra["path"], call_ids)
                self.assertNotIn(extra["name"], call_ids)

    def test_the_main_package_id_is_still_removed_normally(self):
        # extra_locations bulunması, ana Lutris kaydının KENDİ normal
        # kaldırma akışını (install_path onaylanırsa) hiç değiştirmemeli.
        pkg = _pkg(
            id="1", install_path="",  # install_path boş -> onay gerektirmiyor
            extra_locations=[{"name": "Among Us", "path": "/mnt/D/AmongUs",
                               "reported_size": 1}],
        )
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])
        self._clear_leftover_checks(win)
        win._start(backup_base=None)
        self.assertEqual(backend.calls, [["1"]])


if __name__ == "__main__":
    unittest.main()
