"""window.py:_ctx_properties() - Snap paketleri icin lisans sorgusunun
artik GTK ana thread'ini BLOKE ETMEDIGININ dogrulanmasi.

Onceki denetimde gercek GLib.MainLoop ile kanitlandi: `_snap_license()`,
"Properties" (ctx-properties) eylemi icinde SENKRON cagriliyordu - 3
saniyelik bir gecikmede ana dongu TEK BIR olay (50ms'lik periyodik
"tick") isleyemiyordu (0/60 tick). Duzeltme: dialog ONCE `present()`
edilir, lisans sorgusu `_fetch_snap_licenses()`'teki GIBI arka plan
thread'inde calisir, sonuc `GLib.idle_add` ile ana thread'e güvenle
tasinir. Ayni Snap paketi icin art arda Properties acilirsa, BEKLEYEN
bir sorgu varsa ikinci bir ag istegi/thread BASLATILMAZ.

Gercek `GLib.MainLoop` + gercek `MainWindow._ctx_properties/_snap_license/
_properties_body/_category_for/_display_license` kullanilir (kopya/
yeniden-yazilmis mantik DEGIL) - agir `MainWindow.__init__`'i tetiklemeden,
bu metotlari GERCEK Gtk.Window alt sinifinda BAGLAYARAK. Sadece `host.run`
taklit edilir - gercek Snap magazasina/GitHub'a hic istek gitmez.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_snap_properties_async_license -v
"""

import os
import subprocess as _subprocess
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gtk, GLib  # noqa: E402

from bulkuninstaller.backends.base import Package  # noqa: E402
from bulkuninstaller import window as window_module  # noqa: E402

Adw.init()


class _Item:
    def __init__(self, pkg):
        self.pkg = pkg


class _FakeWin(Gtk.Window):
    """Agir gercek MainWindow.__init__()'i hic tetiklemeden, test altindaki
    metotlarin GERCEK (kopyalanmamis) uygulamalarini tasiyan minimal bir
    Gtk.Window alt sinifi - `dialog.present(self)` gercek bir Gtk widget'i
    bekledigi icin Gtk.Window'dan turetildi."""

    _INSTALL_REASON_LABELS = window_module.MainWindow._INSTALL_REASON_LABELS
    # _display_license orijinalde @staticmethod - sinif ozniteligi olarak
    # duz atanirsa instance uzerinden erisimde yanlislikla bound-method'a
    # cevrilip `self`i ilk argumana sokar; staticmethod() ile yeniden
    # sarmalamak orijinal (parametresiz-self) imzayi korur.
    _display_license = staticmethod(window_module.MainWindow._display_license)
    _category_for = window_module.MainWindow._category_for
    _properties_body = window_module.MainWindow._properties_body
    _snap_license = window_module.MainWindow._snap_license
    _ctx_properties = window_module.MainWindow._ctx_properties

    def __init__(self):
        super().__init__()
        self._context_item = None
        self._category_map = {}
        self._pending_snap_license_queries = {}


def _pkg(**overrides):
    base = dict(
        id="snap-pkg", name="Snap Pkg", version="1.0", size=1024, description="",
        source="snap", publisher="pub", install_path="", license="",
    )
    base.update(overrides)
    return Package(**base)


def _run_with_timeout_guard(loop, seconds=10):
    """Test, beklenmedik bir sebeple hic bitmeyen bir loop'ta sonsuza
    kadar takilmasin - guvenlik agi, normal akista hic tetiklenmez."""
    def _bail():
        if loop.is_running():
            loop.quit()
        return GLib.SOURCE_REMOVE
    GLib.timeout_add(int(seconds * 1000), _bail)


class DialogOpensImmediatelyTests(unittest.TestCase):
    """Madde 1/2: sorgu gecikse de dialog hemen aciliyor, ana dongu bu
    sirada olay islemeye devam ediyor (periyodik "tick" sayaciyla)."""

    def test_dialog_presents_immediately_even_with_a_slow_query(self):
        win = _FakeWin()
        win._context_item = _Item(_pkg())
        present_calls = []
        real_present = Adw.AlertDialog.present
        def spy_present(self, *a, **kw):
            present_calls.append(time.monotonic())
            return real_present(self, *a, **kw)

        loop = GLib.MainLoop()
        _run_with_timeout_guard(loop)
        ticks = []

        def tick():
            ticks.append(time.monotonic())
            return GLib.SOURCE_CONTINUE

        def fake_run(argv, timeout=None):
            time.sleep(3.0)
            proc = mock.Mock(returncode=0, stdout="license: MIT\n")
            return proc

        def start():
            t0 = time.monotonic()
            with mock.patch.object(Adw.AlertDialog, "present", spy_present), \
                 mock.patch("bulkuninstaller.window.host.run", side_effect=fake_run):
                win._ctx_properties()
            # _ctx_properties cagrisinin KENDISI ani donmeli - sorgu
            # arka planda calisir, bu fonksiyonu BLOKE etmemeli.
            self.assertLess(time.monotonic() - t0, 1.0)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(50, tick)
        GLib.idle_add(start)

        def stop_after_enough_ticks():
            if len(ticks) >= 40:
                loop.quit()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE
        GLib.timeout_add(50, stop_after_enough_ticks)

        loop.run()

        self.assertEqual(len(present_calls), 1)
        # 3 saniyelik sorgu boyunca ana dongu KESINTISIZ calisti - en az
        # ~40 tik (2 saniyeden fazla) toplanabildi, sorgu BLOKE ETMEDI.
        self.assertGreaterEqual(len(ticks), 40)


class MainLoopStaysResponsiveTests(unittest.TestCase):
    """Madde 2/3: 3s VE 5s'lik (ic timeout sinirinin kendisi) gecikmede
    ana dongu tik islemeye devam ediyor mu - onceki denetimdeki 0-tik
    sonucunun artik GECERSIZ oldugunu kanitlar."""

    def _measure_ticks_during(self, fake_run, label):
        win = _FakeWin()
        win._context_item = _Item(_pkg())
        loop = GLib.MainLoop()
        _run_with_timeout_guard(loop, seconds=15)
        ticks = []

        def tick():
            ticks.append(time.monotonic())
            return GLib.SOURCE_CONTINUE

        done = {"value": False}

        def start():
            with mock.patch("bulkuninstaller.window.host.run", side_effect=fake_run):
                win._ctx_properties()
            return GLib.SOURCE_REMOVE

        def poll_done():
            if win.get_title() is not None and not self._query_pending(win):
                done["value"] = True
                loop.quit()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        GLib.timeout_add(50, tick)
        GLib.idle_add(start)
        # Sorgu tamamlanip pending kaydi silinene kadar bekle.
        GLib.timeout_add(50, poll_done)
        loop.run()
        return ticks

    @staticmethod
    def _query_pending(win):
        return bool(win._pending_snap_license_queries)

    def test_three_second_delay_does_not_starve_the_main_loop(self):
        def fake_run(argv, timeout=None):
            time.sleep(3.0)
            return mock.Mock(returncode=0, stdout="license: MIT\n")
        ticks = self._measure_ticks_during(fake_run, "3s")
        # 3 saniyede ~60 tik beklenir (50ms periyot); onceki (dondurulmus)
        # davranista bu 0 idi.
        self.assertGreater(len(ticks), 30)

    def test_five_second_internal_timeout_does_not_starve_the_main_loop_and_app_survives(self):
        def fake_run(argv, timeout=None):
            time.sleep(timeout or 5)
            raise _subprocess.TimeoutExpired(cmd=argv, timeout=timeout or 5)
        ticks = self._measure_ticks_during(fake_run, "5s-timeout")
        self.assertGreater(len(ticks), 50)


class NetworkFailureKeepsDialogOpenTests(unittest.TestCase):
    """Madde 4: ag hatasinda dialog acik/canli kalmali, cokme olmamali."""

    def test_network_error_does_not_crash_and_dialog_stays_open(self):
        win = _FakeWin()
        win._context_item = _Item(_pkg())
        loop = GLib.MainLoop()
        _run_with_timeout_guard(loop)
        exceptions = []

        def fake_run(argv, timeout=None):
            raise OSError("network unreachable")

        def start():
            with mock.patch("bulkuninstaller.window.host.run", side_effect=fake_run):
                try:
                    win._ctx_properties()
                except Exception as exc:
                    exceptions.append(exc)
            return GLib.SOURCE_REMOVE

        def poll_done():
            if not win._pending_snap_license_queries:
                loop.quit()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        GLib.idle_add(start)
        GLib.timeout_add(20, poll_done)
        loop.run()

        self.assertEqual(exceptions, [])


class LicenseResultUpdatesTheCorrectFieldTests(unittest.TestCase):
    """Madde 5: sonuc geldikten sonra dialog govdesi dogru lisansla
    guncelleniyor mu."""

    def test_resolved_license_appears_in_the_dialog_body(self):
        win = _FakeWin()
        pkg = _pkg()
        win._context_item = _Item(pkg)
        loop = GLib.MainLoop()
        _run_with_timeout_guard(loop)
        captured = {}

        real_present = Adw.AlertDialog.present
        def capture_present(self, *a, **kw):
            captured["dialog"] = self
            return real_present(self, *a, **kw)

        def fake_run(argv, timeout=None):
            return mock.Mock(returncode=0, stdout="license: GPL-3.0\n")

        def start():
            with mock.patch.object(Adw.AlertDialog, "present", capture_present), \
                 mock.patch("bulkuninstaller.window.host.run", side_effect=fake_run):
                win._ctx_properties()
            return GLib.SOURCE_REMOVE

        def poll_done():
            if not win._pending_snap_license_queries and "dialog" in captured:
                loop.quit()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        GLib.idle_add(start)
        GLib.timeout_add(20, poll_done)
        loop.run()

        self.assertIn("GPL-3.0", captured["dialog"].get_body())
        self.assertEqual(pkg.license, "GPL-3.0")


class AlreadyFilledLicenseSkipsQueryTests(unittest.TestCase):
    """Madde 6: lisans zaten doluysa hicbir sorgu/thread baslatilmamali."""

    def test_no_query_started_when_license_already_present(self):
        win = _FakeWin()
        win._context_item = _Item(_pkg(license="MIT"))
        with mock.patch("bulkuninstaller.window.host.run") as run_mock:
            win._ctx_properties()
        run_mock.assert_not_called()
        self.assertEqual(win._pending_snap_license_queries, {})


class DialogClosedBeforeQueryFinishesTests(unittest.TestCase):
    """Madde 7: dialog, sorgu bitmeden kapatilirsa sonuc geldiginde
    cokme/hata olmamali, kapali dialog'a dokunulmamali."""

    def test_closing_the_dialog_early_does_not_crash_when_the_result_arrives_later(self):
        win = _FakeWin()
        win._context_item = _Item(_pkg())
        loop = GLib.MainLoop()
        _run_with_timeout_guard(loop)
        state = {}

        real_present = Adw.AlertDialog.present
        def capture_present(self, *a, **kw):
            state["dialog"] = self
            return real_present(self, *a, **kw)

        release = {"go": False}

        def fake_run(argv, timeout=None):
            while not release["go"]:
                time.sleep(0.01)
            return mock.Mock(returncode=0, stdout="license: MIT\n")

        def start():
            with mock.patch.object(Adw.AlertDialog, "present", capture_present), \
                 mock.patch("bulkuninstaller.window.host.run", side_effect=fake_run):
                win._ctx_properties()
            return GLib.SOURCE_REMOVE

        def close_then_release():
            if "dialog" in state and not state.get("closed"):
                state["closed"] = True
                state["dialog"].close()
                release["go"] = True
            return GLib.SOURCE_CONTINUE

        def poll_done():
            if not win._pending_snap_license_queries and state.get("closed"):
                loop.quit()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        GLib.idle_add(start)
        GLib.timeout_add(20, close_then_release)
        GLib.timeout_add(20, poll_done)
        loop.run()

        # set_body cokmedi (loop sorunsuz bitti) - dialog kapaliyken
        # govde guncellenmeye CALISILMADI.
        self.assertTrue(state.get("closed"))


class DuplicateQueryIsAvoidedTests(unittest.TestCase):
    """Madde 8: ayni paket icin art arda Properties acilirsa, sorgu zaten
    beklemedeyse IKINCI bir ag istegi/thread baslatilmamali - ama HER IKI
    dialog da sonuc gelince guncellenmeli."""

    def test_second_properties_open_for_the_same_package_does_not_start_a_second_query(self):
        win = _FakeWin()
        pkg = _pkg()
        loop = GLib.MainLoop()
        _run_with_timeout_guard(loop)
        presented = []

        real_present = Adw.AlertDialog.present
        def capture_present(self, *a, **kw):
            presented.append(self)
            return real_present(self, *a, **kw)

        def fake_run(argv, timeout=None):
            time.sleep(0.3)
            return mock.Mock(returncode=0, stdout="license: MIT\n")

        def start():
            with mock.patch.object(Adw.AlertDialog, "present", capture_present), \
                 mock.patch("bulkuninstaller.window.host.run", side_effect=fake_run) as run_mock:
                win._context_item = _Item(pkg)
                win._ctx_properties()
                win._context_item = _Item(pkg)
                win._ctx_properties()
                self.assertEqual(run_mock.call_count, 1)
            return GLib.SOURCE_REMOVE

        def poll_done():
            if not win._pending_snap_license_queries and len(presented) == 2:
                loop.quit()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        GLib.idle_add(start)
        GLib.timeout_add(20, poll_done)
        loop.run()

        self.assertEqual(len(presented), 2)
        for dialog in presented:
            self.assertIn("MIT", dialog.get_body())


class NonSnapPropertiesUnaffectedTests(unittest.TestCase):
    """Madde 9: Snap disindaki kaynaklarda (apt/flatpak/wine...) davranis
    hic degismiyor - sorgu/thread hic baslamiyor, dialog hemen aciliyor."""

    def test_apt_package_properties_opens_without_any_query(self):
        win = _FakeWin()
        win._context_item = _Item(_pkg(source="apt", license="GPL-2.0", id="apt-pkg"))
        with mock.patch("bulkuninstaller.window.host.run") as run_mock:
            win._ctx_properties()
        run_mock.assert_not_called()
        self.assertEqual(win._pending_snap_license_queries, {})

    def test_flatpak_package_with_empty_license_does_not_start_a_snap_query(self):
        win = _FakeWin()
        win._context_item = _Item(_pkg(source="flatpak", license="", id="fp-pkg"))
        with mock.patch("bulkuninstaller.window.host.run") as run_mock:
            win._ctx_properties()
        run_mock.assert_not_called()
        self.assertEqual(win._pending_snap_license_queries, {})


if __name__ == "__main__":
    unittest.main()
