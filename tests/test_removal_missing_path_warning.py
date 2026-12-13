"""removal.py:RemovalWindow - Faz 4, Bulgu 2: `install_path_missing=True`
olan Lutris paketleri için kaldırma onay ekranında açık bir
bilgilendirme gösterilmesi.

Kök neden/istek: bir Lutris kaydının `directory`'si artık diskte yoksa
(disk bağlı olmayabilir YA DA oyun gerçekten taşınmış/silinmiş olabilir
- ikisi ayırt edilemez), kullanıcı bunu görmeden "Kaldır"a basarsa
`lutris.py:remove()` hiçbir dosyaya dokunmadan sessizce yalnızca pga.db
kaydını günceller. Bu test, bu durumun artık onay ekranında AÇIKÇA
belirtildiğini doğruluyor - metin diskin KESİNLİKLE bağlı olmadığını
iddia etmiyor ("olabilir" diyor), ve normal (yolu bulunan) paketlerde
hiç görünmüyor.

Gerçek Lutris kurulumuna hiç dokunulmaz - sahte bir backend
(_ScriptedBackend) ve gerçek ama izole Package nesneleri kullanılıyor.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_removal_missing_path_warning -v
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

_MISSING_PATH_WARNING = _(
    "The recorded install directory cannot currently "
    "be reached. The disk may not be connected, or "
    "the game may have been moved. If you continue, "
    "only the Lutris record will be removed — the "
    "game files will not be touched."
)


def _pkg(**overrides):
    base = dict(
        id="1", name="Taşınmış Oyun", version="", size=0, description="",
        source="lutris", install_path="/home/user/Games/MovedGame",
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


def _row_for(win, pkg_id):
    for check, pkg in win._game_folder_checks:
        if pkg.id == pkg_id:
            widget = check
            while widget is not None and not isinstance(widget, Adw.ActionRow):
                widget = widget.get_parent()
            return widget
    raise AssertionError(f"{pkg_id!r} icin satir bulunamadi")


class MissingPathWarningDisplayTests(unittest.TestCase):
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

    def test_missing_path_shows_the_exact_required_warning(self):
        pkg = _pkg(install_path_missing=True)
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])
        row = _row_for(win, "1")
        self.assertEqual(row.get_subtitle(), _MISSING_PATH_WARNING)

    def test_normal_installed_package_shows_its_real_path_not_the_warning(self):
        pkg = _pkg(install_path_missing=False, install_path="/home/user/Games/RealGame")
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])
        row = _row_for(win, "1")
        self.assertEqual(row.get_subtitle(), "/home/user/Games/RealGame")
        self.assertNotEqual(row.get_subtitle(), _MISSING_PATH_WARNING)

    def test_the_real_recorded_path_is_still_available_via_tooltip(self):
        # Uyari metni birincil gorunen metin olsa da, gercek (artik
        # bulunamayan) kayitli yol tamamen kaybolmamali.
        pkg = _pkg(install_path_missing=True, install_path="/mnt/removed_disk/Game")
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])
        row = _row_for(win, "1")
        self.assertEqual(row.get_tooltip_text(), "/mnt/removed_disk/Game")

    def test_checkbox_still_defaults_unchecked_and_still_works_when_confirmed(self):
        # Mevcut DB temizleme davranisi BOZULMAMALI - kullanici onayi
        # ile hala ayni sekilde kaldirmaya gonderilebilmeli.
        pkg = _pkg(install_path_missing=True)
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])
        check, _pkg_ref = win._game_folder_checks[0]
        self.assertFalse(check.get_active())

        check.set_active(True)
        win._checks = []
        win._start(backup_base=None)
        self.assertEqual(backend.calls, [["1"]])

    def test_leaving_it_unchecked_still_skips_removal_as_before(self):
        pkg = _pkg(install_path_missing=True)
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])
        win._checks = []
        win._start(backup_base=None)
        self.assertEqual(backend.calls, [])


if __name__ == "__main__":
    unittest.main()
