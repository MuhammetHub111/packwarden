"""criticality.py / protected.py: Faz 0 göç doğrulaması.

Gerçek paket kaldırma/sistem değişikliği YAPILMAZ - yalnızca saf
fonksiyonlar (`classify()`, `is_protected()`, `_unqualified_name()`)
test edilir.

Amaç: sınıflandırma mantığının protected.py'den criticality.py'ye
TAŞINMASININ, is_protected(pkg) sözleşmesinde HİÇBİR davranış
değişikliğine yol açmadığını kanıtlamak.

Çalıştırma:
    PYTHONPATH=src python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.backends.base import Package  # noqa: E402
from bulkuninstaller.criticality import (  # noqa: E402
    Classification,
    Tier,
    classify,
)
from bulkuninstaller.protected import _unqualified_name, is_protected  # noqa: E402


def _pkg(source, name, required_by=None):
    return Package(
        id=name, name=name, version="1.0", size=0, description="",
        source=source, required_by=required_by,
    )


# protected.py'nin eski halinin aynısı - taşıma SONRASI da aynı sonucu
# vermesi gereken geniş bir örnek kümesi. Kasıtlı olarak önceki
# test_protected_multiarch.py'den BAĞIMSIZ, kendi içinde tam bir küme -
# ikisi birbirini TEKRARLASIN diye değil, biri bozulursa diğerinin
# hâlâ ayakta kalması için.
_SAMPLE_PACKAGES = [
    _pkg("pacman", "glibc"),
    _pkg("pacman", "systemd"),
    _pkg("pacman", "linux-lts"),
    _pkg("pacman", "grub"),
    _pkg("pacman", "firefox"),
    _pkg("pacman", "htop"),
    _pkg("apt", "glibc:amd64"),
    _pkg("apt", "glibc:i386"),
    _pkg("apt", "nvidia-utils:amd64"),
    _pkg("apt", "htop:amd64"),
    _pkg("dnf", "glibc.x86_64"),
    _pkg("zypper", "mesa.i686"),
    _pkg("portage", "sys-libs/glibc:2.2"),
    _pkg("portage", "dev-lang/spidermonkey:78"),
    _pkg("flatpak", "glibc:amd64"),  # SYSTEM_SOURCES dışı - hiç korunmaz
    _pkg("snap", "systemd"),           # SYSTEM_SOURCES dışı - hiç korunmaz
    _pkg("pacman", "cairo", required_by=20),   # required_by eşiği
    _pkg("pacman", "cairo", required_by=5),    # eşiğin altında
    _pkg("apt", "libfoo:amd64", required_by=20),
    _pkg("dnf", "python3.11"),  # nokta GERÇEKTEN adın parçası, mimari değil
]


class IsProtectedMatchesCriticalTierTests(unittest.TestCase):
    """is_protected(pkg) == (classify(pkg).tier is Tier.CRITICAL)
    HER paket için doğru olmalı - bu, Faz 0'ın tek gerçek başarı
    ölçütü."""

    def test_equivalence_on_sample_packages(self):
        for pkg in _SAMPLE_PACKAGES:
            with self.subTest(source=pkg.source, name=pkg.name):
                expected = classify(pkg).tier is Tier.CRITICAL
                self.assertEqual(
                    is_protected(pkg), expected,
                    f"is_protected({pkg.name!r}) ile classify(...).tier "
                    f"is Tier.CRITICAL birbirinden FARKLI sonuç verdi",
                )

    def test_critical_packages_are_still_true(self):
        self.assertTrue(is_protected(_pkg("pacman", "glibc")))
        self.assertTrue(is_protected(_pkg("pacman", "systemd")))
        self.assertTrue(is_protected(_pkg("pacman", "linux-lts")))

    def test_ordinary_packages_are_still_false(self):
        self.assertFalse(is_protected(_pkg("pacman", "firefox")))
        self.assertFalse(is_protected(_pkg("pacman", "htop")))

    def test_non_system_source_is_still_never_protected(self):
        self.assertFalse(is_protected(_pkg("flatpak", "glibc:amd64")))
        self.assertFalse(is_protected(_pkg("snap", "systemd")))

    def test_required_by_threshold_still_grants_true_not_contextual(self):
        # Faz 0'ın en kritik davranış-eşdeğerliği noktası: eşik aşılınca
        # eski kod True veriyordu - yeni kodda bu hâlâ Tier.CRITICAL
        # olmalı, Tier.CONTEXTUAL_RISK'e düşürülmemeli.
        pkg = _pkg("pacman", "cairo", required_by=20)
        result = classify(pkg)
        self.assertIs(result.tier, Tier.CRITICAL)
        self.assertTrue(is_protected(pkg))

    def test_required_by_below_threshold_is_still_false(self):
        pkg = _pkg("pacman", "cairo", required_by=5)
        self.assertIs(classify(pkg).tier, Tier.NORMAL)
        self.assertFalse(is_protected(pkg))


class ClassifyReturnsRichClassificationTests(unittest.TestCase):
    """Yeni classify() API'sinin şekli - Faz 0'ın eklediği tek yeni
    gözlemlenebilir davranış (eski API'yi bozmadan)."""

    def test_classify_returns_a_classification_instance(self):
        result = classify(_pkg("pacman", "glibc"))
        self.assertIsInstance(result, Classification)
        self.assertIsInstance(result.tier, Tier)
        self.assertIsInstance(result.reason, str)
        self.assertTrue(result.reason)  # her zaman dolu, asla boş değil

    def test_tier_has_exactly_three_members(self):
        self.assertEqual(
            {t.name for t in Tier}, {"CRITICAL", "CONTEXTUAL_RISK", "NORMAL"}
        )

    def test_contextual_risk_is_never_produced_in_phase_0(self):
        # Faz 0'ın kasıtlı sınırı: CONTEXTUAL_RISK tanımlı ama hiçbir
        # kural onu üretmiyor. Geniş bir örnek kümesinde bunu doğrula.
        for pkg in _SAMPLE_PACKAGES:
            with self.subTest(source=pkg.source, name=pkg.name):
                self.assertIsNot(classify(pkg).tier, Tier.CONTEXTUAL_RISK)


class UnqualifiedNameReExportTests(unittest.TestCase):
    """_unqualified_name() hem criticality.py'de (gerçek tanım) hem
    protected.py'de (re-export, orphans.py:17'nin hâlâ çalışması için)
    erişilebilir olmalı ve AYNI fonksiyon olmalı."""

    def test_same_function_object_both_modules(self):
        from bulkuninstaller.criticality import (
            _unqualified_name as crit_unqualified,
        )
        self.assertIs(_unqualified_name, crit_unqualified)

    def test_behavior_unchanged(self):
        self.assertEqual(_unqualified_name("glibc:amd64"), "glibc")
        self.assertEqual(_unqualified_name("glibc.x86_64"), "glibc")
        self.assertEqual(_unqualified_name("python3.11"), "python3.11")
        self.assertEqual(_unqualified_name("sys-libs/glibc:2.2"), "glibc")


if __name__ == "__main__":
    unittest.main()
