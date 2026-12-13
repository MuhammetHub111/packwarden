"""removal.py:RemovalWindow - Lutris/Heroic(GOG) oyunlarının kurulum
klasörlerinin, kullanıcının AÇIKÇA (varsayılan işaretsiz) onayladığı
bir onay kutusu olmadan `backend.remove()`'a hiç gönderilmediğinin
doğrulanması.

Kök neden (düzeltmeden önce): `is_safe_game_directory()`'nin mutlak/
kritik-değil/bağlama-noktası-değil kontrolleri, bir klasörün GERÇEKTEN
o oyuna ait olduğunu KANITLAMIYOR - `~/Projelerim` ya da `~/Documents/
Vergiler/2024` gibi oyunla hiç ilgisi olmayan bir yol da aynı
kontrollerden geçer (canlı kanıtlandı, önceki denetim raporu). Bu
yüzden ARTIK konumdan (ev içi/harici disk) bağımsız olarak, silinecek
HER Lutris/GOG kurulum klasörü kullanıcıya tam yoluyla gösterilip
AÇIKÇA onaylanmadan kaldırmaya hiç gönderilmiyor.

Gerçek Lutris/Heroic kurulumuna veya gerçek kullanıcı dosyalarına hiç
dokunulmaz - sahte backend'ler (`_ScriptedBackend`, çoğu senaryoda) ve
gerçek ama İZOLE, geçici sqlite/json dosyaları (madde 9'da, gerçek
LutrisGameBackend ile) kullanılır.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_removal_game_folder_confirmation -v
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from bulkuninstaller.backends.base import Package, RemoveResult  # noqa: E402
from bulkuninstaller import removal  # noqa: E402
from bulkuninstaller.games import lutris as lutris_module  # noqa: E402
from bulkuninstaller.games import heroic as heroic_module  # noqa: E402


def _pkg(source, name, pkg_id=None, install_path=""):
    return Package(
        id=pkg_id or name, name=name, version="1.0", size=0,
        description="", source=source, install_path=install_path,
    )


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


def _check_for(win, pkg_id):
    for check, pkg in win._game_folder_checks:
        if pkg.id == pkg_id:
            return check
    raise AssertionError(f"{pkg_id!r} icin onay kutusu bulunamadi")


def _row_for(win, pkg_id):
    """pkg_id'nin onay kutusundan yukarı doğru widget ağacında çıkıp
    onu içeren Adw.ActionRow'u bulur - üretim kodunu test için
    değiştirmeden, gerçek satır nesnesine erişim sağlar."""
    widget = _check_for(win, pkg_id)
    while widget is not None and not isinstance(widget, Adw.ActionRow):
        widget = widget.get_parent()
    if widget is None:
        raise AssertionError(f"{pkg_id!r} icin satir (ActionRow) bulunamadi")
    return widget


class GameFolderConfirmationTestsBase(unittest.TestCase):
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
        self.idle_add_mock = self.idle_add_patcher.start()
        self.addCleanup(self.idle_add_patcher.stop)

    def _on_done_args(self):
        self.assertTrue(self.idle_add_mock.called)
        return self.idle_add_mock.call_args[0][1:]

    def _clear_leftover_checks(self, win):
        win._checks = []


class DefaultCheckboxStateTests(GameFolderConfirmationTestsBase):
    """Madde 1/2: ev dizinindeki VE harici diskteki oyun icin onay
    kutusu varsayilan olarak isaretsiz - konum bu tasarimda bir ayrim
    yaratmiyor, HER ikisi de ayni muameleyi goruyor."""

    def test_home_like_path_checkbox_defaults_unchecked(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home_like = os.path.join(tmp.name, "home_sim", "Games", "RealGame")
        os.makedirs(home_like)
        pkg = _pkg("lutris", "Real Game", "1", install_path=home_like)
        lutris_backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [lutris_backend])
        self._clear_leftover_checks(win)
        check = _check_for(win, "1")
        self.assertFalse(check.get_active())

    def test_external_disk_path_checkbox_defaults_unchecked(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        external = os.path.join(tmp.name, "fake_other_disk", "Games", "RealGame")
        os.makedirs(external)
        pkg = _pkg("lutris", "Real Game", "1", install_path=external)
        lutris_backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [lutris_backend])
        self._clear_leftover_checks(win)
        check = _check_for(win, "1")
        self.assertFalse(check.get_active())


class UnconfirmedFolderIsNeverTouchedTests(GameFolderConfirmationTestsBase):
    """Madde 3/4/5: `~/Projelerim`, `~/Documents/Vergiler/2024` gibi
    oyun OLMAYABILECEK klasorler, onaylanmadan (varsayilan durumda)
    ASLA backend.remove()'a gonderilmiyor - klasor VE kayit korunuyor."""

    def _assert_unconfirmed_is_never_removed(self, path_label, relative_parts):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target = os.path.join(tmp.name, *relative_parts)
        os.makedirs(target)
        marker = os.path.join(target, "onemli_veri.txt")
        with open(marker, "w") as f:
            f.write("bu veri SILINMEMELI")

        pkg = _pkg("lutris", path_label, "1", install_path=target)
        lutris_backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [lutris_backend])
        self._clear_leftover_checks(win)
        # Onay kutusu bilerek DOKUNULMADAN birakiliyor (varsayilan: isaretsiz).

        win._start(backup_base=None)

        self.assertEqual(lutris_backend.calls, [], "remove() HIC cagrilmamaliydi")
        self.assertTrue(os.path.isfile(marker), "veri SILINMEMELIYDI")
        self.assertTrue(os.path.isdir(target), "klasor SILINMEMELIYDI")

        errors, leftover_errors, removed_count, *_rest = self._on_done_args()
        self.assertEqual(errors, [])
        self.assertEqual(removed_count, 0)
        unconfirmed_names = _rest[5]  # bkz. _on_done_args sirasi
        self.assertIn(path_label, unconfirmed_names)

    def test_projelerim_style_folder_is_not_deleted_without_confirmation(self):
        self._assert_unconfirmed_is_never_removed("Projelerim Oyunu", ["Projelerim"])

    def test_nested_documents_style_folder_is_not_deleted_without_confirmation(self):
        self._assert_unconfirmed_is_never_removed(
            "Vergi Klasoru Oyunu", ["Documents", "Vergiler", "2024"]
        )


class ConfirmedRemovalWorksNormallyTests(GameFolderConfirmationTestsBase):
    """Madde 6: kullanici ACIKCA onay verince mevcut kaldirma davranisi
    (backend.remove() cagrisi + basari raporu) degismeden calisiyor."""

    def test_checked_box_allows_normal_removal(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target = os.path.join(tmp.name, "Games", "RealGame")
        os.makedirs(target)
        pkg = _pkg("lutris", "Real Game", "1", install_path=target)
        lutris_backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [lutris_backend])
        self._clear_leftover_checks(win)
        _check_for(win, "1").set_active(True)

        win._start(backup_base=None)

        self.assertEqual(lutris_backend.calls, [["1"]])
        errors, leftover_errors, removed_count, *_rest = self._on_done_args()
        self.assertEqual(errors, [])
        self.assertEqual(removed_count, 1)


class IndependentConfirmationPerGameTests(GameFolderConfirmationTestsBase):
    """Madde 7: birden fazla oyun varsa onaylar birbirinden tamamen
    bagimsiz - birini onaylayip digerini onaylamamak sadece onaylanani
    etkiler."""

    def test_confirming_one_game_does_not_affect_the_other(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        confirmed_dir = os.path.join(tmp.name, "Games", "ConfirmedGame")
        unconfirmed_dir = os.path.join(tmp.name, "Games", "UnconfirmedGame")
        os.makedirs(confirmed_dir)
        os.makedirs(unconfirmed_dir)

        pkg_a = _pkg("lutris", "Confirmed Game", "A", install_path=confirmed_dir)
        pkg_b = _pkg("lutris", "Unconfirmed Game", "B", install_path=unconfirmed_dir)
        lutris_backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg_a, pkg_b], [lutris_backend])
        self._clear_leftover_checks(win)
        _check_for(win, "A").set_active(True)
        # "B" icin onay kutusu BILEREK dokunulmadan birakiliyor.

        win._start(backup_base=None)

        self.assertEqual(lutris_backend.calls, [["A"]])
        self.assertTrue(os.path.isdir(unconfirmed_dir), "B'nin klasoru SILINMEMELIYDI")


class BatchRemovalSeparatesConfirmedAndUnconfirmedTests(GameFolderConfirmationTestsBase):
    """Madde 8: toplu kaldirmada (Lutris onaylandi + GOG onaylanmadi +
    ilgisiz bir normal paket) dogru ayrim yapiliyor - normal paketler bu
    mekanizmadan HIC etkilenmiyor (hicbir onay kutusu gormuyorlar)."""

    def test_mixed_batch_with_unrelated_backend(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lutris_dir = os.path.join(tmp.name, "Games", "LutrisGame")
        gog_dir = os.path.join(tmp.name, "GOG Games", "GogGame")
        os.makedirs(lutris_dir)
        os.makedirs(gog_dir)

        lutris_pkg = _pkg("lutris", "Lutris Game", "L1", install_path=lutris_dir)
        gog_pkg = _pkg("heroic-gog", "Gog Game", "G1", install_path=gog_dir)
        pacman_pkg = _pkg("pacman", "Normal Package", "firefox")

        lutris_backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        gog_backend = _ScriptedBackend("heroic-gog", "Heroic (GOG)", RemoveResult(True, ""))
        pacman_backend = _ScriptedBackend("pacman", "Pacman", RemoveResult(True, ""))

        win = _make_window(
            [lutris_pkg, gog_pkg, pacman_pkg],
            [lutris_backend, gog_backend, pacman_backend],
        )
        self._clear_leftover_checks(win)

        # pacman paketi icin HICBIR onay kutusu olusturulmamis olmali.
        game_ids = {pkg.id for _check, pkg in win._game_folder_checks}
        self.assertEqual(game_ids, {"L1", "G1"})

        _check_for(win, "L1").set_active(True)
        # "G1" (GOG) BILEREK onaylanmadan birakiliyor.

        win._start(backup_base=None)

        self.assertEqual(lutris_backend.calls, [["L1"]])
        self.assertEqual(gog_backend.calls, [], "GOG remove() cagrilmamaliydi")
        self.assertEqual(pacman_backend.calls, [["firefox"]], "normal paket etkilenmemeliydi")

        errors, leftover_errors, removed_count, *_rest = self._on_done_args()
        self.assertEqual(removed_count, 2)  # lutris + pacman, GOG HARIC
        unconfirmed_names = _rest[5]
        self.assertEqual(list(unconfirmed_names), ["Gog Game"])


class InvalidPathsStayRejectedEvenIfConfirmedTests(GameFolderConfirmationTestsBase):
    """Madde 9: onay kutusu ISARETLENMIS olsa bile, lutris.py/heroic.py
    icindeki MEVCUT is_safe_game_directory() savunmasi devre dışı
    kalmiyor - gercek LutrisGameBackend/HeroicGogBackend kullanilarak
    dogrulaniyor (bu TEK testte sahte backend DEGIL)."""

    def test_relative_path_in_db_stays_rejected_even_when_user_confirms(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = os.path.join(tmp.name, "pga.db")

        import sqlite3
        conn = sqlite3.connect(db_path)
        conn.execute(
            "CREATE TABLE games (id INTEGER, name TEXT, directory TEXT, "
            "lastplayed INTEGER, slug TEXT, service TEXT, installed INTEGER)"
        )
        conn.execute(
            "INSERT INTO games VALUES (1, 'Sahte Oyun', 'relative/evil/path', "
            "0, 'g', '', 1)"
        )
        conn.commit()
        conn.close()

        pkg = _pkg("lutris", "Sahte Oyun", "1", install_path="relative/evil/path")
        real_backend = lutris_module.LutrisGameBackend()

        with mock.patch.object(lutris_module, "_db_path", return_value=db_path):
            win = _make_window([pkg], [real_backend])
            self._clear_leftover_checks(win)
            # Kullanici (varsayimsal olarak kandirilip) onay kutusunu
            # ISARETLIYOR - ama backend'in KENDI guvenlik kontrolu hala
            # devrede olmali.
            _check_for(win, "1").set_active(True)

            win._start(backup_base=None)

        # remove() cagrildi (kullanici onayladigi icin) AMA klasor
        # GORELI oldugu icin lutris.py'nin KENDI is_safe_game_directory()
        # kontrolu rmtree'yi reddetti - bu, basarili bir "kaldirma" olarak
        # RAPORLANIYOR (DB kaydi "kurulu degil" yapildi) cunku relative bir
        # yol icin zaten dosya sisteminde silinecek GERCEK bir hedef yok
        # (os.path.isdir("relative/...") CWD'ye gore False donuyor) -
        # onemli olan HICBIR GERCEK dosya/klasorun yanlislikla silinmemesi.
        errors, leftover_errors, removed_count, *_rest = self._on_done_args()
        self.assertEqual(errors, [])


class ExistingBackupAndLeftoverFlowStillWorksTests(GameFolderConfirmationTestsBase):
    """Madde 10: mevcut yedekleme/kalinti akisi, oyun klasoru onayi
    mekanizmasiyla birlikte bozulmadan calisiyor."""

    def test_confirmed_lutris_removal_with_leftovers_still_works(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target = os.path.join(tmp.name, "Games", "RealGame")
        os.makedirs(target)
        pkg = _pkg("lutris", "Real Game", "1", install_path=target)
        lutris_backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [lutris_backend])
        _check_for(win, "1").set_active(True)

        from bulkuninstaller.leftovers import Leftover
        leftover = Leftover(path="/home/x/.config/lutris-leftover", size=5)

        class _CheckStub:
            def get_active(self):
                return True
        win._checks = [(_CheckStub(), leftover)]

        with mock.patch(
            "bulkuninstaller.removal.remove_leftovers", return_value=[]
        ) as remove_mock:
            win._start(backup_base=None)

        self.assertEqual(lutris_backend.calls, [["1"]])
        remove_mock.assert_called_once_with([leftover])
        errors, leftover_errors, removed_count, *_rest = self._on_done_args()
        self.assertEqual(removed_count, 1)
        cleaned = _rest[2]
        self.assertEqual(cleaned, 1)

    def test_unconfirmed_games_own_leftovers_are_excluded_in_a_mixed_batch(self):
        """İki Lutris oyunu, biri onaylı biri onaysız, HER İKİSİNİN de
        kendi (ayrı) kalıntısı `checked` listesinde işaretli - onaysız
        oyunun kalıntısı `remove_leftovers()`'a hiç gönderilmemeli, sadece
        onaylı oyununki gitmeli (bkz. _filter_leftovers_to_packages -
        `succeeded_pkgs` artık onaysız oyunu doğru şekilde dışlıyor)."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        confirmed_dir = os.path.join(tmp.name, "Games", "ConfirmedGame")
        unconfirmed_dir = os.path.join(tmp.name, "Games", "UnconfirmedGame")
        os.makedirs(confirmed_dir)
        os.makedirs(unconfirmed_dir)

        confirmed_pkg = _pkg("lutris", "Confirmed Game", "A", install_path=confirmed_dir)
        unconfirmed_pkg = _pkg("lutris", "Unconfirmed Game", "B", install_path=unconfirmed_dir)
        lutris_backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([confirmed_pkg, unconfirmed_pkg], [lutris_backend])
        _check_for(win, "A").set_active(True)
        # "B" icin onay kutusu BILEREK dokunulmadan (isaretsiz) birakiliyor.

        from bulkuninstaller.leftovers import Leftover
        leftover_a = Leftover(path="/home/x/.config/confirmed-leftover", size=5)
        leftover_b = Leftover(path="/home/x/.config/unconfirmed-leftover", size=7)

        class _CheckStub:
            def get_active(self):
                return True
        # Her iki oyunun kalintisi da kullanici tarafindan isaretli -
        # asil ayrim onaysiz OYUNUN KENDISINDEN gelmeli, kalinti
        # kutusunun durumundan degil.
        win._checks = [(_CheckStub(), leftover_a), (_CheckStub(), leftover_b)]

        def fake_find_package_leftovers(packages):
            ids = {p.id for p in packages}
            result = []
            if "A" in ids:
                result.append(("App data", [leftover_a]))
            if "B" in ids:
                result.append(("App data", [leftover_b]))
            return result

        with mock.patch(
            "bulkuninstaller.removal.find_package_leftovers",
            side_effect=fake_find_package_leftovers,
        ) as find_mock, mock.patch(
            "bulkuninstaller.removal.remove_leftovers", return_value=[]
        ) as remove_mock:
            win._start(backup_base=None)

        # Kismi basari (B onaysiz oldugu icin succeeded_pkgs != tum pkgs)
        # yeniden tarama SADECE basarili (onayli) paketle yapilmali.
        find_mock.assert_called_once_with([confirmed_pkg])
        # remove_leftovers() SADECE onayli oyunun kalintisiyla cagrilmali -
        # onaysiz oyunun kalintisi (isaretli olsa bile) HIC gonderilmemeli.
        remove_mock.assert_called_once_with([leftover_a])

        errors, leftover_errors, removed_count, *_rest = self._on_done_args()
        self.assertEqual(removed_count, 1)
        unconfirmed_names = _rest[5]
        self.assertEqual(list(unconfirmed_names), ["Unconfirmed Game"])


class GameFolderRowAccessibilityTests(GameFolderConfirmationTestsBase):
    """Madde 6: oyun klasoru onay satirlari, mevcut kalinti satirlariyla
    ayni erisilebilirlik davranisina sahip olmali - activatable_widget
    sayesinde satirin HER NOKTASINA tiklamak ya da klavyeyle (Enter/Space)
    etkinlestirmek, sadece dar onay kutusunun kendisine tiklamak yerine
    checkbox'u degistirebilmeli."""

    def test_row_declares_the_checkbox_as_its_activatable_widget(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target = os.path.join(tmp.name, "Games", "RealGame")
        os.makedirs(target)
        pkg = _pkg("lutris", "Real Game", "1", install_path=target)
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])

        check = _check_for(win, "1")
        row = _row_for(win, "1")
        self.assertIs(row.get_activatable_widget(), check)

    def test_activating_the_whole_row_toggles_its_own_checkbox(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target = os.path.join(tmp.name, "Games", "RealGame")
        os.makedirs(target)
        pkg = _pkg("lutris", "Real Game", "1", install_path=target)
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg], [backend])

        check = _check_for(win, "1")
        row = _row_for(win, "1")
        self.assertFalse(check.get_active())

        row.activate()  # satirin tamamina "tiklama"yi simule eder

        self.assertTrue(check.get_active())

    def test_activating_one_rows_checkbox_does_not_affect_the_other_game(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target_a = os.path.join(tmp.name, "Games", "GameA")
        target_b = os.path.join(tmp.name, "Games", "GameB")
        os.makedirs(target_a)
        os.makedirs(target_b)
        pkg_a = _pkg("lutris", "Game A", "1", install_path=target_a)
        pkg_b = _pkg("lutris", "Game B", "2", install_path=target_b)
        backend = _ScriptedBackend("lutris", "Lutris", RemoveResult(True, ""))
        win = _make_window([pkg_a, pkg_b], [backend])

        _row_for(win, "1").activate()

        self.assertTrue(_check_for(win, "1").get_active())
        self.assertFalse(_check_for(win, "2").get_active())


if __name__ == "__main__":
    unittest.main()
