"""criticality.py: Faz 10.1 — Gentoo çekirdek paketi sınıflandırma
düzeltmesi.

Faz 10 araştırmasının bulduğu gerileme: Gentoo'nun kendi çekirdek
paket adları ("gentoo-kernel", "gentoo-kernel-bin", "gentoo-sources")
`_classify_kernel_family()`'nin "linux"/"kernel" önek kontrolüne hiç
uymadığından yanlışlıkla NORMAL kalıyordu (bkz. Faz 10 raporu —
`classify()` bu isimlerle GERÇEKTEN ÇALIŞTIRILARAK doğrulandı).

Gerçek bir Gentoo sistemine HİÇBİR çağrı yapılmaz (bu oturumda zaten
mevcut değil) - yalnızca saf `classify()` fonksiyonu, sentetik
`Package` nesneleriyle test edilir.

Çalıştırma:
    PYTHONPATH=src python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.backends.base import Package  # noqa: E402
from bulkuninstaller.criticality import Tier, classify  # noqa: E402
from bulkuninstaller.protected import is_protected  # noqa: E402


def _pkg(name, source="pacman"):
    return Package(
        id=name, name=name, version="1.0", size=0, description="", source=source,
    )


class GentooKernelImagesAreCriticalTests(unittest.TestCase):
    """1-2: gentoo-kernel / gentoo-kernel-bin CRITICAL olmalı."""

    def test_gentoo_kernel_is_critical(self):
        self.assertIs(classify(_pkg("gentoo-kernel", "portage")).tier, Tier.CRITICAL)
        self.assertTrue(is_protected(_pkg("gentoo-kernel", "portage")))

    def test_gentoo_kernel_bin_is_critical(self):
        self.assertIs(
            classify(_pkg("gentoo-kernel-bin", "portage")).tier, Tier.CRITICAL
        )
        self.assertTrue(is_protected(_pkg("gentoo-kernel-bin", "portage")))

    def test_defensively_versioned_gentoo_kernel_bin_name_is_still_critical(self):
        # Görev metninde verilen örnek - normalde portage.py zaten
        # sürümü ayırır, ama bu, sonek eşleşmesinin sürüm sızıntısına
        # karşı dayanıklı olduğunu kanıtlıyor.
        self.assertIs(
            classify(_pkg("gentoo-kernel-bin-6.x", "portage")).tier, Tier.CRITICAL
        )


class GentooSourcesGetsItsOwnTechnicalRoleTests(unittest.TestCase):
    """3: gentoo-sources'ın teknik rolüne uygun karar - ÇALIŞAN bir
    imaj değil, bir KAYNAK ağacı; CRITICAL DEĞİL, CONTEXTUAL_RISK."""

    def test_gentoo_sources_is_contextual_risk_not_critical(self):
        result = classify(_pkg("gentoo-sources", "portage"))
        self.assertIs(result.tier, Tier.CONTEXTUAL_RISK)

    def test_gentoo_sources_is_not_protected(self):
        # CONTEXTUAL_RISK, eski is_protected() sözleşmesinde False'a
        # karşılık gelir.
        self.assertFalse(is_protected(_pkg("gentoo-sources", "portage")))

    def test_defensively_versioned_gentoo_sources_name_stays_contextual_risk(self):
        self.assertIs(
            classify(_pkg("gentoo-sources-6.x", "portage")).tier,
            Tier.CONTEXTUAL_RISK,
        )


class ExistingKernelAccessoryPolicyIsPreservedTests(unittest.TestCase):
    """4: başlık/mikroyazılım/belge paketlerinin mevcut politikası
    (Faz 1) hiç değişmedi."""

    def test_headers_and_firmware_stay_contextual_risk(self):
        for name in ("linux-headers", "kernel-headers", "linux-firmware",
                     "linux-cachyos-headers"):
            with self.subTest(name=name):
                self.assertIs(classify(_pkg(name)).tier, Tier.CONTEXTUAL_RISK)

    def test_docs_stays_normal(self):
        self.assertIs(classify(_pkg("linux-docs")).tier, Tier.NORMAL)


class UnrelatedGentooPrefixedPackagesStayNormalTests(unittest.TestCase):
    """5: "gentoo-" ile başlayan ama çekirdekle ilgisi olmayan GERÇEK
    bir paket (ör. OpenRC init betikleri için yardımcı fonksiyonlar
    sağlayan bir paket) yanlışlıkla yakalanmamalı."""

    def test_unrelated_gentoo_prefixed_package_stays_normal(self):
        for name in ("gentoo-functions", "gentoo-perl-overlay", "gentoo-gpg-keys"):
            with self.subTest(name=name):
                self.assertIs(classify(_pkg(name, "portage")).tier, Tier.NORMAL)


class PreviouslySupportedKernelNamesAreUnchangedTests(unittest.TestCase):
    """6: Arch/CachyOS/Fedora çekirdek isimleri hiç değişmedi (Faz 1
    regresyon kontrolü)."""

    def test_arch_cachyos_kernel_names_still_critical(self):
        for name in ("linux", "linux-lts", "linux-cachyos"):
            with self.subTest(name=name):
                self.assertIs(classify(_pkg(name)).tier, Tier.CRITICAL)

    def test_fedora_kernel_names_still_critical(self):
        for name in ("kernel", "kernel-core"):
            with self.subTest(name=name):
                self.assertIs(classify(_pkg(name)).tier, Tier.CRITICAL)


class FalsePositiveRegressionTests(unittest.TestCase):
    """7: linuxcnc gibi yanlış pozitifler hâlâ oluşmuyor (Faz 1
    regresyon kontrolü)."""

    def test_linuxcnc_is_not_mistaken_for_the_kernel(self):
        self.assertIs(classify(_pkg("linuxcnc")).tier, Tier.NORMAL)


class PortageCategoryNameVersionParsingTests(unittest.TestCase):
    """8: kategori/ad biçimindeki GERÇEK Portage kimlikleri, tam
    `classify()` üzerinden (yalnızca `_classify_kernel_family()`
    değil) doğru ayrıştırılıyor - `_unqualified_name()`'in kategori
    ayıklaması zaten mevcuttu (Faz 0), bu fazda dokunulmadı."""

    def test_full_category_qualified_names_are_classified_correctly(self):
        cases = {
            "sys-kernel/gentoo-kernel": Tier.CRITICAL,
            "sys-kernel/gentoo-kernel-bin": Tier.CRITICAL,
            "sys-kernel/gentoo-sources": Tier.CONTEXTUAL_RISK,
            "sys-kernel/linux-headers": Tier.CONTEXTUAL_RISK,
        }
        for name, expected_tier in cases.items():
            with self.subTest(name=name):
                pkg = Package(
                    id=name, name=name, version="1.0", size=0, description="",
                    source="portage",
                )
                self.assertIs(classify(pkg).tier, expected_tier)


if __name__ == "__main__":
    unittest.main()
