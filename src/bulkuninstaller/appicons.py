"""Paket → uygulama simgesi eşlemesi.

Paket adı çoğu zaman simge adıyla aynı değildir (ör. gnome-calculator
paketi → org.gnome.Calculator simgesi). Doğru simgeyi bulmak için
.desktop dosyaları taranır:

1. Sezgisel eşleme: tüm .desktop dosyalarından dosya adı, Exec ve Name
   alanlarına göre bir dizin kurulur (her dağıtımda çalışır).
2. Kesin eşleme: pacman'de her paketin sahip olduğu .desktop dosyası
   bilinir (pacman -Ql); o dosyanın Icon değeri paketle birebir eşlenir
   ve sezgisel eşlemeyi ezer.
"""

import os
import shutil

from . import host

APP_DIRS = (
    "/usr/share/applications",
    "/usr/local/share/applications",
    "~/.local/share/applications",
)

# Flatpak/Snap kendi .desktop dosyalarını yukarıdaki sıradan klasörlere
# değil, kendi dışa aktarma klasörlerine koyar (window.py'deki kısayol
# aramasıyla aynı yollar) — Kategori taraması bunları da içermeli, yoksa
# tüm Flatpak/Snap uygulamaları kategorisiz kalır.
_EXTRA_APP_DIRS = (
    "/var/lib/flatpak/exports/share/applications",
    "~/.local/share/flatpak/exports/share/applications",
    "/var/lib/snapd/desktop/applications",
)

_ICON_EXTENSIONS = (".png", ".svg", ".svgz", ".xpm")

# freedesktop.org menu spesifikasyonundaki "Main Categories" — bir
# .desktop dosyasının Categories alanı bunlardan birini (genelde ilk
# sırada) içerir, gerisi alt kategoridir (ör. Game;ActionGame;). Değerler
# İngilizce kanonik etiket — Türkçeye çeviri window.py'de i18n._() ile
# yapılır (buradaki diğer eşlemeler gibi bu modül dil ayarını bilmiyor).
_MAIN_CATEGORIES = {
    "AudioVideo": "Audio & Video",
    "Audio": "Audio",
    "Video": "Video",
    "Development": "Development",
    "Education": "Education",
    "Game": "Game",
    "Graphics": "Graphics",
    "Network": "Internet",
    "Office": "Office",
    "Science": "Science",
    "Settings": "Settings",
    "System": "System",
    "Utility": "Utility",
}


def _normalize_category(raw: str) -> str:
    for token in raw.split(";"):
        label = _MAIN_CATEGORIES.get(token.strip())
        if label:
            return label
    return ""


def _clean_icon(icon: str) -> str:
    icon = icon.strip()
    # "firefox.png" gibi uzantılı adlar tema aramasında bulunamaz
    if not os.path.isabs(icon):
        for ext in _ICON_EXTENSIONS:
            if icon.endswith(ext):
                return icon[: -len(ext)]
    return icon


def _parse_desktop(path: str):
    """(icon, exec_base, name, category) döner; okunamazsa None."""
    icon = exec_base = name = category = None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            in_entry = False
            for line in f:
                line = line.strip()
                if line.startswith("["):
                    if in_entry:
                        break  # [Desktop Entry] bölümü bitti
                    in_entry = line == "[Desktop Entry]"
                    continue
                if not in_entry:
                    continue
                if line.startswith("Icon=") and icon is None:
                    icon = _clean_icon(line[5:])
                elif line.startswith("Exec=") and exec_base is None:
                    tokens = line[5:].strip().split()
                    if tokens:
                        exec_base = os.path.basename(tokens[0]).lower()
                elif line.startswith("Name=") and name is None:
                    name = line[5:].strip().lower()
                elif line.startswith("Categories=") and category is None:
                    category = _normalize_category(line[len("Categories="):])
    except OSError:
        return None
    return icon, exec_base, name, category


def resolve_exec_path(desktop_id: str) -> str:
    """desktop_id (launcher_map değeri) -> ana programın gerçek, mutlak
    yolu; bulunamazsa boş dize.

    Pacman/apt/dnf/zypper gibi klasik paket yöneticileri "Konum" alanını
    hiç doldurmuyor (paket dosyaları /usr/bin, /usr/lib, /etc gibi
    onlarca yere yayılıyor, TEK bir kök klasör yok) - ama gerçek bir
    uygulaması olan paketler (Ad ekranında görünen, .desktop girdisi
    olanlar) için ana programın kendisi hâlâ anlamlı bir "konum".
    .desktop'ın Exec= alanı genelde PATH'e güvenen çıplak bir komut adı
    (ör. "Exec=dolphin %U"), mutlak yol değil - shutil.which ile
    çözülüyor; zaten mutlak bir yolsa olduğu gibi kullanılır."""
    for base in APP_DIRS + _EXTRA_APP_DIRS:
        path = os.path.join(os.path.expanduser(base), f"{desktop_id}.desktop")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                in_entry = False
                for line in f:
                    line = line.strip()
                    if line.startswith("["):
                        if in_entry:
                            break
                        in_entry = line == "[Desktop Entry]"
                        continue
                    if not in_entry:
                        continue
                    if line.startswith("Exec="):
                        tokens = line[5:].strip().split()
                        if not tokens:
                            return ""
                        command = tokens[0]
                        if os.path.isabs(command):
                            return command if os.path.isfile(command) else ""
                        return shutil.which(command) or ""
        except OSError:
            continue
    return ""


# Exec='in ilk kelimesi (exec_base) BAZEN paketin kendi ikili adıyla
# birebir aynıdır (ör. "dolphin" paketi → Exec=/usr/bin/dolphin) - bu
# durumda sezgisel eşlemede değerli bir sinyaldir. Ama Flatpak'ın HER
# uygulaması "Exec=/usr/bin/flatpak run ..." biçiminde başlatıldığı
# için exec_base bu durumda uygulamanın kendisini değil, paylaşılan
# flatpak başlatıcısını gösterir - gerçek bir kullanıcı raporunda,
# Spotify'ın (bir Flatpak uygulaması) ikonu bu yüzden gerçek `flatpak`
# paketinin (pacman'daki CLI aracı, kendi .desktop dosyası olmadığı
# için pacman'ın kesin eşlemesiyle de düzeltilemiyor) satırında
# görünüyordu. Bilinen genel başlatıcı/yorumlayıcı adları burada hiç
# aday bile sayılmıyor.
_GENERIC_EXEC_BASENAMES = frozenset({
    "flatpak", "snap", "env", "sh", "bash", "python3", "python",
})


def build_maps() -> tuple[
    dict[str, str], dict[str, str], dict[str, str], dict[str, str]
]:
    """Dört eşleme döner (anahtarlar küçük harfli paket adı/kimliği):

    - simgeler: → simge adı (veya mutlak yol)
    - başlatıcılar: → .desktop kimliği (gtk-launch ile çalıştırmak için)
    - kategoriler: → Türkçeleştirilmiş ana kategori (Oyun, Ofis, ...)
    - başlatıcı yolları: → SADECE pacman'ın sahipliğini doğruladığı
      paketler için, o paketin .desktop dosyasının MUTLAK yolu.

    `başlatıcı yolları` kasıtlı olarak sezgisel eşlemeden (aşama 1)
    DEĞİL, yalnızca pacman'ın kesin eşlemesinden (aşama 2) doluyor -
    gerçek bir kullanıcı raporunda doğrulandı: aynı desktop ID'yi
    (ör. "com.heroicgameslauncher.hgl") hem pacman'ın hem bir Flatpak
    kurulumunun paylaşması durumunda, çıplak kimlik `$XDG_DATA_DIRS`
    sırasına göre ÇÖZÜMLENDİĞİ için (Flatpak'ın dışa aktarma klasörü
    genelde /usr/share'den ÖNCE geliyor) `gtk-launch <id>` yanlış
    dosyayı (Flatpak'ınkini) bulabiliyordu - pacman'ın KENDİ, sahipliği
    kanıtlı dosyasının MUTLAK yolu, bu belirsizliği tamamen ortadan
    kaldırıyor (bkz. window.py:_launch_argv())."""
    icons: dict[str, str] = {}
    launchers: dict[str, str] = {}
    categories: dict[str, str] = {}
    launcher_paths: dict[str, str] = {}

    # exec_base üzerinden gelen adaylar AYRI tutuluyor - desktop_id/Name
    # eşlemesinin aksine, exec_base yalnızca tam olarak TEK bir .desktop
    # dosyası tarafından talep edildiğinde güvenilir sayılıyor. Bilinen
    # genel başlatıcılar (_GENERIC_EXEC_BASENAMES) dışında, önceden
    # bilinmeyen bir sarmalayıcı adı da birden fazla FARKLI .desktop
    # dosyası tarafından paylaşılırsa (ör. ileride ortaya çıkabilecek
    # başka bir ortak başlatıcı) aynı şekilde güvenilmez sayılıp hiç
    # kullanılmıyor - sabit listeye ek bir güvenlik katmanı.
    exec_base_claimants: dict[str, set[str]] = {}
    exec_base_icon: dict[str, str] = {}
    exec_base_launcher: dict[str, str] = {}
    exec_base_category: dict[str, str] = {}

    # 1) Sezgisel dizin: dosya adı, Exec ve Name anahtarları — Flatpak/Snap'ın
    # kendi dışa aktarma klasörleri de dahil, yoksa o uygulamalar
    # kategorisiz kalır.
    for base in APP_DIRS + _EXTRA_APP_DIRS:
        base_dir = os.path.expanduser(base)
        try:
            entries = os.listdir(base_dir)
        except OSError:
            continue
        for entry in entries:
            if not entry.endswith(".desktop"):
                continue
            parsed = _parse_desktop(os.path.join(base_dir, entry))
            if not parsed:
                continue
            icon, exec_base, name, category = parsed
            desktop_id = entry[: -len(".desktop")]

            # desktop_id ve Name üzerinden eşleme HER ZAMAN güvenilir -
            # mevcut davranış hiç değişmedi.
            for key in (desktop_id.lower(), name):
                if not key:
                    continue
                if icon:
                    icons.setdefault(key, icon)
                    launchers.setdefault(key, desktop_id)
                if category:
                    categories.setdefault(key, category)

            if exec_base and exec_base not in _GENERIC_EXEC_BASENAMES:
                exec_base_claimants.setdefault(exec_base, set()).add(
                    desktop_id.lower()
                )
                if icon:
                    exec_base_icon[exec_base] = icon
                    exec_base_launcher[exec_base] = desktop_id
                if category:
                    exec_base_category[exec_base] = category

    # exec_base, taranan TÜM .desktop dosyaları arasında tam olarak TEK
    # bir farklı desktop_id tarafından talep edildiyse güvenilir - iki
    # ya da daha fazla FARKLI .desktop aynı exec_base'i paylaşıyorsa
    # (Flatpak'ın paylaşılan başlatıcısı gibi) bu anahtar hiç kullanılmaz.
    for exec_base, claimants in exec_base_claimants.items():
        if len(claimants) != 1:
            continue
        if exec_base in exec_base_icon:
            icons.setdefault(exec_base, exec_base_icon[exec_base])
            launchers.setdefault(exec_base, exec_base_launcher[exec_base])
        if exec_base in exec_base_category:
            categories.setdefault(exec_base, exec_base_category[exec_base])

    # 2) pacman kesin eşlemesi: paket → sahibi olduğu .desktop dosyası
    try:
        proc = host.run(
            [
                "sh", "-c",
                "pacman -Ql 2>/dev/null | "
                "grep -E '/usr/share/applications/[^/]+[.]desktop$'",
            ],
            timeout=120,
        )
        if proc.returncode == 0:
            seen: set[str] = set()
            for line in proc.stdout.splitlines():
                pkg, _, path = line.partition(" ")
                pkg = pkg.lower()
                path = path.strip()
                if not pkg or not path or pkg in seen:
                    continue
                parsed = _parse_desktop(path)
                if parsed:
                    icon, _exec_base, _name, category = parsed
                    seen.add(pkg)
                    # Sahiplik pacman tarafından KANITLANDI (bu satır
                    # pacman -Ql'in kendi çıktısından geliyor) - mutlak
                    # yol, ikon alanı boş olsa bile her zaman güvenilir.
                    launcher_paths[pkg] = path
                    if icon:
                        icons[pkg] = icon
                        launchers[pkg] = os.path.basename(path)[: -len(".desktop")]
                    if category:
                        categories[pkg] = category
    except Exception:
        pass  # simgeler süs; hata listeyi engellememeli

    return icons, launchers, categories, launcher_paths
