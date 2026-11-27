"""Kalıcı kullanıcı ayarları.

Ayarlar ~/.config/bulkuninstaller/settings.json dosyasında tutulur.
Her set() çağrısı diske hemen yazar; dosya bozuksa varsayılanlara
dönülür (uygulama asla ayar yüzünden açılmamazlık etmez).
"""

import json
import os
import tempfile

CONFIG_DIR = os.path.expanduser("~/.config/bulkuninstaller")
CONFIG_PATH = os.path.join(CONFIG_DIR, "settings.json")

DEFAULTS = {
    # Sadece .desktop girdisi olan gerçek uygulamaları listele;
    # kütüphaneleri ve sistem paketlerini gizle
    "apps_only": True,

    # Arayüz dili: "auto" (sistem dili), "tr" veya "en"
    "language": "auto",

    # Kritik sistem paketlerini silmeden önce ek uyarı göster
    "protect_system": True,

    # Açılışta arkaplanda güncelleme denetimi yapıp bulunca
    # güncelleme penceresini otomatik aç
    "auto_update": False,

    # Ana liste sütunlarının kullanıcının belirlediği sırası
    "column_order": [],

    # Başlığa sağ tıklayıp kapatılan sütunların kimlikleri
    "hidden_columns": [],

    # Kullanılmayan uygulamalar penceresindeki eşik:
    # 0=3 ay, 1=6 ay, 2=1 yıl, 3=özel
    "unused_threshold_preset": 1,

    # "Özel" seçiliyken kullanılan gün sayısı
    "unused_threshold_custom_days": 180,

    # Arayüz teması: "system", "light" veya "dark"
    "theme": "system",

    # Kalıntı silme yöntemi: "trash" veya "permanent"
    "leftover_delete_mode": "trash",

    # PackWarden kapalıyken de uygulama kullanımını algılamak için
    # arkaplanda systemd --user servisi çalıştır. Varsayılan kapalı —
    # yalnızca kullanıcı Ayarlar'dan bilerek açarsa etkinleşir.
    "background_usage_detection": False,

    # Kullanıcının Kullanılmayan Programlar listesinden bilerek çıkardığı
    # paketler: {"kaynak:kimlik": "görünen ad"}. Ne kadar kullanılmasa da
    # bir daha bu listede gösterilmez, kullanıcı yönetim panelinden geri
    # alana kadar. Varsayılan boş — hiçbir şey hariç tutulmaz.
    "ignored_unused_programs": {},
}

# Bu surecin BASINDA (herhangi bir get()/set() cagrisindan once, modul
# import edilirken) settings.json dosyasi hic yoktuysa True - "PackWarden'i
# varsayilan olarak Yok Sayilanlar'a ekle" gibi SADECE taze bir kurulumda
# yapilmasi gereken tek seferlik ayarlar icin (bkz. application.py). Modul
# import ediliyorken hesaplaniyor ki set() ile dosyanin GERCEKTEN ilk kez
# olusturulmasindan (bu da ilk get()/set() cagrisiyla olur) ONCE, guvenilir
# sekilde yakalansin.
_IS_FIRST_RUN = not os.path.isfile(CONFIG_PATH)

_cache: dict | None = None


def is_first_run() -> bool:
    return _IS_FIRST_RUN


def _load() -> dict:
    global _cache
    if _cache is None:
        data = {}
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            pass
        _cache = {**DEFAULTS, **data}
    return _cache


def get(key: str):
    return _load().get(key, DEFAULTS.get(key))


def set(key: str, value) -> None:
    """Ayarı hem bellekteki önbelleğe hem diske yazar.

    Diske yazma atomik ve dayanıklıdır: önce aynı dizinde benzersiz bir
    geçici dosyaya yazılır, `fsync` ile verinin gerçekten diske indiği
    garanti edilir, ancak SONRA `os.replace` ile asıl dosyanın yerine
    konur. usage.py'nin zaten kullandığı desenin aynısı + fsync - bu
    oturumda gerçek bir disk bağlantı kopması sırasında, fsync'siz bir
    yazmanın verinin fiziksel diske hiç inmeden "yazıldı" sanılabileceği
    görüldü; tek başına `os.replace` (fsync olmadan) bunu önlemez, sadece
    eşzamanlı yazıcılar arasındaki çakışmayı önler. Dizin girdisinin
    (rename'in) kendisinin de kalıcı olması için CONFIG_DIR ayrıca
    fsync'leniyor - bu olmadan, dosya içeriği diske inmiş olsa bile,
    "yeni ada yönlendirme" kaydı güç kaybı sırasında eski dosyayı
    gösterir durumda kalabilirdi."""
    data = _load()
    data[key] = value
    tmp_path = None
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp_fd, tmp_path = tempfile.mkstemp(
            prefix="settings.json.", dir=CONFIG_DIR
        )
        # mkstemp() varsayılan olarak 0600 (sadece sahibi okur/yazar)
        # izniyle oluşturuyor - ayar dosyasının mevcut, her zamanki izni
        # 0644 (sahibi yazar, herkes okur). os.replace sonrası hedef
        # dosya, geçici dosyanın iznini miras alır - bunu açıkça eski
        # izinle eşleştirmezsek, her set() çağrısı dosyanın iznini
        # sessizce daraltırdı (izin DEĞİŞTİRMEMEK gerekiyor, ne
        # genişletmek ne daraltmak).
        os.chmod(tmp_path, 0o644)
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, CONFIG_PATH)
        tmp_path = None
        try:
            dir_fd = os.open(CONFIG_DIR, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass  # dizin fsync'i her dosya sisteminde desteklenmeyebilir
    except OSError:
        pass  # diske yazılamasa da oturum boyunca ayar geçerli kalır
    finally:
        if tmp_path is not None:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
