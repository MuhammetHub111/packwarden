"""Heroic Games Launcher kütüphanesindeki oyunlar (Epic/GOG/Amazon).

Yalnızca Unused Apps taraması için. Heroic yerelde gerçek "son oynama
zamanı" tutmuyor (doğrulandı) — last_used, kurulum klasörünün
mtime'ı üzerinden YAKLAŞIK olarak hesaplanır; arayüzde bu açıkça
belirtilir.

ÇOKLU HEROIC KURULUMU DESTEĞİ - gerçek bir kullanıcı raporuyla ortaya
çıktı: aynı makinede native (pacman/deb/rpm) Heroic VE Flatpak Heroic
(`com.heroicgameslauncher.hgl`) AYNI ANDA kurulu olabiliyor - ikisi
TAMAMEN AYRI yapılandırma dizinleri kullanıyor (`~/.config/heroic` vs
`~/.var/app/com.heroicgameslauncher.hgl/config/heroic`), kendi
`installed.json`/kütüphane önbelleklerine sahip. Canlı doğrulandı: bir
oyun (Fortnite, ABZÛ) SADECE Flatpak tarafında kuruluyken, eski kod
yalnızca native dizine baktığı için hiç görünmüyordu.

Flatpak'ın "stable" ve "beta" KANALLARI (branch) AYNI uygulama kimliğini
(`com.heroicgameslauncher.hgl`) paylaşır - flatpak'ın veri dizini
UYGULAMA KİMLİĞİNE göre ayrılır, branch'e göre DEĞİL (canlı doğrulandı:
bu makinede `flatpak list` "beta" branch'ini gösteriyor ama veri dizini
hep aynı `~/.var/app/com.heroicgameslauncher.hgl/...` yolu) - yani BU
TEK flatpak yolu, hangi branch kurulu olursa olsun kapsıyor; branch'e
özel ayrı bir yol aranmasına gerek yok.

Silme:
- Epic: birlikte gelen `legendary uninstall <app_name> -y` (doğrulandı)
- Amazon: birlikte gelen `nile uninstall <id>` (dosya yapısı Heroic'in
  kendi decompile edilmiş kaynağından doğrulandı, ama bu makinede
  kurulu Amazon oyunu olmadığı için uçtan uca uninstall çalıştırılıp
  denenemedi)
- GOG: gogdl'de uninstall alt komutu YOK (doğrulandı) — kurulum
  klasörü elle silinip yerel install-info kaydı temizlenir

Bu makinede Epic ve GOG üzerinden kurulu gerçek oyunlarla canlı
doğrulandı (bkz. HeroicGogBackend/HeroicEpicBackend.list_packages).
Amazon'da hiç kurulu oyun olmadığı için list_packages/remove'un dosya
yapısı Heroic'in kendi ana süreç kaynağından (main.js) çıkarılıp
doğrulandı - GOG/Epic'teki gibi canlı bir kurulu oyunla test edilemedi."""

import json
import os
import shutil
import sys
import tempfile

from .. import host
from ..backends.base import Backend, Package, RemoveResult, parse_human_size
from ..i18n import _
from ._icons import _extract_exe_icon, cached_icon
from ._safety import is_safe_game_directory
from ._shortcuts import remove_matching_shortcuts
from .lutris import _dir_size

# Flatpak'ın veri dizini UYGULAMA KİMLİĞİNE göredir, branch'e (stable/
# beta) göre DEĞİL - bkz. modül docstring'i. Bu tek yol, hangi branch
# kurulu olursa olsun kapsar.
_FLATPAK_APP_ID = "com.heroicgameslauncher.hgl"

_BIN_CANDIDATES = (
    # Resmi .deb/.rpm/AppImage paketleri Electron uygulamasını
    # /opt/<AppName>/ altına kurar.
    "/opt/Heroic/resources/app.asar.unpacked/build/bin/x64/linux",
    # Arch/CachyOS'un "heroic-games-launcher" paketi (pacman -Ql ile
    # canli dogrulandi) ayni app.asar.unpacked agacini BUNUN yerine
    # /usr/lib/heroic-games-launcher/ altina koyuyor.
    "/usr/lib/heroic-games-launcher/app.asar.unpacked/build/bin/x64/linux",
)


def _config_roots() -> list[tuple[str, str]]:
    """[(etiket, kök_yol), ...] - gerçekten VAR OLAN (os.path.isdir)
    Heroic yapılandırma kökleri. Sıra SABİT (native önce, flatpak
    sonra) - aynı oyun birden fazla kökte AYNI fiziksel kuruluma
    işaret ediyorsa (bkz. _dedupe_multi_root) hangi kökün "birincil"
    sayılacağını, ve etiketsiz/eski-biçim bir id'nin hangi köke ait
    olduğunu ararken hangi sırayla denenecegini bu belirler.

    `XDG_CONFIG_HOME` saygı gösterilir (Heroic'in kendisi Electron'un
    `app.getPath('userData')` mekanizmasıyla aynı değişkeni kullanır) -
    sabit `~/.config` ASLA tek başına doğru olduğu varsayılmaz.

    Hiçbir kök yoksa boş liste döner - bu bir hata DEĞİL, Heroic'in bu
    makinede hiç kurulu olmadığı anlamına gelir; çağıranların hiçbiri
    bunu ayrıca kontrol etmek ZORUNDA değil, zaten boş sonuç üretir."""
    roots: list[tuple[str, str]] = []
    native_base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    native = os.path.join(native_base, "heroic")
    if os.path.isdir(native):
        roots.append(("native", native))

    flatpak = os.path.expanduser(f"~/.var/app/{_FLATPAK_APP_ID}/config/heroic")
    if os.path.isdir(flatpak) and os.path.realpath(flatpak) != os.path.realpath(native):
        roots.append(("flatpak", flatpak))
    return roots


_ROOT_DESCRIPTIONS = {
    "native": lambda: _("Detected through the native Heroic installation."),
    "flatpak": lambda: _("Detected through the Flatpak Heroic installation."),
}


def _bin_path(tool: str) -> str | None:
    for base in _BIN_CANDIDATES:
        path = os.path.join(base, tool)
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    # _BIN_CANDIDATES bilinen birkac native (deb/rpm/AppImage, Arch)
    # Heroic kurulumunu kapsiyor. Flatpak Heroic'in ikilileri kendi
    # sandbox'inin ICINDE yasiyor, host PATH'ine hic cikmiyor - bu
    # yuzden Flatpak-only bir kurulumda legendary/gogdl/nile burada
    # BULUNAMAZ (removal.py/remove() bunu ayrica ele alir, bkz.
    # HeroicEpicBackend.remove()); listeleme (list_packages) buna
    # bagli DEGIL, dogrudan JSON dosyalarini okur. PATH'te ayni adla
    # bir arac varsa (ör. ayrı bir paketten) ona dusuluyor, hicbir
    # seye guvenmemekten daha iyi.
    return shutil.which(tool)


def _load_json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write_json_atomic(path: str, data) -> None:
    """`data`'yı `path`'e ATOMİK biçimde yazar - prefs.py:set()'teki
    aynı desen (aynı dizinde geçici dosya + fsync + os.replace).

    Eskiden GOG'un installed.json'ı doğrudan `open(path,"w")` ile
    üzerine yazılıyordu - işlem (süreç öldürülür/güç kesilir) yazma
    SIRASINDA kesilirse dosya yarım/bozuk kalır, bir SONRAKİ taramada
    TÜM GOG kütüphanesi (yalnızca o anda kaldırılan oyun değil) sessizce
    kaybolur (list_packages() `isinstance(data, dict)` değilse `[]`
    döner). `os.replace` TEK bir sistem çağrısı olduğu için ya hiç
    olmamış ya da TAMAMEN olmuş gibi görünür - yarım dosya durumu
    imkansız hale gelir; herhangi bir adım (yazma/flush/fsync)
    başarısız olursa ESKİ installed.json'a HİÇ dokunulmamış olur."""
    directory = os.path.dirname(path)
    tmp_fd = None
    tmp_path = None
    try:
        tmp_fd, tmp_path = tempfile.mkstemp(prefix="installed.json.", dir=directory)
        try:
            mode = os.stat(path).st_mode & 0o777
            os.chmod(tmp_path, mode)
        except OSError:
            pass  # eski dosya yoksa/okunamazsa mktemp'in varsayılan izni kalır
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            tmp_fd = None  # fdopen artık fd'nin sahibi - çift kapatma olmasın
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    except (OSError, TypeError, ValueError) as exc:
        # Oyun klasörü zaten silinmiş olabilir; kayıt temizliği ikincil
        # bir adım - ama ESKİ installed.json (yukarıdaki os.replace'e
        # hiç ulaşılmadığı için) bozulmadan, aynen kalır.
        print(
            f"PackWarden: {path} güncellenemedi ({exc}) - önceki içerik "
            f"korunuyor.",
            file=sys.stderr,
        )
    finally:
        if tmp_path is not None:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        if tmp_fd is not None:
            try:
                os.close(tmp_fd)
            except OSError:
                pass


def _approx_last_used(install_path: str) -> float | None:
    try:
        return os.path.getmtime(install_path)
    except OSError:
        return None


def _run_uninstall(
    binary: str, argv_tail: list[str], ids: list[str],
    env_overrides: dict[str, str] | None = None,
) -> RemoveResult:
    env_prefix = (
        ["env"] + [f"{k}={v}" for k, v in env_overrides.items()]
        if env_overrides else []
    )
    failed = []
    messages = []
    for game_id in ids:
        try:
            proc = host.run(env_prefix + [binary, *argv_tail, game_id], timeout=300)
        except Exception as exc:
            failed.append(game_id)
            messages.append(f"{game_id}: {exc}")
            continue
        if proc.returncode != 0:
            failed.append(game_id)
            messages.append(f"{game_id}: {(proc.stdout or '') + (proc.stderr or '')}")
        else:
            # Heroic, oyunu eklerken isteğe bağlı .desktop kısayolu
            # oluşturabiliyor (menü + masaüstü) ama legendary/nile
            # uninstall bunu hiç silmiyor (doğrulandı) — kalırsa oyun
            # tamamen kaldırılsa bile ikonu görünmeye devam ediyor.
            remove_matching_shortcuts(game_id)
    if failed:
        return RemoveResult(False, "\n".join(messages), failed_ids=failed)
    return RemoveResult(True, "")


def _library_map_from_roots(
    relative_path: tuple[str, ...], list_key: str | None, root: str | None,
    row_to_entry,
) -> dict[str, dict]:
    """Ortak iskelet: `root` verilmişse SADECE o kökten, verilmemişse
    `_config_roots()`'daki TÜM köklerden birleştirilmiş bir
    {app_name: {...}} eşlemesi üretir. Her üç mağaza kütüphane
    önbelleği de aynı şekle (bir liste İÇİNDE kayıtlar) sahip olduğu
    için bu iskelet paylaşılıyor; `list_key`/`row_to_entry` ile
    mağazaya özel alan adları/iç içe yapılar korunuyor."""
    roots = [root] if root is not None else [r for _tag, r in _config_roots()]
    result: dict[str, dict] = {}
    for r in roots:
        data = _load_json(os.path.join(r, *relative_path))
        rows = data if list_key is None else (
            data.get(list_key) if isinstance(data, dict) else None
        )
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            parsed = row_to_entry(row)
            if parsed:
                app_name, entry = parsed
                result[app_name] = entry
    return result


def _epic_library_map(root: str | None = None) -> dict[str, dict]:
    """app_name -> {"art_square", "developer", "is_dlc"}
    (legendary_library.json'dan).

    Bu dosya Heroic'in kendi Epic kütüphane önbelleği — gerçek geliştirici
    adı (Epic mağazasındaki "developer" alanı) burada zaten yerelde
    duruyor, ağ isteği gerekmiyor. `root` verilmezse TÜM bilinen Heroic
    köklerinden (native + Flatpak) birleştirilir.

    `is_dlc` - `entry["install"]["is_dlc"]`'den (canlı doğrulandı: Epic
    DLC kayıtları, ör. "LEGO® Fortnite İçeriği", burada `True`; sıradan
    oyunlar `False`) - installed.json'un KENDİSİNDE bu bilgi YOK, bu
    yüzden ayrı bir alan/tahmin yerine Heroic'in KENDİ, zaten var olan
    kataloğundan okunuyor. Bilinmiyorsa (kayıt kataloğa hiç yansımamış)
    `None` döner - "DLC değil" ile "bilinmiyor" KARIŞTIRILMAZ (bkz.
    HeroicEpicBackend._measurable_sizes - paylaşılan bir kurulum
    yolunda bu ayrım, hangi kaydın gerçek boyutu gösterebileceğini
    belirlemek için kritik)."""
    def _row(entry):
        if not entry.get("app_name"):
            return None
        install = entry.get("install")
        is_dlc = install.get("is_dlc") if isinstance(install, dict) else None
        return entry["app_name"], {
            "art_square": entry.get("art_square") or "",
            "developer": entry.get("developer") or "",
            "is_dlc": is_dlc if isinstance(is_dlc, bool) else None,
        }
    return _library_map_from_roots(
        ("store_cache", "legendary_library.json"), "library", root, _row,
    )


def _gog_library_map(root: str | None = None) -> dict[str, dict]:
    """app_name -> {"title", "art_square", "art_icon", "developer"}
    (store_cache/gog_library.json'dan - Epic'in legendary_library.json'ı
    ile aynı rolde, kullanıcının GOG'da sahip olduğu TÜM oyunların
    önbelleği, kurulu olsun olmasın).

    `art_icon` - GOG'un KENDİ kataloğunda `art_square` ile AYRI, özel
    bir alan (canlı doğrulandı: "Beneath a Steel Sky (1994)" için
    `art_square` 923x1300 - dikey poster, Epic'teki aynı adlandırma
    tuzağı - ama `art_icon` GERÇEKTEN kare, 720x720). Bu kütüphanedeki
    41 oyunun 40'ında `art_icon` dolu - nadir bir istisna değil, GOG'un
    genel kataloğunun bir parçası. `HeroicGogBackend` artık bunu
    `art_square`'den ÖNCE deniyor (bkz. list_packages)."""
    def _row(entry):
        if not entry.get("app_name"):
            return None
        return entry["app_name"], {
            "title": entry.get("title") or "",
            "art_square": entry.get("art_square") or "",
            "art_icon": entry.get("art_icon") or "",
            "developer": entry.get("developer") or "",
        }
    return _library_map_from_roots(
        ("store_cache", "gog_library.json"), "games", root, _row,
    )


def _nile_library_map(root: str | None = None) -> dict[str, dict]:
    """app_name -> {"title", "art_square", "developer"}
    (nile_config/nile/library.json'dan - Heroic'in kendi decompile
    edilmiş kaynağından doğrulandı: Epic/GOG'un aksine bu dosya
    {"library"/"games": [...]} şeklinde SARILMAMIŞ, düz bir dizi; her
    öğenin alanları da iç içe - product.title, product.id,
    product.productDetail.iconUrl (art_square karşılığı),
    ...details.developer."""
    def _row(entry):
        product = entry.get("product")
        if not isinstance(product, dict) or not product.get("id"):
            return None
        detail = product.get("productDetail") or {}
        details = detail.get("details") or {}
        return product["id"], {
            "title": product.get("title") or "",
            "art_square": detail.get("iconUrl") or "",
            "developer": details.get("developer") or "",
        }
    return _library_map_from_roots(
        ("nile_config", "nile", "library.json"), None, root, _row,
    )


def _coerce_version(value) -> str:
    """`installed.json`'daki `version` alanı str OLMALI, ama bu dosya
    legendary'nin kendi, PackWarden'ın denetlemediği bir kaydı - beklenmeyen
    bir tür (None, sayı, liste...) gelirse ASLA tahmin edilmez/uydurulmaz,
    "" döner (bkz. _launcher_manifests._coerce_version - Lutris Epic'teki
    AYNI ilke, ama orada iki yedek alanlı bir manifest sözlüğü var;
    burada tek bir düz alan olduğu için imza daha basit)."""
    return value if isinstance(value, str) and value else ""


def _dedupe_multi_root(app_name: str, entries: list[tuple[str, str, dict]],
                        path_key: str) -> list[tuple[str, str, dict]]:
    """`entries`: AYNI `app_name`'in birden fazla Heroic kökünde bulunan
    kayıtları, [(root_tag, root, info), ...] biçiminde (_config_roots()
    sırasıyla). Kurallar:

    - Tek kayıt varsa değişiklik yok.
    - Hepsi AYNI `info[path_key]` (gerçek kurulum yolu) değerine
      işaret ediyorsa, bu AYNI FİZİKSEL kurulumun birden fazla
      yapılandırma kaynağından (ör. hem native hem Flatpak Heroic'in
      KENDİ önbellekleri senkron değilse) görünmesidir - TEK kayıt
      (ilk/öncelikli kök) tutulur, bir tanılama mesajı yazılır.
    - Kurulum yolları FARKLIYSA, bunlar GERÇEKTEN ayrı kurulumlardır
      (ör. aynı oyun hem native hem Flatpak Heroic üzerinden, farklı
      klasörlere kurulmuş) - KÖRLEMESİNE birleştirilmez, HEPSİ korunur;
      çağıran bunları `id`'de kök etiketiyle ayırt eder (bkz.
      _tag_package_ids)."""
    if len(entries) <= 1:
        return entries
    paths = {(info.get(path_key) or "") for _tag, _root, info in entries}
    if len(paths) == 1:
        print(
            f"PackWarden: {app_name!r} birden fazla Heroic yapılandırma "
            f"kökünde AYNI kurulum yoluyla bulundu - yinelenen kayıt tek "
            f"satıra indirildi.",
            file=sys.stderr,
        )
        return entries[:1]
    return entries


def _tag_package_ids(
    app_name: str, entries: list[tuple[str, str, dict]],
) -> list[tuple[str, str, str, dict]]:
    """[(pkg_id, root_tag, root, info), ...] - `entries` tek kayıtsa
    `pkg_id` sade `app_name` (ESKİ biçimle AYNI - tek-kök kullanıcılar
    için `id` hiç değişmez, ör. "ignored_unused_programs" gibi id bazlı
    kayıtlar bozulmaz). Birden fazla GERÇEKTEN ayrı kurulum varsa (bkz.
    _dedupe_multi_root) her biri `"{root_tag}:{app_name}"` ile ayrı bir
    kimlik alır - çakışma/karışma imkansız hale gelir (Lutris Epic'teki
    `f"{lutris_row_id}:{app_name}"` ile AYNI ilke)."""
    if len(entries) == 1:
        root_tag, root, info = entries[0]
        return [(app_name, root_tag, root, info)]
    return [
        (f"{root_tag}:{app_name}", root_tag, root, info)
        for root_tag, root, info in entries
    ]


def _split_package_id(pkg_id: str, roots: list[tuple[str, str]]) -> tuple[str, str | None]:
    """(app_name, root_tag) - `pkg_id` "etiket:ad" biçimindeyse VE
    etiket GERÇEKTEN bilinen bir kök etiketiyse ayrıştırılır; aksi
    halde (eski/tek-kök biçimi - ya da app_name'in kendisi bir ":"
    içeriyorsa) (pkg_id, None) döner - çağıran bu durumda tüm kökleri
    sırayla deneyerek hangisine ait olduğunu bulmalıdır."""
    known_tags = {tag for tag, _ in roots}
    if ":" in pkg_id:
        prefix, _, rest = pkg_id.partition(":")
        if prefix in known_tags:
            return rest, prefix
    return pkg_id, None


def _find_root_with_app_name(
    roots: list[tuple[str, str]], app_name: str, names_in_root,
) -> str | None:
    """Etiketsiz (eski biçim) bir id için: `app_name`'i GERÇEKTEN
    içeren İLK kökü döner (bkz. _config_roots() sıralaması - native
    önce denenir). `names_in_root(root)` o kökteki kurulu app_name
    kümesini döner; herhangi bir okuma hatası o kökü sessizce eler
    (diğer kökleri aramayı engellemez)."""
    for _tag, root in roots:
        try:
            if app_name in names_in_root(root):
                return root
        except Exception:
            continue
    return None


class HeroicEpicBackend(Backend):
    id = "heroic-epic"
    display_name = "Heroic (Epic)"
    needs_root = False

    def is_available(self) -> bool:
        # Flatpak Heroic'in legendary ikilisi sandbox İÇİNDE yaşar, host
        # PATH'inde hiç görünmez - bu yüzden "available" artık yalnızca
        # ikiliye değil, GERÇEKTEN var olan bir Heroic yapılandırma
        # köküne de bağlı (listeleme ikiliye hiç ihtiyaç duymuyor,
        # doğrudan JSON okuyor - bkz. list_packages).
        return _bin_path("legendary") is not None or bool(_config_roots())

    def _epic_app_names(self, root: str) -> set[str]:
        data = _load_json(os.path.join(root, "legendaryConfig", "legendary", "installed.json"))
        return set(data) if isinstance(data, dict) else set()

    def list_packages(self) -> list[Package]:
        roots = _config_roots()
        grouped: dict[str, list[tuple[str, str, dict]]] = {}
        for root_tag, root in roots:
            data = _load_json(
                os.path.join(root, "legendaryConfig", "legendary", "installed.json")
            )
            if not isinstance(data, dict):
                continue
            for app_name, info in data.items():
                if not isinstance(info, dict):
                    continue
                grouped.setdefault(app_name, []).append((root_tag, root, info))

        resolved: list[tuple[str, str, str, str, dict]] = []  # (pkg_id, root_tag, root, app_name, info)
        for app_name, entries in grouped.items():
            entries = _dedupe_multi_root(app_name, entries, "install_path")
            for pkg_id, root_tag, root, info in _tag_package_ids(app_name, entries):
                resolved.append((pkg_id, root_tag, root, app_name, info))

        measurable = self._measurable_sizes(resolved)

        packages = []
        for pkg_id, root_tag, root, app_name, info in resolved:
            title = info.get("title") or app_name
            install_path = info.get("install_path") or ""
            try:
                reported_size = int(info.get("install_size") or 0) or None
            except (TypeError, ValueError):
                reported_size = None
            size = 0
            if install_path and pkg_id in measurable:
                try:
                    size = _dir_size(install_path)
                except Exception:
                    size = 0
            meta = _epic_library_map(root).get(app_name, {})

            # İkon: ÖNCE EXE'nin kendi gömülü PE ikon kaynağı
            # (Lutris Epic'teki Faz 6H mekanizmasıyla AYNI,
            # games/_icons.py'den paylaşılan fonksiyon) -
            # installed.json'ın `executable` alanı (launcher'ın
            # bildirdiği GERÇEK ana çalıştırılabilir, "ilk .exe"
            # ASLA tahmin edilmez), başarısız olursa katalog
            # görseline (art_square) düşülür.
            executable = info.get("executable")
            executable = (
                executable if isinstance(executable, str) and executable else None
            )
            icon_path = ""
            if install_path:
                try:
                    icon_path = _extract_exe_icon(install_path, executable)
                except Exception:
                    icon_path = ""  # herhangi bir hata genele dusun, cokmesin
            if not icon_path:
                icon_path = cached_icon(meta.get("art_square", "")) or ""

            describe = _ROOT_DESCRIPTIONS.get(root_tag) if pkg_id != app_name else None
            packages.append(Package(
                id=pkg_id,
                name=title,
                version=_coerce_version(info.get("version")),
                size=size,
                description=describe() if describe else "",
                source=self.id,
                publisher=meta.get("developer") or "Epic Games (Heroic)",
                last_used=_approx_last_used(install_path) if install_path else None,
                icon_path=icon_path,
                install_path=install_path,
                reported_size=reported_size,
                # Heroic gerçek kurulum tarihini ayrı tutmuyor; kurulum
                # klasörünün değişim zamanı en yakın karşılığı (last_used
                # ile aynı kaynağı paylaşıyor, ikisi de yaklaşık).
                install_date=_approx_last_used(install_path) if install_path else None,
            ))
        return packages

    @staticmethod
    def _measurable_sizes(
        resolved: list[tuple[str, str, str, str, dict]],
    ) -> set[str]:
        """Hangi `pkg_id`lerin GERÇEK disk boyutunu ölçmesi (bkz.
        `_dir_size`) GÜVENLİ - hangisinin DEĞİL.

        Fortnite'ın kendisi ve DLC'leri (ör. "LEGO® Fortnite İçeriği")
        AYNI `install_path`'i paylaşıyor - canlı doğrulandı (hepsi
        `/mnt/D/Fortnite`). Üçünü de bağımsız ölçmek, AYNI 44 GB'lık
        klasörü üç farklı satırda tekrar göstermek olurdu - bu hem
        yanıltıcı (sanki üç ayrı büyük şey varmış gibi) hem de "Aynı
        dosyalar iki kayıt tarafından paylaşılıyorsa boyutlar yanlış
        biçimde toplanmasın" ilkesini ihlal eder.

        Kural: bir `install_path`'i SADECE TEK bir kayıt kullanıyorsa
        sorun yok, ölçülür. BİRDEN FAZLA kayıt paylaşıyorsa, Heroic'in
        KENDİ katalog verisindeki (`_epic_library_map`'teki `is_dlc`)
        TAM OLARAK BİR "DLC değil" (is_dlc != True) kayıt varsa SADECE
        O ölçülür (gerçek oyunun kendisi) - diğerleri (DLC'ler) için
        boyut uydurulmaz, 0 kalır. Bu ayrım (zaten DLC'yi "is_dlc"
        olarak doğru işaretleyen Heroic'in KENDİ verisinden geliyor,
        hiçbir tahmin YOK) belirsizse (hiçbiri/birden fazlası "DLC
        değil" görünüyorsa, ya da katalog hiç yoksa) GÜVENLİ TARAF
        seçilir: o yolu paylaşan HİÇBİR kayıt ölçülmez - yanlış
        atfedilmiş bir boyut göstermektense hiç göstermemek."""
        by_path: dict[str, list[tuple[str, bool | None]]] = {}
        for pkg_id, _root_tag, root, app_name, info in resolved:
            install_path = info.get("install_path") or ""
            if not install_path:
                continue
            is_dlc = _epic_library_map(root).get(app_name, {}).get("is_dlc")
            by_path.setdefault(install_path, []).append((pkg_id, is_dlc))

        measurable: set[str] = set()
        for _path, owners in by_path.items():
            if len(owners) == 1:
                measurable.add(owners[0][0])
                continue
            non_dlc = [pkg_id for pkg_id, is_dlc in owners if is_dlc is not True]
            if len(non_dlc) == 1:
                measurable.add(non_dlc[0])
            # aksi halde (0 ya da >1 "DLC degil" adayi) - bu yolu
            # paylasan HICBIRI measurable'a eklenmez, hepsi 0 kalir.
        return measurable

    def remove_argv(self, ids: list[str]) -> list[str]:
        return ["true"]  # remove() birlikte gelen legendary ikilisini çağırır

    def remove(self, ids: list[str]) -> RemoveResult:
        binary = _bin_path("legendary")
        if not binary:
            return RemoveResult(False, "legendary not found", failed_ids=ids)
        roots = _config_roots()

        # legendary, LEGENDARY_CONFIG_PATH verilmezse KENDİ varsayılan
        # config klasörünü (~/.config/legendary) kullanır - Heroic'in
        # kendi kopyası (installed.json dahil) legendaryConfig/legendary
        # altında, apayrı bir yer. id'ler artık BİRDEN FAZLA köke ait
        # olabileceği için (bkz. _tag_package_ids), her id KENDİ kökünün
        # LEGENDARY_CONFIG_PATH'iyle, köke göre GRUPLANARAK çağrılır.
        groups: dict[str, list[tuple[str, str]]] = {}
        unresolved: list[str] = []
        for pkg_id in ids:
            app_name, root_tag = _split_package_id(pkg_id, roots)
            root = (
                dict(roots).get(root_tag) if root_tag is not None
                else _find_root_with_app_name(roots, app_name, self._epic_app_names)
            )
            if root is None:
                unresolved.append(pkg_id)
                continue
            groups.setdefault(root, []).append((pkg_id, app_name))

        failed = []
        messages = []
        for root, pairs in groups.items():
            env = {"LEGENDARY_CONFIG_PATH": os.path.join(root, "legendaryConfig", "legendary")}
            app_names = [app_name for _pkg_id, app_name in pairs]
            result = _run_uninstall(binary, ["uninstall", "-y"], app_names, env_overrides=env)
            failed_app_names = set(result.failed_ids)
            for pkg_id, app_name in pairs:
                if app_name in failed_app_names:
                    failed.append(pkg_id)
            if not result.ok and result.output:
                messages.append(result.output)

        for pkg_id in unresolved:
            failed.append(pkg_id)
            messages.append(f"{pkg_id}: Heroic yapılandırma kökü bulunamadı")

        if failed:
            return RemoveResult(False, "\n".join(messages), failed_ids=failed)
        return RemoveResult(True, "")


class HeroicAmazonBackend(Backend):
    id = "heroic-amazon"
    display_name = "Heroic (Amazon)"
    needs_root = False

    def is_available(self) -> bool:
        return _bin_path("nile") is not None or bool(_config_roots())

    def _amazon_app_names(self, root: str) -> set[str]:
        data = _load_json(os.path.join(root, "nile_config", "nile", "installed.json"))
        if not isinstance(data, list):
            return set()
        return {e.get("id") for e in data if isinstance(e, dict) and e.get("id")}

    def list_packages(self) -> list[Package]:
        # DİKKAT (GOG'daki aynı hata sınıfı, Heroic'in kendi decompile
        # edilmiş kaynağından doğrulandı): store_cache/nile_install_info.json
        # "kurulu oyunlar" listesi DEĞİL, Heroic'in kendi ayrı iç
        # önbelleği. Gerçek kurulu-oyun listesi nile_config/nile/
        # installed.json - GOG'dan farklı olarak bu dosya {"installed":
        # [...]} şeklinde SARILMAMIŞ, DÜZ bir dizi; alan adları da farklı
        # ("id" değil "appName", "path" değil "install_path" vb. yok -
        # "id"/"path"/"size"/"version"). Başlık/ikon/geliştirici için
        # ayrıca _nile_library_map()'e bakılıyor.
        roots = _config_roots()
        grouped: dict[str, list[tuple[str, str, dict]]] = {}
        for root_tag, root in roots:
            data = _load_json(os.path.join(root, "nile_config", "nile", "installed.json"))
            if not isinstance(data, list):
                continue
            for entry in data:
                if not isinstance(entry, dict):
                    continue
                app_name = entry.get("id")
                if not app_name:
                    continue
                grouped.setdefault(app_name, []).append((root_tag, root, entry))

        packages = []
        for app_name, entries in grouped.items():
            entries = _dedupe_multi_root(app_name, entries, "path")
            for pkg_id, root_tag, root, entry in _tag_package_ids(app_name, entries):
                install_path = entry.get("path") or ""
                try:
                    size = int(entry.get("size") or 0)
                except (TypeError, ValueError):
                    size = 0
                meta = _nile_library_map(root).get(app_name, {})
                icon_path = cached_icon(meta.get("art_square", "")) or ""
                describe = _ROOT_DESCRIPTIONS.get(root_tag) if pkg_id != app_name else None
                packages.append(Package(
                    id=pkg_id,
                    name=meta.get("title") or app_name,
                    version=entry.get("version") or "",
                    size=size,
                    description=describe() if describe else "",
                    source=self.id,
                    publisher=meta.get("developer") or "Amazon Games (Heroic)",
                    last_used=_approx_last_used(install_path) if install_path else None,
                    icon_path=icon_path,
                    install_path=install_path,
                    install_date=_approx_last_used(install_path) if install_path else None,
                ))
        return packages

    def remove_argv(self, ids: list[str]) -> list[str]:
        return ["true"]  # remove() birlikte gelen nile ikilisini çağırır

    def remove(self, ids: list[str]) -> RemoveResult:
        binary = _bin_path("nile")
        if not binary:
            return RemoveResult(False, "nile not found", failed_ids=ids)
        roots = _config_roots()

        # legendary'deki AYNI sorunun nile'da da olması bekleniyor -
        # Heroic'in kendi decompile edilmiş kaynağından DOĞRULANDI:
        # options.env.NILE_CONFIG_PATH = path.dirname(nileConfigPath),
        # nileConfigPath = appFolder/nile_config/nile. Yani legendary'nin
        # tersine (LEGENDARY_CONFIG_PATH tam "legendary" klasörünü
        # gösteriyor), nile kendi "nile" alt klasörünü İÇERDE kendisi
        # ekliyor - buraya "nile_config/nile" verilseydi çift katmanlı
        # "nile_config/nile/nile/..." aranırdı (önceki hatalı hâl).
        groups: dict[str, list[tuple[str, str]]] = {}
        unresolved: list[str] = []
        for pkg_id in ids:
            app_name, root_tag = _split_package_id(pkg_id, roots)
            root = (
                dict(roots).get(root_tag) if root_tag is not None
                else _find_root_with_app_name(roots, app_name, self._amazon_app_names)
            )
            if root is None:
                unresolved.append(pkg_id)
                continue
            groups.setdefault(root, []).append((pkg_id, app_name))

        failed = []
        messages = []
        for root, pairs in groups.items():
            env = {"NILE_CONFIG_PATH": os.path.join(root, "nile_config")}
            app_names = [app_name for _pkg_id, app_name in pairs]
            result = _run_uninstall(binary, ["uninstall"], app_names, env_overrides=env)
            failed_app_names = set(result.failed_ids)
            for pkg_id, app_name in pairs:
                if app_name in failed_app_names:
                    failed.append(pkg_id)
            if not result.ok and result.output:
                messages.append(result.output)

        for pkg_id in unresolved:
            failed.append(pkg_id)
            messages.append(f"{pkg_id}: Heroic yapılandırma kökü bulunamadı")

        if failed:
            return RemoveResult(False, "\n".join(messages), failed_ids=failed)
        return RemoveResult(True, "")


class HeroicGogBackend(Backend):
    id = "heroic-gog"
    display_name = "Heroic (GOG)"
    needs_root = False

    def is_available(self) -> bool:
        return _bin_path("gogdl") is not None or bool(_config_roots())

    def _gog_app_names(self, root: str) -> set[str]:
        data = _load_json(os.path.join(root, "gog_store", "installed.json"))
        installed = data.get("installed") if isinstance(data, dict) else None
        if not isinstance(installed, list):
            return set()
        return {e.get("appName") for e in installed if isinstance(e, dict) and e.get("appName")}

    def list_packages(self) -> list[Package]:
        # DİKKAT: store_cache/gog_install_info.json "kurulu oyunlar"
        # listesi DEĞİL - GOG'un indirme manifest önbelleği (canlı
        # doğrulandı: gerçek bir GOG oyunu kurulunca burada iç içe
        # {"game": {...}} yapısı VE "__timestamp" adında bir bakım
        # anahtarı görüldü - önceki kod ikisini de "kurulu oyun"
        # sanıp __timestamp'i de listede bir paket gibi gösteriyordu).
        # Gerçek kurulu-oyun listesi gog_store/installed.json'daki
        # "installed" dizisi - başlık/ikon/geliştirici için ayrıca
        # _gog_library_map()'e bakılıyor.
        roots = _config_roots()
        grouped: dict[str, list[tuple[str, str, dict]]] = {}
        for root_tag, root in roots:
            data = _load_json(os.path.join(root, "gog_store", "installed.json"))
            if not isinstance(data, dict):
                continue
            installed = data.get("installed")
            if not isinstance(installed, list):
                continue
            for entry in installed:
                if not isinstance(entry, dict):
                    continue
                app_name = entry.get("appName")
                if not app_name:
                    continue
                grouped.setdefault(app_name, []).append((root_tag, root, entry))

        packages = []
        for app_name, entries in grouped.items():
            entries = _dedupe_multi_root(app_name, entries, "install_path")
            for pkg_id, root_tag, root, entry in _tag_package_ids(app_name, entries):
                install_path = entry.get("install_path") or ""
                meta = _gog_library_map(root).get(app_name, {})

                # İkon: Epic Heroic'teki AYNI öncelik sırası (paylaşılan
                # games/_icons.py fonksiyonu, tekrar yazılmadı) - ÖNCE
                # EXE'nin kendi gömülü PE ikon kaynağı (installed.json'ın
                # `executable` alanı doluysa - GOG'un çoğu kaydında bu
                # alan boş olabiliyor, bu durumda katman sessizce
                # atlanır), başarısız/yoksa katalog görseline düşülür -
                # ama "art_square" DEĞİL, önce `art_icon` (bkz.
                # _gog_library_map docstring'i: GOG'un KENDİ kataloğunda
                # GERÇEKTEN kare olan ayrı bir alan, "art_square" adına
                # rağmen o gerçekte dikey poster) denenir.
                executable = entry.get("executable")
                executable = (
                    executable if isinstance(executable, str) and executable else None
                )
                icon_path = ""
                if install_path and executable:
                    try:
                        icon_path = _extract_exe_icon(install_path, executable)
                    except Exception:
                        icon_path = ""
                if not icon_path:
                    icon_path = (
                        cached_icon(meta.get("art_icon") or meta.get("art_square") or "")
                        or ""
                    )
                describe = _ROOT_DESCRIPTIONS.get(root_tag) if pkg_id != app_name else None
                packages.append(Package(
                    id=pkg_id,
                    name=meta.get("title") or app_name,
                    version=entry.get("version") or "",
                    # install_size burada "2.31 GiB" gibi biçimlendirilmiş
                    # bir dize - Epic/Amazon'daki ham bayt sayısından farklı.
                    size=parse_human_size(entry.get("install_size") or ""),
                    description=describe() if describe else "",
                    source=self.id,
                    publisher=meta.get("developer") or "GOG (Heroic)",
                    last_used=_approx_last_used(install_path) if install_path else None,
                    icon_path=icon_path,
                    install_path=install_path,
                    install_date=_approx_last_used(install_path) if install_path else None,
                ))
        return packages

    def remove_argv(self, ids: list[str]) -> list[str]:
        return ["true"]  # remove() gogdl'de uninstall olmadığı için elle siler

    def remove(self, ids: list[str]) -> RemoveResult:
        # gogdl'de uninstall alt komutu yok (doğrulandı) — kurulum
        # klasörünü elle sil, gog_store/installed.json'daki "installed"
        # dizisinden kaydı çıkar. id'ler BİRDEN FAZLA köke ait olabilir
        # (bkz. _tag_package_ids) - her biri (pkg_id, app_name) ÇİFTİ
        # olarak, KENDİ kökünün installed.json'ından ayrı ayrı temizlenir
        # - app_name'in kendisi id ile her zaman aynı olmayabileceği
        # için (çok-kök durumunda) başarısızlıklar orijinal pkg_id ile
        # bildirilir, asla çıplak app_name ile değil.
        roots = _config_roots()
        by_root: dict[str, list[tuple[str, str]]] = {}
        unresolved: list[str] = []
        for pkg_id in ids:
            app_name, root_tag = _split_package_id(pkg_id, roots)
            root = (
                dict(roots).get(root_tag) if root_tag is not None
                else _find_root_with_app_name(roots, app_name, self._gog_app_names)
            )
            if root is None:
                unresolved.append(pkg_id)
                continue
            by_root.setdefault(root, []).append((pkg_id, app_name))

        failed = []
        messages = []
        for root, pairs in by_root.items():
            # pairs: [(pkg_id, app_name), ...] - app_name -> pkg_id eslemesi
            # icin ters cevriliyor (dict(pairs) OLSAYDI yanlis yonde,
            # {pkg_id: app_name} uretirdi).
            app_name_to_pkg_id = {app_name: pkg_id for pkg_id, app_name in pairs}
            app_names = set(app_name_to_pkg_id)
            info_path = os.path.join(root, "gog_store", "installed.json")
            data = _load_json(info_path)
            if not isinstance(data, dict) or not isinstance(data.get("installed"), list):
                for pkg_id in app_name_to_pkg_id.values():
                    failed.append(pkg_id)
                    messages.append(f"{pkg_id}: {info_path}'de GOG kaydı bulunamadı")
                continue

            found = set()
            remaining = []
            for entry in data["installed"]:
                app_name = entry.get("appName") if isinstance(entry, dict) else None
                if app_name not in app_names:
                    remaining.append(entry)
                    continue
                found.add(app_name)
                pkg_id = app_name_to_pkg_id[app_name]
                install_path = entry.get("install_path")
                try:
                    # install_path, Heroic'in yerel JSON kaydından geliyor —
                    # sıradan, korumasız bir dosya, herhangi bir yerel süreç
                    # tarafından değiştirilebilir. Kurcalanmışsa (ör. göreli,
                    # boş, ev dizinine ya da bir diskin tam köküne
                    # ayarlanmışsa) rmtree çağırmadan önce reddet - bkz.
                    # _safety.py:is_safe_game_directory.
                    if install_path and os.path.isdir(install_path):
                        if is_safe_game_directory(install_path):
                            shutil.rmtree(install_path)
                        else:
                            print(
                                f"PackWarden: GOG oyunu {app_name!r} için "
                                f"kurulum dizini ({install_path!r}) güvenlik "
                                f"nedeniyle silinmedi - kayıt yalnızca "
                                f"yerel listeden çıkarılıyor.",
                                file=sys.stderr,
                            )
                    remove_matching_shortcuts(app_name)
                except OSError as exc:
                    failed.append(pkg_id)
                    messages.append(f"{pkg_id}: {exc}")
                    remaining.append(entry)  # silinemedi, kayıtta tut

            for missing in app_names - found:
                pkg_id = app_name_to_pkg_id[missing]
                failed.append(pkg_id)
                messages.append(f"{pkg_id}: gog_store/installed.json'da bulunamadı")

            data["installed"] = remaining
            _write_json_atomic(info_path, data)

        for pkg_id in unresolved:
            failed.append(pkg_id)
            messages.append(f"{pkg_id}: Heroic yapılandırma kökü bulunamadı")

        if failed:
            return RemoveResult(False, "\n".join(messages), failed_ids=failed)
        return RemoveResult(True, "")


# ---- Oyun başlatma: doğru Heroic kurulumunu DOĞRUDAN hedefleme ----
#
# Kök neden (gerçek bir kullanıcı raporuyla doğrulandı): Heroic'in
# oluşturduğu her oyun kısayolu (.desktop) "heroic://launch?appName=
# <id>&runner=<runner>" biçiminde bir derin bağlantı kullanıyor,
# `xdg-open` üzerinden sistemin x-scheme-handler/heroic KAYDINA
# yönlendiriliyor. Bu makinede CANLI doğrulandı: hem native (pacman)
# hem Flatpak Heroic AYNI "com.heroicgameslauncher.hgl.desktop" kimliğini
# `x-scheme-handler/heroic` olarak kaydediyor - `$XDG_DATA_DIRS` sırası
# (Flatpak'ın dışa aktarma dizini `/usr/share`'den ÖNCE geliyor) bu
# yüzden `heroic://` her zaman FLATPAK sürümüne gidiyor - GERÇEKTE oyun
# native tarafta kurulu olsa bile. Native tarafta kurulu bir oyun
# (ör. GTA V) böylece YANLIŞ (Flatpak) Heroic kopyasında açılıyor -
# o kopya oyunu KENDİ installed.json'ında bulamadığı için "kurulu değil"
# diyor; ayrıca İKİ FARKLI Heroic süreci (biri zaten açık, diğeri
# yanlışlıkla tetiklenen) arasında pencere/örnek etkinleştirme
# çakışması muhtemelen "pencere sahiplenilemedi" hatasına yol açıyor.
#
# Bu, `appicons.py:build_maps()`'in KENDİ dokümantasyonunda zaten
# tanımlanan AYNI hastalık sınıfı (native pacman Heroic yerine Flatpak
# Beta'nın açılması) - orada Heroic UYGULAMASININ KENDİSİ için pacman
# doğrulamasıyla çözülmüştü; burada AYNI kökten kaynaklanan, ama
# Heroic İÇİNDEKİ TEK TEK OYUNLARI etkileyen bir varyantı çözülüyor.
#
# Çözüm: sistemin ambigü `heroic://` çözümlemesine HİÇ güvenmeden,
# PackWarden'ın ZATEN bildiği (_config_roots/_split_package_id) kökten
# hangi Heroic kopyasının bu oyunu GERÇEKTEN kurulu gösterdiği doğrudan
# belirlenip, O KOPYA doğrudan çalıştırılıyor - aynı derin bağlantı
# argüman olarak VERİLEREK (native .desktop dosyasının zaten yaptığı
# "Exec=heroic %U" ile BİREBİR aynı çağrı biçimi, sadece x-scheme-
# handler dolaylamasından geçmeden).

def _resolve_launch_root_tag(
    pkg_id: str, roots: list[tuple[str, str]], names_in_root,
) -> tuple[str, str | None]:
    """(app_name, root_tag) - pkg_id etiketliyse doğrudan, değilse
    `_find_root_with_app_name` ile ARANARAK bulunur (bkz. o fonksiyonun
    docstring'i - remove()'daki AYNI çözümleme, tekrar yazılmadı)."""
    app_name, root_tag = _split_package_id(pkg_id, roots)
    if root_tag is not None:
        return app_name, root_tag
    root = _find_root_with_app_name(roots, app_name, names_in_root)
    if root is None:
        return app_name, None
    tag = next((t for t, r in roots if r == root), None)
    return app_name, tag


def _heroic_deep_link_argv(root_tag: str, app_name: str, runner: str) -> list[str]:
    """`root_tag`'e GÖRE doğru Heroic kopyasını, oyunun KENDİ derin
    bağlantısıyla doğrudan çalıştırır - "native" için `heroic` ikilisi
    (host PATH'inde, native .desktop dosyasının "Exec=heroic %U" ile
    AYNI çağrı biçimi), "flatpak" için `flatpak run <app-id> <url>`
    (aynı mantık, sandbox içinde)."""
    url = f"heroic://launch?appName={app_name}&runner={runner}"
    if root_tag == "flatpak":
        return ["flatpak", "run", _FLATPAK_APP_ID, url]
    return ["heroic", url]


def epic_launch_argv(pkg_id: str) -> list[str] | None:
    """Bir `heroic-epic` paketi için başlatma komutu, ya da bu oyunun
    ait olduğu kök belirlenemiyorsa None (çağıran - window.py - bunu
    "başlatılamıyor" olarak ele alır, hiçbir şeyi TAHMİN ETMEZ)."""
    roots = _config_roots()
    backend = HeroicEpicBackend()
    app_name, root_tag = _resolve_launch_root_tag(pkg_id, roots, backend._epic_app_names)
    if root_tag is None:
        return None
    return _heroic_deep_link_argv(root_tag, app_name, "legendary")


def gog_launch_argv(pkg_id: str) -> list[str] | None:
    """Bir `heroic-gog` paketi için başlatma komutu - "runner=gog"
    canlı doğrulandı (gerçek bir Heroic-oluşturdu kısayoldan, bkz.
    Faz araştırması: "Beneath a Steel Sky (1994)" kısayolu)."""
    roots = _config_roots()
    backend = HeroicGogBackend()
    app_name, root_tag = _resolve_launch_root_tag(pkg_id, roots, backend._gog_app_names)
    if root_tag is None:
        return None
    return _heroic_deep_link_argv(root_tag, app_name, "gog")


def amazon_launch_argv(pkg_id: str) -> list[str] | None:
    """Bir `heroic-amazon` paketi için başlatma komutu.

    DİKKAT: "runner=nile" bu makinede CANLI bir kısayolla doğrulanamadı
    (hiç kurulu Amazon oyunu yok) - ama Heroic'in TÜM Amazon-ilişkili iç
    adlandırması (NILE_CONFIG_PATH, nile_config, "nile uninstall", bkz.
    HeroicAmazonBackend.remove()) tutarlı biçimde "nile" kullanıyor; bu
    aynı ismin runner kimliği olarak da kullanıldığı ÇOK KUVVETLİ bir
    çıkarım, ama GOG'un "gogdl" aracının runner'ı "gog" olması (araç
    adıyla BİREBİR aynı değil) gibi bir istisna da var - bu yüzden bu
    tek değer, GOG/Epic'in aksine, canlı doğrulanmadığı açıkça
    belirtilerek kullanılıyor."""
    roots = _config_roots()
    backend = HeroicAmazonBackend()
    app_name, root_tag = _resolve_launch_root_tag(pkg_id, roots, backend._amazon_app_names)
    if root_tag is None:
        return None
    return _heroic_deep_link_argv(root_tag, app_name, "nile")
