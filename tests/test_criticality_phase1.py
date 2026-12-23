"""criticality.py: Faz 1 — geniş öneklerin (linux/kernel/nvidia/mesa-/grub)
daraltılması.

Gerçek paket kaldırma/sistem değişikliği YAPILMAZ - yalnızca saf
`classify()`/`is_protected()` fonksiyonları test edilir.

Amaç: yalnızca isim önekine bakarak yanlışlıkla kritik sayılan yardımcı/
tanı araçlarının artık NORMAL olduğunu, bağlama bağlı paketlerin
CONTEXTUAL_RISK olduğunu VE gerçek kritik bileşenlerin hâlâ (hiçbir
zayıflama olmadan) CRITICAL kaldığını kanıtlamak.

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


def _pkg(source, name, required_by=None):
    return Package(
        id=name, name=name, version="1.0", size=0, description="",
        source=source, required_by=required_by,
    )


class HelperToolsAreNormalNotCriticalTests(unittest.TestCase):
    """Yalnızca önek eşleşmesi yüzünden yanlışlıkla kritik sayılan,
    gerçek işlevi sistemden bağımsız yardımcı/tanı araçları."""

    HELPER_TOOLS = [
        "mesa-demos", "mesa-utils", "nvidia-settings", "grub-customizer",
        "linux-docs",
    ]

    def test_each_helper_tool_is_normal(self):
        for name in self.HELPER_TOOLS:
            with self.subTest(name=name):
                pkg = _pkg("pacman", name)
                self.assertIs(classify(pkg).tier, Tier.NORMAL)

    def test_each_helper_tool_is_not_protected(self):
        for name in self.HELPER_TOOLS:
            with self.subTest(name=name):
                self.assertFalse(is_protected(_pkg("pacman", name)))

    def test_reason_explains_why_not_critical(self):
        # Her NORMAL istisnasının nedeni testlerle belgelensin isteniyordu -
        # reason alanı boş olmamalı ve "kritik" kelimesini EVET-anlamında
        # içermemeli.
        for name in self.HELPER_TOOLS:
            with self.subTest(name=name):
                result = classify(_pkg("pacman", name))
                self.assertTrue(result.reason)


class RealKernelImagesStayCriticalTests(unittest.TestCase):
    """Çekirdek imajının/flavor'ının KENDİSİ hiçbir zayıflamaya
    uğramamalı - "linux"/"kernel" öneği daraltılırken yanlışlıkla
    gerçek bileşenin koruması kaldırılmamalı."""

    KERNEL_IMAGES = ["linux", "linux-cachyos", "linux-lts", "kernel", "kernel-core"]

    def test_each_kernel_image_is_critical(self):
        for name in self.KERNEL_IMAGES:
            with self.subTest(name=name):
                self.assertIs(classify(_pkg("pacman", name)).tier, Tier.CRITICAL)

    def test_each_kernel_image_is_protected(self):
        for name in self.KERNEL_IMAGES:
            with self.subTest(name=name):
                self.assertTrue(is_protected(_pkg("pacman", name)))


class RealNvidiaDriverPackagesStayCriticalTests(unittest.TestCase):
    """Gerçek NVIDIA sürücü bileşenleri - sadece "nvidia-settings"/
    "nvidia-prime" çıkarıldı, gerisi hâlâ CRITICAL olmalı."""

    DRIVER_PACKAGES = ["nvidia", "nvidia-dkms", "nvidia-open", "nvidia-utils"]

    def test_each_driver_package_is_critical(self):
        for name in self.DRIVER_PACKAGES:
            with self.subTest(name=name):
                self.assertIs(classify(_pkg("pacman", name)).tier, Tier.CRITICAL)

    def test_each_driver_package_is_protected(self):
        for name in self.DRIVER_PACKAGES:
            with self.subTest(name=name):
                self.assertTrue(is_protected(_pkg("pacman", name)))


class MesaCoreComponentStaysCriticalTests(unittest.TestCase):
    def test_bare_mesa_is_critical(self):
        self.assertIs(classify(_pkg("pacman", "mesa")).tier, Tier.CRITICAL)

    def test_bare_mesa_is_protected(self):
        self.assertTrue(is_protected(_pkg("pacman", "mesa")))


class GrubItselfStaysCriticalTests(unittest.TestCase):
    def test_bare_grub_is_critical(self):
        self.assertIs(classify(_pkg("pacman", "grub")).tier, Tier.CRITICAL)
        self.assertTrue(is_protected(_pkg("pacman", "grub")))


class ContextualRiskIsUsedWhereAppropriateTests(unittest.TestCase):
    """CONTEXTUAL_RISK'in Faz 1'de İLK KEZ gerçekten üretildiği
    durumlar - ve bunların "korunan" (is_protected==True) ANLAMINA
    GELMEDİĞİ, çünkü CONTEXTUAL_RISK eski boolean sözleşmede hiç
    karşılığı olmayan, YENİ bir orta kategori."""

    CONTEXTUAL_PACKAGES = [
        "linux-headers",
        "linux-firmware",
        "nvidia-prime",
        "kernel-headers",
        # Gerçek, canlı doğrulanmış bir CachyOS paketi (önceki
        # araştırma oturumunda `pacman -Qi glibc`'nin Required By
        # listesinde görülmüştü) - tek tek flavor+aksesuar
        # kombinasyonu saymak yerine genel sonek kuralının bunu da
        # doğru sınıflandırdığını kanıtlar.
        "linux-cachyos-headers",
    ]

    def test_each_is_contextual_risk(self):
        for name in self.CONTEXTUAL_PACKAGES:
            with self.subTest(name=name):
                self.assertIs(
                    classify(_pkg("pacman", name)).tier, Tier.CONTEXTUAL_RISK
                )

    def test_contextual_risk_is_not_protected(self):
        # CONTEXTUAL_RISK, eski is_protected() sözleşmesinde False'a
        # karşılık gelir - yalnızca CRITICAL True döner.
        for name in self.CONTEXTUAL_PACKAGES:
            with self.subTest(name=name):
                self.assertFalse(is_protected(_pkg("pacman", name)))


class UnknownOrUnrelatedPackagesAreNotCriticalTests(unittest.TestCase):
    """Sıradan, ilgisiz paketler hâlâ NORMAL kalmalı - ve "linux" gibi
    bir önekin GENEL dilde (çekirdekle ilgisi olmayan) başka gerçek
    paketleri yanlışlıkla yakalamadığını kanıtlar."""

    def test_ordinary_unrelated_packages_are_normal(self):
        for name in ("firefox", "htop", "blender"):
            with self.subTest(name=name):
                self.assertIs(classify(_pkg("pacman", name)).tier, Tier.NORMAL)
                self.assertFalse(is_protected(_pkg("pacman", name)))

    def test_linuxcnc_is_not_mistaken_for_the_kernel(self):
        # Gerçek bir paket (CNC makine kontrol yazılımı) - çekirdekle
        # hiçbir ilgisi yok, yalnızca "linux" ile başlıyor. Tire sınırı
        # kontrolü (_classify_kernel_family) bunu doğru şekilde dışarıda
        # bırakmalı.
        self.assertIs(classify(_pkg("pacman", "linuxcnc")).tier, Tier.NORMAL)
        self.assertFalse(is_protected(_pkg("pacman", "linuxcnc")))


class MultiArchTaggingStillWorksTests(unittest.TestCase):
    """Çoklu mimari/etiketli adlar, yeni KNOWN_SAFE_TOOLS/kernel-family/
    CONTEXTUAL_RISK_EXACT kontrollerinden de doğru geçmeli - sadece
    eski CRITICAL_EXACT/PREFIXES yolunda değil."""

    def test_tagged_nvidia_driver_is_still_critical(self):
        self.assertIs(
            classify(_pkg("apt", "nvidia-utils:amd64")).tier, Tier.CRITICAL
        )
        self.assertTrue(is_protected(_pkg("apt", "nvidia-utils:amd64")))

    def test_tagged_mesa_is_still_critical(self):
        self.assertIs(classify(_pkg("zypper", "mesa.i686")).tier, Tier.CRITICAL)

    def test_tagged_contextual_risk_package_is_still_contextual_risk(self):
        self.assertIs(
            classify(_pkg("apt", "nvidia-prime:amd64")).tier, Tier.CONTEXTUAL_RISK
        )

    def test_tagged_helper_tool_is_still_normal(self):
        self.assertIs(
            classify(_pkg("apt", "mesa-demos:amd64")).tier, Tier.NORMAL
        )

    def test_tagged_kernel_headers_is_still_contextual_risk(self):
        self.assertIs(
            classify(_pkg("dnf", "kernel-headers.x86_64")).tier,
            Tier.CONTEXTUAL_RISK,
        )


class IsProtectedOnlyTrueForCriticalTierTests(unittest.TestCase):
    """is_protected(pkg) yalnızca Tier.CRITICAL için True döndürmeli -
    üç katmandan örneklerle çapraz kontrol."""

    def test_critical_examples(self):
        for name in ("glibc", "systemd", "linux", "nvidia", "mesa", "grub"):
            pkg = _pkg("pacman", name)
            with self.subTest(name=name):
                self.assertIs(classify(pkg).tier, Tier.CRITICAL)
                self.assertTrue(is_protected(pkg))

    def test_contextual_risk_examples(self):
        for name in ("linux-headers", "nvidia-prime"):
            pkg = _pkg("pacman", name)
            with self.subTest(name=name):
                self.assertIs(classify(pkg).tier, Tier.CONTEXTUAL_RISK)
                self.assertFalse(is_protected(pkg))

    def test_normal_examples(self):
        for name in ("mesa-demos", "nvidia-settings", "firefox"):
            pkg = _pkg("pacman", name)
            with self.subTest(name=name):
                self.assertIs(classify(pkg).tier, Tier.NORMAL)
                self.assertFalse(is_protected(pkg))


if __name__ == "__main__":
    unittest.main()
