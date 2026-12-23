import os
import re

from .base import Backend, Package, RemoveResult

SCAN_DIRS = (
    "~/Applications",
    "~/AppImages",
    "~/.local/bin",
    "~/bin",
    "~/Desktop",
    "~/Masaüstü",
    "~/Downloads",
    "~/İndirilenler",
)


def _xdg_scan_dirs() -> tuple[str, ...]:
    """~/.config/user-dirs.dirs icindeki gercek (yerellestirilmis) Masaustu/
    Indirilenler klasor yollarini okur - Ingilizce/Turkce disindaki dil
    paketlerinde (Almanca "Schreibtisch" gibi) SCAN_DIRS'in sabit tahminleri
    eslesmez. Dosya yoksa, okunamiyorsa ya da ilgili anahtar icinde yoksa
    bos tuple doner; cagiran zaten sabit tahminlere de bakiyor, bu yuzden
    guvenli varsayilan budur."""
    path = os.path.expanduser("~/.config/user-dirs.dirs")
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return ()
    home = os.path.expanduser("~")
    found = []
    for key in ("XDG_DESKTOP_DIR", "XDG_DOWNLOAD_DIR"):
        match = re.search(rf'{key}="([^"]*)"', text)
        if match:
            found.append(match.group(1).replace("$HOME", home))
    return tuple(found)


class AppImageBackend(Backend):
    """Ev dizinindeki .AppImage dosyaları.

    AppImage'ler paket yöneticisine kayıtlı değildir; bilinen
    klasörlerdeki dosyalar taranarak bulunur. Kaldırmak = dosyayı silmek.
    """

    id = "appimage"
    display_name = "AppImage"
    needs_root = False

    def is_available(self) -> bool:
        return bool(self._scan())

    def list_packages(self) -> list[Package]:
        packages = []
        for path in self._scan():
            base = os.path.basename(path)
            name = base
            for ext in (".AppImage", ".appimage"):
                if name.endswith(ext):
                    name = name[: -len(ext)]
            try:
                stat = os.stat(path)
                size = stat.st_size
                # AppImage'ler bir kurulum aracına kayıtlı değil; dosyanın
                # indirilme/kopyalanma zamanına en yakın karşılık ctime
                install_date = stat.st_ctime
            except OSError:
                size = 0
                install_date = None
            packages.append(Package(
                id=path,  # kaldırma dosya yoluyla yapılır
                name=name,
                version="",
                size=size,
                description=path,
                source=self.id,
                origin=os.path.basename(os.path.dirname(path)),
                install_date=install_date,
                install_path=path,
            ))
        return packages

    def _scan(self) -> list[str]:
        found = []
        seen_dirs = set()
        all_dirs = SCAN_DIRS + _xdg_scan_dirs()
        for base in all_dirs:
            base_dir = os.path.realpath(os.path.expanduser(base))
            if base_dir in seen_dirs:
                continue
            seen_dirs.add(base_dir)
            try:
                entries = os.listdir(base_dir)
            except OSError:
                continue
            for entry in entries:
                if entry.lower().endswith(".appimage"):
                    found.append(os.path.join(base_dir, entry))
        return sorted(found)

    def remove_argv(self, ids: list[str]) -> list[str]:
        return ["rm", "--"] + ids  # kullanılmıyor; remove() ezildi

    def remove(self, ids: list[str]) -> RemoveResult:
        errors = []
        for path in ids:
            try:
                os.remove(path)
            except OSError as exc:
                errors.append(f"{path}: {exc}")
        return RemoveResult(
            ok=not errors,
            output="\n".join(errors),
            failed_ids=[e.split(":", 1)[0] for e in errors],
        )
