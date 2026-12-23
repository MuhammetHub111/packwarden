"""criticality.py: Faz 5 — APT/dpkg native metadata katmanı
(`AptEssentialProvider`).

Gerçek bir Debian/Ubuntu/dpkg sistemine HİÇBİR çağrı yapılmaz (bu
oturumda zaten mevcut değil - bkz. görev raporu) - yalnızca saf
`classify()`/`NativeSignalProvider` fonksiyonları, sentetik `Package`
nesneleriyle test edilir. Essential/Priority alanlarının gerçek
anlamı Debian Policy Manual'ın kendi belgelerine dayanıyor, CANLI
doğrulanmadı.

Çalıştırma:
    PYTHONPATH=src python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.backends.base import Package  # noqa: E402
from bulkuninstaller.criticality import (  # noqa: E402
    NATIVE_PROVIDERS,
    AptEssentialProvider,
    DistroContext,
    PacmanRequiredByProvider,
    Tier,
    classify,
)
from bulkuninstaller.protected import is_protected  # noqa: E402


def _apt_pkg(name, essential=None, priority="", required_by=None):
    return Package(
        id=name, name=name, version="1.0", size=0, description="",
        source="apt", essential=essential, priority=priority,
        required_by=required_by,
    )


class AptEssentialProviderUnitTests(unittest.TestCase):
    """`AptEssentialProvider.evaluate()` doğrudan test ediliyor."""

    def setUp(self):
        self.provider = AptEssentialProvider()

    def test_essential_yes(self):
        # "dash" (Debian'ın varsayılan /bin/sh'si) - genel bilgiye göre
        # gerçekten Essential, CANLI doğrulanmadı.
        pkg = _apt_pkg("dash", essential=True)
        self.assertIs(self.provider.evaluate(pkg), Tier.CRITICAL)

    def test_essential_no(self):
        # dpkg'nin kendi sözleşmesi: Essential alanı yoksa apt.py bunu
        # False'a eşler (bkz. apt.py) - "hayır" sinyali gerçek ve kesin.
        pkg = _apt_pkg("openssh-server", essential=False)
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_essential_field_missing_entirely(self):
        # Satır beklenenden kısa geldiğinde apt.py None atar - "bozuk/
        # eksik veri", "hayır" değil - ikisi de aynı şekilde (sinyal
        # yok) ele alınıyor ama kavramsal olarak farklı.
        pkg = _apt_pkg("some-package", essential=None)
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_priority_required_has_no_effect_without_essential(self):
        pkg = _apt_pkg("some-package", essential=False, priority="required")
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_priority_important_has_no_effect(self):
        pkg = _apt_pkg("some-package", essential=False, priority="important")
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_priority_standard_has_no_effect(self):
        pkg = _apt_pkg("some-package", essential=False, priority="standard")
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_priority_optional_has_no_effect(self):
        pkg = _apt_pkg("some-package", essential=False, priority="optional")
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_priority_extra_has_no_effect(self):
        pkg = _apt_pkg("some-package", essential=False, priority="extra")
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_unknown_priority_value_has_no_effect_and_does_not_crash(self):
        pkg = _apt_pkg("some-package", essential=False, priority="totally-unknown-value")
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_priority_never_overrides_essential_either_direction(self):
        # Essential=True + Priority="optional" (tutarsız bir kombinasyon,
        # gerçek hayatta olmaz) - yine de Essential kazanır, Priority'nin
        # hiçbir etkisi yok.
        pkg = _apt_pkg("dash", essential=True, priority="optional")
        self.assertIs(self.provider.evaluate(pkg), Tier.CRITICAL)

    def test_corrupted_essential_value_does_not_crash(self):
        # Package frozen değil - elle bozulmuş bir değer (`is True`
        # kontrolü KASITLI, isinstance değil - bkz. criticality.py
        # yorumu) hiçbir zaman istisna fırlatmamalı.
        pkg = _apt_pkg("some-package")
        pkg.essential = "yes"  # str, bool değil - "yes" is True -> False
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_missing_metadata_fields_entirely(self):
        pkg = _apt_pkg("some-package", essential=None, priority="")
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_non_apt_backend_never_produces_a_signal(self):
        # "APT dışı backend'de provider'ın sinyal üretmemesi" - essential
        # yapay olarak True verilse bile pacman/dnf paketinde hiç
        # tetiklenmemeli.
        for source in ("pacman", "dnf", "zypper", "apk", "xbps", "portage", "nix"):
            with self.subTest(source=source):
                pkg = Package(
                    id="x", name="x", version="1", size=0, description="",
                    source=source, essential=True,
                )
                self.assertIsNone(self.provider.evaluate(pkg))

    def test_apt_is_registered_in_native_providers(self):
        self.assertIn("apt", NATIVE_PROVIDERS)
        self.assertIsInstance(NATIVE_PROVIDERS["apt"], AptEssentialProvider)


class ClassifyWithAptProviderTests(unittest.TestCase):
    """`classify()` üzerinden uçtan uca."""

    def test_essential_package_not_already_in_universal_list_becomes_critical(self):
        # "dash"/"findutils" CRITICAL_EXACT'te YOK (pacman-merkezli
        # evrensel liste bu Debian'a özgü isimleri hiç bilmiyor) - bu,
        # AptEssentialProvider'ın GERÇEK katma değeri.
        for name in ("dash", "findutils"):
            with self.subTest(name=name):
                pkg = _apt_pkg(name, essential=True)
                self.assertIs(classify(pkg).tier, Tier.CRITICAL)
                self.assertTrue(is_protected(pkg))

    def test_non_essential_server_package_stays_normal(self):
        # openssh-server Essential DEĞİL (genel bilgi) - gereksiz
        # yere CRITICAL yapılmamalı.
        pkg = _apt_pkg("openssh-server", essential=False)
        self.assertIs(classify(pkg).tier, Tier.NORMAL)

    def test_universal_critical_packages_are_unaffected_by_essential_field(self):
        # libc6/bash/coreutils/apt/dpkg zaten CRITICAL_EXACT'te -
        # Essential=False/None olsa bile (ya da hiç olmasa bile)
        # evrensel kural zaten devreye giriyor, native katmana hiç
        # ulaşılmıyor.
        for name in ("libc6", "bash", "coreutils", "apt", "dpkg"):
            with self.subTest(name=name):
                pkg = _apt_pkg(name, essential=False)
                self.assertIs(classify(pkg).tier, Tier.CRITICAL)

    def test_network_manager_and_grub_already_covered_without_essential(self):
        # Debian/Ubuntu'nun gerçek paket adları ("network-manager"
        # tireli, "grub-pc" grub-önekli) zaten evrensel listede/
        # önekte - Essential bilgisi olmasa bile CRITICAL kalıyor.
        self.assertIs(
            classify(_apt_pkg("network-manager", essential=False)).tier,
            Tier.CRITICAL,
        )
        self.assertIs(
            classify(_apt_pkg("grub-pc", essential=False)).tier, Tier.CRITICAL,
        )

    def test_linux_image_already_covered_by_kernel_family_without_essential(self):
        # Çekirdek imajı Essential olarak işaretlenmez (genel bilgi)
        # ama zaten Faz 1'in çekirdek-ailesi kuralı "linux-" önekiyle
        # yakalıyor.
        pkg = _apt_pkg("linux-image-generic", essential=False)
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)

    def test_native_provider_is_never_invoked_for_universal_critical(self):
        fake_provider = mock.Mock()
        fake_provider.evaluate.return_value = Tier.NORMAL
        with mock.patch.dict(NATIVE_PROVIDERS, {"apt": fake_provider}):
            pkg = _apt_pkg("libc6", essential=False)
            self.assertIs(classify(pkg).tier, Tier.CRITICAL)
        fake_provider.evaluate.assert_not_called()

    def test_distro_overlay_decision_still_wins_over_native_metadata(self):
        # Arch ailesi overlay'i SADECE isme ve dağıtım bağlamına bakıyor
        # (bkz. _family_distro_override) - kaynak apt olsa bile, eğer
        # ad "base-devel" ise ve dağıtım bağlamı Arch ailesindeyse,
        # overlay native sağlayıcıdan ÖNCE çalışır ve kazanır. Bu,
        # sıralamanın kaynaktan bağımsız, dağıtım bağlamına göre
        # çalıştığının kanıtı.
        pkg = _apt_pkg("base-devel", essential=True)  # yapay/gerçekçi değil
        result = classify(
            pkg, distro=DistroContext(id="cachyos", id_like=("arch",))
        )
        self.assertIs(result.tier, Tier.CONTEXTUAL_RISK)

    def test_ordinary_debian_package_unaffected_by_debian_overlay(self):
        # Faz 5 sırasında Debian ailesi için hiçbir overlay kuralı
        # yoktu - Faz 14 "login"/"mount"/"login.defs" için birini
        # ekledi (bkz. criticality.py: _FAMILY_OVERLAYS["debian"]),
        # ama bu, SIRADAN bir Debian paketini (overlay'de adı
        # geçmeyen) hâlâ etkilememeli.
        pkg = _apt_pkg("some-ordinary-package", essential=False)
        result = classify(pkg, distro=DistroContext(id="debian", id_like=()))
        self.assertIs(result.tier, Tier.NORMAL)

    def test_error_while_evaluating_apt_metadata_does_not_crash(self):
        broken_provider = mock.Mock()
        broken_provider.evaluate.side_effect = RuntimeError("simüle edilmiş hata")
        with mock.patch.dict(NATIVE_PROVIDERS, {"apt": broken_provider}):
            pkg = _apt_pkg("dash", essential=True, required_by=None)
            result = classify(pkg)  # istisna sızmamalı
        # Sağlayıcı bozuk olduğu için sinyal yok - required_by de yok,
        # hiçbir evrensel kural eşleşmiyor -> NORMAL'e düşer, ama en
        # önemlisi hiç ÇÖKMEDİ.
        self.assertIs(result.tier, Tier.NORMAL)

    def test_pacman_provider_behavior_is_unaffected_by_apt_provider_addition(self):
        self.assertIn("pacman", NATIVE_PROVIDERS)
        self.assertIsInstance(NATIVE_PROVIDERS["pacman"], PacmanRequiredByProvider)
        pkg = Package(
            id="cairo", name="cairo", version="1", size=0, description="",
            source="pacman", required_by=20,
        )
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)

    def test_is_protected_compatibility(self):
        self.assertTrue(is_protected(_apt_pkg("dash", essential=True)))
        self.assertFalse(is_protected(_apt_pkg("openssh-server", essential=False)))


if __name__ == "__main__":
    unittest.main()
