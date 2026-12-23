"""removal.py: Faz 2 — CONTEXTUAL_RISK paketleri için hafif, engellemeyen
bilgilendirme (CRITICAL'in checkbox/zorunlu-onay mekanizmasından tamamen
ayrı).

Gerçek paket kaldırma/sistem değişikliği YAPILMAZ. `Adw.AlertDialog`
taklit edilir (bu dosyadaki diğer removal.py testleriyle AYNI, zaten
kullanılan desen - bkz. test_removal_protection_checkbox.py); paket
listesindeki satırlar (`Adw.ActionRow`/`Adw.ExpanderRow`) GERÇEK
widget'lardır.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/home/muhammet/RecoveredProjects/packwarden/src \
        python3 -m unittest tests.test_removal_contextual_risk_badge -v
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
from bulkuninstaller.criticality import Tier, classify  # noqa: E402
from bulkuninstaller.i18n import _  # noqa: E402
from bulkuninstaller import removal  # noqa: E402
from bulkuninstaller.removal import _risk_badge  # noqa: E402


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


# Her üç katmandan birer gerçek örnek (Faz 1'de sınıflandırılmış) +
# sıradan bir paket.
_CRITICAL_PKG = _pkg("pacman", "glibc")
_CONTEXTUAL_RISK_PKG = _pkg("pacman", "linux-headers")
_NORMAL_PKG = _pkg("pacman", "firefox")


class RiskBadgeFunctionTests(unittest.TestCase):
    """`_risk_badge()` — saf karar mantığı, gerçek GTK widget'ı
    oluşturmadan doğrudan test edilebiliyor."""

    def test_critical_package_gets_warning_badge(self):
        # _() aktif locale'e göre çevirir (bu testin host'u Türkçe) - bu
        # yüzden beklenen metin de _() ÜZERİNDEN alınıyor, sabit İngilizce
        # dize ile karşılaştırılmıyor.
        icon, css, suffix, tooltip = _risk_badge(_CRITICAL_PKG)
        self.assertEqual(icon, "dialog-warning-symbolic")
        self.assertEqual(css, "warning")
        self.assertIn(_("critical system package"), suffix)
        self.assertIsNone(tooltip)

    def test_contextual_risk_package_gets_info_badge(self):
        icon, css, suffix, tooltip = _risk_badge(_CONTEXTUAL_RISK_PKG)
        self.assertEqual(icon, "dialog-information-symbolic")
        self.assertIsNone(css)  # CRITICAL'in "warning" rengini TAŞIMIYOR
        self.assertIn(_("may affect some configurations"), suffix)
        expected_tooltip = _(
            "This package may be related to some system functions. "
            "Removing it may affect certain features depending on "
            "your current configuration."
        )
        self.assertEqual(tooltip, expected_tooltip)

    def test_normal_package_gets_no_badge(self):
        self.assertIsNone(_risk_badge(_NORMAL_PKG))

    def test_critical_and_contextual_risk_badges_are_textually_distinct(self):
        # Aynı paket asla ikisini birden alamaz (classify() karşılıklı
        # dışlayıcı) - ama ayrıca İKİ farklı rozetin GÖRSEL olarak da
        # (ikon + metin) birbirinden ayırt edilebildiğini doğruluyoruz,
        # kullanıcı yanlışlıkla ikisini aynı şey sanmasın diye.
        critical = _risk_badge(_CRITICAL_PKG)
        contextual = _risk_badge(_CONTEXTUAL_RISK_PKG)
        self.assertNotEqual(critical[0], contextual[0])  # farklı ikon
        self.assertNotEqual(critical[2], contextual[2])  # farklı metin


class MixedBatchClassificationTests(unittest.TestCase):
    """Birden fazla paket seçildiğinde her birinin sınıfı AYRI AYRI ve
    doğru değerlendiriliyor - bir kategori diğerini örtmüyor/karıştırmıyor."""

    def setUp(self):
        self.win = _make_window(
            [_CRITICAL_PKG, _CONTEXTUAL_RISK_PKG, _NORMAL_PKG]
        )

    def test_protected_contains_only_the_critical_package(self):
        self.assertEqual(self.win._protected, [_CRITICAL_PKG])

    def test_contextual_risk_contains_only_the_contextual_risk_package(self):
        self.assertEqual(self.win._contextual_risk, [_CONTEXTUAL_RISK_PKG])

    def test_protected_and_contextual_risk_never_overlap(self):
        # "Bir paket aynı anda iki farklı risk uyarısı almıyor" - liste
        # düzeyinde doğrulama.
        protected_ids = {p.id for p in self.win._protected}
        contextual_ids = {p.id for p in self.win._contextual_risk}
        self.assertEqual(protected_ids & contextual_ids, set())

    def test_normal_package_is_in_neither_list(self):
        self.assertNotIn(_NORMAL_PKG, self.win._protected)
        self.assertNotIn(_NORMAL_PKG, self.win._contextual_risk)


class ContextualRiskDoesNotTriggerCriticalGateTests(unittest.TestCase):
    """CONTEXTUAL_RISK paketleri CRITICAL'in checkbox/zorunlu-onay
    mekanizmasını HİÇ tetiklemiyor - "normal kaldırma akışı" aynen
    çalışıyor (bkz. test_removal_protection_checkbox.py:
    OrdinaryPackagesAreUnaffectedTests ile aynı desen)."""

    def test_only_contextual_risk_package_never_shows_the_warning_dialog(self):
        win = _make_window([_CONTEXTUAL_RISK_PKG])
        self.assertEqual(win._protected, [])  # is_protected() == False
        self.assertEqual(win._contextual_risk, [_CONTEXTUAL_RISK_PKG])
        with mock.patch.object(
            win, "_show_protection_warning"
        ) as warn, mock.patch.object(win, "_start") as start:
            win._on_remove(None, False)
        warn.assert_not_called()
        start.assert_called_once_with(backup_base=None)

    def test_mixed_batch_warning_lists_only_the_critical_package(self):
        # CRITICAL + CONTEXTUAL_RISK birlikte seçildiğinde, zorunlu onay
        # diyaloğu açılıyor (CRITICAL yüzünden) AMA diyalogdaki isim
        # listesi (_protected) CONTEXTUAL_RISK paketini HİÇ içermiyor.
        win = _make_window([_CRITICAL_PKG, _CONTEXTUAL_RISK_PKG])
        with mock.patch.object(win, "_show_protection_warning") as warn:
            win._on_remove(None, False)
        warn.assert_called_once_with(False)
        self.assertEqual(win._protected, [_CRITICAL_PKG])


class CriticalProtectionIsUnchangedTests(unittest.TestCase):
    """Faz 2'nin CRITICAL davranışına HİÇ dokunmadığının regresyon
    kanıtı - `is_protected()` hâlâ aynı sözleşmeyle çalışıyor, mevcut
    `_show_protection_warning()`/checkbox akışı (test_removal_
    protection_checkbox.py'de zaten ayrıntılı test edildi) bu dosyadan
    hiç değiştirilmedi."""

    def test_critical_package_is_still_protected(self):
        self.assertTrue(removal.is_protected(_CRITICAL_PKG))

    def test_window_with_only_a_critical_package_still_gates_removal(self):
        win = _make_window([_CRITICAL_PKG])
        with mock.patch.object(win, "_show_protection_warning") as warn:
            win._on_remove(None, False)
        warn.assert_called_once_with(False)


class ClassifyAndIsProtectedAgreeTests(unittest.TestCase):
    """Faz 0/1 eşdeğerliğinin bu dosyadaki (removal.py) kullanım
    noktasında da doğru olduğunu doğrular - `is_protected(pkg)` burada
    da yalnızca `Tier.CRITICAL` için True."""

    def test_critical(self):
        self.assertIs(classify(_CRITICAL_PKG).tier, Tier.CRITICAL)
        self.assertTrue(removal.is_protected(_CRITICAL_PKG))

    def test_contextual_risk_is_not_protected(self):
        self.assertIs(classify(_CONTEXTUAL_RISK_PKG).tier, Tier.CONTEXTUAL_RISK)
        self.assertFalse(removal.is_protected(_CONTEXTUAL_RISK_PKG))

    def test_normal_is_not_protected(self):
        self.assertIs(classify(_NORMAL_PKG).tier, Tier.NORMAL)
        self.assertFalse(removal.is_protected(_NORMAL_PKG))


if __name__ == "__main__":
    unittest.main()
