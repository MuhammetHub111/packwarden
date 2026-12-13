"""Lutris'in yönettiği Wine öneklerinde tespit edilen Epic Games
Launcher oyunlarını, ana paket listesinde BAĞIMSIZ bir girdi olarak
sunan ve artık GÜVENLİ biçimde kaldırabilen backend.

Faz 0-5'te bu tespit yalnızca `games/lutris.py`'nin ürettiği
`Package.extra_locations` alanında (Lutris paketinin İÇİNDE, gizli bir
bilgi olarak) vardı. Bu modül AYNI çözümleyiciyi (bkz.
_launcher_manifests.resolve_epic_games - burada TEKRAR YAZILMIYOR,
yeniden kullanılıyor) kullanarak, her tespit edilen Epic oyununu ana
listede kendi satırı olan bir `Package`'a çevirir.

KALDIRMA (Faz 6I'ye kadar bilerek salt-okunurdu - neden): tespit
mekanizmasının (dosdevices sürücü çözümlemesi, manifest ayrıştırma,
çoklu önek/çoklu oyun senaryoları) önce birkaç faz boyunca (Faz 4
güvenlik denetimi, Faz 5 çoklu-önek testleri, Faz 6D-6H sürüm/ikon/
boyut doğrulaması) sağlamlaştırılması, kaldırma gibi YIKICI bir
yeteneğin ÜZERİNE güvenle inşa edilebilmesi için BİLİNÇLİ bir ilk-aşama
kararıydı - temel bir teknik engel DEĞİLDİ. Artık bu temel sağlam
olduğundan, aşağıdaki güvenlik koşulları SAĞLANDIĞI sürece kaldırma
etkinleştirildi:

- `remove()`, her id için `_is_safe_epic_removal_target()` ile GÜVENLİ
  olduğu doğrulanmayan hiçbir yolu ASLA silmez (bkz. o fonksiyonun
  docstring'i - ev dizini/kritik klasörler/bağlama noktaları VE Wine
  öneğinin/sürücü köklerinin KENDİSİ ayrıca dışlanır).
- Yalnızca OYUNUN KENDİ `host_path`'i silinir - paylaşımlı Wine öneğinin
  KENDİSİ, diğer oyunların klasörleri, ya da pga.db/Lutris yapılandırması
  HİÇBİR KOŞULDA dokunulmaz (bu oyun Lutris'in pga.db'sinde bağımsız bir
  satır DEĞİL - sadece Wine öneğinin İÇİNDEKİ Epic manifestinden
  türetilmiş bilgidir).
- Dosyalar başarıyla silindikten (ya da zaten yoksa) SONRA, Epic Games
  Launcher'ın bu oyunu artık "kurulu" sanmaması için SADECE bu oyuna
  ait TEK `.item` manifest dosyası kaldırılır - başka hiçbir manifest/
  veritabanı kaydına dokunulmaz.
- `source = "lutris-epic"` - gerçek Lutris paketlerinin kullandığı
  `"lutris"` DIŞINDA bir kimlik - bu, `removal.py`'nin
  `LutrisGameBackend`'e id yönlendirmesinin (`groups.get(backend.id)`,
  bkz. removal.py:_start()) bu paketlerin id'lerini ASLA
  `LutrisGameBackend.remove()`'a göndermeyeceğini YAPISAL olarak
  garanti eder - `source` farklı olduğu sürece o backend bu id'leri
  hiç talep etmez.

YAYINCI (publisher): Epic'in manifestinde bu bilgi YOK - ama Epic Games
Launcher'ın KENDİ, zaten diskte duran katalog önbelleğinde (bkz.
`_load_catalog_developers`, `catcache.bin`) var - bu makinede canlı
doğrulandı: Among Us -> "Innersloth", 20 Minutes Till Dawn -> "flanne".
SADECE bu yerel kaynaktan doğrulanabilirse kullanılır; "Epic Games
Store" (bir DAĞITIM PLATFORMU, oyunun yayıncısı DEĞİL) asla publisher
yerine konmaz - doğrulanamazsa boş bırakılır.

İKON - Faz 6D/6F/6H'de kademeli olarak geliştirildi, ÜÇ katmanlı
öncelik sırası (her katman kendi içinde sessizce başarısız olup
sıradakine düşer, hiçbiri çökmez):

1. EXE'nin KENDİ gömülü PE ikon kaynağı (bkz. `games/_icons.py:
   _extract_exe_icon` - bu fonksiyon artık BURADA DEĞİL, Heroic Epic'in
   de AYNI mekanizmayı kullanabilmesi için paylaşılan ikon modülüne
   taşındı, bkz. o modülün docstring'i) - manifestin bildirdiği
   `LaunchExecutable` ÜZERİNDEN (klasördeki "ilk .exe" ASLA tahmin
   edilmez), `icoutils` paketinin (`wrestool`+`icotool`) sistemde
   KURULU olması KOŞULUYLA. Bu makinede canlı doğrulandı: hem Among
   Us.exe hem MinutesTillDawn.exe gerçek, KARE, yüksek çözünürlüklü
   (256x256) ikon kaynağı taşıyor - bu, Epic'in "art_square" kapak
   görselinden (gerçekte 1200x1600, dikey poster oranı) daha İYİ bir
   kaynak. icoutils kurulu değilse bu katman sessizce atlanır - YENİ
   bir ZORUNLU bağımlılık DEĞİL.
2. Heroic/Epic katalog görseli (Faz 6F) - Heroic kuruluysa KENDİ Epic
   kütüphane önbelleği (bkz. heroic.py:_epic_library_map,
   store_cache/legendary_library.json), AppName ile eşleştirilip
   (isim benzerliğiyle DEĞİL) `games/_icons.py:cached_icon()` ile
   indirilip önbelleğe alınır.
3. Hiçbiri yoksa `icon_path` boş kalır, `window.py:_icon_name_for()`
   zaten var olan, güvenli "applications-games" genel simgesine düşer.
"""

import base64
import json
import os
import shutil
import sqlite3
import sys

from ..backends.base import Backend, Package, RemoveResult
from ..i18n import _
from . import _launcher_manifests, _wineprefix, lutris
from ._icons import _extract_exe_icon, cached_icon
from ._safety import is_safe_game_directory, is_within
from .heroic import _epic_library_map
from .lutris import _dir_size

# (manifest_path'ler) - AppName'i olmayan bir manifest BİR KEZ
# tanılanır, her taramada tekrar tekrar basılmaz (bkz.
# _launcher_manifests._warned_unresolved_drives ile aynı desen).
_warned_missing_app_name: set[str] = set()

# Epic Games Launcher'ın KENDİ, zaten diskte duran katalog önbelleği -
# base64 ile kodlanmış bir JSON listesi, her girdide o oyunun gerçek
# "developer" (geliştirici/yayıncı) alanı var. Bu makinede canlı
# doğrulandı: Among Us -> "Innersloth", 20 Minutes Till Dawn -> "flanne".
# SADECE OKUNUR, hiçbir ağ isteği YAPILMAZ - dosya zaten Epic'in kendisi
# tarafından (bu Wine öneği içinde EGS normal kullanımı sırasında)
# yazılmış durumda.
_CATALOG_CACHE_SUBPATH = (
    "drive_c", "ProgramData", "Epic", "EpicGamesLauncher", "Data", "Catalog",
    "catcache.bin",
)


def _load_catalog_developers(wine_prefix: str) -> dict[str, str]:
    """{catalogItemId: developer} eşlemesi - Epic'in kendi katalog
    önbelleğinden. Dosya yoksa/bozuksa/beklenen biçimde değilse (ör.
    Epic Games Launcher bu önekte hiç kütüphane sayfası açılmadan
    kapatıldıysa dosya hiç oluşmamış olabilir) boş sözlük döner -
    HİÇBİR ŞEY UYDURULMAZ, çağıran bunu "doğrulanamadı" olarak ele
    almalı (bkz. LutrisEpicBackend.list_packages() - publisher boş
    bırakılır, asla "Epic Games Store" gibi genel bir değere
    düşürülmez)."""
    path = os.path.join(wine_prefix, *_CATALOG_CACHE_SUBPATH)
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return {}
    try:
        decoded = base64.b64decode(raw, validate=False)
        entries = json.loads(decoded)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    if not isinstance(entries, list):
        return {}

    result: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        item_id = entry.get("id")
        developer = entry.get("developer")
        if (
            isinstance(item_id, str) and item_id
            and isinstance(developer, str) and developer
        ):
            result[item_id] = developer
    return result


def _resolve_catalog_icon_path(app_name: str, epic_library: dict[str, dict]) -> str:
    """(Faz 6F) Epic'in KENDİ AppName'i (isim benzerliği DEĞİL) üzerinden
    Heroic'in yerel kütüphane önbelleğinde eşleşen bir kayıt varsa,
    onun `art_square` URL'sini (zaten var olan) `cached_icon()` ile
    indirip - zaten önbellekteyse yeniden İNDİRMEDEN - yerel dosya
    yolunu döner. Eşleşme/URL/indirme yoksa "" döner - çağıran genel
    simgeye düşer, HİÇBİR ŞEY UYDURULMAZ/TAHMİN EDİLMEZ."""
    entry = epic_library.get(app_name)
    if not entry:
        return ""
    art_square = entry.get("art_square")
    if not art_square:
        return ""
    return cached_icon(art_square) or ""


def _resolve_icon_path(
    app_name: str, host_path: str, launch_executable: str | None,
    epic_library: dict[str, dict],
) -> str:
    """Faz 6H'nin üç katmanlı öncelik sırası: 1) EXE'nin gömülü ikonu,
    2) Heroic/Epic katalog görseli (Faz 6F), 3) "" (çağıran genel
    simgeye düşer). Her katman zaten kendi içinde sessizce başarısız
    oluyor - burada sadece sıra uygulanıyor."""
    icon_path = _extract_exe_icon(host_path, launch_executable)
    if icon_path:
        return icon_path
    return _resolve_catalog_icon_path(app_name, epic_library)


def _lutris_wine_prefixes() -> list[tuple[str, str, str]]:
    """pga.db'deki kurulu (installed=1) satırlardan, `directory`'si
    GERÇEK bir Wine öneği olanların (lutris_row_id, lutris_adı,
    directory) üçlüsü. Lutris'in KENDİ listeleme mantığı (boyut/ikon/
    yayıncı hesaplama) burada TEKRARLANMAZ - bu backend SADECE hangi
    satırların Epic taraması için uygun olduğunu bulur, gerisini
    `_launcher_manifests.resolve_epic_games()`'e bırakır."""
    path = lutris._db_path()
    if not path:
        return []
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            rows = conn.execute(
                "SELECT id, name, directory FROM games WHERE installed = 1"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        print(
            f"PackWarden: Lutris veritabanı okunamadı ({exc}) - Lutris "
            f"Epic taraması bu seferlik atlanıyor.",
            file=sys.stderr,
        )
        return []
    return [
        (str(row_id), name or "", directory)
        for row_id, name, directory in rows
        if directory and _wineprefix.is_wine_prefix(directory)
    ]


def _warn_missing_app_name_once(manifest_path: str) -> None:
    if manifest_path in _warned_missing_app_name:
        return
    _warned_missing_app_name.add(manifest_path)
    print(
        f"PackWarden: Epic manifest {manifest_path!r} bir AppName "
        f"taşımıyor - kararlı/benzersiz bir paket kimliği üretilemediği "
        f"için bu oyun ana listede ayrı bir paket olarak gösterilmiyor "
        f"(Lutris paketinin 'ek konumlar' bilgisinde görünmeye devam "
        f"ediyor).",
        file=sys.stderr,
    )


def _is_safe_epic_removal_target(wine_prefix: str, host_path: str) -> bool:
    """`host_path` (bir Epic manifestinden, DOĞRULANMAMIŞ, güvenilmeyen
    bir kaynaktan gelen) gerçekten `shutil.rmtree()` ile silinmeye
    uygun mu?

    İki katman:
    1. `_safety.is_safe_game_directory()` - Lutris/GOG'un KENDİ
       kaldırmasında zaten kullanılan genel kontrol (mutlak olmalı,
       ev dizini/kritik klasör olmamalı, kendisi bir bağlama noktası
       olmamalı). Bu, CRITICAL/ROOT/MISSING sınıflandırmalarının
       (bkz. _wineprefix.classify_path) HEPSİNİ zaten kapsar - is_critical()
       "/" ve ev dizinini de içerir, os.lstat() var-olmama durumunu da
       yakalar; bu yüzden classify_path()'in sonucu burada TEKRAR
       sorulmuyor (tek, tutarlı bir yetkili kaynak).
    2. BU FONKSİYONA ÖZEL ek kontrol: `host_path`, Wine öneğinin
       KENDİSİ, öneğin `drive_c`'si, ya da öneğin dosdevices'taki
       HERHANGİ bir sürücü harfinin KÖKÜ OLAMAZ. Gerekçe: bozuk/
       kurcalanmış bir manifest "InstallLocation": "C:\\" ya da
       "W:\\" gibi bir KÖK bildirirse, `windows_path_to_host_path()`
       bunu sessizce prefix'in `drive_c`'sine ya da "W:"nin işaret
       ettiği TÜM bir diske/bölüme çevirir - `is_safe_game_directory()`
       bunu TEK BAŞINA yakalamaz (ör. "/mnt" her zaman bir bağlama
       noktası OLMAYABİLİR). Bu katman, "bir oyunu kaldır" işleminin
       yanlışlıkla "paylaşımlı Wine öneğinin/bütün bir diskin
       içeriğini sil" işlemine dönüşmesini KALICI olarak engeller."""
    if not is_safe_game_directory(host_path):
        return False
    real_host = os.path.realpath(host_path)
    real_prefix = os.path.realpath(wine_prefix)
    protected_roots = {real_prefix, os.path.join(real_prefix, "drive_c")}
    try:
        for target in _wineprefix.list_drive_mappings(wine_prefix).values():
            protected_roots.add(os.path.realpath(target))
    except Exception:
        pass  # sürücü haritası okunamadı - zaten yukarıdaki iki kök korur
    return real_host not in protected_roots


def launch_argv(pkg_id: str) -> list[str] | None:
    """Bir Lutris Epic paketini başlatma komutu; bulunamazsa/
    çözülemezse None.

    Kök neden (düzeltmeden önce): bu kaynak (`lutris-epic`) için
    window.py:_launch_argv()'ta HİÇ ÖZEL bir dal yoktu - jenerik
    `.desktop` tabanlı geri dönüşe düşüyordu. Ama bu oyunlar Lutris'in
    KENDİ kütüphanesinde AYRI bir kayıt DEĞİL (bkz. modül docstring'i -
    paylaşımlı bir Wine öneğinin İÇİNDEN tespit ediliyorlar); Lutris bu
    oyunlar için hiçbir zaman kendi `.desktop` kısayolunu oluşturmaz -
    bu yüzden jenerik arama her zaman "bulunamadı" (None) ile
    sonuçlanırdı, oyun hiç açılmazdı.

    Çözüm: `backends/wine.py:launch_argv()` ile BİREBİR AYNI, basit
    `WINEPREFIX=<önek> wine <exe>` deseni (TEKRAR YAZILMADI, aynı
    ilke) - ama exe burada, manifestin KENDİ `LaunchExecutable`'ı
    (`_launcher_manifests.py` zaten ayrıştırıyor, "ilk .exe" ASLA
    tahmin edilmez) ve oyunun KENDİ `host_path`'i ile, kaldırmadaki
    AYNI güvenlik kontrolüyle (`is_within` - exe, host_path'in
    DIŞINA asla çıkamaz) belirleniyor."""
    lutris_row_id, sep, app_name = pkg_id.partition(":")
    if not sep or not app_name:
        return None

    directory = next(
        (d for row_id, _name, d in _lutris_wine_prefixes() if row_id == lutris_row_id),
        None,
    )
    if directory is None:
        return None

    try:
        games = _launcher_manifests.resolve_epic_games(directory)
    except Exception:
        return None
    game = next((g for g in games if g.app_name == app_name), None)
    if game is None or not game.path_exists or not game.launch_executable:
        return None

    exe_path = os.path.join(game.host_path, game.launch_executable)
    if not is_within(exe_path, game.host_path):
        return None
    if not os.path.isfile(os.path.realpath(exe_path)):
        return None
    return ["env", f"WINEPREFIX={directory}", "wine", exe_path]


class LutrisEpicBackend(Backend):
    id = "lutris-epic"
    display_name = "Lutris Epic"
    needs_root = False
    supports_removal = True

    def is_available(self) -> bool:
        return lutris._db_path() is not None

    def list_packages(self) -> list[Package]:
        packages: list[Package] = []
        # Lutris satırlarının TAMAMI için BİR KEZ okunur - Heroic'in
        # kütüphane önbelleği bir Wine öneğine özgü değil, tek, paylaşılan
        # bir dosya (bkz. heroic.py:_epic_library_map). Heroic hiç kurulu
        # değilse veya dosya yoksa/okunamazsa boş sözlük döner - bu
        # durumda TÜM oyunlar güvenle genel simgeye düşer, hiç çökmez.
        try:
            epic_library = _epic_library_map()
        except Exception:
            epic_library = {}

        for lutris_row_id, lutris_name, directory in _lutris_wine_prefixes():
            try:
                games = _launcher_manifests.resolve_epic_games(directory)
            except Exception as exc:
                print(
                    f"PackWarden: {directory!r} içindeki Epic manifestleri "
                    f"okunamadı ({exc}) - bu önek için Epic paketleri "
                    f"atlanıyor.",
                    file=sys.stderr,
                )
                continue

            # Öneki başına BİR KEZ okunur, taramadaki her oyun için
            # tekrar tekrar açılmaz.
            catalog_developers = _load_catalog_developers(directory)

            for game in games:
                if not game.app_name:
                    _warn_missing_app_name_once(game.manifest_path)
                    continue

                # Gerçek yayıncı/geliştirici SADECE Epic'in kendi
                # katalog önbelleğinden doğrulanabiliyorsa kullanılır -
                # "Epic Games Store" (dağıtım platformu) ASLA oyunun
                # yayıncısı yerine konmaz; doğrulanamıyorsa boş bırakılır
                # (yanlış bir değer göstermektense).
                publisher = ""
                if game.catalog_item_id:
                    publisher = catalog_developers.get(game.catalog_item_id, "")

                try:
                    icon_path = _resolve_icon_path(
                        game.app_name, game.host_path, game.launch_executable,
                        epic_library,
                    )
                except Exception:
                    icon_path = ""  # herhangi bir hata genele düşsün, çökmesin

                # Gerçek, ÖLÇÜLMÜŞ disk boyutu - Epic'in bildirdiği
                # `InstallSize` (reported_size) DEĞİL, AYRI. Yalnızca
                # klasör GERÇEKTEN varsa ölçülür (lutris.py:_dir_size -
                # aynı, zaten test edilmiş fonksiyon, burada TEKRAR
                # YAZILMADI) - eksik kurulumda 0 kalır, ölçüm hiç
                # denenmez.
                size = 0
                if game.path_exists:
                    try:
                        size = _dir_size(game.host_path)
                    except Exception:
                        size = 0

                packages.append(Package(
                    id=f"{lutris_row_id}:{game.app_name}",
                    name=game.display_name,
                    version=game.version,
                    size=size,
                    description=_(
                        "Detected through the Wine prefix of the Lutris "
                        "entry \"{name}\" (Epic Games Launcher manifest)."
                    ).format(name=lutris_name),
                    source=self.id,
                    publisher=publisher,
                    install_path=game.host_path,
                    install_path_missing=not game.path_exists,
                    reported_size=game.reported_size,
                    icon_path=icon_path,
                ))
        return packages

    def remove_argv(self, ids: list[str]) -> list[str]:
        return ["true"]  # remove() asagidaki gercek mantigi kendisi uygular

    def remove(self, ids: list[str]) -> RemoveResult:
        """Her id (`"{lutris_row_id}:{app_name}"`) için, oyunu YENİDEN
        çözümleyip (bkz. modül docstring'i - hiçbir şey önbellekten/
        list_packages()'ın bir önceki taramasından güvenilmez, her
        kaldırma kendi güncel gerçeğini okur) güvenliyse `host_path`'i
        siler, sonra SADECE o oyuna ait `.item` manifestini kaldırır.

        Tek bir id'nin başarısız olması (bulunamadı/güvensiz/gerçek bir
        OSError) DİĞER id'lerin işlenmesini ASLA engellemez - her biri
        bağımsız değerlendirilir, bağımsız başarılı/başarısız olur."""
        failed: list[str] = []
        messages: list[str] = []
        prefixes = {
            row_id: directory for row_id, _name, directory in _lutris_wine_prefixes()
        }

        for pkg_id in ids:
            lutris_row_id, sep, app_name = pkg_id.partition(":")
            if not sep or not app_name:
                failed.append(pkg_id)
                messages.append(f"{pkg_id}: geçersiz paket kimliği")
                continue

            directory = prefixes.get(lutris_row_id)
            if directory is None:
                failed.append(pkg_id)
                messages.append(
                    f"{pkg_id}: bu oyunun ait olduğu Lutris Wine öneği "
                    f"artık bulunamıyor"
                )
                continue

            try:
                games = _launcher_manifests.resolve_epic_games(directory)
            except Exception as exc:
                failed.append(pkg_id)
                messages.append(f"{pkg_id}: Epic manifestleri okunamadı ({exc})")
                continue

            game = next((g for g in games if g.app_name == app_name), None)
            if game is None:
                failed.append(pkg_id)
                messages.append(
                    f"{pkg_id}: bu oyunun Epic manifesti artık bulunamıyor "
                    f"(taşınmış/silinmiş olabilir)"
                )
                continue

            if game.path_exists:
                if not _is_safe_epic_removal_target(directory, game.host_path):
                    failed.append(pkg_id)
                    messages.append(
                        f"{pkg_id}: kurulum dizini ({game.host_path!r}) "
                        f"güvenlik nedeniyle silinmedi"
                    )
                    continue
                try:
                    shutil.rmtree(game.host_path)
                except OSError as exc:
                    failed.append(pkg_id)
                    messages.append(f"{pkg_id}: {exc}")
                    continue
            # game.path_exists False ise silinecek bir klasör yok -
            # (lutris.py/heroic.py'nin "zaten yok, yine de kaydı
            # temizle" davranışıyla tutarlı) doğrudan manifest
            # temizliğine geçilir.

            # Dosyalar başarıyla kaldırıldı (ya da zaten yoktu) - SADECE
            # ŞİMDİ, Epic Games Launcher'ın bu oyunu hâlâ "kurulu"
            # sanmaması için TEK manifest dosyası siliniyor. Manifest
            # silinemezse (izin hatası vb.) GENEL sonucu BAŞARISIZ
            # SAYMIYORUZ - asıl, riskli işlem (dosya silme) zaten
            # başarıyla tamamlandı; bu ikincil bir temizlik adımı.
            try:
                os.remove(game.manifest_path)
            except OSError as exc:
                print(
                    f"PackWarden: {pkg_id} için Epic manifesti "
                    f"({game.manifest_path!r}) silinemedi ({exc}) - oyun "
                    f"dosyaları başarıyla kaldırıldı, ama Epic Games "
                    f"Launcher bu oyunu hâlâ 'kurulu' gösterebilir.",
                    file=sys.stderr,
                )

        if failed:
            return RemoveResult(False, "\n".join(messages), failed_ids=failed)
        return RemoveResult(True, "")
