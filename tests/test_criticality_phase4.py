"""criticality.py: Faz 4 — backend'e özgü native metadata katmanı
(şimdilik yalnızca pacman: `PacmanRequiredByProvider`).

Gerçek paket yöneticisine/sisteme HİÇBİR çağrı yapılmaz - yalnızca saf
`classify()`/`NativeSignalProvider` fonksiyonları, sentetik `Package`
nesneleriyle test edilir.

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
    DistroContext,
    PacmanRequiredByProvider,
    Tier,
    classify,
)
from bulkuninstaller.protected import is_protected  # noqa: E402


def _pkg(source, name, required_by=None, install_reason=""):
    return Package(
        id=name, name=name, version="1.0", size=0, description="",
        source=source, required_by=required_by, install_reason=install_reason,
    )


class PacmanRequiredByProviderUnitTests(unittest.TestCase):
    """`PacmanRequiredByProvider.evaluate()` doğrudan, `classify()`'dan
    bağımsız olarak test ediliyor."""

    def setUp(self):
        self.provider = PacmanRequiredByProvider()

    def test_metadata_present_and_valid_above_threshold(self):
        pkg = _pkg("pacman", "cairo", required_by=20)
        self.assertIs(self.provider.evaluate(pkg), Tier.CRITICAL)

    def test_metadata_present_and_valid_below_threshold(self):
        pkg = _pkg("pacman", "cairo", required_by=3)
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_metadata_missing_is_none_not_a_crash(self):
        pkg = _pkg("pacman", "cairo", required_by=None)
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_metadata_empty_zero_dependents(self):
        pkg = _pkg("pacman", "cairo", required_by=0)
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_metadata_unexpected_type_does_not_crash(self):
        # Bozuk/beklenmeyen bir Package - pacman.py'nin kendi
        # _required_by()'ı bunu asla üretmez, ama bu PUBLIC bir API;
        # elle oluşturulmuş bir Package için `>=` karşılaştırması
        # TypeError fırlatmamalı.
        pkg = _pkg("pacman", "cairo")
        pkg.required_by = "bozuk-veri"  # Package frozen değil, türü bilerek bozuluyor
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_wrong_backend_is_always_none_even_with_high_required_by(self):
        pkg = _pkg("apt", "cairo", required_by=999)
        self.assertIsNone(self.provider.evaluate(pkg))

    def test_pacman_is_registered_in_native_providers(self):
        self.assertIn("pacman", NATIVE_PROVIDERS)
        self.assertIsInstance(NATIVE_PROVIDERS["pacman"], PacmanRequiredByProvider)

    def test_dnf_zypper_apk_xbps_portage_nix_have_no_provider_yet(self):
        # Faz 4'ün kapsamı KASITLI olarak yalnızca pacman'dı. Faz 5
        # "apt"ı meşru olarak ekledi (bkz. test_criticality_phase5.py)
        # - bu yüzden burada artık "SADECE pacman" iddia edilmiyor,
        # yalnızca henüz sağlayıcısı OLMAYAN backend'lerin hâlâ boş
        # olduğu doğrulanıyor.
        for source in ("dnf", "zypper", "apk", "xbps", "portage", "nix"):
            with self.subTest(source=source):
                self.assertNotIn(source, NATIVE_PROVIDERS)


class ClassifyWithNativeProviderTests(unittest.TestCase):
    """`classify()` üzerinden uçtan uca - öncelik sırasının, evrensel/
    aile/dağıtım kararlarını native katmanın asla ezemediğinin kanıtı."""

    _CACHYOS = DistroContext(id="cachyos", id_like=("arch",))

    def test_multiple_but_below_threshold_dependents_stay_normal(self):
        # "Birden fazla bağımlısı olan normal paket" - 3 bağımlı, eşik
        # 15 - salt "birden fazla" olması CRITICAL yapmıyor.
        pkg = _pkg("pacman", "some-ordinary-lib", required_by=3)
        self.assertIs(classify(pkg).tier, Tier.NORMAL)

    def test_critical_package_with_zero_dependents_stays_critical(self):
        # "Hiç bağımlısı olmayan kritik paket" - gerçek `base` paketi,
        # canlı doğrulandı (Faz 3): Required By: None (0). Evrensel
        # CRITICAL_EXACT zaten yakalıyor, required_by=0 olması hiç
        # önemli değil.
        pkg = _pkg("pacman", "base", required_by=0)
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)

    def test_explicitly_installed_package_is_not_critical_just_because_of_that(self):
        pkg = _pkg(
            "pacman", "some-ordinary-app", required_by=0, install_reason="explicit"
        )
        self.assertIs(classify(pkg).tier, Tier.NORMAL)

    def test_dependency_installed_package_can_still_be_critical(self):
        pkg = _pkg(
            "pacman", "cairo", required_by=20, install_reason="dependency"
        )
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)

    def test_group_membership_has_no_classification_code_path(self):
        # Package modelinde hiç "groups" alanı YOK (bilinçli - bkz.
        # Faz 4 raporu) ve classify() hiçbir yerde böyle bir alana
        # bakmıyor - bu yüzden (gerçek hayatta "cachyos" grubunda olan
        # cachyos-hooks/cachyos-settings DIŞINDA) sıradan, HERHANGİ bir
        # grupta olabilecek sıradan bir paket, başka hiçbir kural
        # eşleşmediği sürece NORMAL kalmalı - grup üyeliği TEK BAŞINA
        # hiçbir zaman kritiklik üretmiyor.
        self.assertFalse(hasattr(Package(
            id="x", name="x", version="1", size=0, description="", source="pacman"
        ), "groups"))
        pkg = _pkg("pacman", "some-grouped-but-ordinary-package", required_by=2)
        self.assertIs(classify(pkg).tier, Tier.NORMAL)

    def test_native_provider_cannot_override_universal_critical(self):
        # glibc zaten CRITICAL_EXACT'te - required_by NE OLURSA olsun
        # (0 dahil) hâlâ CRITICAL olmalı, native katmana hiç ulaşılmaz.
        for required_by in (0, None, 999):
            with self.subTest(required_by=required_by):
                pkg = _pkg("pacman", "glibc", required_by=required_by)
                self.assertIs(classify(pkg).tier, Tier.CRITICAL)

    def test_native_provider_is_never_even_invoked_for_universal_critical(self):
        # Yukarıdaki testin daha güçlü hali: sahte bir sağlayıcı NORMAL
        # dönecek şekilde geçici olarak kaydedilse bile glibc hâlâ
        # CRITICAL kalmalı - çünkü evrensel kural zaten 7. adıma hiç
        # ULAŞMADAN dönüyor.
        fake_provider = mock.Mock()
        fake_provider.evaluate.return_value = Tier.NORMAL
        with mock.patch.dict(NATIVE_PROVIDERS, {"pacman": fake_provider}):
            pkg = _pkg("pacman", "glibc", required_by=0)
            self.assertIs(classify(pkg).tier, Tier.CRITICAL)
        fake_provider.evaluate.assert_not_called()

    def test_native_provider_cannot_override_distro_overlay_decision(self):
        # base-devel zaten Arch ailesi overlay'inde CONTEXTUAL_RISK -
        # required_by yapay olarak eşiğin ÜSTÜNDE olsa bile (gerçekte
        # hiç bu kadar yüksek değil) sonuç DEĞİŞMEMELİ, native katmana
        # hiç ulaşılmamalı.
        pkg = _pkg("pacman", "base-devel", required_by=999)
        self.assertIs(classify(pkg, distro=self._CACHYOS).tier, Tier.CONTEXTUAL_RISK)

    def test_provider_unavailable_for_non_pacman_backend(self):
        # "Pacman metadata sağlayıcısının kullanılamaması" - dnf/apt/vb.
        # NATIVE_PROVIDERS'ta hiç yok, akış bir sonraki (backend'den
        # bağımsız required_by) katmana sessizce geçmeli.
        self.assertNotIn("dnf", NATIVE_PROVIDERS)
        pkg_low = _pkg("dnf", "some-lib", required_by=3)
        self.assertIs(classify(pkg_low).tier, Tier.NORMAL)
        # backend'den bağımsız genel yedek hâlâ çalışıyor (Faz 0
        # geriye dönük uyumluluğu, bkz. classify() adım 8):
        pkg_high = _pkg("dnf", "some-lib", required_by=20)
        self.assertIs(classify(pkg_high).tier, Tier.CRITICAL)

    def test_error_while_evaluating_native_metadata_does_not_crash_classify(self):
        # "Metadata alınırken hata oluşması" - sağlayıcı istisna
        # fırlatsa bile classify() çökmemeli, sessizce bir sonraki
        # katmana (burada: backend'den bağımsız required_by yedeği)
        # geçmeli.
        broken_provider = mock.Mock()
        broken_provider.evaluate.side_effect = RuntimeError("simüle edilmiş hata")
        with mock.patch.dict(NATIVE_PROVIDERS, {"pacman": broken_provider}):
            pkg = _pkg("pacman", "cairo", required_by=20)
            result = classify(pkg)  # istisna sızmamalı
        self.assertIs(result.tier, Tier.CRITICAL)  # genel required_by yedeği yakaladı

    def test_is_protected_compatibility_unaffected(self):
        self.assertTrue(is_protected(_pkg("pacman", "cairo", required_by=20)))
        self.assertFalse(is_protected(_pkg("pacman", "cairo", required_by=3)))


if __name__ == "__main__":
    unittest.main()
