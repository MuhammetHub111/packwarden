"""Lutris kütüphanesindeki oyunlar (yalnızca Unused Apps taraması için).

Lutris CLI'sinde oyun silme komutu yok (yalnızca -u/--uninstall-runner
var, o da Wine sürümü siler) — bu yüzden silme, oyun klasörünü silip
pga.db'de installed=0 işaretlemek şeklinde yapılır. Bu, Lutris'in
kütüphanede "kurulu değil" göstermesiyle aynı sonucu verir ama
bazı oyunların kendi özel kaldırma betiklerini atlar.

Şema ve ikon/yayıncı bilgisi Lutris'in kendi Python paketinden
(/usr/lib/python3.*/site-packages/lutris/) doğrudan okunarak
doğrulandı - Heroic'in decompile edilmiş Electron paketinin aksine bu
paket zaten düz Python, kaynağı doğrudan okunabiliyor:
- database/schema.py: "games" tablosunun tam sütun listesi (slug,
  service, runner, platform dahil - önceki kod sadece 4 sütun
  okuyordu).
- util/resources.py + settings.py: bir oyunun küçük ikonu her zaman
  ~/.local/share/icons/hicolor/128x128/apps/lutris_<slug>.png (XDG
  hicolor temasına kaydedilmiş gerçek bir PNG).
- services/*.py: "service" sütunundaki ham kimlik (gog/egs/ea_app/
  ubisoft/steam/amazon/battlenet/humblebundle/itchio) her servisin
  kendi dosyasındaki "id"/"name" sabitleriyle eşleştirildi.

Bu makinede Lutris kurulu ama hiç kullanılmamış (pga.db yok) - şema
kaynaktan doğrulandı ama gerçek bir oyunla canlı test edilemedi.
"""

import os
import shutil
import sqlite3
import sys

from ..backends.base import Backend, Package, RemoveResult
from . import _launcher_manifests, _wineprefix
from ._safety import is_safe_game_directory

PGA_DB_PATH = "~/.local/share/lutris/pga.db"

# Lutris'in kendi services/ klasöründeki HER dosyanın "id"/"name"
# sabitleri, tek tek kontrol edildi (grep ile, tahmin değil) - "service"
# sütunu bunlardan birini (ya da manuel eklenen/yerel oyunlarda boş)
# tutar. "zoom" dosya adı olsa da gerçek id "zoomplatform".
_SERVICE_NAMES = {
    "gog": "GOG",
    "egs": "Epic Games Store",
    "ea_app": "EA App",
    "ubisoft": "Ubisoft Connect",
    "steam": "Steam",
    "amazon": "Amazon",
    "battlenet": "Battle.net",
    "humblebundle": "Humble Bundle",
    "itchio": "itch.io",
    "dolphin": "Dolphin",
    "flathub": "Flathub",
    "mame": "MAME",
    "scummvm": "ScummVM",
    "steamfamily": "Steam Family",
    "steamwindows": "Steam for Windows",
    "xdg": "Local",
    "zoomplatform": "ZOOM Platform",
    "lutris": "Lutris",
}

# ~/.local/share/icons/hicolor/128x128/apps - Lutris'in kendi
# util/resources.py:get_icon_path()'i de burayı kullanıyor.
_ICON_DIR = os.path.expanduser(
    "~/.local/share/icons/hicolor/128x128/apps"
)


def _lutris_icon_path(slug: str) -> str:
    if not slug:
        return ""
    path = os.path.join(_ICON_DIR, f"lutris_{slug}.png")
    return path if os.path.isfile(path) else ""


def _db_path() -> str | None:
    path = os.path.expanduser(PGA_DB_PATH)
    return path if os.path.isfile(path) else None


def _dir_size(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path, onerror=lambda _e: None):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return total


def _epic_extra_locations(directory: str) -> list[dict]:
    """directory bir Wine öneği ise, içinde çalışan Epic Games
    Launcher'ın KENDİ manifestlerinden (bkz. _launcher_manifests.py)
    tespit edilen oyunları, Package.extra_locations biçiminde döner -
    directory'nin kendi `size`'ını HİÇ etkilemez, sadece ek bilgi.

    AYNI Wine öneği altında (ör. tek bir "Epic Games Store" Lutris
    kaydı) birden fazla Epic oyunu bulunması NORMALDİR - hepsi ayrı
    birer girdi olarak döner. Bozuk bir manifest/erişilemeyen bir
    önek/tanınmayan bir sürücü harfi - hiçbiri bu taramayı çökertmez,
    `resolve_epic_games()` bunların tümünü kendi içinde ele alır; ek
    bir savunma katmanı olarak burada da tüm hatalar yutulur."""
    if not _wineprefix.is_wine_prefix(directory):
        return []
    try:
        epic_games = _launcher_manifests.resolve_epic_games(directory)
    except Exception as exc:
        print(
            f"PackWarden: {directory!r} içindeki Epic manifestleri "
            f"okunamadı ({exc}) - ek konum bilgisi atlanıyor.",
            file=sys.stderr,
        )
        return []
    return [
        {
            "name": game.display_name,
            "path": game.host_path,
            "exists": game.path_exists,
            "classification": game.classification.value,
            "reported_size": game.reported_size,
            "source": "epic-manifest",
        }
        for game in epic_games
    ]


class LutrisGameBackend(Backend):
    id = "lutris"
    display_name = "Lutris"
    needs_root = False

    def is_available(self) -> bool:
        return _db_path() is not None

    def list_packages(self) -> list[Package]:
        path = _db_path()
        if not path:
            return []
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            try:
                rows = conn.execute(
                    "SELECT id, name, directory, lastplayed, slug, service "
                    "FROM games WHERE installed = 1"
                ).fetchall()
            finally:
                conn.close()
        except sqlite3.Error as exc:
            print(
                f"PackWarden: Lutris veritabanı ({path}) okunamadı ({exc}) - "
                f"Lutris oyun listesi bu taramada atlanıyor.",
                file=sys.stderr,
            )
            return []

        packages = []
        for row_id, name, directory, lastplayed, slug, service in rows:
            if not name:
                continue
            size = 0
            install_date = None
            install_path_missing = False
            extra_locations: list[dict] = []
            if directory and os.path.isdir(directory):
                size = _dir_size(directory)
                try:
                    install_date = os.stat(directory).st_mtime
                except OSError:
                    pass
                extra_locations = _epic_extra_locations(directory)
            elif directory:
                # pga.db'de bir dizin KAYITLI ama diskte artık yok -
                # taşınmış/silinmiş olabilir; size=0 "oyun yok" demek
                # DEĞİLDİR, bu yüzden ayrı bir bayrakla işaretleniyor.
                install_path_missing = True
            if service and service != "lutris":
                publisher = f"{_SERVICE_NAMES.get(service, service)} (Lutris)"
            else:
                # service boşsa (manuel eklenen oyun) ya da "lutris"
                # servisinin kendisiyse (Lutris'in kendi kurulum betiğiyle
                # kurulmuş, harici bir mağazadan değil) - "Lutris
                # (Lutris)" gibi tekrarlı görünmesin.
                publisher = "Lutris"
            packages.append(Package(
                id=str(row_id),
                name=name,
                version="",
                size=size,
                description="",
                source=self.id,
                publisher=publisher,
                last_used=float(lastplayed) if lastplayed else None,
                icon_path=_lutris_icon_path(slug),
                install_path=directory or "",
                install_date=install_date,
                install_path_missing=install_path_missing,
                extra_locations=extra_locations,
            ))
        return packages

    def remove_argv(self, ids: list[str]) -> list[str]:
        return ["true"]  # remove() pga.db'yi ve dizini doğrudan işler

    def remove(self, ids: list[str]) -> RemoveResult:
        path = _db_path()
        if not path:
            return RemoveResult(False, "Lutris database not found", failed_ids=ids)

        try:
            conn = sqlite3.connect(path)
        except sqlite3.Error as exc:
            print(
                f"PackWarden: Lutris veritabanı ({path}) açılamadı ({exc}).",
                file=sys.stderr,
            )
            return RemoveResult(False, str(exc), failed_ids=ids)

        failed = []
        messages = []
        try:
            for row_id in ids:
                try:
                    row = conn.execute(
                        "SELECT directory FROM games WHERE id = ?", (row_id,)
                    ).fetchone()
                    directory = row[0] if row else None
                    # directory, pga.db'den geliyor — sıradan, korumasız
                    # bir SQLite dosyası, herhangi bir yerel süreç
                    # tarafından değiştirilebilir. Kurcalanmışsa (göreli,
                    # bos, kritik bir kullanıcı klasörü ya da bir diskin
                    # tam kökü) rmtree çağırmadan önce reddet - bkz.
                    # _safety.py:is_safe_game_directory.
                    if directory and os.path.isdir(directory):
                        if is_safe_game_directory(directory):
                            shutil.rmtree(directory)
                        else:
                            print(
                                f"PackWarden: Lutris oyunu {row_id!r} için "
                                f"kurulum dizini ({directory!r}) güvenlik "
                                f"nedeniyle silinmedi - kayıt yalnızca "
                                f"'kurulu değil' olarak işaretleniyor.",
                                file=sys.stderr,
                            )
                    conn.execute(
                        "UPDATE games SET installed = 0 WHERE id = ?", (row_id,)
                    )
                    conn.commit()
                except (OSError, sqlite3.Error) as exc:
                    failed.append(row_id)
                    messages.append(f"{row_id}: {exc}")
        finally:
            conn.close()

        if failed:
            return RemoveResult(False, "\n".join(messages), failed_ids=failed)
        return RemoveResult(True, "")
