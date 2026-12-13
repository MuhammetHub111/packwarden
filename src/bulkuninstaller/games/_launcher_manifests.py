"""Wine içinde çalışan Epic Games Launcher'ın KENDİ manifest dosyalarını
(drive_c/ProgramData/Epic/EpicGamesLauncher/Data/Manifests/*.item) okuyarak,
Lutris'in pga.db'sindeki tek `directory` kaydının ötesinde, Epic'in kendi
bildirdiği gerçek oyun kurulum yollarını ve boyutlarını tespit eder.

Neden gerekli: bu makinede canlı doğrulandı - bir manifest'te
"InstallLocation": "W:\\D\\123\\AmongUs" kaydı vardı; "W:" sürücüsü
dosdevices/w: üzerinden "/mnt"e eşleniyordu ve gerçek yol
"/mnt/D/123/AmongUs", Lutris'in izlediği Wine önekinden tamamen ayrı,
başka bir fiziksel diskte duruyordu - "InstallSize": 1170142844 alanı da
gerçek dizin boyutuyla (1,1 GB) birebir eşleşiyordu.

Bu modül SADECE okur: hiçbir dosya/klasör değiştirmez, hiçbir oyunu
silmez, pkexec/sudo istemez, hiçbir ağ isteği yapmaz. Henüz HİÇBİR
backend'e (lutris.py, heroic.py, steam.py), Package'a ya da arayüze
bağlanmamıştır - bu Faz 2'nin konusu. GOG için eşdeğer bir çözümleyici
henüz yok (bu makinede doğrulanabilecek gerçek bir GOG-in-Wine
kurulumu yok).

`reported_size`, Epic'in KENDİ bildirdiği değerdir - gerçek bir disk
taraması DEĞİLDİR (manifest güncel olmayabilir) - bu yüzden asla
`size` adlandırılmaz, gerçek disk boyutuymuş gibi sunulmaz.
"""

import json
import os
import re
import sys
from dataclasses import dataclass

from . import _wineprefix
from ._wineprefix import MappingKind

_MANIFEST_SUBPATH = (
    "drive_c", "ProgramData", "Epic", "EpicGamesLauncher", "Data", "Manifests",
)
_WINDOWS_PATH_RE = re.compile(r"^([A-Za-z]):[\\/](.*)$")

# (manifest_path, "x:") çiftleri - bir sürücü harfi bu öneğin dosdevices
# eşlemesinde bulunamadığında BİR KEZ tanı mesajı basılır, her taramada
# (ör. usage_daemon'ın periyodik yenilemesi, kullanıcının F5'i) aynı
# bilinen durum tekrar tekrar stderr'e yazılmaz. Süreç bazlı, kalıcı
# değil - yeniden başlatmada sıfırlanır, bu kasıtlı (basit tutuluyor,
# hiçbir yeni dosya/ayar eklenmiyor).
_warned_unresolved_drives: set[tuple[str, str]] = set()


@dataclass
class ResolvedEpicGame:
    """Tek bir Epic manifest kaydından çözümlenen, salt bilgilendirici
    sonuç - hiçbir silme/değiştirme işlemiyle ilişkilendirilmemiştir."""

    app_name: str | None
    display_name: str
    host_path: str
    path_exists: bool
    classification: MappingKind
    reported_size: int | None  # Epic'in bildirdiği boyut - gerçek disk taraması değil
    manifest_path: str
    # Epic'in KENDİ katalog kimliği (manifestteki "CatalogItemId") -
    # Epic Games Launcher'ın yerel katalog önbelleğindeki (catcache.bin)
    # gerçek geliştirici/yayıncı bilgisiyle eşleştirmek için (bkz.
    # games/lutris_epic.py:_load_catalog_developers). Yoksa None.
    catalog_item_id: str | None = None
    # Epic'in manifestteki "AppVersionString" alanı (CompleteVersion
    # genelde aynı değeri taşıyor, sadece bu alan boş/eksikse yedek
    # olarak denenir). Hiçbiri yoksa "" - ASLA tahmin edilmez.
    version: str = ""
    # Manifestteki "LaunchExecutable" - host_path'e GÖRELİ, Epic'in
    # KENDİ belirttiği ana .exe dosyasının adı (ör. "Among Us.exe").
    # Klasördeki "ilk .exe" tahmin edilmez - bu, EXE gömülü ikonunu
    # çıkarmak için (bkz. games/lutris_epic.py:_extract_exe_icon)
    # TEK güvenilir kaynak. Yoksa/boşsa None.
    launch_executable: str | None = None


def _coerce_version(data: dict) -> str:
    """"AppVersionString" - manifestteki ASIL sürüm alanı; boş/eksik/
    yanlış tür ise "CompleteVersion" yedek olarak denenir (bu makinede
    canlı doğrulandı: ikisi genelde AYNI değeri taşıyor - ör. Among Us
    için ikisi de "7793"). İkisi de kullanılamaz durumdaysa "" döner -
    ASLA tahmin edilmez/uydurulmaz."""
    for key in ("AppVersionString", "CompleteVersion"):
        value = data.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


def _coerce_size(raw: object) -> int | None:
    """InstallSize alanını güvenli bir int'e çevirir; bool, negatif,
    eksik ya da tanınmayan bir tür ise None döner - bilinmiyor olarak
    ele alınmalı, asla 0 ya da hatalı bir sayı olarak DEĞİL."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int) and raw >= 0:
        return raw
    if isinstance(raw, float) and raw.is_integer() and raw >= 0:
        return int(raw)
    return None


def _manifests_dir(wine_prefix: str) -> str:
    return os.path.join(wine_prefix, *_MANIFEST_SUBPATH)


def find_epic_manifest_files(wine_prefix: str) -> list[str]:
    """wine_prefix içindeki Epic Games Launcher manifest (*.item)
    dosyalarının mutlak yollarını, kararlı (sıralı) bir sırayla döner.
    Manifest dizini yoksa/erişilemiyorsa boş liste döner - hata
    fırlatmaz (Epic hiç kurulmamış/çalıştırılmamış bir önek için bu
    normal bir durumdur)."""
    directory = _manifests_dir(wine_prefix)
    try:
        entries = os.listdir(directory)
    except OSError:
        return []
    return sorted(
        os.path.join(directory, name) for name in entries if name.endswith(".item")
    )


def _load_manifest(path: str) -> dict | None:
    """Bir manifest dosyasını okuyup json.loads eder; her türlü okuma/
    biçim hatasında (bozuk JSON, kodlama hatası, erişim hatası, ya da
    üst seviyenin bir nesne olmaması) None döner - çağıran bunu
    basitçe atlayıp diğer manifestlere geçmeli."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _split_windows_path(win_path: str) -> tuple[str, str] | None:
    """"W:\\D\\123\\AmongUs" -> ("w:", "D\\123\\AmongUs"). win_path
    biçimi tanınmıyorsa (sürücü harfi yok/boş/beklenmeyen tür) None
    döner. Bu, hem windows_path_to_host_path() hem de
    resolve_epic_games()'in tanılama katmanı tarafından paylaşılan,
    yan etkisiz TEK bir ayrıştırma noktası - ikisi farklı davranmasın."""
    if not isinstance(win_path, str) or not win_path:
        return None
    match = _WINDOWS_PATH_RE.match(win_path)
    if not match:
        return None
    return f"{match.group(1).lower()}:", match.group(2)


def windows_path_to_host_path(wine_prefix: str, win_path: str) -> str | None:
    """"W:\\D\\123\\AmongUs" gibi bir Windows yolunu, dosdevices sürücü
    eşlemeleri (bkz. _wineprefix.list_drive_mappings) üzerinden gerçek,
    mutlak bir Linux yoluna çevirir. Sürücü harfinin dosdevices'ta
    karşılığı yoksa (c: için öneğin kendi drive_c'si istisna) ya da
    win_path biçimi tanınmıyorsa None döner - ASLA tahmini bir yol
    üretilmez, bilinmeyen bir sürücü sessizce "en yakın" bir şeye
    eşlenmeye ÇALIŞILMAZ."""
    split = _split_windows_path(win_path)
    if split is None:
        return None
    drive_key, remainder = split
    letter = drive_key[0]

    mappings = _wineprefix.list_drive_mappings(wine_prefix)
    drive_root = mappings.get(drive_key)
    if drive_root is None and letter == "c":
        # c:, dosdevices'ta da bulunur ama öneğin KENDİ drive_c'si
        # yapısal olarak her zaman mevcuttur - yedek olarak kullan.
        drive_root = os.path.join(wine_prefix, "drive_c")
    if drive_root is None:
        return None

    parts = [p for p in re.split(r"[\\/]", remainder) if p not in ("", ".")]
    if not parts:
        return drive_root
    return os.path.normpath(os.path.join(drive_root, *parts))


def _diagnose_unresolved_drive(manifest_path: str, drive_key: str) -> None:
    """Bir manifestin 'InstallLocation'ı iyi biçimli (gerçek bir sürücü
    harfi içeriyor) ama o harf bu öneğin dosdevices eşlemesinde yoksa,
    bunu BİR KEZ (bkz. _warned_unresolved_drives) stderr'e yazar - hangi
    manifest dosyasının ve hangi sürücü harfinin çözülemediğini
    belirtir. Kullanıcı arayüzüne HİÇ ulaşmaz - bu salt bir geliştirici/
    destek tanı notu, mevcut "sessizce atla" davranışını değiştirmez."""
    key = (manifest_path, drive_key)
    if key in _warned_unresolved_drives:
        return
    _warned_unresolved_drives.add(key)
    print(
        f"PackWarden: Epic manifest {manifest_path!r}, dosdevices'ta "
        f"karşılığı bulunamayan {drive_key!r} sürücüsünü kullanıyor - bu "
        f"oyun ek konum olarak gösterilemeyecek (sürücü bağlantısı "
        f"kaldırılmış/değişmiş olabilir).",
        file=sys.stderr,
    )


def _dedupe_by_app_name(games: list[ResolvedEpicGame]) -> list[ResolvedEpicGame]:
    """Aynı AppName'e sahip birden fazla manifest bulunursa (ör. eski
    bir manifest silinmeden yeni bir kurulum manifest'i oluşmuşsa),
    hangisi tutulmalı?

    Tercih sırası:
    1. GERÇEKTEN VAR OLAN kurulum dizinine sahip kayıt - var olmayan
       bir kayıt (oyun taşınmış/silinmiş, manifest güncellenmemiş
       olabilir) üzerine ASLA tercih edilmez, mtime'dan bile önce
       gelir - çünkü "daha yeni ama artık var olmayan" bir kayıt,
       kullanıcıya gerçek diskte bulunan oyunu gizlemiş olur.
    2. Varlık durumu eşitse (ikisi de var ya da ikisi de yok),
       manifest dosyasının değişim zamanına (mtime) göre EN YENİSİ
       tutulur.

    AppName'i olmayan/boş kayıtlar benzersiz kabul edilir, birbirleriyle
    hiç eşlenmez."""
    best: dict[str, ResolvedEpicGame] = {}
    unique: list[ResolvedEpicGame] = []
    for game in games:
        if not game.app_name:
            unique.append(game)
            continue
        existing = best.get(game.app_name)
        if existing is None:
            best[game.app_name] = game
            continue
        if game.path_exists != existing.path_exists:
            if game.path_exists:
                best[game.app_name] = game
            continue  # existing path_exists=True, new=False -> existing kalır
        try:
            existing_mtime = os.path.getmtime(existing.manifest_path)
            new_mtime = os.path.getmtime(game.manifest_path)
        except OSError:
            continue  # biri artık okunamıyorsa mevcut kaydı koru, çökme
        if new_mtime > existing_mtime:
            best[game.app_name] = game
    return unique + list(best.values())


def resolve_epic_games(wine_prefix: str) -> list[ResolvedEpicGame]:
    """wine_prefix içindeki TÜM Epic manifest kayıtlarını çözümler.

    Erişilemeyen/geçersiz bir Wine öneği, eksik manifest dizini, bozuk
    JSON, eksik zorunlu alanlar ya da tek tek manifest hataları -
    bunların HİÇBİRİ tüm taramayı durdurmaz, sadece ilgili tek kaydı
    atlar (kök neden: bir kullanıcının TEK bozuk dosyası, diğer tüm
    gerçek oyunlarının görünmez olmasına yol açmamalı)."""
    if not _wineprefix.is_wine_prefix(wine_prefix):
        return []
    own = _wineprefix._own_device(wine_prefix)
    if own is None:
        return []
    _prefix_real, prefix_dev = own

    resolved: list[ResolvedEpicGame] = []
    for manifest_path in find_epic_manifest_files(wine_prefix):
        data = _load_manifest(manifest_path)
        if data is None:
            continue

        display_name = data.get("DisplayName")
        install_location = data.get("InstallLocation")
        if not isinstance(display_name, str) or not display_name:
            continue
        if not isinstance(install_location, str) or not install_location:
            continue

        host_path = windows_path_to_host_path(wine_prefix, install_location)
        if host_path is None:
            # win_path iyi biçimliyse (gerçek bir sürücü harfi
            # içeriyorsa) ama yine de çözülemediyse, tek olası sebep bu
            # harfin dosdevices'ta karşılığının olmaması - bunu tanı
            # amacıyla (BİR KEZ) kaydet. win_path'in KENDİSİ bozuksa
            # (sürücü harfi bile yoksa) bu bir "sürücü" sorunu değil,
            # sessizce atlanmaya devam eder (kapsam dışı).
            split = _split_windows_path(install_location)
            if split is not None:
                _diagnose_unresolved_drive(manifest_path, split[0])
            continue

        app_name = data.get("AppName")
        app_name = app_name if isinstance(app_name, str) and app_name else None

        catalog_item_id = data.get("CatalogItemId")
        catalog_item_id = (
            catalog_item_id if isinstance(catalog_item_id, str) and catalog_item_id
            else None
        )

        launch_executable = data.get("LaunchExecutable")
        launch_executable = (
            launch_executable
            if isinstance(launch_executable, str) and launch_executable
            else None
        )

        resolved.append(
            ResolvedEpicGame(
                app_name=app_name,
                display_name=display_name,
                host_path=host_path,
                path_exists=os.path.isdir(host_path),
                classification=_wineprefix.classify_path(prefix_dev, host_path),
                reported_size=_coerce_size(data.get("InstallSize")),
                manifest_path=manifest_path,
                catalog_item_id=catalog_item_id,
                version=_coerce_version(data),
                launch_executable=launch_executable,
            )
        )

    return _dedupe_by_app_name(resolved)
