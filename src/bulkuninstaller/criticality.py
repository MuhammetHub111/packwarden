"""Paket kritiklik sınıflandırması — katmanlı mimarinin temeli.

FAZ 0: tek-boolean `is_protected()`'ın arkasındaki mantık birebir
davranışla buraya taşındı.

FAZ 1: `linux`/`kernel`/`nvidia`/`mesa-`/`grub` gibi geniş önekler,
gerçek bileşeni (CRITICAL) yardımcı/tanı araçlarından (NORMAL) ve
bağlama bağlı aksesuarlardan (CONTEXTUAL_RISK) ayırt edecek şekilde
daraltıldı.

FAZ 2: `removal.py` bu sınıflandırmayı CRITICAL'den ayrı, engellemeyen
bir CONTEXTUAL_RISK bilgilendirmesine bağladı.

FAZ 3: `/etc/os-release`'den çözümlenen dağıtım bağlamı
(`DistroContext`) eklendi — `ID_LIKE` (dağıtım AİLESİ) ve `ID`
(dağıtıma ÖZEL) katmanları yalnızca evrensel kuralların hiçbir sonuç
vermediği paketler için devreye giriyor. Şu an yalnızca Arch ailesi
(Arch/CachyOS/Manjaro/EndeavourOS) dolduruldu; diğer aileler için
henüz hiçbir kural yok, bilinçli olarak.

FAZ 4: Backend'in KENDİ metadata'sına dayanan, backend'e özgü bir
genişletme noktası (`NativeSignalProvider`) eklendi - pacman için
`PacmanRequiredByProvider` (mevcut `required_by` eşiğinin kendi mimari
yerine taşınması, yeni bir davranış değil).

FAZ 5 (bu faz): APT/dpkg için `AptEssentialProvider` eklendi -
dpkg'nin KENDİ `Essential: yes` alanına dayanıyor (bkz. apt.py'nin
`list_packages()`'ı artık bunu da, AYNI mevcut `dpkg-query` çağrısına
ek bir sütun olarak okuyor - yeni subprocess YOK). GERÇEK bir Debian/
Ubuntu sistemi bu oturumda MEVCUT DEĞİL (bu makine Arch/CachyOS) -
Essential/Priority'nin anlamı Debian Policy'nin kendi belgelerine
dayanıyor, CANLI doğrulanamadı; bu, görev raporunda açıkça belirtildi.
`Priority` alanı da (aynı sorguya eklendi, `Package.priority`) AYRICA
taşınıyor ama KASITLI olarak hiçbir kararda KULLANILMIYOR - araştırma
sonucu: yalnızca "required" seviyesi Essential ile örtüşüyor (ve
Essential zaten daha güvenilir/açık), "important"/"standard"/
"optional"/"extra" CRITICAL anlamına GELMİYOR (Debian Policy §2.5).

FAZ 10.1: Faz 10'un (Portage araştırması) bulduğu bir gerileme
düzeltildi — Gentoo'nun kendi çekirdek paket adları ("gentoo-kernel",
"gentoo-kernel-bin", "gentoo-sources") `_classify_kernel_family()`'nin
"linux"/"kernel" önek kontrolüne hiç uymadığından yanlışlıkla NORMAL
kalıyordu. Bu, yeni bir native-metadata-provider kararı DEĞİL, dar
kapsamlı bir çekirdek-ailesi düzeltmesi.

FAZ 14: Faz 13'ün yedi dağıtımda (Alpine/Debian/Ubuntu/Fedora/
openSUSE/Gentoo/NixOS) CANLI doğruladığı bulgular entegre edildi —
yalnızca yeterli kanıt taşıyan adlar, hiçbir yeni mimari eklenmeden:
- `CRITICAL_EXACT`'e: "alpine-baselayout", "baselayout" (Alpine/
  Gentoo'nun "temel dizin yapısı + init betikleri" paketleri — adları
  kendiliğinden ayırt edici, başka hiçbir ekosistemle çakışma riski
  yok), "libzypp" (zypper'ın KENDİSİNİN bağımlı olduğu kütüphane,
  `rpm --whatrequires libzypp` ile canlı doğrulandı), "dnf5" (Fedora
  45'in varsayılan paket yöneticisi — "dnf" ile aynı kategori).
- `CONTEXTUAL_RISK_EXACT`'e: "ca-certificates" (Alpine+Fedora'da canlı
  doğrulandı, TLS doğrulamasını VE paket yöneticisinin kendi HTTPS
  depo erişimini etkileyebilir), "alpine-conf" (yalnızca ilk-kurulum/
  yeniden-yapılandırma araçları, çalışan sistemi bozmaz).
- Yeni `_FAMILY_OVERLAYS["debian"]`: "login"/"mount" CRITICAL (Debian
  13 VE Ubuntu 26.04'te bağımsız olarak canlı doğrulandı — `dpkg -L`
  ile gerçek `/bin/login`/`/usr/bin/mount` ikili dosyaları), "login.
  defs" CONTEXTUAL_RISK (yalnızca `/etc/login.defs` yapılandırma
  dosyası taşıyor). Evrensel listeye DEĞİL overlay'e konuldu - "login"/
  "mount" sıradan İngilizce kelimeler, başka bir backend'in (ör. aynı
  Debian host'ta kurulu Nix) ilgisiz bir paketiyle çakışma riski
  "alpine-baselayout"/"libzypp" gibi adlara göre daha yüksek.
- Yeni `_DISTRO_OVERLAYS["fedora"]`: "selinux-policy-targeted"
  CONTEXTUAL_RISK (yalnızca SELinux enforcing modundaysa önemli;
  yalnızca Fedora'da canlı doğrulandı, RHEL/CentOS gibi aile üyelerine
  GENELLENMEDİ - `_FAMILY_OVERLAYS` değil `_DISTRO_OVERLAYS` kullanıldı).

"firewalld" (yetersiz kanıt) ve "patterns-base-minimal_base" (canlı
doğrulama yalnızca 58 baytlık, hiçbir gerçek dosya taşımayan saf bir
belge-paketi olduğunu gösterdi — gerçek sistem davranışına ölçülebilir
etkisi yok) KASITLI olarak eklenmedi, NORMAL kaldı. Faz 11/12'nin
Gentoo "eudev" ve NixOS "udev"/"nixos-install-tools" için öne sürdüğü
boşluk iddiaları Faz 13'ün canlı verisiyle geçersizleşti (güncel Gentoo
OpenRC artık "systemd-utils" kullanıyor - zaten "systemd-" önekiyle
kapsanıyor; nixpkgs'te "udev" systemd'nin kendisine bir alias) - bu
isimler BİLEREK eklenmedi.

Ayrıca: Faz 5'in "`Essential` alanı ya 'yes'tir ya da satırda hiç
yoktur, 'no' asla yazılmaz" varsayımı Faz 13'ün gerçek Debian 13/
Ubuntu 26.04 `dpkg-query` çıktısıyla YANLIŞLANDI - "no" değeri açıkça
yazılabiliyor (ör. `apt`/`libc6` paketleri). `apt.py`'nin ayrıştırma
KODU bundan etkilenmiyor (zaten "yes" dışındaki HER değeri False
sayıyor), yalnızca buradaki ve apt.py'deki GEREKÇE yorumu düzeltildi.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from .backends.base import Package


class Tier(Enum):
    """Bir paketin kaldırılma riski açısından sınıfı."""

    CRITICAL = "critical"
    CONTEXTUAL_RISK = "contextual_risk"
    NORMAL = "normal"


@dataclass(frozen=True)
class Classification:
    """`classify()`'ın sonucu. `reason`, ileride kullanıcıya veya
    log'a gösterilebilecek kısa, insan-okur bir açıklama — şu an
    hiçbir çağıran bunu okumuyor, yalnızca `tier` kullanılıyor
    (bkz. `protected.is_protected()`)."""

    tier: Tier
    reason: str


@dataclass(frozen=True)
class DistroContext:
    """`/etc/os-release`'den çözümlenen dağıtım kimliği.

    `id`: `ID=` alanı, küçük harfe çevrilmiş (os-release sözleşmesi
    zaten küçük harf önerir) — dosya yoksa/okunamazsa/alan boşsa None.
    `id_like`: `ID_LIKE=` alanının boşlukla ayrılmış değerleri, tuple —
    os-release RESMEN birden fazla değeri destekler (ör. Pop!_OS:
    ID_LIKE="ubuntu debian"), bu yüzden tek bir str değil tuple. Alan
    yoksa/boşsa boş tuple."""

    id: str | None = None
    id_like: tuple[str, ...] = ()

    def families(self) -> frozenset[str]:
        """Aile-eşleştirmesi için aday anahtarlar: `id_like`'taki HER
        değer, ARTI kendi `id`'si.

        Kendi `id`'si de dahil edilmesinin nedeni: bir ailenin KÖKÜ/
        referans dağıtımı genelde `ID_LIKE` hiç BELİRTMEZ — bu os-
        release sözleşmesinin kendisinde böyle: Arch Linux'un KENDİSİ
        `ID=arch`'tır, `ID_LIKE` YOKTUR (CachyOS/Manjaro/EndeavourOS
        gibi türevleri `ID_LIKE=arch` yazar, ama Arch'ın kendisi
        kendine "arch'a benziyor" demez). Yalnızca `id_like`'a
        bakılsaydı, "arch" ailesi kuralı türevlerde çalışır ama Arch
        Linux'un KENDİSİNDE hiç çalışmazdı - bu tutarsız olurdu."""
        families = set(self.id_like)
        if self.id is not None:
            families.add(self.id)
        return frozenset(families)


_OS_RELEASE_PATH = "/etc/os-release"
# Süreç başına BİR KEZ hesaplanıp yeniden kullanılır (varsayılan yol
# için) - dosya çalışma sırasında değişmez, her paket için tekrar
# tekrar açılıp okunmasına gerek yok. Yalnızca varsayılan yol
# çağrıldığında dolduruluyor; testlerin verdiği özel bir `path` bu
# önbelleği hiç görmez (bkz. resolve_distro_context()).
_cached_default_context: DistroContext | None = None


def _parse_os_release(path: str) -> DistroContext:
    """`path`'teki dosyayı `KEY=VALUE` (os-release biçimi) olarak
    ayrıştırır, yalnızca `ID`/`ID_LIKE` alanlarını çıkarır.

    Dosya yoksa, okunamazsa, boşsa ya da bu iki alandan biri/ikisi de
    hiç yoksa - HİÇBİRİ hata sayılmaz, hepsi sessizce eksik bilgiye
    (`DistroContext`'in ilgili alanı `None`/boş tuple) düşer. Bu
    fonksiyon hiçbir koşulda istisna fırlatmaz - çağıran `classify()`
    akışının geri kalanı dağıtım bilgisi hiç olmasa da çalışmaya
    devam etmeli."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return DistroContext()

    distro_id = None
    id_like: tuple[str, ...] = ()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        # os-release değerleri çift/tek tırnaklı olabilir (ör.
        # ID_LIKE="ubuntu debian") - resmi sözleşme shell quoting'i
        # izin verir, burada yalnızca en dıştaki tırnak çiftini
        # ayıklayan basit/yeterli bir yaklaşım kullanılıyor.
        value = value.strip().strip('"').strip("'")
        if key == "ID" and value:
            distro_id = value.lower()
        elif key == "ID_LIKE" and value:
            id_like = tuple(value.lower().split())
    return DistroContext(id=distro_id, id_like=id_like)


def resolve_distro_context(path: str = _OS_RELEASE_PATH) -> DistroContext:
    """`/etc/os-release`'i (ya da testler için verilen başka bir
    `path`'i) okuyup çözümler.

    Varsayılan yol için sonuç önbelleğe alınır (bkz. yukarısı);
    başka bir `path` verildiğinde önbellek tamamen atlanır - testler
    gerçek `/etc/os-release` dosyasına hiç dokunmadan, kendi geçici
    dosyalarıyla bu fonksiyonu doğrudan çağırabilir."""
    global _cached_default_context
    if path != _OS_RELEASE_PATH:
        return _parse_os_release(path)
    if _cached_default_context is None:
        _cached_default_context = _parse_os_release(path)
    return _cached_default_context


# _unqualified_name()'in GÜVENLİ biçimde ayıkladığı, dnf/zypper'ın
# "ad.mimari" sözdizimindeki bilinen RPM mimarileri — "python3.11"
# gibi GERÇEK bir nokta içeren adın yanlışlıkla kısaltılmaması için.
_KNOWN_RPM_ARCHES = {
    "x86_64", "i686", "i586", "noarch", "aarch64",
    "armv7hl", "armv6hl", "ppc64le", "s390x",
}


def _unqualified_name(name: str) -> str:
    """Bilinen multiarch/multislot eklerini GÜVENLİ biçimde ayıklar.

    - "/" (portage'ın "kategori/ad"ı) desteklenen hiçbir paket
      yöneticisinin GERÇEK adında geçmez - sondaki "/"a kadarki kısım
      güvenle atılabilir.
    - ":" (apt'nin "ad:mimari"sı, portage'ın "ad:slot"u) de aynı
      şekilde hiçbir ekosistemin gerçek adında geçmez.
    - "." (dnf/zypper'ın "ad.mimari"sı) GERÇEKTEN adın bir parçası
      olabilir (ör. "python3.11") - bu yüzden yalnızca son nokta
      sonrası BİLİNEN gerçek bir RPM mimarisiyse ayıklanır; aksi
      hâlde ad hiç değiştirilmeden bırakılır.
    """
    if "/" in name:
        name = name.rpartition("/")[2]
    if ":" in name:
        base = name.rpartition(":")[0]
        if base:
            name = base
    if "." in name:
        base, _, suffix = name.rpartition(".")
        if base and suffix in _KNOWN_RPM_ARCHES:
            name = base
    return name


SYSTEM_SOURCES = {
    "pacman", "apt", "dnf", "zypper", "apk", "xbps", "portage", "nix",
}

CRITICAL_EXACT = {
    # temel sistem ve önyükleme
    "base", "filesystem", "mkinitcpio", "dracut", "efibootmgr",
    "systemd", "openrc", "runit", "init",
    # FAZ 14: Alpine/Gentoo'nun "temel dizin yapısı + init betikleri"
    # paketleri - Arch'ın "base"/"filesystem"iyle AYNI kavramsal rol,
    # farklı dağıtımlarda farklı ad. İkisi de canlı doğrulandı (Faz 13):
    # apk "alpine-baselayout": "Alpine base dir structure and init
    # scripts"; Portage "sys-apps/baselayout" (_unqualified_name()
    # zaten "baselayout"a indirgiyor): "Filesystem baselayout and init
    # scripts". Her iki ad da kendiliğinden ayırt edici - başka hiçbir
    # backend'in İLGİSİZ bir paketiyle çakışma riski yok.
    "alpine-baselayout", "baselayout",
    # C kütüphanesi ve çekirdek araçlar
    "glibc", "libc6", "libc-bin", "musl", "bash", "coreutils",
    "util-linux", "busybox", "shadow", "pam",
    # yetki ve iletişim
    "sudo", "doas", "polkit", "dbus", "dbus-broker",
    # paket yöneticilerinin kendileri
    "pacman", "apt", "dpkg", "dnf", "rpm", "zypper", "apk-tools",
    "xbps", "portage", "nix", "flatpak", "snapd",
    # FAZ 14: "dnf5" Fedora 45'in VARSAYILAN paket yöneticisi (canlı
    # doğrulandı - `dnf5 info` gerçek Fedora 45 depolarına eriştiğinde
    # "dnf" paketinin AYRI bir sürümü, aynı CRITICAL_EXACT'teki "dnf"
    # onu kapsamıyor). "libzypp" zypper'ın KENDİSİNİN bağımlı olduğu
    # kütüphane (`rpm --whatrequires libzypp` canlı doğrulandı: yalnızca
    # "zypper" paketi) - "zypper" zaten listede ama "libzypp" AYRI bir
    # paket adı, kaldırılması zypper'ı çalışamaz hale getirir.
    "dnf5", "libzypp",
    # ağ
    "networkmanager", "network-manager", "iwd", "dhcpcd",
    # grafik ve oturum
    "mesa", "xorg-server", "wayland", "sddm", "gdm", "gdm3", "lightdm",
    "plasma-desktop", "plasma-workspace", "gnome-shell", "kwin", "mutter",
    # disk ve dosya sistemi
    "e2fsprogs", "btrfs-progs", "xfsprogs", "dosfstools",
    "lvm2", "cryptsetup", "mdadm",
}

CRITICAL_PREFIXES = (
    "grub",       # önyükleyici: grub, grub2-efi… ("grub-customizer" aşağıda
                  # KNOWN_SAFE_TOOLS ile ayrıca çıkarılıyor)
    "systemd-",   # systemd-libs, systemd-sysvcompat…
    "glibc-",
    "nvidia",     # sürücü ailesi: nvidia, nvidia-dkms, nvidia-open,
                  # nvidia-utils… ("nvidia-settings" NORMAL, "nvidia-prime"
                  # CONTEXTUAL_RISK olarak AYRICA çıkarılıyor, aşağıda)
    "mesa-",      # "mesa-demos"/"mesa-utils" NORMAL olarak ayrıca çıkarılıyor
    "xf86-",      # Xorg sürücüleri
    "amd-ucode", "intel-ucode",  # işlemci mikrokodu
    # "linux"/"kernel" BURADAN ÇIKARILDI - çekirdek imajı ile aksesuarları
    # (başlık/mikroyazılım/belge) ayırt etmek için _classify_kernel_family()
    # kullanılıyor, bkz. aşağısı.
)

# Yalnızca adı bu geniş öneklerle başladığı için yanlışlıkla kritik
# sayılan, gerçek işlevi sistemden TAMAMEN bağımsız olan bilinen
# yardımcı/tanı araçları. Bu liste HİÇBİR katman tarafından geçersiz
# kılınamaz (classify()'da en önce kontrol ediliyor) — "mesa-"/"nvidia"/
# "grub" önekleri hâlâ geniş kalmaya devam ediyor (gelecekte ortaya
# çıkabilecek başka sürücü/bootloader alt-paketlerini de yakalasın diye),
# bu yüzden burada SADECE somut olarak doğrulanmış, zararsız araçlar var.
KNOWN_SAFE_TOOLS = frozenset({
    "mesa-demos",       # OpenGL demo/test araçları - render altyapısı değil
    "mesa-utils",       # glxinfo/glxgears gibi tanı araçları - aynı gerekçe
    "nvidia-settings",  # GUI ayar paneli - sürücü bundan bağımsız çalışır
    "grub-customizer",  # GRUB yapılandırmasını düzenleyen GUI - GRUB'un
                        # KENDİSİ değil
})

# Adı bir CRITICAL önekiyle başlasa bile, gerçek önemi KOŞULLU olan
# (her sistemde aynı ölçüde gerekli olmayan) paketler.
CONTEXTUAL_RISK_EXACT = frozenset({
    "nvidia-prime",  # yalnızca hibrit (Optimus) GPU'lu dizüstülerde
                      # anlamlı - tek-GPU sistemlerde etkisiz
    # FAZ 14, canlı doğrulandı (Faz 13): "ca-certificates" Alpine
    # (apk) VE Fedora (dnf/rpm) üzerinde AYNI adla, aynı rolle (Mozilla
    # CA paketleri) doğrulandı - TLS doğrulamasını VE paket
    # yöneticisinin kendi HTTPS depo erişimini etkileyebilir, ama
    # sistemi doğrudan ÇÖKERTMEZ (önyükleme/init bundan bağımsız).
    # Ad kendiliğinden ayırt edici olduğundan (hiçbir backend'de
    # İLGİSİZ bir anlamda kullanılmaz) dağıtıma özgü overlay yerine
    # evrensel olarak eklendi.
    "ca-certificates",
    # "alpine-conf": yalnızca ilk-kurulum/yeniden-yapılandırma araçları
    # (setup-disk/setup-hostname/setup-interfaces/...) sağlıyor (canlı
    # doğrulandı, Faz 13) - ÇALIŞAN bir sistemi kaldırılması hemen
    # bozmaz, yalnızca GELECEKTEKİ yeniden yapılandırma yeteneğini
    # etkiler. "alpine-" öneki kendiliğinden ayırt edici.
    "alpine-conf",
})

# "linux"/"kernel" ailesi: imajın/flavor'ın KENDİSİ (linux, linux-lts,
# linux-cachyos, kernel-core…) CRITICAL kalmalı - bu onlarca varyantı
# tek tek saymak yerine hâlâ bir önek gerektiriyor. Ama AYNI önekle
# başlayan aksesuarlar (başlıklar, mikroyazılım, belgeler) imajın
# kendisiyle AYNI risk seviyesinde değil - bkz. _classify_kernel_family().
_KERNEL_NAMES = ("linux", "kernel")
_KERNEL_NORMAL_SUFFIXES = ("-docs",)
_KERNEL_CONTEXTUAL_SUFFIXES = ("-headers", "-firmware")

# FAZ 10.1: Gentoo'nun kendi çekirdek paket adlandırması "linux"/"kernel"
# ailesine HİÇ UYMUYOR (Faz 10 araştırmasının bulgusu — CANLI bir Gentoo
# sisteminde değil, ama classify() bu isimlerle GERÇEKTEN ÇALIŞTIRILARAK
# doğrulandı, bkz. Faz 10.1 görev raporu). İki AYRI temel ad söz konusu,
# "linux"/"kernel" + aksesuar-soneki modeliyle KARIŞTIRILMAMALI:
# - "gentoo-kernel"/"gentoo-kernel-bin": GERÇEK, önyüklenebilir çekirdek
#   imajları (biri kaynaktan derlenen, biri önceden derlenmiş ikili) -
#   "-bin" burada bir AKSESUAR soneki DEĞİL, imajın kendi varyant adının
#   bir parçası - tek bir "gentoo-kernel" KÖK öneki ikisini de kapsar.
# - "gentoo-sources": ÇALIŞAN bir çekirdek imajı DEĞİL, çekirdeği
#   DERLEMEK için kullanılan kaynak kodu ağacı - kaldırılması
#   hâlihazırda kurulu/çalışan çekirdeği hemen BOZMAZ (mevcut
#   "-headers" ile AYNI CONTEXTUAL_RISK mantığı, farklı bir isimle).
_GENTOO_KERNEL_IMAGE_PREFIX = "gentoo-kernel"
_GENTOO_KERNEL_SOURCE_PREFIX = "gentoo-sources"


def _classify_kernel_family(name: str) -> "Classification | None":
    """`name`, "linux"/"kernel" ailesinden mi (tam ad ya da "linux-"/
    "kernel-" ile başlıyor) YA DA Gentoo'nun kendi çekirdek adlandırması
    mı ("gentoo-kernel"/"gentoo-kernel-bin"/"gentoo-sources")? Değilse
    None - çağıran bir sonraki kurala geçer.

    Tire sınırı KASITLI: ham `str.startswith("linux")` "linuxcnc" gibi
    çekirdekle hiç ilgisi olmayan GERÇEK bir paketi de (CNC makine
    kontrol yazılımı) yanlışlıkla eşleştirirdi - yalnızca tam "linux"/
    "kernel" ya da "linux-"/"kernel-" ile başlayanlar bu ailenin
    parçası sayılıyor. Aynı tire-sınırı mantığı Gentoo için de geçerli:
    yalnızca tam "gentoo-kernel"/"gentoo-sources" ya da bunlara "-" ile
    devam eden adlar eşleşiyor - ilgisiz "gentoo-" ile başlayan BAŞKA
    bir paket (ör. OpenRC yardımcı betikleri sağlayan gerçek bir paket)
    asla yanlışlıkla yakalanmıyor.

    Aksesuar sonekleri genel tutuldu (tek tek "linux-cachyos-headers"
    gibi her flavor+aksesuar kombinasyonunu saymak yerine) - böylece
    hangi çekirdek flavor'ı olursa olsun ("linux-cachyos-headers",
    "linux-lts-headers", "kernel-headers"…) aynı kurala tabi olur."""
    if name in _KERNEL_NAMES or name.startswith(("linux-", "kernel-")):
        if name.endswith(_KERNEL_NORMAL_SUFFIXES):
            return Classification(
                Tier.NORMAL, "çekirdek belgeleri — fonksiyonel etkisi yok"
            )
        if name.endswith(_KERNEL_CONTEXTUAL_SUFFIXES):
            return Classification(
                Tier.CONTEXTUAL_RISK,
                "çekirdek aksesuarı (başlık/mikroyazılım) — yalnızca DKMS "
                "modülü derleniyorsa ya da ilgili donanım bu mikroyazılımı "
                "gerektiriyorsa önemli",
            )
        return Classification(Tier.CRITICAL, "çekirdek imajı/flavor'ı")

    if name == _GENTOO_KERNEL_IMAGE_PREFIX or name.startswith(
        _GENTOO_KERNEL_IMAGE_PREFIX + "-"
    ):
        return Classification(
            Tier.CRITICAL,
            "Gentoo çekirdek imajı (gentoo-kernel/gentoo-kernel-bin)",
        )
    if name == _GENTOO_KERNEL_SOURCE_PREFIX or name.startswith(
        _GENTOO_KERNEL_SOURCE_PREFIX + "-"
    ):
        return Classification(
            Tier.CONTEXTUAL_RISK,
            "Gentoo çekirdek KAYNAK ağacı — çalışan çekirdeği hemen "
            "bozmaz, yeniden derleme/güncelleme yeteneğini etkiler",
        )

    return None

# Sabit listede adı geçmeyen ama onlarca başka paketin ihtiyaç duyduğu
# bir paylaşımlı kütüphane de (ör. cairo, gtk3, icu) aynı derecede
# tehlikeli olabilir — gerçek sistemde denendi: 15+ eşiği sıradan
# kullanıcı uygulamalarını (bunlarda required_by neredeyse hep 0-4)
# etkilemeden alsa-lib/cairo/gnutls/gtk3 gibi temel kütüphaneleri yakalıyor.
#
# FAZ 0 NOTU: Bu eşik aşıldığında sonuç CRITICAL'dir, CONTEXTUAL_RISK
# DEĞİL — eski is_protected()'ın bu durumda True döndürdüğü davranışla
# birebir eşdeğer kalması için kasıtlı. Bu eşiği CONTEXTUAL_RISK'e
# düşürmek sonraki bir fazın (davranış değişikliği onaylandıktan
# sonraki) kararı olmalı, Faz 0'ın değil.
REQUIRED_BY_THRESHOLD = 15


# ---------------- Faz 3: dağıtım ailesi / dağıtıma özel katman ----------------
#
# Yalnızca EVRENSEL kuralların (yukarısı) HİÇBİR sonuç vermediği adlar
# için devreye girer (bkz. classify()'daki konumu - CRITICAL_EXACT/
# CRITICAL_PREFIXES kontrolünden SONRA). Bu sıralama KASITLI: evrensel
# CRITICAL/geri-alınamaz-NORMAL kararları bu katmana hiç ULAŞMAZ bile -
# aile/dağıtım kuralı onları ASLA ezemez, yalnızca aksi hâlde NORMAL
# kalacak bir adı CONTEXTUAL_RISK'e yükseltebilir.
#
# Faz 3 SADECE Arch ailesini (ID_LIKE=arch + Arch'ın kendi ID=arch'ı,
# bkz. DistroContext.families()) doldurmuştu - CachyOS/Manjaro/
# EndeavourOS/Arch Linux'un hepsi aynı resmi pacman depolarını
# kullandığından aynı paket adları/açıklamaları geçerli. Faz 14 bu
# tabloya "debian" ailesini ekledi (bkz. aşağısı, Faz 13'ün canlı
# doğrulaması). Fedora/openSUSE/... için hâlâ BİLEREK bir AİLE kuralı
# yok (Fedora yalnızca `_DISTRO_OVERLAYS`'te, kendi ID'sine ÖZEL -
# aşağıya bkz. - çünkü canlı doğrulama yalnızca Fedora'nın kendisinde
# yapıldı, RHEL/CentOS gibi aile üyelerine GENELLENMEDİ).
_FAMILY_OVERLAYS: dict[str, dict[str, Tier]] = {
    "arch": {
        # CANLI DOĞRULANDI (bu makinede, CachyOS - `pacman -Si
        # base-devel`): "Basic tools to build Arch Linux packages"
        # (gcc/make/binutils/autoconf/fakeroot/sudo/...). Sistemin
        # ÇALIŞMASI için gerekmiyor - yalnızca AUR/makepkg ile
        # KAYNAKTAN paket DERLEMEK isteyenleri (çoğu AUR yardımcısı -
        # yay/paru - bunu dolaylı gerektirir) etkiliyor. `base` ile
        # KARIŞTIRILMAMALI: `base` zaten CRITICAL_EXACT'te, bambaşka
        # bir paket (temel kurulum kümesi).
        "base-devel": Tier.CONTEXTUAL_RISK,
        # CANLI DOĞRULANDI (bu makinede - `pacman -Qi seatd`):
        # "A minimal seat management daemon..." - Required By: SADECE
        # "gamescope" (Valve'ın oyun-odaklı Wayland compositor'ı,
        # CachyOS gibi oyun-odaklı dağıtımlarda yaygın). systemd-logind
        # zaten kurulu/etkin olduğundan (bu ailede systemd evrensel
        # CRITICAL) seatd GENEL oturum/seat yönetimi için GEREKMİYOR -
        # yalnızca doğrudan seat erişimi isteyen belirli Wayland
        # compositor'larını/oyun araçlarını etkiliyor.
        "seatd": Tier.CONTEXTUAL_RISK,
    },
    # FAZ 14: Debian ailesi (ID_LIKE=debian + Debian'ın kendi ID=debian'ı
    # - Ubuntu/Mint/Pop!_OS gibi türevler ID_LIKE'ta "debian" taşır, bkz.
    # Faz 13'te CANLI doğrulanan Ubuntu 26.04'ün os-release'i).
    "debian": {
        # CANLI DOĞRULANDI (Faz 13 - hem Debian 13 "trixie" HEM Ubuntu
        # 26.04'te BAĞIMSIZ olarak, `dpkg-query` ile): Essential=no,
        # Priority=required. `dpkg -L mount` gerçek `/usr/bin/mount`,
        # `/usr/bin/umount`, `/usr/sbin/swapon`/`swapoff` ikili
        # dosyalarını taşıdığını gösterdi - dummy/geçiş paketi DEĞİL.
        # Evrensel CRITICAL_EXACT'e DEĞİL buraya konuldu: "mount"/
        # "login" sıradan İngilizce kelimeler, aynı host'ta kurulu
        # olabilecek başka bir backend'in (ör. Nix) İLGİSİZ bir
        # paketiyle çakışma riski "alpine-baselayout" gibi kendiliğinden
        # ayırt edici adlara göre daha yüksek - yalnızca Debian/Ubuntu
        # bağlamında etkinleşmesi bu riski sınırlıyor.
        "mount": Tier.CRITICAL,
        # Aynı canlı doğrulama - "login" paketinin PAM bağımlılık
        # zinciri (libpam-modules/libpam-runtime) ve `login.defs`'e
        # Pre-Depends'i doğrudan gözlendi; dosya listesinin kendisi
        # (gerçek `/bin/login` ikili dosyası) bu oturumda görüntü
        # çıktısı sınırı nedeniyle doğrudan teyit edilemedi - bu yüzden
        # kanıt "mount"a göre biraz daha dolaylı, ama Essential=no +
        # Priority=required ikili bağımsız doğrulama (Debian + Ubuntu)
        # ve paketin genel bilinen rolüyle birlikte yeterli görüldü.
        "login": Tier.CRITICAL,
        # "login.defs": yalnızca `/etc/login.defs` yapılandırma dosyasını
        # taşıyor (canlı doğrulandı, `dpkg -L` - tek dosya, hiçbir ikili
        # yok). Kaldırılması `login`/`passwd`/`useradd` gibi araçların
        # varsayılan politika dosyasını kaybetmesine yol açar ama bu
        # araçlar dosya yoksa kendi gömülü varsayılanlarına döner -
        # sistemi ANINDA bozmaz, CRITICAL değil CONTEXTUAL_RISK.
        "login.defs": Tier.CONTEXTUAL_RISK,
    },
}

# Dağıtıma ÖZEL (ID) - yalnızca O TEK dağıtımda var olan, ailenin
# GENELİNDE bulunmayan paketler. `_FAMILY_OVERLAYS`'ten AYRI tutulması
# kasıtlı (bkz. Faz 3 görev tanımı, madde 4) - "arch" ailesindeki HER
# dağıtımı etkileyecek bir kural ile "sadece CachyOS'ta var olan bir
# paket" kuralının birbirine karışmaması için. FAZ 14'ün "fedora"
# girdisi de aynı gerekçeyle buraya (AİLE değil, TEK dağıtım) kondu -
# bkz. aşağısı.
_DISTRO_OVERLAYS: dict[str, dict[str, Tier]] = {
    "cachyos": {
        # CANLI DOĞRULANDI (bu makinede - `pacman -Qi cachyos-hooks`):
        # "CachyOS libalpm hooks" (Groups: cachyos) - pacman paket
        # işlemleri sırasında otomatik tetiklenen kancalar (ör.
        # initramfs/önyükleyici güncellemesi gibi bakım adımları).
        # Kaldırılması sistemi ANINDA bozmaz ama CachyOS'un beklenen
        # otomatik bakım davranışını sessizce devre dışı bırakabilir -
        # yalnızca CachyOS'a özgü, vanilya Arch/Manjaro/EndeavourOS'ta
        # bu paket hiç yok.
        "cachyos-hooks": Tier.CONTEXTUAL_RISK,
        # CANLI DOĞRULANDI (bu makinede - `pacman -Qi cachyos-settings`):
        # "CachyOS - Settings" (Groups: cachyos) - zram-generator,
        # ananicy-cpp, kablosuz regülasyon veritabanı gibi CachyOS'un
        # varsayılan ayar/optimizasyon paketlerini bir araya getiren
        # META-PAKET. Meta-paket olduğu için kaldırılması bağımlılarını
        # OTOMATİK kaldırmaz (pacman'ın normal -R davranışı) - ama
        # CachyOS'un beklenen varsayılan yapılandırma takibini bozar.
        "cachyos-settings": Tier.CONTEXTUAL_RISK,
    },
    # FAZ 14: CANLI DOĞRULANDI (Faz 13 - Fedora 45'in resmi konteyner
    # imajında, gerçek `dnf5 info` çıktısıyla): "selinux-policy-
    # targeted" (18.9 MiB) SELinux'un "targeted" ilkesini sağlıyor.
    # Önemi SELinux'un enforcing/permissive/disabled modunda olmasına
    # BAĞLI - enforcing modda kaldırılması oturum açmayı bile
    # engelleyebilir, disabled modda hiçbir etkisi yok. Bu durum-
    # bağımlılığı tam olarak CONTEXTUAL_RISK'in tanımı. Yalnızca
    # Fedora'nın KENDİSİNDE canlı doğrulandığından `_FAMILY_OVERLAYS`
    # (RHEL/CentOS/Rocky gibi ID_LIKE=fedora taşıyan türevlere de
    # sirayet ederdi) DEĞİL, bu `_DISTRO_OVERLAYS` kullanıldı.
    "fedora": {
        "selinux-policy-targeted": Tier.CONTEXTUAL_RISK,
    },
}


# ---------------- Faz 4: backend'e özgü native metadata katmanı ----------------
#
# Araştırma sonucu (bkz. görev raporu): pacman'ın `Groups`, `Depends
# On`, `Optional For`, `Install Reason` alanlarının HİÇBİRİ tek başına
# güvenilir bir CRITICAL/CONTEXTUAL_RISK sinyali vermiyor:
# - `Groups`: canlı doğrulandı (Faz 3) - modern Arch'ta `base`/
#   `base-devel` artık birer GRUP değil, düz paket. Var olan tek grup
#   örneği (`cachyos`) bir GÜVENLİK/önem göstergesi değil, yalnızca
#   dağıtımın kendi marka/küme etiketi - "bir grupta olmak" otomatik
#   kritiklik ANLAMINA GELMİYOR (ör. bir masaüstü grubu onlarca sıradan
#   paketi de kapsar).
# - `Depends On`: paketin KENDİ ihtiyaç duyduklarını gösterir, ona
#   bağımlı olanları DEĞİL - bu alan paketin KENDİ önemine dair hiçbir
#   şey kanıtlamıyor.
# - `Optional For`: "Required By"den bile DAHA ZAYIF bir sinyal -
#   tanım gereği İSTEĞE BAĞLI bir geliştirme ilişkisi, kaldırılsa bile
#   bağımlı paket çalışmaya devam eder.
# - `Install Reason` ("explicitly installed" / "dependency"): paketin
#   sisteme NASIL girdiğini gösterir, kaldırılmasının ne kadar riskli
#   olduğunu DEĞİL - kullanıcının elle kurduğu bir paket de, bağımlılık
#   olarak gelen bir paket de aynı derecede kritik ya da zararsız olabilir.
#
# Bu yüzden bu katman YAPAY bir yeni kural İÇERMİYOR - yalnızca zaten
# var olan `Required By` eşiğini (Faz 0'dan beri), pacman'a özgü kendi
# mimari yuvasına taşıyor.
class NativeSignalProvider(Protocol):
    """Bir backend'in KENDİ metadata'sına dayanan kritiklik sinyali.

    İleride APT/DNF/Zypper/APK/XBPS/Portage/Nix için de birer
    sağlayıcı eklenebilir (bu fazın kapsamı DIŞINDA - yalnızca pacman
    uygulandı). Her sağlayıcı yalnızca KENDİ `pkg.source`'u için
    anlamlı bir sonuç üretmeli, başka bir backend'in paketi için her
    zaman `None` dönmelidir."""

    def evaluate(self, pkg: Package) -> Tier | None:
        """`None` = bu paket için güvenilir bir sinyal YOK (backend
        uyuşmuyor, metadata eksik/bozuk, ya da gerçekten kararsız) -
        ASLA "NORMAL" anlamına gelmez; çağıran sessizce bir sonraki
        katmana geçer."""
        ...


class PacmanRequiredByProvider:
    """pacman'ın `Required By` alanına dayanan TEK güvenilir (ama
    zayıf, bkz. yukarısı) sinyal. Eşik/davranış Faz 0'dan beri AYNI -
    bu sınıf yeni bir karar eklemiyor, yalnızca mevcut mantığı doğru
    mimari yerine taşıyor."""

    def evaluate(self, pkg: Package) -> Tier | None:
        if pkg.source != "pacman":
            return None
        required_by = pkg.required_by
        # isinstance koruması KASITLI: pacman.py'nin kendi _required_by()
        # fonksiyonu her zaman int|None üretir (canlı kod yolunda bu dal
        # hiç tetiklenmez) - ama bu PUBLIC bir uzantı noktası, bozuk/
        # beklenmeyen türde bir değer (ör. elle oluşturulmuş bir Package)
        # sessizce "sinyal yok"a düşmeli, `>=` karşılaştırmasında
        # TypeError fırlatıp TÜM sınıflandırmayı çökertmemeli.
        if not isinstance(required_by, int):
            return None
        if required_by >= REQUIRED_BY_THRESHOLD:
            return Tier.CRITICAL
        return None


# ---------------- Faz 5: APT/dpkg native metadata ----------------
#
# ÖNEMLİ: bu oturumda GERÇEK bir Debian/Ubuntu sistemi YOK (bu makine
# Arch/CachyOS) - aşağıdaki Essential/Priority yorumu, CANLI
# doğrulanmış bir sistemden DEĞİL, Debian Policy Manual'ın kendi
# belgelerinden (§3.8 Essential packages, §2.5 Priorities) geliyor.
# Bu fark görev raporunda ayrıca vurgulandı.
#
# `Essential: yes` - dpkg'nin KENDİSİNİN "force olmadan kaldırılamaz"
# diye işaretlediği, küçük ve KASITLI bir paket kümesi (dpkg/libc-bin/
# bash/coreutils/dash/tar/sed/grep/findutils/gzip/hostname/perl-base/
# init-system-helpers/base-files/base-passwd gibi - CANLI doğrulandı,
# Faz 13: Debian 13 "trixie" VE Ubuntu 26.04'te birebir aynı 21-22
# paketlik küme). DİKKAT: "apt" ve "libc6" bu kümede DEĞİL - ikisi de
# canlı doğrulamada `Essential: no` çıktı (aşağıdaki FAZ 14 notuna
# bkz.); CRITICAL olmaları AptEssentialProvider'dan değil, zaten
# evrensel `CRITICAL_EXACT`'te olmalarından kaynaklanıyor.
#
# FAZ 14 DÜZELTMESİ (Faz 13'ün canlı bulgusu): Faz 5 burada "bu alan ya
# 'yes'tir ya da satırda HİÇ yoktur - 'no' diye bir değer YAZILMAZ"
# iddia etmişti - bu YANLIŞ çıktı. Gerçek Debian 13/Ubuntu 26.04
# `dpkg-query` çıktısında `apt` VE `libc6` paketleri AÇIKÇA
# `Essential: no` taşıyor (muhtemelen geçmişte Essential olup
# SONRADAN bu statüden çıkarılan paketler için kasıtlı bir maintainer
# pratiği). Bu, `apt.py`'nin ayrıştırma KODUNU hiç BOZMUYOR - zaten
# "yes" dışındaki HER değeri (boş dahil) güvenle False sayıyor, "no"
# da bunun bir örneği - yalnızca bu yorumun "no asla yazılmaz" iddiası
# yanlıştı, düzeltildi. Ayrıca Faz 5'in örnek listesinde yer alan
# "login"/"mount" GERÇEKTE Essential=no çıktı (CANLI doğrulandı, Faz
# 13) - bu iki paket artık `_FAMILY_OVERLAYS["debian"]`'de AYRI bir
# kural olarak ele alınıyor (bkz. yukarısı), AptEssentialProvider'ın
# listesinden çıkarıldı.
#
# AMA Essential=no, "silmek güvenli" ANLAMINA GELMEZ - pek çok GERÇEKTEN
# kritik paket (systemd, linux-image-*, grub, network-manager, login,
# mount) dpkg'nin dar "Essential" tanımına (dpkg'yi bootstrap etmek
# için gereken paketler) GİRMEZ, yine de kaldırılmaları felaket olur.
# Bu paketlerin çoğu zaten evrensel CRITICAL_EXACT/CRITICAL_PREFIXES'te
# ya da (login/mount için) Debian ailesi overlay'inde (systemd, grub,
# networkmanager) - bu yüzden AptEssentialProvider onlara HİÇ
# ulaşmaz (classify() zaten önceki adımda karar vermiştir), bu bir
# eksiklik değil, katmanların doğru çalıştığının kanıtı.
#
# `Priority` KASITLI olarak hiçbir karara KATILMIYOR - araştırma:
# - "required": Policy'nin kendi metni "genellikle Essential ile de
#   işaretlenir" diyor - yani çoğunlukla Essential'ın ZATEN kapsadığı
#   aynı kümeyi tekrarlıyor, bağımsız bir sinyal değil.
# - "important": Policy'nin kendi tanımı - "deneyimli bir Unix
#   kullanıcısının eksikliğini fark edeceği" paketler (ör. less/wget
#   gibi beklenen araçlar) - kaldırılması sistemi BOZMAZ, yalnızca
#   beklenen bir aracı eksiltir. CRITICAL anlamına GELMİYOR.
# - "standard"/"optional"/"extra": sıradan paketler, hiçbir özel önem
#   taşımıyor.
class AptEssentialProvider:
    """apt/dpkg'nin `Essential` alanına dayanan TEK güvenilir sinyal
    (bkz. yukarısı). `pkg.priority` KASITLI olarak hiç okunmuyor -
    yalnızca bilgi amaçlı taşınıyor (bkz. Package.priority)."""

    def evaluate(self, pkg: Package) -> Tier | None:
        if pkg.source != "apt":
            return None
        # `is True` KASITLI (isinstance değil): pkg.essential zaten
        # bool|None - beklenmeyen bir tür (ör. elle bozulmuş bir
        # Package) olsa bile `is True` hiçbir zaman istisna
        # fırlatmaz, yalnızca güvenle False'a eşdeğer davranır.
        if pkg.essential is True:
            return Tier.CRITICAL
        return None


# Backend id -> sağlayıcı. Şimdilik yalnızca "pacman"/"apt" dolu -
# diğer backend'ler için BİLEREK boş bırakıldı (bu fazların kapsamı
# dışında).
NATIVE_PROVIDERS: dict[str, NativeSignalProvider] = {
    "pacman": PacmanRequiredByProvider(),
    "apt": AptEssentialProvider(),
}


def _native_provider_result(pkg: Package) -> Classification | None:
    """`NATIVE_PROVIDERS`'ta `pkg.source` için bir sağlayıcı varsa
    çalıştırır. Sağlayıcı kendi İÇİNDE bir istisna fırlatırsa (ör.
    ileride eklenecek bir APT/DNF sağlayıcısı gerçek bir komut/dosya
    hatasıyla karşılaşırsa) bu İSTİSNA burada YUTULUR - "native
    metadata bulunamadı" ile "native metadata ALINIRKEN hata oluştu"
    bu katman için aynı sonucu doğurur: sessizce bir sonraki kurala
    geç, sınıflandırmanın TAMAMINI asla çökertme."""
    provider = NATIVE_PROVIDERS.get(pkg.source)
    if provider is None:
        return None
    try:
        tier = provider.evaluate(pkg)
    except Exception:
        return None
    if tier is None:
        return None
    return Classification(tier, f"'{pkg.source}' native metadata sinyali")


def _family_distro_override(
    name: str, distro: DistroContext
) -> Classification | None:
    """`name` için `_FAMILY_OVERLAYS`/`_DISTRO_OVERLAYS`'te bir kural
    var mı? Aile kuralı(ları) ÖNCE, dağıtıma özel kural SONRA
    kontrol edilir — ikisi de eşleşirse dağıtıma özel olan KAZANIR
    (daha spesifik bilgi, daha genel aile kuralını ezer). Eşleşen
    kural yoksa `None` — çağıran bir sonraki (required_by) katmana
    geçer."""
    result = None
    for family in distro.families():
        tier = _FAMILY_OVERLAYS.get(family, {}).get(name)
        if tier is not None:
            result = Classification(tier, f"'{family}' ailesine özgü kural")
    if distro.id is not None:
        tier = _DISTRO_OVERLAYS.get(distro.id, {}).get(name)
        if tier is not None:
            result = Classification(tier, f"'{distro.id}' dağıtımına özgü kural")
    return result


def classify(pkg: Package, distro: DistroContext | None = None) -> Classification:
    """Bu paket silinirse sistem zarar görür mü?

    `is_protected(pkg) == (classify(pkg).tier is Tier.CRITICAL)` her
    girdi için doğru olmalı — bkz. tests/test_criticality_phase0.py.

    `distro`: `None` ise `resolve_distro_context()` ile OTOMATİK
    çözümlenir (gerçek `/etc/os-release`, önbellekli) - mevcut TÜM
    çağıranlar (`protected.is_protected()`, `removal.py`) bunu hiç
    bilmeden, parametre eklemeden çalışmaya devam eder. Testler
    gerçek dosyaya dokunmadan kendi `DistroContext(...)`'lerini
    doğrudan geçirebilir (bkz. tests/test_criticality_phase3.py).

    Öncelik sırası (ilk kesin sonuç kazanır):
    1. Kapsam dışı source → NORMAL
    2. KNOWN_SAFE_TOOLS (geri alınamaz, hiçbir sonraki kural geçersiz
       kılamaz) → NORMAL
    3. "linux"/"kernel" ailesi (_classify_kernel_family) → CRITICAL/
       CONTEXTUAL_RISK/NORMAL
    4. CONTEXTUAL_RISK_EXACT → CONTEXTUAL_RISK
    5. CRITICAL_EXACT / CRITICAL_PREFIXES (evrensel CRITICAL) → CRITICAL
    6. Dağıtım ailesi (ID_LIKE)/dağıtıma özel (ID) katman (FAZ 3,
       yalnızca 1-5'in HİÇBİRİ sonuç vermediyse devreye girer) →
       CRITICAL/CONTEXTUAL_RISK/NORMAL
    7. Backend'e özgü native metadata sağlayıcısı (FAZ 4/5, yalnızca
       1-6'nın HİÇBİRİ sonuç vermediyse devreye girer - bu yüzden
       evrensel/aile/dağıtım kararlarını ASLA ezemez; şimdilik yalnızca
       pacman/apt için dolu, bkz. NATIVE_PROVIDERS) → CRITICAL
    8. required_by'ın backend'den BAĞIMSIZ genel yedeği (FAZ 0'dan
       değişmeden - CRITICAL verir, CONTEXTUAL_RISK'e düşürülmedi;
       pacman paketleri için adım 7 zaten yakaladığından bu adıma HİÇ
       ulaşmaz, ama `test_protected_multiarch.py`'nin sentetik
       required_by testleri (apt kaynaklı, backend'den bağımsız
       required_by) için KASITLI olarak korundu) → CRITICAL
    9. varsayılan → NORMAL

    NOT (Faz 3 araştırmasının bulgusu, bkz. görev raporu): yukarıdaki
    3. adım (çekirdek ailesi) kendi içinde CRITICAL/CONTEXTUAL_RISK/
    NORMAL üretebiliyor ve 6. adımdan (aile/dağıtım) ÖNCE çalışıyor -
    yani ileride "linux-*-headers" gibi bir adın dağıtıma göre FARKLI
    sınıflandırılması istenirse, aile/dağıtım katmanına bugünkü
    hâliyle hiç ulaşamaz. Bu, mevcut davranışı (3. adımın bugünkü
    kuralları) BOZMADAN bırakıldı - Faz 3'ün araştırdığı hiçbir gerçek
    paket bu çakışmaya girmediği için şimdilik değiştirilmedi.
    """
    if pkg.source not in SYSTEM_SOURCES:
        return Classification(
            Tier.NORMAL, "kaynak korunan sistem paket yöneticilerinden değil"
        )

    name = _unqualified_name(pkg.name.lower())

    if name in KNOWN_SAFE_TOOLS:
        return Classification(
            Tier.NORMAL, "bilinen yardımcı/tanı aracı — gerçek bileşen değil"
        )

    kernel_result = _classify_kernel_family(name)
    if kernel_result is not None:
        return kernel_result

    if name in CONTEXTUAL_RISK_EXACT:
        return Classification(Tier.CONTEXTUAL_RISK, "koşullu önem taşıyor")

    if name in CRITICAL_EXACT:
        return Classification(Tier.CRITICAL, "sabit kritik paket listesinde")

    if name.startswith(CRITICAL_PREFIXES):
        return Classification(Tier.CRITICAL, "kritik önek eşleşmesi")

    if distro is None:
        distro = resolve_distro_context()
    family_distro_result = _family_distro_override(name, distro)
    if family_distro_result is not None:
        return family_distro_result

    native_result = _native_provider_result(pkg)
    if native_result is not None:
        return native_result

    if isinstance(pkg.required_by, int) and pkg.required_by >= REQUIRED_BY_THRESHOLD:
        return Classification(
            Tier.CRITICAL,
            f"{pkg.required_by} paket buna bağımlı "
            f"(eşik: {REQUIRED_BY_THRESHOLD})",
        )

    return Classification(Tier.NORMAL, "kritik olarak sınıflandırılmadı")
