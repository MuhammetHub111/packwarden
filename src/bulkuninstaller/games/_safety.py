"""Oyun kaldırma işlemlerinin güvenlik ortak kodu.

Steam/GOG/Lutris'in "bu oyun nereye kuruldu" bilgisi, kullanıcının
kendi ev dizininde sıradan, korumasız — yani çalışan HERHANGİ BİR
yerel süreç tarafından değiştirilebilir — dosyalarda tutuluyor: Steam'in
.acf metin dosyası, Heroic/GOG'un JSON'ı, Lutris'in SQLite veritabanı.
Buradan okunan bir yolu doğrulamadan doğrudan shutil.rmtree()'ye vermek,
o dosyayı değiştirebilen herhangi bir şeyin (kırık bir oyun kurulumu,
kötü niyetli bir mod, vb.) "oyunu kaldır" tıklamasını "~/Belgeler'i sil"
işlemine çevirebilmesi demek — çünkü os.path.join, parçalardan biri
mutlak yol olunca öncekileri sessizce yok sayıyor.

Bu modül iki savunma katmanı sunar:
- is_within(path, root): silinecek yolun GERÇEKTEN beklenen kütüphane
  kökünün altında kaldığını doğrular (Steam için — kesin bir kök
  biliniyor: steamapps/common/).
- is_critical(path): GOG/Lutris gibi kesin bir kök bilinmeyen
  durumlarda, en azından ev dizininin kendisini ve Belgeler/İndirilenler
  gibi bilinen kritik kullanıcı klasörlerini reddeden bir kara liste.
"""

import os
import re

_CRITICAL_BASENAMES_FALLBACK = {
    "desktop", "documents", "downloads", "download", "music", "pictures",
    "videos", "templates", "public",
}

_CRITICAL_ABSOLUTE_ROOTS = (
    "/", "/home", "/root", "/etc", "/usr", "/var", "/boot", "/opt",
    "/bin", "/sbin", "/lib", "/lib64", "/proc", "/sys", "/dev",
)


def _xdg_user_dirs() -> set[str]:
    """~/.config/user-dirs.dirs içindeki gerçek (yerelleştirilmiş)
    kullanıcı klasörlerini okur — Masaüstü/Belgeler/İndirilenler gibi.
    Dosya yoksa ya da okunamıyorsa boş küme döner, çağıran zaten
    İngilizce isim tahminine de bakıyor."""
    path = os.path.expanduser("~/.config/user-dirs.dirs")
    result = set()
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return result
    home = os.path.expanduser("~")
    for match in re.finditer(r'XDG_\w+_DIR="([^"]*)"', text):
        raw = match.group(1).replace("$HOME", home)
        result.add(os.path.realpath(raw))
    return result


def is_within(path: str, root: str) -> bool:
    """path, gerçekten root'un bir alt klasörü mü (root'un kendisi
    hariç)? Sembolik bağ/`..` gibi numaralara kanmamak için ikisi de
    realpath ile çözülür."""
    if not path or not root:
        return False
    real_path = os.path.realpath(path)
    real_root = os.path.realpath(root)
    if real_path == real_root:
        return False
    return os.path.commonpath([real_path, real_root]) == real_root


def is_critical(path: str) -> bool:
    """path; ev dizininin kendisi, bilinen bir kullanıcı klasörü
    (Belgeler/İndirilenler/Masaüstü vb., yerelleştirilmiş adlarıyla)
    ya da bir sistem kökü mü? Öyleyse silinmemeli."""
    if not path:
        return True
    real = os.path.realpath(path)
    home = os.path.realpath(os.path.expanduser("~"))

    if real == home or real in _CRITICAL_ABSOLUTE_ROOTS:
        return True
    if real in _xdg_user_dirs():
        return True
    if os.path.dirname(real) == home:
        basename = os.path.basename(real).lower()
        if basename in _CRITICAL_BASENAMES_FALLBACK:
            return True
    return False


def is_safe_game_directory(path: str) -> bool:
    """Lutris/GOG gibi SABİT bir kütüphane kökü olmayan kaynaklardan
    gelen bir kurulum dizini, rmtree() ile silinmeye uygun mu?

    Steam için kesin bir kök bilindiğinden `is_within()` kullanılabiliyor
    (bkz. yukarısı) - ama Lutris/GOG'un öyle sabit bir kökü yok, kullanıcı
    oyunlarını herhangi bir yere (başka bir disk/bölüm dahil) kurabilir.
    Bu yüzden `is_within()`'i buraya uyarlamak anlamsız; onun yerine
    `is_critical()`'in kara listesine, GERÇEK bir oyun klasörünün ASLA
    taşıyamayacağı iki biçimsel özelliği ek eleme olarak katıyoruz:

    - path MUTLAK olmalı: Lutris'in pga.db'si ve Heroic'in installed.json'ı
      HER ZAMAN mutlak yol yazar (kaynak koddan doğrulandı) - göreli bir
      değer, os.getcwd()'e bağımlı öngörülemez bir hedefe işaret eder ve
      bu başlı başına bir bozulma/kurcalanma işaretidir.
    - path bir dosya sisteminin/bölümün KENDİSİ (bir bağlama noktası)
      OLMAMALI: gerçek bir oyun kurulumu asla bir diskin tam kökünde
      durmaz, hep onun ALTINDAKİ bir alt klasördür (ör. "/mnt/Disk/Games/
      Ad", "/mnt/Disk" değil) - `os.path.ismount()` ile, "başka bir
      diskin TAMAMEN silinmesi" riski (denetimde tespit edilen asıl
      senaryo) burada kapatılıyor; gerçek hiçbir kurulumu etkilemeden."""
    if not path or not os.path.isabs(path):
        return False
    if is_critical(path):
        return False
    real = os.path.realpath(path)
    try:
        os.lstat(real)
    except OSError:
        # Yol doğrulanamıyor - ör. bozuk/döngüsel bir sembolik bağ
        # (os.path.realpath() döngüde sonsuza kadar DÖNMEZ ama en
        # iyi-çaba ile, var olmayan/erişilemeyen bir sonuç üretebilir).
        # Gerçek çağıranlar (lutris.py/heroic.py) zaten bu fonksiyonu
        # ÖNCE kendi os.path.isdir() kontrolünden geçirip çağırıyor, bu
        # yüzden pratikte bu dal pek tetiklenmez - ama bu fonksiyonun
        # KENDİ sözleşmesi ("rmtree()'ye uygun mu?") yalnızca o dış
        # koruyucuya güvenmemeli: doğrulanamayan bir yol asla "güvenli"
        # sayılmamalı (fail-closed).
        return False
    if os.path.ismount(real):
        return False
    return True
