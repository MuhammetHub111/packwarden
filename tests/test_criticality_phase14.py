"""criticality.py: Faz 14 — Faz 13'ün yedi dağıtımda (Alpine/Debian/
Ubuntu/Fedora/openSUSE/Gentoo/NixOS) CANLI doğruladığı bulguların
entegrasyonu.

Gerçek bir dağıtım sistemine/paket yöneticisine HİÇBİR çağrı yapılmaz
(bu oturumda zaten mevcut değil) - yalnızca saf `classify()` fonksiyonu,
sentetik `Package`/`DistroContext` nesneleriyle test edilir. Faz 13'ün
kendisi (bu testlerin DAYANDIĞI canlı kanıt) ayrı, geçici bir oturumda
(resmi rootfs/imaj + bwrap) yürütülmüştü - bkz. Faz 13 görev raporu.

Çalıştırma:
    PYTHONPATH=src python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.backends.base import Package  # noqa: E402
from bulkuninstaller.criticality import (  # noqa: E402
    DistroContext,
    Tier,
    classify,
)
from bulkuninstaller.protected import is_protected  # noqa: E402

_DEBIAN = DistroContext(id="debian", id_like=())
_UBUNTU = DistroContext(id="ubuntu", id_like=("debian",))
_LINUX_MINT = DistroContext(id="linuxmint", id_like=("ubuntu", "debian"))
_FEDORA = DistroContext(id="fedora", id_like=())
_RHEL = DistroContext(id="rhel", id_like=("fedora",))
_CACHYOS = DistroContext(id="cachyos", id_like=("arch",))


def _pkg(name, source="pacman", **kwargs):
    return Package(
        id=name, name=name, version="1.0", size=0, description="",
        source=source, **kwargs,
    )


class AlpineAndGentooBaselayoutAreCriticalTests(unittest.TestCase):
    """2: "baselayout" (temel dizin yapısı + init betikleri) Alpine VE
    Gentoo'da - iki farklı ad, aynı evrensel kural."""

    def test_alpine_baselayout_is_critical(self):
        self.assertIs(classify(_pkg("alpine-baselayout", "apk")).tier, Tier.CRITICAL)
        self.assertTrue(is_protected(_pkg("alpine-baselayout", "apk")))

    def test_gentoo_baselayout_is_critical_via_category_qualified_name(self):
        # Portage'ın "kategori/ad" biçimi - _unqualified_name() zaten
        # "sys-apps/"i atıyor (Faz 0'dan beri var, bu fazda dokunulmadı).
        pkg = _pkg("sys-apps/baselayout", "portage")
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)
        self.assertTrue(is_protected(pkg))

    def test_bare_baselayout_name_is_critical(self):
        self.assertIs(classify(_pkg("baselayout", "portage")).tier, Tier.CRITICAL)

    def test_unrelated_apk_or_portage_packages_stay_normal(self):
        # "baselayout"/"alpine-baselayout" tam eşleşme - benzer ama
        # FARKLI bir ad yanlışlıkla yakalanmamalı.
        for name, source in [
            ("alpine-baselayout-doc", "apk"),
            ("not-baselayout", "portage"),
            ("baselayout-data", "portage"),
        ]:
            with self.subTest(name=name):
                self.assertIs(classify(_pkg(name, source)).tier, Tier.NORMAL)


class PackageManagerOwnLibrariesAreCriticalTests(unittest.TestCase):
    """2: "libzypp" (zypper'ın kendisinin bağımlı olduğu kütüphane) ve
    "dnf5" (Fedora'nın varsayılan paket yöneticisi)."""

    def test_libzypp_is_critical(self):
        pkg = _pkg("libzypp", "zypper")
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)
        self.assertTrue(is_protected(pkg))

    def test_dnf5_is_critical(self):
        pkg = _pkg("dnf5", "dnf")
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)
        self.assertTrue(is_protected(pkg))

    def test_existing_dnf_and_zypper_entries_unaffected(self):
        # "dnf"/"zypper" zaten CRITICAL_EXACT'teydi - yeni "dnf5"/
        # "libzypp" eklemeleri bunları hiç etkilememeli.
        self.assertIs(classify(_pkg("dnf", "dnf")).tier, Tier.CRITICAL)
        self.assertIs(classify(_pkg("zypper", "zypper")).tier, Tier.CRITICAL)


class UniversalContextualRiskAdditionsTests(unittest.TestCase):
    """3: "ca-certificates" (Alpine+Fedora'da canlı doğrulandı, evrensel)
    ve "alpine-conf" (Alpine'a özgü, ama kendiliğinden ayırt edici)."""

    def test_ca_certificates_is_contextual_risk_regardless_of_backend(self):
        # Evrensel eklendi (dağıtıma özgü overlay değil) - apk/apt/dnf
        # hangi backend'den gelirse gelsin aynı sonuç vermeli.
        for source in ("apk", "apt", "dnf", "zypper"):
            with self.subTest(source=source):
                pkg = _pkg("ca-certificates", source)
                self.assertIs(classify(pkg).tier, Tier.CONTEXTUAL_RISK)
                self.assertFalse(is_protected(pkg))

    def test_alpine_conf_is_contextual_risk(self):
        pkg = _pkg("alpine-conf", "apk")
        self.assertIs(classify(pkg).tier, Tier.CONTEXTUAL_RISK)
        self.assertFalse(is_protected(pkg))


class DebianFamilyOverlayTests(unittest.TestCase):
    """2/3: "login"/"mount" CRITICAL, "login.defs" CONTEXTUAL_RISK -
    Debian AİLESİ overlay'i (Debian'ın kendisi + Ubuntu + Mint gibi
    ID_LIKE=debian taşıyan türevler), Faz 13'te Debian 13 VE Ubuntu
    26.04'te BAĞIMSIZ canlı doğrulandı."""

    def test_login_and_mount_are_critical_on_debian_itself(self):
        for name in ("login", "mount"):
            with self.subTest(name=name):
                pkg = _pkg(name, "apt")
                self.assertIs(classify(pkg, distro=_DEBIAN).tier, Tier.CRITICAL)

    def test_login_and_mount_are_critical_on_ubuntu_via_id_like(self):
        # Ubuntu'nun KENDİ ID'si "ubuntu" - yalnızca ID_LIKE="debian"
        # sayesinde families()'e "debian" giriyor (bkz. DistroContext).
        for name in ("login", "mount"):
            with self.subTest(name=name):
                pkg = _pkg(name, "apt")
                self.assertIs(classify(pkg, distro=_UBUNTU).tier, Tier.CRITICAL)

    def test_login_and_mount_are_critical_on_further_debian_derivatives(self):
        # Linux Mint: ID_LIKE="ubuntu debian" - iki seviyeli miras.
        for name in ("login", "mount"):
            with self.subTest(name=name):
                pkg = _pkg(name, "apt")
                self.assertIs(classify(pkg, distro=_LINUX_MINT).tier, Tier.CRITICAL)

    def test_login_defs_is_contextual_risk_not_critical(self):
        pkg = _pkg("login.defs", "apt")
        result = classify(pkg, distro=_DEBIAN)
        self.assertIs(result.tier, Tier.CONTEXTUAL_RISK)
        self.assertFalse(is_protected(pkg))

    def test_login_and_mount_stay_normal_without_debian_family_context(self):
        # Overlay yalnızca dağıtım bağlamı gerçekten Debian ailesindeyse
        # devreye girmeli - Fedora/Arch/bağlamsız (varsayılan) durumda
        # bu adlar sıradan kalmalı.
        for distro in (_FEDORA, _CACHYOS):
            for name in ("login", "mount", "login.defs"):
                with self.subTest(distro=distro.id, name=name):
                    pkg = _pkg(name, "apt")
                    self.assertIs(classify(pkg, distro=distro).tier, Tier.NORMAL)

    def test_ordinary_debian_package_names_are_unaffected(self):
        pkg = _pkg("some-ordinary-apt-package", "apt")
        self.assertIs(classify(pkg, distro=_DEBIAN).tier, Tier.NORMAL)

    def test_essential_field_has_no_bearing_on_the_new_overlay_rule(self):
        # login/mount, Essential alanından BAĞIMSIZ olarak (gerçekte
        # ikisi de Essential=no) overlay sayesinde CRITICAL olmalı.
        pkg = _pkg("login", "apt", essential=False, priority="required")
        self.assertIs(classify(pkg, distro=_DEBIAN).tier, Tier.CRITICAL)


class FedoraDistroOverlayTests(unittest.TestCase):
    """3: "selinux-policy-targeted" CONTEXTUAL_RISK - yalnızca
    Fedora'nın KENDİSİNDE (ID), RHEL/CentOS gibi aile üyelerine
    GENELLENMEDİ."""

    def test_selinux_policy_targeted_is_contextual_risk_on_fedora(self):
        pkg = _pkg("selinux-policy-targeted", "dnf")
        result = classify(pkg, distro=_FEDORA)
        self.assertIs(result.tier, Tier.CONTEXTUAL_RISK)
        self.assertFalse(is_protected(pkg))

    def test_selinux_policy_targeted_stays_normal_on_rhel_family(self):
        # Kasıtlı: _FAMILY_OVERLAYS değil _DISTRO_OVERLAYS kullanıldı -
        # yalnızca Fedora'nın KENDİSİNDE canlı doğrulandığı için RHEL
        # gibi ID_LIKE=fedora taşıyan türevlere SIRAYET ETMEMELİ.
        pkg = _pkg("selinux-policy-targeted", "dnf")
        self.assertIs(classify(pkg, distro=_RHEL).tier, Tier.NORMAL)

    def test_selinux_policy_targeted_stays_normal_without_distro_context(self):
        pkg = _pkg("selinux-policy-targeted", "dnf")
        self.assertIs(classify(pkg).tier, Tier.NORMAL)

    def test_firewalld_stays_normal_insufficient_evidence(self):
        # Faz 13: yetersiz kanıt nedeniyle KASITLI olarak hiçbir kural
        # eklenmedi - Fedora bağlamında bile NORMAL kalmalı.
        pkg = _pkg("firewalld", "dnf")
        self.assertIs(classify(pkg, distro=_FEDORA).tier, Tier.NORMAL)


class RejectedCandidatesStayNormalTests(unittest.TestCase):
    """4/8: Yetersiz kanıt nedeniyle KASITLI olarak eklenmeyen adaylar -
    hepsi NORMAL kalmaya devam etmeli."""

    def test_patterns_base_minimal_base_stays_normal(self):
        # Canlı doğrulama (Faz 13): yalnızca 58 bayt, tek bir belge
        # dosyası taşıyan saf meta-paket - gerçek sistem davranışına
        # ölçülebilir etkisi yok, CONTEXTUAL_RISK bile fazla olurdu.
        pkg = _pkg("patterns-base-minimal_base", "zypper")
        self.assertIs(classify(pkg).tier, Tier.NORMAL)

    def test_patterns_base_bootloader_stays_normal_unverified(self):
        # Faz 13'te canlı doğrulanamadı (bu imajda kurulu değildi) -
        # Faz 14 kapsamında da BİLEREK eklenmedi.
        pkg = _pkg("patterns-base-bootloader", "zypper")
        self.assertIs(classify(pkg).tier, Tier.NORMAL)

    def test_wicked_stays_normal_unverified(self):
        pkg = _pkg("wicked", "zypper")
        self.assertIs(classify(pkg).tier, Tier.NORMAL)


class InvalidatedGentooAndNixOSAssumptionsAreNotReintroducedTests(unittest.TestCase):
    """4: Faz 13'ün çürüttüğü eski varsayımlar (Gentoo "eudev", NixOS
    "udev"/"nixos-install-tools") yeni kritik paket olarak EKLENMEDİ -
    bu testler bunun kalıcı olduğunu kanıtlıyor."""

    def test_gentoo_eudev_was_not_added_as_critical(self):
        # Canlı doğrulama (Faz 13, Gentoo stage3-openrc): güncel Gentoo
        # OpenRC artık eudev değil "sys-apps/systemd-utils" kullanıyor -
        # bu zaten "systemd-" öneğiyle CRITICAL, "eudev" adının kendisi
        # için ayrı bir kural eklenmedi.
        self.assertIs(classify(_pkg("eudev", "portage")).tier, Tier.NORMAL)
        self.assertIs(classify(_pkg("sys-fs/eudev", "portage")).tier, Tier.NORMAL)

    def test_systemd_utils_is_already_covered_by_existing_prefix_rule(self):
        # Yeni bir kural EKLENMEDİ - zaten var olan "systemd-" öneki
        # yeterli, bu test bunu kanıtlıyor (regresyon değil, mevcut
        # davranışın canlı doğrulanmış teyidi).
        self.assertIs(classify(_pkg("sys-apps/systemd-utils", "portage")).tier, Tier.CRITICAL)

    def test_nixos_udev_was_not_added_as_critical(self):
        # Canlı doğrulama (Faz 13, nix eval): nixpkgs'te "udev" bağımsız
        # bir paket değil, "systemd"nin kendisine bir alias - PackWarden
        # bu paketi pratikte "udev" adıyla hiç görmeyecek, ayrı bir
        # kural eklemeye gerek yok.
        self.assertIs(classify(_pkg("udev", "nix")).tier, Tier.NORMAL)

    def test_nixos_install_tools_was_not_added_as_critical(self):
        # Canlı doğrulama (Faz 13, nix eval): "Essential commands from
        # the NixOS installer" - yalnızca KURULUM aracı, çalışan
        # sistemde gereksiz; reddedilme kararı teyit edildi.
        self.assertIs(classify(_pkg("nixos-install-tools", "nix")).tier, Tier.NORMAL)


class ExistingBehaviorIsPreservedTests(unittest.TestCase):
    """6: Arch/CachyOS kuralları, Gentoo çekirdek sınıflandırması ve
    genel CONTEXTUAL_RISK/NORMAL davranışları Faz 14'ten ETKİLENMEMELİ."""

    def test_arch_family_overlay_unaffected(self):
        self.assertIs(
            classify(_pkg("base-devel", "pacman"), distro=_CACHYOS).tier,
            Tier.CONTEXTUAL_RISK,
        )
        self.assertIs(
            classify(_pkg("seatd", "pacman"), distro=_CACHYOS).tier,
            Tier.CONTEXTUAL_RISK,
        )

    def test_cachyos_distro_overlay_unaffected(self):
        self.assertIs(
            classify(_pkg("cachyos-hooks", "pacman"), distro=_CACHYOS).tier,
            Tier.CONTEXTUAL_RISK,
        )

    def test_gentoo_kernel_classification_unaffected(self):
        # Faz 10.1'in düzeltmesi - bu fazda dokunulmadı, hâlâ doğru.
        self.assertIs(
            classify(_pkg("gentoo-kernel", "portage")).tier, Tier.CRITICAL
        )
        self.assertIs(
            classify(_pkg("gentoo-sources", "portage")).tier, Tier.CONTEXTUAL_RISK
        )

    def test_existing_contextual_risk_exact_entry_unaffected(self):
        self.assertIs(classify(_pkg("nvidia-prime", "pacman")).tier, Tier.CONTEXTUAL_RISK)

    def test_universal_critical_entries_unaffected(self):
        for name in ("base", "glibc", "systemd", "openrc"):
            with self.subTest(name=name):
                self.assertIs(classify(_pkg(name)).tier, Tier.CRITICAL)

    def test_known_safe_tools_unaffected(self):
        self.assertIs(classify(_pkg("mesa-demos", "pacman")).tier, Tier.NORMAL)

    def test_native_providers_unaffected(self):
        pkg = _pkg("cairo", "pacman", required_by=20)
        self.assertIs(classify(pkg).tier, Tier.CRITICAL)
        apt_pkg = _pkg("dash", "apt", essential=True)
        self.assertIs(classify(apt_pkg).tier, Tier.CRITICAL)


class ProtectedCompatibilityTests(unittest.TestCase):
    """6: `protected.is_protected()` yeni eklenen her kural için de
    `classify(pkg).tier is Tier.CRITICAL` eşdeğerliğini korumalı."""

    def test_new_critical_entries_are_protected(self):
        for name, source in [
            ("alpine-baselayout", "apk"),
            ("baselayout", "portage"),
            ("libzypp", "zypper"),
            ("dnf5", "dnf"),
        ]:
            with self.subTest(name=name):
                self.assertTrue(is_protected(_pkg(name, source)))

    def test_new_contextual_risk_entries_are_not_protected(self):
        for name, source in [
            ("ca-certificates", "apk"),
            ("alpine-conf", "apk"),
        ]:
            with self.subTest(name=name):
                self.assertFalse(is_protected(_pkg(name, source)))

    def test_general_equivalence_principle_holds_for_every_new_rule(self):
        # Faz 0'dan beri değişmeyen eşdeğerlik: is_protected(pkg) ==
        # (classify(pkg).tier is Tier.CRITICAL) - is_protected() kendi
        # bağlamını (gerçek /etc/os-release) kullandığından bu test
        # yalnızca VARSAYILAN çağrıyı karşılaştırır (overlay'in kendisi
        # ayrı DistroContext testleriyle yukarıda zaten doğrulandı).
        for name, source in [
            ("alpine-baselayout", "apk"), ("baselayout", "portage"),
            ("libzypp", "zypper"), ("dnf5", "dnf"),
            ("ca-certificates", "apk"), ("alpine-conf", "apk"),
            ("login", "apt"), ("mount", "apt"), ("login.defs", "apt"),
            ("selinux-policy-targeted", "dnf"),
        ]:
            with self.subTest(name=name):
                pkg = _pkg(name, source)
                self.assertEqual(
                    is_protected(pkg), classify(pkg).tier is Tier.CRITICAL
                )


if __name__ == "__main__":
    unittest.main()
