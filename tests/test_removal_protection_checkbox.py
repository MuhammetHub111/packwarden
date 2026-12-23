"""removal.py: RemovalWindow._show_protection_warning() - kritik paket
uyarısına eklenen onay kutusunun kaldırma yanıtını kilitlemesi.

Kök neden/istek: ikinci risk penceresindeki kırmızı "Remove anyway"
yanıtı eskiden hep ETKİNDİ - kullanıcı gövde metnini hiç okumadan,
yalnızca Enter'a basarak (ya da odak kaldır düğmesindeyken) kritik bir
paketi kaldırmaya geçebilirdi. Artık bu yanıt, kullanıcı AÇIKÇA bir
onay kutusunu işaretleyene kadar `Adw.AlertDialog.set_response_enabled`
ile devre dışı tutuluyor.

Gerçek paket kaldırma/sistem değişikliği YAPILMAZ - `Adw.AlertDialog`
gerçek bir pencere göstermemesi için taklit edilir (bu dosyadaki diğer
removal.py testleriyle aynı, zaten doğrulanmış desen); onay kutusunun
kendisi GERÇEK bir `Gtk.CheckButton` - `set_active()`'in GERÇEKTEN
"toggled" sinyalini tetiklediği (taklit edilmediği) doğrudan kanıtlanır.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_removal_protection_checkbox -v
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk  # noqa: E402

from bulkuninstaller.backends.base import Package  # noqa: E402
from bulkuninstaller import removal  # noqa: E402


def _pkg(source, name, required_by=None):
    return Package(
        id=name, name=name, version="1.0", size=0, description="",
        source=source, required_by=required_by,
    )


class _Item:
    def __init__(self, pkg):
        self.pkg = pkg


def _make_window(pkgs):
    main_win = Gtk.Window()
    main_win._backends = []
    main_win._launcher_map = {}
    return removal.RemovalWindow(main_win, [_Item(p) for p in pkgs])


class _DialogHarness:
    """`_show_protection_warning()`'ı, GERÇEK bir pencere açmadan
    çağırıp sonucunu incelemek için gereken ortak kurulum. `Adw.
    AlertDialog` taklit edilir (bu dosyanın diğer removal.py
    testleriyle AYNI, zaten kullanılan desen) - ama eklenen onay
    kutusu/açıklama etiketi GERÇEK Gtk widget'ları, taklit edilmez."""

    def __init__(self, protected_pkg):
        self.win = _make_window([protected_pkg])
        assert self.win._protected, "test paketi is_protected()==True olmalı"
        patcher = mock.patch("bulkuninstaller.removal.Adw.AlertDialog")
        self.dialog_cls = patcher.start()
        self.addCleanup = patcher.stop
        self.dialog = mock.Mock()
        self.dialog_cls.return_value = self.dialog
        self.win._show_protection_warning(make_backup=False)

    def checkbox(self) -> Gtk.CheckButton:
        extra_box = self.dialog.set_extra_child.call_args[0][0]
        child = extra_box.get_first_child()
        assert isinstance(child, Gtk.CheckButton)
        return child

    def response_handler(self):
        # dialog.connect("response", on_response) - ikinci pozisyonel
        # argüman bağlanan geri çağırma.
        for call in self.dialog.connect.call_args_list:
            if call.args[0] == "response":
                return call.args[1]
        raise AssertionError("'response' sinyaline bağlanan geri çağırma bulunamadı")


class NoSeparateExplanationLabelTests(unittest.TestCase):
    """Onay kutusunun altındaki ayrı açıklama etiketi kaldırıldı - gövde
    metni zaten aynı riski anlattığı için tekrar olmasın diye. Onay
    kutusu, ek bölümdeki TEK çocuk olmalı."""

    def test_checkbox_is_the_only_child_of_the_extra_section(self):
        h = _DialogHarness(_pkg("pacman", "cairo", required_by=27))
        self.addCleanup(h.addCleanup)
        extra_box = h.dialog.set_extra_child.call_args[0][0]
        self.assertIsNone(extra_box.get_first_child().get_next_sibling())


class CheckboxLabelIsPartOfTheClickableAreaTests(unittest.TestCase):
    """GTK4'te `Gtk.CheckButton(label=...)`, etiketi AYRI bir widget
    olarak değil kendi şablonunun İÇİNDE barındırır - bu yüzden metnin
    üzerine tıklamak da kutunun kendisine tıklamakla AYNI, tek
    aktivasyon hedefidir (ayrı bir Gtk.Label + GestureClick gerekmez).
    `.activate()`, "widget'ın herhangi bir yerine tıklama/Space ile
    etkinleştirme" ile AYNI eylemi tetikler - gerçek bir fare tıklaması
    simüle edilmeden bunu doğrulamanın GTK'nın kendi önerdiği yolu."""

    def test_activating_the_whole_button_toggles_it_like_a_label_click_would(self):
        checkbox = Gtk.CheckButton(label="örnek metin", active=False)
        checkbox.activate()
        self.assertTrue(checkbox.get_active())
        checkbox.activate()
        self.assertFalse(checkbox.get_active())

    def test_the_labels_internal_text_widget_belongs_to_the_checkbox_itself(self):
        # Gtk.CheckButton(label=...) metni kendi BİLEŞİK şablonunun
        # (ikon + Gtk.Label) içinde, dahili bir çocuk olarak barındırır -
        # bu, benim kodumun EKLEDİĞİ (ör. eski açıklama etiketi gibi)
        # AYRI/bağımsız bir widget değildir (bkz. NoSeparateExplanation-
        # LabelTests - dialogdaki checkbox'ın kardeşsiz olduğu zaten
        # orada doğrulandı). Bu dahili etiketin GERÇEKTEN bu checkbox'a
        # ait olduğunu - başka bir widget'a değil - doğruluyoruz.
        checkbox = Gtk.CheckButton(label="örnek metin")
        internal_label = None
        child = checkbox.get_first_child()
        while child is not None:
            if isinstance(child, Gtk.Label):
                internal_label = child
            child = child.get_next_sibling()
        self.assertIsNotNone(internal_label)
        self.assertEqual(internal_label.get_label(), "örnek metin")
        self.assertIs(internal_label.get_parent(), checkbox)


class CheckboxStartsUncheckedAndProceedDisabledTests(unittest.TestCase):
    """Madde 1: kutu boşken kırmızı buton devre dışı."""

    def test_proceed_response_starts_disabled(self):
        h = _DialogHarness(_pkg("pacman", "cairo", required_by=27))
        self.addCleanup(h.addCleanup)
        h.dialog.set_response_enabled.assert_any_call("proceed", False)

    def test_checkbox_starts_unchecked(self):
        h = _DialogHarness(_pkg("pacman", "cairo", required_by=27))
        self.addCleanup(h.addCleanup)
        self.assertFalse(h.checkbox().get_active())


class CheckboxTogglingEnablesAndDisablesProceedTests(unittest.TestCase):
    """Madde 2 ve 3: işaretlenince etkin, kaldırılınca tekrar devre dışı."""

    def test_checking_the_box_enables_proceed(self):
        h = _DialogHarness(_pkg("pacman", "cairo", required_by=27))
        self.addCleanup(h.addCleanup)
        h.checkbox().set_active(True)  # GERÇEK "toggled" sinyali tetiklenir
        h.dialog.set_response_enabled.assert_called_with("proceed", True)

    def test_unchecking_the_box_disables_proceed_again(self):
        h = _DialogHarness(_pkg("pacman", "cairo", required_by=27))
        self.addCleanup(h.addCleanup)
        h.checkbox().set_active(True)
        h.checkbox().set_active(False)
        h.dialog.set_response_enabled.assert_called_with("proceed", False)


class CancelAndProceedResponsesTests(unittest.TestCase):
    """Madde 4: Vazgeç kaldırmayı iptal ediyor (hiçbir şey değişmiyor,
    _risk_acknowledged False kalıyor)."""

    def test_cancel_leaves_risk_not_acknowledged(self):
        h = _DialogHarness(_pkg("pacman", "cairo", required_by=27))
        self.addCleanup(h.addCleanup)
        h.response_handler()(h.dialog, "cancel")
        self.assertFalse(h.win._risk_acknowledged)

    def test_proceed_sets_risk_acknowledged(self):
        h = _DialogHarness(_pkg("pacman", "cairo", required_by=27))
        self.addCleanup(h.addCleanup)
        with mock.patch.object(h.win, "_on_remove") as on_remove:
            h.response_handler()(h.dialog, "proceed")
        self.assertTrue(h.win._risk_acknowledged)
        on_remove.assert_called_once_with(None, False)


class StartIsGatedBehindAcknowledgementTests(unittest.TestCase):
    """Madde 5 ve 6: onay verilmeden _start() çağrılmıyor; onay
    verildikten sonra mevcut kaldırma akışı (gerçek _on_remove mantığı,
    yeniden yazılmadı) doğru şekilde _start()'a ulaşıyor."""

    def test_without_acknowledgement_start_is_never_reached(self):
        win = _make_window([_pkg("pacman", "cairo", required_by=27)])
        with mock.patch.object(
            win, "_show_protection_warning"
        ) as warn, mock.patch.object(win, "_start") as start:
            win._on_remove(None, False)
        warn.assert_called_once_with(False)
        start.assert_not_called()

    def test_after_acknowledgement_start_is_reached(self):
        win = _make_window([_pkg("pacman", "cairo", required_by=27)])
        win._risk_acknowledged = True  # checkbox + "proceed" akışının sonucu
        with mock.patch.object(win, "_start") as start:
            win._on_remove(None, False)
        start.assert_called_once_with(backup_base=None)


class OrdinaryPackagesAreUnaffectedTests(unittest.TestCase):
    """Madde 7: sıradan (korunmayan) bir paket için yeni onay kutusu
    hiç görünmüyor - _show_protection_warning() hiç çağrılmıyor."""

    def test_ordinary_package_never_shows_the_warning(self):
        win = _make_window([_pkg("pacman", "vlc", required_by=0)])
        self.assertEqual(win._protected, [])
        with mock.patch.object(
            win, "_show_protection_warning"
        ) as warn, mock.patch.object(win, "_start") as start:
            win._on_remove(None, False)
        warn.assert_not_called()
        start.assert_called_once_with(backup_base=None)


class AcknowledgementResetsPerSessionTests(unittest.TestCase):
    """Madde 8: her yeni kaldırma penceresi (oturumu) kendi, sıfırlanmış
    _risk_acknowledged durumuyla başlıyor - önceki pencerede verilen
    onay bir SONRAKİ pencereye hiç sızmıyor."""

    def test_a_fresh_window_never_inherits_a_previous_windows_acknowledgement(self):
        win1 = _make_window([_pkg("pacman", "cairo", required_by=27)])
        win1._risk_acknowledged = True

        win2 = _make_window([_pkg("pacman", "alsa-lib", required_by=20)])
        self.assertFalse(win2._risk_acknowledged)


if __name__ == "__main__":
    unittest.main()
