"""criticality.py: Faz 3 — `/etc/os-release` tabanlı dağıtım ailesi
(`ID_LIKE`) ve dağıtıma özel (`ID`) sınıflandırma katmanı.

Gerçek paket kaldırma/sistem değişikliği YAPILMAZ. Gerçek `/etc/os-
release` dosyasına HİÇ dokunulmaz - `_parse_os_release()`/
`resolve_distro_context()` testleri kendi geçici dosyalarını kullanır;
`classify()` testleri doğrudan `DistroContext(...)` nesnesi geçirir.

Çalıştırma:
    PYTHONPATH=src python3 -m unittest discover -s tests -v
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller import criticality  # noqa: E402
from bulkuninstaller.backends.base import Package  # noqa: E402
from bulkuninstaller.criticality import (  # noqa: E402
    DistroContext,
    Tier,
    _parse_os_release,
    classify,
    resolve_distro_context,
)
from bulkuninstaller.protected import is_protected  # noqa: E402


def _pkg(source, name, required_by=None):
    return Package(
        id=name, name=name, version="1.0", size=0, description="",
        source=source, required_by=required_by,
    )


def _write_os_release(tmp_path, content):
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(content)
    return tmp_path


# Bu makinenin (CachyOS) GERÇEK /etc/os-release içeriğinin birebir
# kopyası - canlı doğrulandı (bkz. Faz 3 araştırması). Sabit bir
# dosyaya yazılıp OKUNUYOR, gerçek /etc/os-release'e hiç dokunulmuyor.
_REAL_CACHYOS_OS_RELEASE = """\
NAME="CachyOS Linux"
PRETTY_NAME="CachyOS"
ID=cachyos
ID_LIKE=arch
BUILD_ID=rolling
ANSI_COLOR="38;2;23;147;209"
HOME_URL="https://cachyos.org/"
DOCUMENTATION_URL="https://wiki.cachyos.org/"
SUPPORT_URL="https://discuss.cachyos.org/"
BUG_REPORT_URL="https://github.com/cachyos"
PRIVACY_POLICY_URL="https://terms.archlinux.org/docs/privacy-policy/"
LOGO=cachyos
"""


class ParseOsReleaseTests(unittest.TestCase):
    """`_parse_os_release()` — dosya ayrıştırma mantığı, gerçek
    `/etc/os-release`'e hiç dokunmadan, kendi geçici dosyalarıyla."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)

    def _path(self, name="os-release"):
        return os.path.join(self._tmpdir.name, name)

    def test_real_cachyos_content_is_parsed_correctly(self):
        path = _write_os_release(self._path(), _REAL_CACHYOS_OS_RELEASE)
        ctx = _parse_os_release(path)
        self.assertEqual(ctx.id, "cachyos")
        self.assertEqual(ctx.id_like, ("arch",))

    def test_missing_file_returns_empty_context_not_an_exception(self):
        ctx = _parse_os_release(self._path("does-not-exist"))
        self.assertEqual(ctx, DistroContext())

    def test_empty_file_returns_empty_context(self):
        path = _write_os_release(self._path(), "")
        self.assertEqual(_parse_os_release(path), DistroContext())

    def test_multiple_id_like_values_are_split_into_a_tuple(self):
        # Pop!_OS deseni: ID_LIKE="ubuntu debian" - os-release RESMEN
        # birden fazla değeri destekler.
        path = _write_os_release(
            self._path(), 'ID=pop\nID_LIKE="ubuntu debian"\n'
        )
        ctx = _parse_os_release(path)
        self.assertEqual(ctx.id, "pop")
        self.assertEqual(ctx.id_like, ("ubuntu", "debian"))

    def test_quoted_and_unquoted_values_both_work(self):
        path = _write_os_release(self._path(), 'ID="arch"\nID_LIKE=arch\n')
        ctx = _parse_os_release(path)
        self.assertEqual(ctx.id, "arch")
        self.assertEqual(ctx.id_like, ("arch",))

    def test_comments_and_blank_lines_are_ignored(self):
        path = _write_os_release(
            self._path(),
            "# bu bir yorum satırı\n\nID=cachyos\n\n# başka bir yorum\nID_LIKE=arch\n",
        )
        ctx = _parse_os_release(path)
        self.assertEqual(ctx.id, "cachyos")
        self.assertEqual(ctx.id_like, ("arch",))

    def test_missing_id_like_field_entirely_is_empty_tuple(self):
        path = _write_os_release(self._path(), "ID=arch\n")
        ctx = _parse_os_release(path)
        self.assertEqual(ctx.id, "arch")
        self.assertEqual(ctx.id_like, ())

    def test_missing_id_field_entirely_is_none(self):
        path = _write_os_release(self._path(), "ID_LIKE=arch\n")
        ctx = _parse_os_release(path)
        self.assertIsNone(ctx.id)
        self.assertEqual(ctx.id_like, ("arch",))

    def test_malformed_lines_without_equals_sign_are_skipped(self):
        path = _write_os_release(
            self._path(), "this line has no equals sign\nID=arch\n"
        )
        ctx = _parse_os_release(path)
        self.assertEqual(ctx.id, "arch")

    def test_id_is_lowercased(self):
        # os-release sözleşmesi zaten küçük harf önerir, ama girdi
        # her ihtimale karşı normalize ediliyor.
        path = _write_os_release(self._path(), "ID=CachyOS\n")
        self.assertEqual(_parse_os_release(path).id, "cachyos")


class DistroContextFamiliesTests(unittest.TestCase):
    """`DistroContext.families()` — ID_LIKE + kendi ID'si birleşimi."""

    def test_id_like_values_are_included(self):
        ctx = DistroContext(id="cachyos", id_like=("arch",))
        self.assertEqual(ctx.families(), frozenset({"cachyos", "arch"}))

    def test_own_id_is_included_even_without_id_like(self):
        # Arch Linux'un KENDİSİ: ID=arch, ID_LIKE YOK - yine de "arch"
        # ailesi kuralı burada da çalışmalı.
        ctx = DistroContext(id="arch", id_like=())
        self.assertEqual(ctx.families(), frozenset({"arch"}))

    def test_fully_empty_context_has_no_families(self):
        self.assertEqual(DistroContext().families(), frozenset())


class ResolveDistroContextCachingTests(unittest.TestCase):
    """Varsayılan yol için önbellekleme; özel `path` için önbellek
    tamamen atlanıyor (testlerin gerçek dosyaya dokunmasına gerek
    kalmıyor)."""

    def setUp(self):
        # Modül düzeyindeki önbelleği bu testten ÖNCEKİ hâline geri
        # koy - başka testlerin (ya da bu testin kendisinin) bıraktığı
        # durumun sızmaması için.
        self._original_cache = criticality._cached_default_context
        self.addCleanup(
            setattr, criticality, "_cached_default_context", self._original_cache
        )

    def test_custom_path_bypasses_the_cache_entirely(self):
        with tempfile.TemporaryDirectory() as d:
            path = _write_os_release(os.path.join(d, "a"), "ID=aaa\n")
            first = resolve_distro_context(path)
            # Dosyayı DEĞİŞTİR - önbelleklenseydi eski değer dönerdi.
            _write_os_release(path, "ID=bbb\n")
            second = resolve_distro_context(path)
        self.assertEqual(first.id, "aaa")
        self.assertEqual(second.id, "bbb")

    def test_default_path_result_is_cached_across_calls(self):
        criticality._cached_default_context = None
        first = resolve_distro_context()
        second = resolve_distro_context()
        self.assertIs(first, second)  # AYNI nesne - yeniden ayrıştırılmadı


class ArchFamilyClassificationTests(unittest.TestCase):
    """Faz 3'ün araştırdığı gerçek Arch ailesi paketleri - her biri
    AÇIKÇA verilen bir DistroContext ile, gerçek ortamdan bağımsız."""

    _CACHYOS = DistroContext(id="cachyos", id_like=("arch",))
    _ARCH_ITSELF = DistroContext(id="arch", id_like=())
    _MANJARO = DistroContext(id="manjaro", id_like=("arch",))
    _ENDEAVOUROS = DistroContext(id="endeavouros", id_like=("arch",))
    _UNKNOWN = DistroContext(id="some-made-up-distro", id_like=())
    _NO_INFO = DistroContext()

    def test_base_devel_is_contextual_risk_on_every_arch_family_member(self):
        for distro in (self._CACHYOS, self._ARCH_ITSELF, self._MANJARO,
                       self._ENDEAVOUROS):
            with self.subTest(distro=distro.id):
                pkg = _pkg("pacman", "base-devel")
                self.assertIs(
                    classify(pkg, distro=distro).tier, Tier.CONTEXTUAL_RISK
                )

    def test_seatd_is_contextual_risk_on_every_arch_family_member(self):
        for distro in (self._CACHYOS, self._ARCH_ITSELF, self._MANJARO,
                       self._ENDEAVOUROS):
            with self.subTest(distro=distro.id):
                pkg = _pkg("pacman", "seatd")
                self.assertIs(
                    classify(pkg, distro=distro).tier, Tier.CONTEXTUAL_RISK
                )

    def test_cachyos_hooks_is_contextual_risk_only_on_cachyos(self):
        pkg = _pkg("pacman", "cachyos-hooks")
        self.assertIs(
            classify(pkg, distro=self._CACHYOS).tier, Tier.CONTEXTUAL_RISK
        )
        # Vanilya Arch'ta, Manjaro'da, EndeavourOS'ta bu paket zaten
        # hiç kurulu olmaz - ama tanım gereği aile kuralı değil,
        # dağıtıma özel olduğu için hiçbirinde eşleşmemeli.
        for distro in (self._ARCH_ITSELF, self._MANJARO, self._ENDEAVOUROS):
            with self.subTest(distro=distro.id):
                self.assertIs(
                    classify(pkg, distro=distro).tier, Tier.NORMAL
                )

    def test_cachyos_settings_is_contextual_risk_only_on_cachyos(self):
        pkg = _pkg("pacman", "cachyos-settings")
        self.assertIs(
            classify(pkg, distro=self._CACHYOS).tier, Tier.CONTEXTUAL_RISK
        )
        self.assertIs(
            classify(pkg, distro=self._ARCH_ITSELF).tier, Tier.NORMAL
        )

    def test_unknown_distro_gets_no_family_or_distro_rule(self):
        for name in ("base-devel", "seatd", "cachyos-hooks", "cachyos-settings"):
            with self.subTest(name=name):
                pkg = _pkg("pacman", name)
                self.assertIs(
                    classify(pkg, distro=self._UNKNOWN).tier, Tier.NORMAL
                )

    def test_missing_distro_info_gets_no_family_or_distro_rule(self):
        # /etc/os-release bulunamadığında DistroContext() - hiçbir
        # aile/dağıtım varsayımı YAPILMAMALI, paketler sebepsiz CRITICAL
        # ya da CONTEXTUAL_RISK olmamalı.
        for name in ("base-devel", "seatd", "cachyos-hooks", "cachyos-settings"):
            with self.subTest(name=name):
                pkg = _pkg("pacman", name)
                self.assertIs(
                    classify(pkg, distro=self._NO_INFO).tier, Tier.NORMAL
                )

    def test_distro_specific_rule_wins_over_a_hypothetical_family_conflict(self):
        # cachyos-hooks hem "arch" ailesinde (hiç kural yok, None)
        # hem "cachyos" dağıtımında (CONTEXTUAL_RISK) aranıyor -
        # dağıtıma özel sonuç kazanmalı.
        pkg = _pkg("pacman", "cachyos-hooks")
        result = classify(pkg, distro=self._CACHYOS)
        self.assertIs(result.tier, Tier.CONTEXTUAL_RISK)
        self.assertIn("cachyos", result.reason)


class UniversalRulesAlwaysWinTests(unittest.TestCase):
    """Evrensel CRITICAL/geri-alınamaz-NORMAL kuralları, HER dağıtım
    bağlamında (hatta Arch/CachyOS context'inde bile) aynen korunuyor -
    aile/dağıtım katmanı bunları asla ezemez."""

    _CACHYOS = DistroContext(id="cachyos", id_like=("arch",))

    def test_universal_critical_packages_stay_critical_on_cachyos(self):
        for name in ("glibc", "systemd", "linux", "mesa", "grub", "base"):
            with self.subTest(name=name):
                pkg = _pkg("pacman", name)
                self.assertIs(
                    classify(pkg, distro=self._CACHYOS).tier, Tier.CRITICAL
                )

    def test_known_safe_tools_stay_normal_on_cachyos(self):
        for name in ("mesa-demos", "mesa-utils", "nvidia-settings",
                     "grub-customizer", "linux-docs"):
            with self.subTest(name=name):
                pkg = _pkg("pacman", name)
                self.assertIs(
                    classify(pkg, distro=self._CACHYOS).tier, Tier.NORMAL
                )

    def test_existing_contextual_risk_rules_stay_the_same_on_cachyos(self):
        for name in ("linux-headers", "nvidia-prime"):
            with self.subTest(name=name):
                pkg = _pkg("pacman", name)
                self.assertIs(
                    classify(pkg, distro=self._CACHYOS).tier, Tier.CONTEXTUAL_RISK
                )


class RequiredByStaysLowestPriorityTests(unittest.TestCase):
    """required_by hâlâ yalnızca yardımcı bir sinyal - aile/dağıtım
    kuralından SONRA devreye giriyor, tek başına CRITICAL vermeye
    devam ediyor (Faz 0 sözleşmesi bozulmadı) ama bir aile/dağıtım
    kuralı zaten varsa ona hiç ulaşmıyor."""

    def test_required_by_still_grants_critical_when_no_other_rule_applies(self):
        pkg = _pkg("pacman", "cairo", required_by=20)
        result = classify(pkg, distro=DistroContext(id="cachyos", id_like=("arch",)))
        self.assertIs(result.tier, Tier.CRITICAL)

    def test_family_rule_is_checked_before_required_by(self):
        # base-devel'in required_by'ı GERÇEKTE çok düşük olsa bile
        # (ya da hiç olmasa bile) aile kuralı zaten CONTEXTUAL_RISK
        # veriyor - required_by'a hiç bakılmasına gerek kalmıyor.
        pkg = _pkg("pacman", "base-devel", required_by=0)
        result = classify(pkg, distro=DistroContext(id="cachyos", id_like=("arch",)))
        self.assertIs(result.tier, Tier.CONTEXTUAL_RISK)


class IsProtectedCompatibilityTests(unittest.TestCase):
    """`is_protected()` Faz 3'ten sonra da yalnızca CRITICAL için True
    döndürüyor - yeni CONTEXTUAL_RISK üreten paketler (base-devel,
    seatd, cachyos-hooks, cachyos-settings) is_protected()==True
    ÜRETMEMELİ (hangi gerçek ortamda çalışırsa çalışsın, çünkü
    is_protected() == classify(...).tier is Tier.CRITICAL sözleşmesi
    distro bağlamından bağımsız, yapısal bir eşitlik)."""

    def test_classify_result_for_new_contextual_risk_names_is_never_critical(self):
        for name in ("base-devel", "seatd", "cachyos-hooks", "cachyos-settings"):
            with self.subTest(name=name):
                pkg = _pkg("pacman", name)
                result = classify(
                    pkg, distro=DistroContext(id="cachyos", id_like=("arch",))
                )
                self.assertIsNot(result.tier, Tier.CRITICAL)

    def test_classify_call_without_distro_argument_does_not_crash(self):
        # Gerçek /etc/os-release'e dokunan tek test - ama hangi
        # ortamda çalışırsa çalışsın (sandbox/host), "firefox" hiçbir
        # kuralı tetiklemediği için sonuç deterministik: NORMAL.
        pkg = _pkg("pacman", "firefox")
        result = classify(pkg)
        self.assertIs(result.tier, Tier.NORMAL)
        self.assertFalse(is_protected(pkg))


if __name__ == "__main__":
    unittest.main()
