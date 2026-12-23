"""Kaldırma öncesi yedekleme.

Yedek içeriği:
- paketler.txt  → kaldırılan paketlerin listesi (kaynak, kimlik, sürüm);
  geri kurulum için başvuru.
- dosyalar.tar.gz → paketlere ait ayar/veri klasörleri. Önbellekler
  (~/.cache) yedeğe alınmaz; yeniden üretilebilir veridir ve arşivi
  gereksiz şişirir. "registry" türü kalıntılar (Wine registry anahtarları
  - gerçek bir dosya DEĞİL) de hiç arşivlenmeye çalışılmaz; bunların
  kaydı zaten paketler.txt'teki paket listesidir.
"""

import os
import tarfile
import time
from dataclasses import dataclass, field

from .backends.base import Package
from .leftovers import Leftover

BACKUP_BASE = "~/PackWarden-Yedek"


def _is_cache(path: str) -> bool:
    cache_dir = os.path.realpath(os.path.expanduser("~/.cache"))
    return os.path.realpath(path).startswith(cache_dir + os.sep)


@dataclass
class BackupResult:
    """create_backup()'ın sonucu.

    `failed_leftovers`: arşive TAM olarak giremeyen Leftover'ların
    `.path`'ine göre anahtarlanmış, o öğe içinde arşive eklenemeyen
    GERÇEK alt yolların listesi. Boş sözlük = istenen her şey başarıyla
    yedeklendi. Çağıran taraf (removal.py) bu anahtarları kullanarak
    ilgili Leftover'ların TAMAMINI silme listesinden çıkarmalı - kısmi
    yedeklenen bir klasör ASLA kısmen silinmemeli (gerçek bir raporda,
    bir dizindeki TEK okunamayan dosyanın o dizinin TAMAMINI yedeksiz
    bıraktığı, ama yine de silindiği kanıtlanmıştı)."""

    dest: str
    failed_leftovers: dict[str, list[str]] = field(default_factory=dict)


def create_backup(
    packages: list[Package],
    leftovers: list[Leftover],
    base: str = BACKUP_BASE,
) -> BackupResult:
    """Yedeği oluşturur; yedek yolunu ve (varsa) arşive tam giremeyen
    öğeleri taşıyan bir BackupResult döner."""
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    dest = os.path.join(os.path.expanduser(base), stamp)
    os.makedirs(dest, exist_ok=True)

    with open(os.path.join(dest, "paketler.txt"), "w", encoding="utf-8") as f:
        f.write("# PackWarden yedeği — kaldırılan paketler\n")
        f.write("# Geri kurmak için örnek:\n")
        f.write("#   pacman  : sudo pacman -S <kimlik>\n")
        f.write("#   apt     : sudo apt install <kimlik>\n")
        f.write("#   dnf     : sudo dnf install <kimlik>\n")
        f.write("#   flatpak : flatpak install <kimlik>\n\n")
        for pkg in packages:
            f.write(f"{pkg.source}\t{pkg.id}\t{pkg.version}\n")

    failed_leftovers = _archive(dest, leftovers)
    return BackupResult(dest=dest, failed_leftovers=failed_leftovers)


def _archive(dest: str, leftovers: list[Leftover]) -> dict[str, list[str]]:
    """Kalıntıları `dest/dosyalar.tar.gz`'a arşivler.

    `tarfile.add()`'in VARSAYILAN özyinelemeli (recursive=True) davranışı
    KASITLI OLARAK kullanılmıyor: bir dizinin içinde TEK bir alt dosya
    okunamazsa, bu istisna üst `tar.add(dizin, ...)` çağrısına kadar
    yayılır ve dizinin TÜM diğer sağlıklı içeriği de (sadece o tek
    dosya değil) hiç arşive girmemiş olur - izole bir betikle kanıtlandı.
    Bunun yerine her GERÇEK dosya/alt dizin kendi `tar.add()` çağrısıyla,
    kendi try/except'iyle TEK TEK ekleniyor - bir öğenin hatası
    KARDEŞLERİNİ asla etkilemiyor.

    "registry" türündeki kalıntılar (Wine registry anahtarları, gerçek
    bir dosya sistemi yolu DEĞİL) ve önbellek yolları hiç arşivlenmeye
    ÇALIŞILMIYOR - bu yüzden "başarısız" da sayılmıyorlar; bu, önceki
    davranışla (bu iki tür kalıntının her zaman silinebilir kalması)
    tutarlı, bilinçli bir tercih.

    Döner: arşive TAM giremeyen Leftover'ların `.path`'ine göre
    anahtarlanmış, o öğe içinde başarısız olan gerçek alt yolların
    listesi (boş sözlük = hepsi başarılı)."""
    to_archive = [
        item for item in leftovers
        if item.kind == "file" and not _is_cache(item.path)
    ]
    if not to_archive:
        return {}

    archive_path = os.path.join(dest, "dosyalar.tar.gz")
    failures: dict[str, list[str]] = {}
    with tarfile.open(archive_path, "w:gz") as tar:
        for item in to_archive:
            failed_paths = _add_path_recursively(tar, item.path)
            if failed_paths:
                failures[item.path] = failed_paths
    return failures


def _add_path_recursively(tar: tarfile.TarFile, path: str) -> list[str]:
    """`path`'i (dosya, dizin ya da sembolik bağ) arşive DOSYA DOSYA
    ekler - bir alt öğenin hatası kardeşlerini asla etkilemez.

    Sembolik bağlantılar TAKİP EDİLMİYOR: `tarfile.add()` zaten
    `os.lstat()` tabanlı çalıştığı için bir bağ, hedefinin İÇERİĞİ
    DEĞİL, bağın kendisi (hedef yol bilgisiyle) olarak arşivleniyor;
    burada her çağrıya `recursive=False` verilerek tarfile'ın kendi
    otomatik özyinelemesi tamamen devre dışı bırakılıyor - TÜM
    özyineleme bu fonksiyonun kendi `os.walk()` döngüsüyle, dosya
    dosya, kontrollü olarak yapılıyor.

    `os.walk(..., onerror=...)`: os.walk VARSAYILAN olarak bir alt
    dizine erişim hatasını SESSİZCE yutar - bu, "bir alt dizine hiç
    inilemedi" durumunu hiçbir yere yansıtmazdı; burada açıkça
    yakalanıp başarısız listesine ekleniyor.

    Döner: arşive EKLENEMEYEN tam yolların listesi (boş liste = tam
    başarı)."""
    failed: list[str] = []

    try:
        is_real_dir = os.path.isdir(path) and not os.path.islink(path)
    except OSError:
        failed.append(path)
        return failed

    try:
        tar.add(path, arcname=path.lstrip(os.sep), recursive=False)
    except (OSError, tarfile.TarError):
        failed.append(path)
        if not is_real_dir:
            return failed
        # Dizinin KENDİ girdisi eklenemedi (ör. üst dizine erişim
        # reddedildi) - yine de içeriğine inmeyi dene; bazı alt
        # öğeler hâlâ okunabilir olabilir, os.walk kendi erişim
        # hatasını ayrıca (onerror ile) yakalayacak.

    if not is_real_dir:
        return failed

    def _on_walk_error(exc: OSError) -> None:
        failed.append(getattr(exc, "filename", None) or str(exc))

    for root, dirs, files in os.walk(path, onerror=_on_walk_error, followlinks=False):
        for name in dirs:
            # Alt dizinlerin KENDİSİ de (içi boş olsa bile) arşivde
            # ayrı birer girdi olarak yer almalı.
            sub = os.path.join(root, name)
            try:
                tar.add(sub, arcname=sub.lstrip(os.sep), recursive=False)
            except (OSError, tarfile.TarError):
                failed.append(sub)
        for name in files:
            sub = os.path.join(root, name)
            try:
                tar.add(sub, arcname=sub.lstrip(os.sep), recursive=False)
            except (OSError, tarfile.TarError):
                failed.append(sub)

    return failed
