"""Faz 6I - Lutris Wine öneğinden tespit edilen Epic oyun paketlerinin
artık GÜVENLİ biçimde kaldırılabilir olduğunun ARAYÜZ/YÖNLENDİRME
katmanında doğrulanması (backend'in KENDİ kaldırma MEKANİĞİ -
güvenli/güvensiz yol ayrımı, manifest temizliği, vb. -
tests/test_lutris_epic_removal.py'de).

1. `window.py:MainWindow._is_removable()` - artık Lutris Epic paketleri
   için de True (backend'in `supports_removal = True` olması üzerinden,
   genel/jenerik mekanizma - burada ÖZEL bir kod yok).
2. `window.py:_on_table_context_menu()`/`_ctx_uninstall()` - sağ tık
   menüsü artık Epic paketleri için de "Kaldır"ı teklif ediyor.
3. `unusedwindow.py:_on_remove_clicked()` - AYRI kaldırma giriş noktası,
   aynı şekilde artık Epic paketlerini de işleme alıyor.
4. Uçtan uca: gerçek `RemovalWindow._start()` üzerinden, Epic paketi
   kimliklerinin HÂLÂ `LutrisGameBackend.remove()`'a ASLA
   gönderilmediğinin (kendi `source="lutris-epic"`'i üzerinden kendi
   backend'ine doğru yönlendirildiğinin) kanıtı - bu YAPISAL garanti,
   kaldırma izni verilmiş olsa da OLMASA da aynı şekilde geçerli.

Gerçek Lutris kurulumuna/kullanıcı dosyalarına hiç dokunulmaz.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_lutris_epic_removal_safety -v
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gio, Gtk  # noqa: E402

from bulkuninstaller.backends.base import Package, RemoveResult  # noqa: E402
from bulkuninstaller import window, removal  # noqa: E402


def _pkg(**overrides):
    base = dict(
        id="1:app-amongus", name="Among Us", version="", size=0,
        description="", source="lutris-epic", install_path="/mnt/D/123/AmongUs",
    )
    base.update(overrides)
    return Package(**base)


class _FakeBackendEntry:
    def __init__(self, backend_id, supports_removal):
        self.id = backend_id
        self.supports_removal = supports_removal


class IsRemovableHelperTests(unittest.TestCase):
    """window.py:MainWindow._is_removable() - saf mantık, gerçek GTK
    penceresi gerekmiyor (unbound çağrı, test_window_name_cell_badges.py
    ile aynı desen)."""

    class _FakeWindow:
        def __init__(self, backends):
            self._backends = backends

    def test_lutris_epic_is_now_removable(self):
        fake = self._FakeWindow([
            _FakeBackendEntry("lutris", True),
            _FakeBackendEntry("lutris-epic", True),
        ])
        pkg = _pkg(source="lutris-epic")
        self.assertTrue(window.MainWindow._is_removable(fake, pkg))

    def test_real_lutris_package_is_still_removable(self):
        fake = self._FakeWindow([
            _FakeBackendEntry("lutris", True),
            _FakeBackendEntry("lutris-epic", True),
        ])
        pkg = _pkg(source="lutris", id="1")
        self.assertTrue(window.MainWindow._is_removable(fake, pkg))

    def test_unmatched_source_defaults_to_removable(self):
        # Eslesen backend yoksa (olagan disi) varsayilan, MEVCUT
        # davranisi YENI bir sekilde kisitlamayan True'dur.
        fake = self._FakeWindow([_FakeBackendEntry("pacman", True)])
        pkg = _pkg(source="flatpak", id="org.example.App")
        self.assertTrue(window.MainWindow._is_removable(fake, pkg))


class _Item:
    def __init__(self, pkg):
        self.pkg = pkg


class ContextMenuGateTests(unittest.TestCase):
    """Sağ tık menüsü - bu uygulamadaki TEK kaldırma tetikleyicisi (ayrı
    araç çubuğu/kısayol yok, Faz 6A araştırmasıyla doğrulandı) - artık
    Epic paketleri için de "Kaldır"ı teklif ediyor."""

    class _FakeWindow:
        _is_removable = window.MainWindow._is_removable
        _ctx_uninstall = window.MainWindow._ctx_uninstall
        _on_table_context_menu = window.MainWindow._on_table_context_menu

        def __init__(self, backends):
            self._backends = backends
            self._busy = False
            self._context_item = None
            self.popup_calls = []
            self._action = Gio.SimpleAction.new("ctx-uninstall", None)
            self._action.set_enabled(True)
            self.removal_window_calls = []

            class _FakeTable:
                def get_selected_items(_self):
                    return []

            self._table = _FakeTable()

        def lookup_action(self, name):
            return self._action if name == "ctx-uninstall" else None

        def _popup_context_menu(self, *_args, **_kwargs):
            self.popup_calls.append(True)

    def _backends(self):
        return [
            _FakeBackendEntry("lutris", True),
            _FakeBackendEntry("lutris-epic", True),
        ]

    def test_uninstall_action_stays_enabled_for_an_epic_only_selection(self):
        fake = self._FakeWindow(self._backends())
        items = [_Item(_pkg(source="lutris-epic"))]
        window.MainWindow._on_table_context_menu(fake, items, 0, 0)
        self.assertTrue(fake._action.get_enabled())

    def test_uninstall_action_stays_enabled_for_a_mixed_selection(self):
        fake = self._FakeWindow(self._backends())
        items = [_Item(_pkg(source="lutris", id="1")), _Item(_pkg(source="lutris-epic"))]
        window.MainWindow._on_table_context_menu(fake, items, 0, 0)
        self.assertTrue(fake._action.get_enabled())

    def test_uninstall_action_stays_enabled_for_an_ordinary_selection(self):
        fake = self._FakeWindow(self._backends())
        items = [_Item(_pkg(source="lutris", id="1"))]
        window.MainWindow._on_table_context_menu(fake, items, 0, 0)
        self.assertTrue(fake._action.get_enabled())

    def test_ctx_uninstall_now_opens_for_an_epic_package(self):
        fake = self._FakeWindow(self._backends())
        fake._context_item = _Item(_pkg(source="lutris-epic"))
        with mock.patch("bulkuninstaller.window.RemovalWindow") as removal_window_cls:
            window.MainWindow._ctx_uninstall(fake)
        removal_window_cls.assert_called_once()

    def test_ctx_uninstall_still_opens_for_an_ordinary_package(self):
        fake = self._FakeWindow(self._backends())
        fake._context_item = _Item(_pkg(source="lutris", id="1"))
        with mock.patch("bulkuninstaller.window.RemovalWindow") as removal_window_cls:
            window.MainWindow._ctx_uninstall(fake)
        removal_window_cls.assert_called_once()


class _FakeCheck:
    def __init__(self, active):
        self._active = active

    def get_active(self):
        return self._active


class UnusedAppsRemoveGateTests(unittest.TestCase):
    """unusedwindow.py:_on_remove_clicked() - AYRI bir kaldırma giriş
    noktası, bağımsız olarak test ediliyor."""

    class _FakeMain:
        def __init__(self, backends):
            self._backends = backends
        _is_removable = window.MainWindow._is_removable

    class _FakeUnusedWindow:
        _unused_cls = __import__(
            "bulkuninstaller.unusedwindow", fromlist=["UnusedAppsWindow"]
        ).UnusedAppsWindow
        _on_remove_clicked = _unused_cls._on_remove_clicked
        _selected_packages = _unused_cls._selected_packages

        def __init__(self, main, checks):
            self._main = main
            self._checks = checks

        def close(self):
            pass

    def test_checked_epic_package_now_proceeds(self):
        fake_main = self._FakeMain([
            _FakeBackendEntry("lutris", True),
            _FakeBackendEntry("lutris-epic", True),
        ])
        fake = self._FakeUnusedWindow(fake_main, [
            (_FakeCheck(True), _pkg(source="lutris-epic")),
        ])
        with mock.patch("bulkuninstaller.unusedwindow.RemovalWindow") as removal_window_cls:
            type(fake)._on_remove_clicked(fake)
        removal_window_cls.assert_called_once()

    def test_ordinary_package_still_proceeds(self):
        fake_main = self._FakeMain([
            _FakeBackendEntry("lutris", True),
            _FakeBackendEntry("lutris-epic", True),
        ])
        fake = self._FakeUnusedWindow(fake_main, [
            (_FakeCheck(True), _pkg(source="lutris", id="1")),
        ])
        with mock.patch("bulkuninstaller.unusedwindow.RemovalWindow") as removal_window_cls:
            type(fake)._on_remove_clicked(fake)
        removal_window_cls.assert_called_once()


class _ScriptedBackend:
    def __init__(self, backend_id, display_name, result, supports_removal=True):
        self.id = backend_id
        self.display_name = display_name
        self.supports_removal = supports_removal
        self._result = result
        self.calls = []

    def remove(self, ids):
        self.calls.append(list(ids))
        return self._result


class _ImmediateThread:
    def __init__(self, target=None, daemon=None):
        self._target = target

    def start(self):
        self._target()


class EndToEndLutrisBackendNeverReceivesEpicIdsTests(unittest.TestCase):
    """Üçüncü/son kanıt katmanı: gerçek RemovalWindow._start() üzerinden,
    "lutris" backend'inin ids listesinde ASLA bir Epic paket kimliği
    (ör. "1:app-amongus") görmediğinin uçtan uca kanıtı."""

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

    def test_lutris_backend_never_sees_an_epic_id(self):
        # Epic artik kaldirilabilir oldugu icin bu backend GERCEKTEN
        # cagrilmali - ama "lutris" backend'i hicbir zaman bu id'yi
        # GORMEMELI (source farkli oldugu icin ayri yonlendiriliyor).
        lutris_backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        epic_backend = _ScriptedBackend(
            "lutris-epic", "Lutris Epic", RemoveResult(True, ""),
            supports_removal=True,
        )
        main_win = Gtk.Window()
        main_win._backends = [lutris_backend, epic_backend]
        main_win._launcher_map = {}

        lutris_pkg = _pkg(source="lutris", id="1", install_path="")
        epic_pkg = _pkg(source="lutris-epic", id="1:app-amongus")
        win = removal.RemovalWindow(main_win, [_Item(lutris_pkg), _Item(epic_pkg)])
        win._checks = []
        # Epic paketinin kurulum klasörü onay kutusu (bkz. removal.py'nin
        # "Game folders to delete" listesi, artık "lutris-epic"i de
        # kapsıyor) GERÇEKTEN işaretlenmeli - aksi halde (varsayılan
        # işaretsiz durumda) bu id hiç gönderilmez, test hiçbir şeyi
        # kanıtlamaz.
        for check, pkg in win._game_folder_checks:
            if pkg.id == "1:app-amongus":
                check.set_active(True)
        win._start(backup_base=None)

        for call_ids in lutris_backend.calls:
            self.assertNotIn("1:app-amongus", call_ids)
        self.assertEqual(epic_backend.calls, [["1:app-amongus"]])
        self.assertEqual(lutris_backend.calls, [["1"]])


if __name__ == "__main__":
    unittest.main()
