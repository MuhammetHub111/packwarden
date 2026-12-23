import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from .. import host


@dataclass
class Package:
    id: str            # identifier the package manager understands
    name: str          # human-readable name
    version: str
    size: int          # installed size in bytes, 0 if unknown
    description: str
    source: str        # backend id, e.g. "pacman"
    publisher: str = ""  # who makes/ships the app (project site, vendor)
    origin: str = ""     # repo/remote the package came from (extra, flathub, AUR)
    last_used: float | None = None  # epoch timestamp, when the backend knows it
    install_date: float | None = None  # epoch timestamp, when the backend knows it
    install_path: str = ""  # yalnızca TEK bir kök dizine kurulan kaynaklarda dolu
    install_reason: str = ""  # "explicit" | "dependency" | "" (bilinmiyor)
    required_by: int | None = None  # bu pakete bağımlı paket sayısı, biliniyorsa
    # dpkg'nin KENDİ "Essential" alanı (bkz. criticality.py:
    # AptEssentialProvider) - yalnızca apt dolduruyor. None = bu
    # backend hiç bilmiyor/sormuyor; True/False = apt SORDU ve kesin
    # cevap aldı (dpkg-query boş döndürse bile bu "bilinmiyor" değil,
    # "Essential alanı yok" = False'tur - dpkg'nin kendi sözleşmesi).
    essential: bool | None = None
    # dpkg'nin "Priority" alanı (required/important/standard/optional/
    # extra) - yalnızca BİLGİ amaçlı taşınır, hiçbir sınıflandırma
    # kararında KULLANILMIYOR (bkz. criticality.py'deki Faz 5 araştırma
    # notu - "important"/"standard" CRITICAL anlamına gelmiyor,
    # "required" zaten Essential ile örtüşüyor).
    priority: str = ""
    license: str = ""
    category: str = ""  # .desktop dosyasının Categories alanından, Türkçeleştirilmiş
    icon_path: str = ""  # absolute path to a real icon/cover, if the backend has one
    has_desktop_entry: bool | None = None  # backend belirlediyse True/False, aksi None

    # Wine içinde çalışan bir yükleyicinin (ör. Epic Games Launcher)
    # KENDİ defterine göre tespit edilen, install_path/size'ın dışında
    # kalan ek konumlar - ASLA install_path/size'ın üzerine yazılmaz,
    # ASLA otomatik silme hedefi olmaz (bkz. games/lutris.py). Her
    # girdi: {"name": str, "path": str, "exists": bool,
    # "classification": str (_wineprefix.MappingKind.value),
    # "reported_size": int | None (KAYNAĞIN bildirdiği değer, gerçek
    # disk taraması DEĞİL), "source": str}.
    extra_locations: list[dict] = field(default_factory=list)
    # Kaynağın kendi kaydındaki (ör. Lutris pga.db) kurulum dizini
    # artık diskte yoksa True - taşınmış/silinmiş olabilir, size=0
    # bu yüzden "oyun yok" anlamına gelmeyebilir.
    install_path_missing: bool = False
    # Kaynağın (ör. Epic Games Launcher manifesti) KENDİ bildirdiği,
    # DOĞRULANMAMIŞ kurulum boyutu - gerçek bir disk taraması DEĞİL.
    # Bilerek `size`'dan AYRI tutulur: `size` HER ZAMAN (doluysa) gerçek
    # ölçülmüş bir değerdir, bu alan asla `size`'ın yerine KULLANILMAZ -
    # Özellikler ekranı bunu ayrı, açıkça etiketlenmiş bir satırda
    # gösterir (bkz. games/lutris_epic.py, window.py:_properties_body).
    reported_size: int | None = None

    # Tiplerine göre HER ZAMAN str taşıması gereken alanlar - __post_init__
    # bunların tümünü aynı tek, ortak doğrulama noktasından geçirir.
    _STR_FIELDS = ("name", "version", "publisher", "install_path", "license")

    def __post_init__(self) -> None:
        """Yukarıdaki `_STR_FIELDS`in HER ZAMAN gerçek bir str olmasını
        garanti eden tek, ortak doğrulama noktası — bu olmadan onu
        tüketen her yer (packagetable.py'nin alfabetik sıralaması,
        window.py'deki sütun başına ~10 ayrı sort_key, ikon eşlemesi)
        kendi başına savunma yazmak zorunda kalırdı. Gerçek bir kullanıcı
        raporunda (Kubuntu), TEK bozuk bir `name` (None ya da beklenmeyen
        bir tür) ana listedeki paketlerin TAMAMINI görünmez kılmıştı -
        bkz. packagetable.py:PackageTableArea._rebuild(). Aynı tuzak,
        Wine registry'sinin `version`/`publisher` gibi alanları da
        REG_DWORD (int) yazabilmesi yüzünden `version`/`publisher`/
        `install_path`/`license` için de canlı olarak doğrulandı - bkz.
        backends/wine.py'deki DWORD koruması (InstallLocation/
        DisplayIcon/UninstallString) ile aynı kök tuzak, farklı alanlar."""
        for field_name in self._STR_FIELDS:
            value = getattr(self, field_name)
            if isinstance(value, str):
                continue
            print(
                f"PackWarden: Package(id={self.id!r}) beklenmeyen bir "
                f"'{field_name}' değeri taşıyor ({value!r}, tür="
                f"{type(value).__name__}) — normalize ediliyor.",
                file=sys.stderr,
            )
            setattr(self, field_name, str(value) if value is not None else "")


@dataclass
class RemoveResult:
    ok: bool
    output: str
    cancelled: bool = False  # user dismissed the polkit dialog
    failed_ids: list[str] = field(default_factory=list)


class Backend(ABC):
    """One package source (pacman, apt, flatpak, ...).

    Adding support for a new distro means adding one subclass.
    """

    id: str = ""
    display_name: str = ""
    needs_root: bool = True
    # Bu kaynaktan gelen paketler kaldırılabilir mi? Varsayılan True -
    # TÜM mevcut backend'lerin davranışı değişmeden kalır. Yalnızca
    # kaldırmayı KASITLI olarak desteklemeyen bir backend (ör.
    # games/lutris_epic.py - Lutris Wine öneğinden tespit edilen Epic
    # oyunları, henüz kendi başlarına güvenle kaldırılamaz) bunu
    # False yapar; window.py/unusedwindow.py bu paketler için kaldırma
    # eylemini hiç TEKLİF ETMEZ (bkz. MainWindow._is_removable()).
    supports_removal: bool = True

    @abstractmethod
    def is_available(self) -> bool:
        """Whether this package manager exists on the host."""

    @abstractmethod
    def list_packages(self) -> list[Package]:
        ...

    @abstractmethod
    def remove_argv(self, ids: list[str]) -> list[str]:
        """Host command that removes the given packages non-interactively."""

    def remove(self, ids: list[str]) -> RemoveResult:
        argv = self.remove_argv(ids)
        try:
            if self.needs_root:
                proc = host.run_privileged(argv)
            else:
                proc = host.run(argv, timeout=1800)
        except Exception as exc:  # timeout, portal failure, ...
            return RemoveResult(False, str(exc), failed_ids=ids)

        output = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode == 0:
            return RemoveResult(True, output)
        cancelled = self.needs_root and proc.returncode in (126, 127)
        return RemoveResult(False, output, cancelled=cancelled, failed_ids=ids)


def parse_human_size(text: str) -> int:
    """'4.31 MiB' / '1.2 GB' -> bytes. Returns 0 when unparseable."""
    parts = text.strip().split()
    if not parts:
        return 0
    try:
        value = float(parts[0].replace(",", "."))
    except ValueError:
        return 0
    unit = parts[1].lower() if len(parts) > 1 else "b"
    multipliers = {
        "b": 1,
        "kb": 1000, "kib": 1024,
        "mb": 1000**2, "mib": 1024**2,
        "gb": 1000**3, "gib": 1024**3,
        "tb": 1000**4, "tib": 1024**4,
    }
    return int(value * multipliers.get(unit, 1))


def format_size(size: int) -> str:
    if size <= 0:
        return ""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1000 or unit == "TB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1000
    return ""


def format_install_date(timestamp: float | None) -> str:
    """Kaynağın verdiği zaman damgasını gün.ay.yıl olarak göster.

    Bazı arka uçlarda (apt, flatpak, portage, appimage) bu, paket
    yöneticisinin izlemediği gerçek kurulum tarihi değil, o paketin
    dosyalarının en son değiştiği zamana en yakın karşılıktır."""
    if not timestamp:
        return ""
    try:
        return datetime.fromtimestamp(timestamp).strftime("%d.%m.%Y")
    except (OSError, OverflowError, ValueError):
        return ""
