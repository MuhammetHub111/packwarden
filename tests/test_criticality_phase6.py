"""criticality.py: Faz 6 — XBPS/Void Linux native metadata araştırması.

SONUÇ: hiçbir provider eklenmedi (bkz. görev raporu) - `xbps-query -m`
(manuel kurulum) pacman'ın `Install Reason`ı / apt'nin `Install
Reason`ıyla AYNI temel sorunu taşıyor: kullanıcı niyetini/geçmişini
gösterir, sistem önemini DEĞİL. Bu dosya bu yüzden YENİ bir
`XbpsNativeMetadataProvider`'ı DEĞİL, XBPS paketlerinin provider'sız
hâlde de (yalnızca evrensel/aile/dağıtım/required_by katmanlarıyla)
doğru ve güvenli sınıflandırıldığını kanıtlıyor.

Gerçek bir Void Linux/XBPS sistemine HİÇBİR çağrı yapılmaz (bu oturumda
zaten mevcut değil) - yalnızca saf `classify()` fonksiyonu, sentetik
`Package` nesneleriyle test edilir.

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


def _xbps_pkg(name, install_reason="", required_by=None):
    return Package(
        id=name, name=name, version="1.0", size=0, description="",
        source="xbps", install_reason=install_reason, required_by=required_by,
    )


class NoProviderIsRegisteredForXbpsTests(unittest.TestCase):
    """Araştırma sonucu: güvenilir bir sinyal bulunamadı - "xbps"
    `NATIVE_PROVIDERS`'ta YOK, tıpkı dnf/zypper/apk/portage/nix gibi."""

    def test_xbps_has_no_registered_provider(self):
        self.assertNotIn("xbps", NATIVE_PROVIDERS)

    def test_only_pacman_and_apt_are_registered_so_far(self):
        self.assertEqual(set(NATIVE_PROVIDERS.keys()), {"pacman", "apt"})


class ManualInstallInformationDoesNotDriveClassificationTests(unittest.TestCase):
    """"Manuel kurulmuş paket" / "bağımlılık olarak kurulmuş paket" -
    XBPS'in `install_reason`'ı (xbps.py HİÇ doldurmuyor, ama Package
    modelinde genel bir alan olarak var) hiçbir sınıflandırma kararını
    ETKİLEMİYOR - tıpkı pacman/apt'te olduğu gibi (bkz. Faz 4/5
    raporları, aynı bulgu)."""

    def test_manually_installed_ordinary_app_stays_normal(self):
        # "Sıradan manuel uygulama" - EN YAYGIN durum: bir kullanıcının
        # `xbps-install firefox` demesi onu kritik yapmaz.
        pkg = _xbps_pkg("firefox", install_reason="explicit")
        self.assertIs(classify(pkg).tier, Tier.NORMAL)

    def test_dependency_installed_critical_package_still_critical(self):
        # "Sistem açısından önemli fakat bağımlılık olarak kurulmuş
        # paket" - glibc genelde base-system'ın bağımlılığı olarak
        # gelir (genel bilgi, canlı doğrulanmadı), ASLA elle
        # `xbps-install glibc` denmez - yine de CRITICAL_EXACT zaten
        # yakalıyor, install_reason'dan tamamen bağımsız.
        pkg = _xbps_pkg("glibc", install_reason="dependency")
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)

    def test_manually_installed_critical_package_is_not_critical_because_of_that(self):
        # Ters senaryo: "linux" (Void'de çekirdek paketinin GERÇEK adı,
        # Arch'taki gibi flavor'lanmamış) kullanıcı tarafından elle
        # seçilmiş olabilir - ama bunu CRITICAL yapan install_reason
        # DEĞİL, zaten var olan çekirdek-ailesi kuralı.
        pkg = _xbps_pkg("linux", install_reason="explicit")
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)

    def test_missing_install_reason_metadata_has_no_effect(self):
        # "Manuel kurulum metadata'sının eksik olması" - xbps.py bu
        # alanı HİÇ doldurmuyor (varsayılan "") - sınıflandırma yine
        # de doğru çalışmaya devam ediyor.
        pkg = _xbps_pkg("firefox")  # install_reason="" (varsayılan)
        self.assertIs(classify(pkg).tier, Tier.NORMAL)
        pkg2 = _xbps_pkg("glibc")
        self.assertIs(classify(pkg2).tier, Tier.CRITICAL)

    def test_corrupted_install_reason_value_does_not_crash(self):
        # "Bozuk metadata" - install_reason beklenmeyen bir değer
        # taşısa bile (Package frozen değil) hiçbir yerde KULLANILMADIĞI
        # için çökme riski yok.
        pkg = _xbps_pkg("firefox")
        pkg.install_reason = 12345  # str değil, bozuk/beklenmeyen tür
        result = classify(pkg)  # istisna fırlatmamalı
        self.assertIs(result.tier, Tier.NORMAL)


class ReverseDependencyInformationTests(unittest.TestCase):
    """"Reverse dependency bilgisi" - XBPS'in bu bilgiyi PAKET BAŞINA
    ayrı bir sorgu gerektirmeden (pacman -Qi'nin "Required By"yi AYNI
    toplu çağrıya gömdüğü gibi) sağladığına dair bir kanıt bulunamadı
    (bkz. görev raporu) - bu yüzden xbps.py required_by'ı hiç
    doldurmuyor. Mimari YİNE DE hazır: required_by backend'den bağımsız
    genel yedek olarak çalışmaya devam ediyor."""

    def test_required_by_defaults_to_none_for_xbps(self):
        pkg = _xbps_pkg("glibc")
        self.assertIsNone(pkg.required_by)

    def test_generic_required_by_fallback_still_works_if_ever_populated(self):
        # Mimarinin gelecekte (güvenilir/toplu bir yöntem bulunursa)
        # required_by'ı destekleyebileceğinin kanıtı - şu an xbps.py
        # bunu HİÇ doldurmasa da, Faz 0'ın backend-bağımsız yedeği
        # hâlâ çalışıyor.
        pkg = _xbps_pkg("some-shared-lib", required_by=20)
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)

    def test_low_required_by_does_not_grant_criticality(self):
        pkg = _xbps_pkg("some-ordinary-lib", required_by=2)
        self.assertIs(classify(pkg).tier, Tier.NORMAL)


class UniversalAndOverlayDecisionsAreUnaffectedTests(unittest.TestCase):
    """"Evrensel CRITICAL kararlarının korunması" / "Distro overlay
    kararlarının korunması" - Void için henüz bir aile/dağıtım overlay'i
    YOK (Faz 3 yalnızca Arch ailesini doldurdu, bu fazın da kapsamı
    dışında) - evrensel liste/çekirdek-ailesi kuralları tek başına
    çalışıyor."""

    def test_universal_critical_names_already_cover_void(self):
        # xbps/runit/networkmanager zaten CRITICAL_EXACT'te (canlı
        # KOD incelemesiyle doğrulandı, Void sisteminde değil).
        for name in ("glibc", "bash", "coreutils", "xbps", "runit", "networkmanager"):
            with self.subTest(name=name):
                self.assertIs(classify(_xbps_pkg(name)).tier, Tier.CRITICAL)

    def test_kernel_family_rule_covers_void_linux_and_firmware_packages(self):
        # Void'de çekirdek paketinin adı tam olarak "linux" (Arch'taki
        # gibi flavor'lanmamış) - genel bilgi, canlı doğrulanmadı.
        self.assertIs(classify(_xbps_pkg("linux")).tier, Tier.CRITICAL)
        self.assertIs(
            classify(_xbps_pkg("linux-firmware")).tier, Tier.CONTEXTUAL_RISK
        )

    def test_optional_service_packages_stay_normal(self):
        # "openssh" (Void'de muhtemelen istemci+sunucu birleşik tek
        # paket, genel bilgi) - apt'teki openssh-server bulgusuyla
        # tutarlı: opsiyonel bir servis, CRITICAL değil.
        self.assertIs(classify(_xbps_pkg("openssh")).tier, Tier.NORMAL)

    def test_void_specific_distro_context_has_no_overlay_rules_yet(self):
        pkg = _xbps_pkg("base-system")
        result = classify(pkg, distro=DistroContext(id="void", id_like=()))
        self.assertIs(result.tier, Tier.NORMAL)

    def test_base_system_naming_gap_is_a_documented_limitation_not_a_crash(self):
        # ARAŞTIRMA BULGUSU: "base-system" (Void'in Arch'taki "base"
        # karşılığı, genel bilgi) tam-ad eşleşmesinde YOK ("base" ile
        # AYNI dize değil) - bu, gelecekteki bir Void-ailesi overlay
        # adayı olarak raporlandı, bu fazda DÜZELTİLMEDİ. En azından
        # çökmediği ve öngörülebilir biçimde NORMAL'e düştüğü
        # doğrulanıyor.
        self.assertIs(classify(_xbps_pkg("base-system")).tier, Tier.NORMAL)


class OtherProvidersAreUnaffectedTests(unittest.TestCase):
    """"APT Essential provider davranışının korunması" / "Pacman
    Required By provider davranışının korunması" / "XBPS dışındaki
    backend'lerde provider'ın sinyal üretmemesi"."""

    def test_apt_essential_provider_unaffected(self):
        self.assertIn("apt", NATIVE_PROVIDERS)
        self.assertIsInstance(NATIVE_PROVIDERS["apt"], AptEssentialProvider)
        pkg = Package(
            id="dash", name="dash", version="1", size=0, description="",
            source="apt", essential=True,
        )
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)

    def test_pacman_required_by_provider_unaffected(self):
        self.assertIn("pacman", NATIVE_PROVIDERS)
        self.assertIsInstance(NATIVE_PROVIDERS["pacman"], PacmanRequiredByProvider)
        pkg = Package(
            id="cairo", name="cairo", version="1", size=0, description="",
            source="pacman", required_by=20,
        )
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)

    def test_a_hypothetical_xbps_flag_never_leaks_into_other_backends(self):
        # xbps kaynaklı bir paketin (gerçekte var olmayan) bir
        # "manuel kurulum" bayrağı olsa bile, bu pacman/apt
        # sağlayıcılarının evaluate()'ine hiç ULAŞMAZ (kaynak
        # eşleşmesi zaten engelliyor).
        self.assertIsNone(
            PacmanRequiredByProvider().evaluate(_xbps_pkg("x", required_by=999))
        )
        self.assertIsNone(
            AptEssentialProvider().evaluate(_xbps_pkg("x"))
        )


class ForwardCompatibilityIfAProviderIsAddedLaterTests(unittest.TestCase):
    """"Provider hatasında uygulamanın çökmeden devam etmesi" - xbps
    için şu an bir sağlayıcı YOK, ama mimarinin (Faz 4'teki
    `_native_provider_result()`) hata-toleranslı mekanizması
    GELECEKTE eklenecek herhangi bir sağlayıcı için zaten hazır -
    geçici olarak bozuk bir sahte sağlayıcı kaydedilerek kanıtlanıyor."""

    def test_a_future_broken_xbps_provider_would_not_crash_classify(self):
        broken_provider = mock.Mock()
        broken_provider.evaluate.side_effect = RuntimeError("simüle edilmiş hata")
        with mock.patch.dict(NATIVE_PROVIDERS, {"xbps": broken_provider}):
            pkg = _xbps_pkg("some-ordinary-package")
            result = classify(pkg)  # istisna sızmamalı
        self.assertIs(result.tier, Tier.NORMAL)

    def test_is_protected_compatibility_for_xbps_packages(self):
        self.assertTrue(is_protected(_xbps_pkg("glibc")))
        self.assertFalse(is_protected(_xbps_pkg("firefox", install_reason="explicit")))


if __name__ == "__main__":
    unittest.main()
