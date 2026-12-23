#!/bin/sh
# PackWarden installer.
# Install:  curl -fsSL https://raw.githubusercontent.com/MuhammetHub111/packwarden/main/install.sh | sh
# Remove:   sh ~/.local/share/packwarden/install.sh remove
set -e

REPO="https://github.com/MuhammetHub111/packwarden"
DIR="$HOME/.local/share/packwarden"
BIN="$HOME/.local/bin"
APPS="$HOME/.local/share/applications"
SYSTEMD_USER="$HOME/.config/systemd/user"
USAGE_SERVICE="packwarden-usage-daemon.service"
CONFIG_DIR="$HOME/.config/bulkuninstaller"

desktop_dir() {
    if command -v xdg-user-dir >/dev/null 2>&1; then
        xdg-user-dir DESKTOP
    else
        echo "$HOME/Desktop"
    fi
}

if [ "$1" = "remove" ] || [ "$1" = "--remove" ]; then
    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user disable --now "$USAGE_SERVICE" >/dev/null 2>&1 || true
    fi
    rm -rf "$DIR" "$BIN/packwarden" "$BIN/packwarden-usage-daemon" \
        "$APPS/io.github.muhammethub111.PackWarden.desktop" \
        "$SYSTEMD_USER/$USAGE_SERVICE"
    rm -f "$(desktop_dir)/packwarden.desktop" "$(desktop_dir)/io.github.muhammethub111.PackWarden.desktop"
    # Ayarlar ve kullanım geçmişi (settings.json, usage.json) KALICI
    # silinmez - uygulamanın kendi kalıntı silme varsayılanıyla (çöp
    # kutusu, bkz. leftovers.py) tutarlı olarak çöp kutusuna taşınır;
    # "gio" yoksa ya da taşıma başarısız olursa dokunulmaz, kullanıcıya
    # nerede olduğu söylenir - izinsiz kalıcı silme yok.
    if [ -d "$CONFIG_DIR" ]; then
        if ! { command -v gio >/dev/null 2>&1 && gio trash "$CONFIG_DIR" 2>/dev/null; }; then
            echo "Note: your settings and usage history are still at $CONFIG_DIR — remove them yourself if you don't need them."
        fi
    fi
    command -v systemctl >/dev/null 2>&1 && systemctl --user daemon-reload 2>/dev/null || true
    command -v kbuildsycoca6 >/dev/null 2>&1 && kbuildsycoca6 2>/dev/null || true
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS" 2>/dev/null || true
    echo "PackWarden removed."
    exit 0
fi

echo "Installing PackWarden..."

if command -v curl >/dev/null 2>&1; then
    GET="curl -fsSL"
elif command -v wget >/dev/null 2>&1; then
    GET="wget -qO-"
else
    echo "Error: curl or wget is required." >&2
    exit 1
fi

if ! python3 -c "
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
import cairo
from gi.repository import PangoCairo
PangoCairo.create_layout(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1)))
" 2>/dev/null; then
    echo "Error: Python 3 with GTK4, libadwaita and the GI-Cairo bridge (PyGObject) is required." >&2
    echo "Install it with your package manager, for example:" >&2
    echo "  Arch:   sudo pacman -S python-gobject gtk4 libadwaita" >&2
    echo "  Debian: sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1" >&2
    echo "  Fedora: sudo dnf install python3-gobject gtk4 libadwaita" >&2
    exit 1
fi

mkdir -p "$BIN" "$APPS"

# ---- Guvenli yeniden kurulum: staging + geri-alma ----
# Mevcut kurulum, yeni surum TAMAMEN inip dogrulanip hazir olana kadar
# SILINMEZ - src/bulkuninstaller/updater.py'nin _activate_new_install()'i
# ile ayni ilke: ayni dosya sisteminde bir yedege tasi, yeniyi yerine
# koy, herhangi bir adim basarisiz olursa eskiyi geri yukle. Eskiden
# (bu korumalar olmadan) `rm -rf "$DIR"` indirmeden ONCE calisiyordu -
# indirme/dogrulama/cikarmanin HERHANGI bir adiminda olusan bir hata,
# mevcut kurulumu geri getirilemez sekilde siliyordu.
PARENT="$(dirname "$DIR")"
mkdir -p "$PARENT"
if [ ! -w "$PARENT" ]; then
    echo "Error: no write permission on $PARENT - aborting before touching the existing install." >&2
    exit 1
fi

TMP_ARCHIVE=""
STAGE_DIR=""
BACKUP_DIR=""

cleanup() {
    # BACKUP_DIR KASITLI OLARAK burada temizlenmiyor - bu, eski
    # kurulumun GUVENLI KOPYASI; yalnizca devreye alma TAMAMEN basarili
    # olduktan SONRA, asagidaki acik satirla silinir. Ctrl+C/HUP/TERM
    # ne zaman gelirse gelsin, bu fonksiyon yedegi ASLA silmemeli.
    [ -n "$TMP_ARCHIVE" ] && [ -f "$TMP_ARCHIVE" ] && rm -f "$TMP_ARCHIVE"
    [ -n "$STAGE_DIR" ] && [ -d "$STAGE_DIR" ] && rm -rf "$STAGE_DIR"
    # Bu fonksiyonun kendi test ifadelerinin (ornegin degiskenler zaten
    # bosken [ -n "$STAGE_DIR" ]'in false donmesi) dönüş değeri, EXIT
    # trap'i uzerinden script'in GERCEK cikis kodunun UZERINE yazardi -
    # basarili bir kurulum bile yanlislikla exit 1 ile bitebilirdi.
    # cleanup() HER ZAMAN 0 donmeli, script'in kendi exit kodu gecerli
    # kalsin.
    return 0
}
# EXIT ile sinyal trap'leri KASITLI OLARAK ayrildi: sadece EXIT icin
# trap kurulsaydi, HUP/INT/TERM `cleanup`'i calistirip script'i
# SONLANDIRMADAN akisa devam ettirirdi (POSIX trap'in "exit" icermeyen
# bir sinyal gorevi, kabugu kendiliginden sonlandirmaz" kurali - canli
# dogrulandi). Her sinyal kendi `exit N`'ini acikca cagiriyor; bu da
# EXIT trap'ini TEKRAR tetikler (cleanup() iki kez calisir) - zararsiz,
# cleanup() tamamen idempotent (bkz. asagidaki govdesi).
trap cleanup EXIT
trap 'cleanup; exit 129' HUP
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM

TMP_ARCHIVE="$(mktemp "$PARENT/packwarden-download.XXXXXX")" || {
    echo "Error: could not create a temporary file in $PARENT." >&2
    exit 1
}

echo "Downloading update..."
if ! $GET "$REPO/archive/refs/heads/main.tar.gz" > "$TMP_ARCHIVE"; then
    echo "Error: download failed. Your existing installation (if any) was not touched." >&2
    exit 1
fi
if [ ! -s "$TMP_ARCHIVE" ]; then
    echo "Error: downloaded file is empty. Your existing installation (if any) was not touched." >&2
    exit 1
fi

echo "Verifying archive..."
LISTING="$(mktemp "$PARENT/packwarden-listing.XXXXXX")" || {
    echo "Error: could not create a temporary file in $PARENT." >&2
    exit 1
}
if ! tar -tzf "$TMP_ARCHIVE" > "$LISTING" 2>/dev/null; then
    rm -f "$LISTING"
    echo "Error: downloaded archive is corrupt or not a valid tar.gz file. Your existing installation (if any) was not touched." >&2
    exit 1
fi
if [ ! -s "$LISTING" ]; then
    rm -f "$LISTING"
    echo "Error: downloaded archive is empty. Your existing installation (if any) was not touched." >&2
    exit 1
fi
rm -f "$LISTING"

STAGE_DIR="$(mktemp -d "$PARENT/packwarden-staging.XXXXXX")" || {
    echo "Error: could not create a staging directory in $PARENT." >&2
    exit 1
}

echo "Extracting..."
if ! tar -xz -C "$STAGE_DIR" --strip-components=1 -f "$TMP_ARCHIVE"; then
    echo "Error: could not extract the archive. Your existing installation (if any) was not touched." >&2
    exit 1
fi

if [ ! -f "$STAGE_DIR/install.sh" ] || [ ! -d "$STAGE_DIR/src/bulkuninstaller" ]; then
    echo "Error: the downloaded archive doesn't look like a valid PackWarden install. Your existing installation (if any) was not touched." >&2
    exit 1
fi

rm -f "$TMP_ARCHIVE"
TMP_ARCHIVE=""

echo "Installing..."
# DIR bir dizin, duz dosya veya (bozuk olabilecek) bir sembolik bag
# olabilir - hangisi olursa olsun HEDEFINI TAKIP ETMEDEN kendisini
# (ayni ust dizinde, dolayisiyla atomik bir `mv`yle) kenara aliyoruz.
if [ -e "$DIR" ] || [ -L "$DIR" ]; then
    # Yedek adi `$$` (surec PID'i) ile degil, mktemp ile uretiliyor -
    # PID'ler zaman icinde yeniden kullanilir; `$DIR.old-$$` onceden
    # (ornegin daha once BASARISIZ bir rollback'ten kasitlia KORUNMUS
    # bir yedekten) var olabilirdi ve `rm -rf` ile SESSIZCE silinebilirdi
    # - canli izole bir problayla kanitlandi. mktemp -d BENZERSIZ bir ad
    # garanti eder, hicbir onceden var olan dosya/dizine ASLA dokunmaz.
    BACKUP_DIR="$(mktemp -d "$PARENT/packwarden-backup.XXXXXX")" || {
        echo "Error: could not create a unique backup location in $PARENT. Your existing installation was not touched." >&2
        exit 1
    }
    # mktemp -d BOS bir dizin olusturur - $DIR'in KENDISI o konuma
    # tasinacagi icin once bu bos dizin kaldirilir (rmdir: sadece
    # GERCEKTEN bos ise basarili olur, boylece mktemp'in olusturdugu
    # disinda bir seyin yanlislikla silinmesi mumkun degildir).
    if ! rmdir "$BACKUP_DIR" 2>/dev/null; then
        echo "Error: could not prepare the backup location. Your existing installation was not touched." >&2
        exit 1
    fi
    if ! mv "$DIR" "$BACKUP_DIR" 2>/dev/null; then
        echo "Error: could not move the existing installation aside. Your existing installation was not touched." >&2
        exit 1
    fi
fi

if ! mv "$STAGE_DIR" "$DIR" 2>/dev/null; then
    echo "Error: could not move the new installation into place." >&2
    if [ -n "$BACKUP_DIR" ]; then
        if mv "$BACKUP_DIR" "$DIR" 2>/dev/null; then
            echo "Your previous installation was restored - nothing was lost." >&2
            BACKUP_DIR=""
        else
            echo "Error: could not restore the previous installation either." >&2
            echo "It is safely kept at: $BACKUP_DIR" >&2
            echo "Restore it yourself with: mv \"$BACKUP_DIR\" \"$DIR\"" >&2
        fi
    fi
    exit 1
fi
STAGE_DIR=""

if [ -n "$BACKUP_DIR" ]; then
    rm -rf "$BACKUP_DIR"
    BACKUP_DIR=""
fi

cat > "$BIN/packwarden" << LAUNCHER
#!/bin/sh
# Bu betik, PackWarden'in kendi Python kodu HENUZ calismadan once
# calisir - bu yuzden kurtarma mantigi burada, saf POSIX shell'de.
# Bir guncelleme iki "rename" arasinda kesilirse (surec oldurulur,
# guc kesilir), DIR kaybolup BACKUP_DIR saglam kalabilir; DIR icindeki
# Python kodu (updater.py) bu durumda hic calisma sansi bulamaz,
# cunku calismasi gereken kod da DIR'in icinde kaybolmustur.
DIR="$DIR"
BACKUP_DIR="\$DIR.update-backup"

is_valid_install() {
    [ -f "\$1/install.sh" ] && [ -d "\$1/src/bulkuninstaller" ]
}

if ! is_valid_install "\$DIR"; then
    if is_valid_install "\$BACKUP_DIR"; then
        # Bozuk hedefi DOGRUDAN silmek yerine benzersiz bir karantina
        # adina tasi - geri alinabilir kalsin.
        quarantine=""
        if [ -e "\$DIR" ] || [ -L "\$DIR" ]; then
            quarantine="\$DIR.broken-\$\$"
            mv "\$DIR" "\$quarantine" 2>/dev/null
        fi
        if mv "\$BACKUP_DIR" "\$DIR" 2>/dev/null; then
            echo "PackWarden: an interrupted update was detected and the previous version was restored." >&2
        else
            echo "PackWarden: could not restore the previous version from \$BACKUP_DIR. Please check it manually." >&2
            [ -n "\$quarantine" ] && mv "\$quarantine" "\$DIR" 2>/dev/null
            exit 1
        fi
    else
        echo "PackWarden: the install at \$DIR is missing or broken, and no usable backup was found." >&2
        echo "Reinstall with: curl -fsSL https://raw.githubusercontent.com/MuhammetHub111/packwarden/main/install.sh | sh" >&2
        exit 1
    fi
fi

exec env PYTHONPATH="\$DIR/src" python3 -m bulkuninstaller "\$@"
LAUNCHER
chmod +x "$BIN/packwarden"

cat > "$BIN/packwarden-usage-daemon" << LAUNCHER
#!/bin/sh
exec env PYTHONPATH="$DIR/src" python3 -m bulkuninstaller.usage_daemon "\$@"
LAUNCHER
chmod +x "$BIN/packwarden-usage-daemon"

# Arkaplan kullanım algılama servisi: birim dosyası burada yazılır ama
# hiç etkinleştirilmez — yalnızca Ayarlar > Gizlilik'ten bilerek
# açıldığında systemctl ile devreye girer (bkz. usage_service.py).
mkdir -p "$SYSTEMD_USER"
cat > "$SYSTEMD_USER/$USAGE_SERVICE" << SERVICE
[Unit]
Description=PackWarden local app-usage detector (optional, off by default)

[Service]
ExecStart=$BIN/packwarden-usage-daemon
Restart=on-failure

[Install]
WantedBy=default.target
SERVICE
command -v systemctl >/dev/null 2>&1 && systemctl --user daemon-reload 2>/dev/null || true

# data/io.github.muhammethub111.PackWarden.desktop (repodaki referans/
# paketleme kopyası) burada KASITLI olarak yeniden üretiliyor, kopyalanmıyor:
# o dosya Icon= için bir simge TEMASI adı kullanıyor (Flathub/dağıtım
# paketleyicisi gibi ikonu hicolor temasına ayrıca kuran yöntemler için
# doğru), ama bu kurulum yöntemi (~/.local altına, tema kaydı olmadan)
# öyle bir adım atmıyor - bu yüzden Icon= burada mutlak SVG yoluna,
# Exec= de PATH'e güvenmeden $BIN'in mutlak yoluna ayarlanıyor. Diğer
# TÜM alanlar (Comment/Categories/Keywords) iki dosya arasında birebir
# aynı tutuluyor - önceden "packages" vs "applications" gibi küçük,
# amaçsız bir metin farkı vardı.
cat > "$APPS/io.github.muhammethub111.PackWarden.desktop" << DESKTOP
[Desktop Entry]
Type=Application
Name=PackWarden
Comment=Uninstall applications in bulk from every package manager
Comment[tr]=Tüm paket yöneticilerinden uygulamaları toplu kaldırın
Exec=$BIN/packwarden
Icon=$DIR/data/icons/io.github.muhammethub111.PackWarden.svg
Terminal=false
Categories=System;Utility;PackageManager;
Keywords=uninstall;remove;package;bulk;cleaner;kaldır;
DESKTOP

command -v kbuildsycoca6 >/dev/null 2>&1 && kbuildsycoca6 2>/dev/null || true
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS" 2>/dev/null || true

# Masaüstü kısayolu sorusu: curl | sh ile bile klavyeden okuyabilmek
# için /dev/tty kullanılır; etkileşimli değilse sessizce atlanır
REPLY=""
if { printf "Add a desktop icon? [y/N] " && read -r REPLY; } < /dev/tty > /dev/tty 2>/dev/null; then :; fi
case "$REPLY" in
    [yYeE]*)
        DESK="$(desktop_dir)"
        mkdir -p "$DESK"
        cp "$APPS/io.github.muhammethub111.PackWarden.desktop" "$DESK/io.github.muhammethub111.PackWarden.desktop"
        chmod +x "$DESK/io.github.muhammethub111.PackWarden.desktop" 2>/dev/null || true
        echo "Desktop icon added."
        ;;
esac

echo ""
echo "Done! PackWarden is in your application menu."
echo "You can also start it with: $BIN/packwarden"
echo "To remove it later: sh $DIR/install.sh remove"
