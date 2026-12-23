"""Basit çeviri katmanı.

Sistem dili Türkçe ise arayüz tamamen Türkçe görünür; diğer dillerde
İngilizce kalır. İleride gettext'e geçilecek; sözlük yapısı o geçişi
kolaylaştırmak için gettext ile aynı mantıkta kuruldu.
"""

import os

TR = {
    "Search packages…": "Paket ara…",
    "Refresh package list": "Paket listesini yenile",
    "File": "Dosya",
    "Tools": "Araçlar",
    "Help": "Yardım",
    "About PackWarden": "PackWarden Hakkında",
    "Quit": "Çık",
    "All sources": "Tüm kaynaklar",
    "{name} — all": "{name} — tümü",
    "Name": "Ad",
    "Loading packages…": "Paketler yükleniyor…",
    "Reading installed packages from every source":
        "Tüm kaynaklardan kurulu paketler okunuyor",
    "{shown} of {total} packages": "{total} paketten {shown} tanesi",
    "{count} selected": "{count} seçildi",
    "Selection mode (Esc to finish)": "Seçim modu (bitirmek için Esc)",
    "Uninstall {count} selected…": "Seçilen {count} uygulamayı kaldır…",
    "Cancel": "Vazgeç",
    "Some packages could not be removed": "Bazı paketler kaldırılamadı",
    "Some leftover files could not be removed": "Bazı kalıntı dosyalar silinemedi",
    "No further details": "Başka ayrıntı yok",
    "Installed apps were affected": "Kurulu uygulamalar etkilendi",
    "Cleaning up unused Flatpak data also removed these "
    "installed apps as a side effect. You may want to "
    "reinstall them:":
        "Kullanılmayan Flatpak verilerini temizlemek, yan etki olarak şu "
        "kurulu uygulamaları da kaldırdı. Yeniden kurmak isteyebilirsin:",
    "OK": "Tamam",
    "Authorization was cancelled": "Yetkilendirme iptal edildi",
    "Uninstalled {count} packages": "{count} paket kaldırıldı",
    "Uninstalled {count} of {total} packages":
        "{total} paketten {count} tanesi kaldırıldı",
    "{count} removal(s) were cancelled": "{count} kaldırma işlemi iptal edildi",
    "Removal is in progress and cannot be stopped":
        "Kaldırma işlemi sürüyor, durdurulamaz",
    "Always removed together with the package - cannot be backed up "
    "or skipped separately":
        "Her durumda paketle birlikte silinir - ayrıca yedeklenemez veya "
        "atlanamaz",
    "Game folders to delete": "Silinecek oyun klasörleri",
    "PackWarden cannot verify that these folders belong "
    "to the games. Leave a folder unchecked to keep that "
    "game installed.":
        "PackWarden bu klasörlerin gerçekten bu oyunlara ait olduğunu "
        "doğrulayamaz. Bir oyunu kurulu tutmak istiyorsan, ilgili "
        "klasörü işaretlemeden bırak.",
    "not included in the backup": "yedeğe dahil edilmez",
    "Update from where you installed PackWarden":
        "PackWarden'ı kurduğun yerden güncelle",
    "This copy wasn't installed with PackWarden's own "
    "installer script, so the built-in updater can't "
    "update it. Use Flatpak, your package manager, or "
    "your software center instead.":
        "Bu kopya PackWarden'ın kendi kurulum betiğiyle kurulmadı, bu "
        "yüzden yerleşik güncelleyici onu güncelleyemez. Bunun yerine "
        "Flatpak'ı, paket yöneticini veya yazılım merkezini kullan.",
    "Found an interrupted update - restoring the previous version…":
        "Yarıda kalmış bir güncelleme bulundu - önceki sürüm geri "
        "yükleniyor…",
    "Found a leftover update backup that doesn't look valid - "
    "moved it aside to {path} instead of deleting it.":
        "Geçerli görünmeyen, önceki bir güncellemeden kalma bir yedek "
        "bulundu - silmek yerine {path} konumuna taşındı.",
    "An update is already in progress.": "Zaten sürmekte olan bir güncelleme var.",
    "Could not reach GitHub to check the latest release.":
        "En son sürümü denetlemek için GitHub'a ulaşılamadı.",
    "Error: release metadata is incomplete.": "Hata: sürüm bilgisi eksik.",
    "Fetching checksum…": "Sağlama toplamı alınıyor…",
    "Error: no checksum published for this release — refusing to install.":
        "Hata: bu sürüm için yayınlanmış bir sağlama toplamı yok - "
        "kurulum reddediliyor.",
    "Verifying checksum…": "Sağlama toplamı doğrulanıyor…",
    "Error: checksum mismatch (expected {expected}…, got "
    "{actual}…). Update aborted, nothing was installed.":
        "Hata: sağlama toplamı uyuşmuyor (beklenen {expected}…, alınan "
        "{actual}…). Güncelleme iptal edildi, hiçbir şey kurulmadı.",
    "Checksum OK.": "Sağlama toplamı doğru.",
    "Error while installing the update: {error}. The previous "
    "version was restored, nothing was lost.":
        "Güncelleme kurulurken hata oluştu: {error}. Önceki sürüm geri "
        "yüklendi, hiçbir şey kaybolmadı.",
    "Closed {count} running app(s) before removal":
        "Kaldırmadan önce {count} çalışan uygulama kapatıldı",
    "Backup failed — nothing was removed":
        "Yedek oluşturulamadı — hiçbir şey kaldırılmadı",
    "Backup saved: {path}": "Yedek kaydedildi: {path}",
    "{count} game folder(s) were not removed — confirmation was not given":
        "{count} oyun klasörü kaldırılmadı — onay verilmedi",
    "pkexec is not installed. Install a polkit authentication "
    "agent to remove packages that require administrator "
    "privileges.":
        "pkexec kurulu değil. Yönetici izni gerektiren paketleri "
        "kaldırmak için bir polkit kimlik doğrulama aracısı kur.",
    "{count} leftover item(s) could not be fully backed up and were kept, "
    "not removed":
        "{count} kalıntı öğesi tam olarak yedeklenemediği için silinmeden "
        "korundu",
    "No leftover files found": "Kalıntı dosya bulunamadı",
    "Moved {count} leftover items to Trash": "{count} kalıntı çöp kutusuna taşındı",
    "Permanently deleted {count} leftover items": "{count} kalıntı kalıcı olarak silindi",
    "Settings": "Ayarlar",
    "General": "Genel",
    "Package list": "Paket listesi",
    "Safety": "Güvenlik",
    "Protect system packages": "Sistem paketlerini koru",
        "Leftover deletion method": "Kalıntı silme yöntemi",
    "Choose what happens to leftover files":
        "Kalıntı dosyalarına ne yapılacağını seç",
    "Move to Trash": "Çöp Kutusu'na taşı",
    "Delete permanently": "Kalıcı olarak sil",
    "Shows an extra warning before removing packages your system needs to run":
        "Sistemin çalışması için gereken paketleri silmeden önce ek uyarı gösterir",
    "critical system package": "kritik sistem paketi",
    "⚠ These packages are vital to your system!":
        "⚠ Bu paketler sistemin çalışması için hayati!",
    "{names}\n\nRemoving these packages may prevent your computer from "
    "starting properly, cause your graphical desktop environment or "
    "display to stop working, interrupt your network or internet "
    "connection, or lead to serious system instability. Only continue "
    "if you know exactly what you are doing.":
        "{names}\n\nBu paketler silinirse bilgisayarın düzgün açılmayabilir, "
        "grafik masaüstü ortamın veya görüntün çalışmayı durdurabilir, ağ "
        "veya internet bağlantın kesilebilir ya da ciddi sistem "
        "kararsızlığına yol açabilir. Yalnızca ne yaptığından kesinlikle "
        "eminsen devam et.",
    "Remove anyway (I accept the risk)": "Yine de kaldır (riski kabul ediyorum)",
    "I understand the risks and still want to remove these "
    "packages.":
        "Riskleri anlıyorum ve yine de bu paketleri kaldırmak istiyorum.",
    "may affect some configurations": "bazı yapılandırmaları etkileyebilir",
    "This package may be related to some system functions. Removing it "
    "may affect certain features depending on your current configuration.":
        "Bu paket bazı sistem işlevleriyle ilişkili olabilir. Kaldırılması "
        "mevcut yapılandırmanıza bağlı olarak bazı özellikleri etkileyebilir.",
    "Privacy": "Gizlilik",
    "Off by default. Fully local, no network access. Only a "
    "package id and a timestamp are stored, never process "
    "names or window titles.":
        "Varsayılan olarak kapalıdır. Her şey bu cihazda kalır, ağa erişim "
        "olmaz, süreç adı ya da pencere başlığı saklanmaz, yalnızca bir "
        "paket kimliği ve zaman damgası tutulur.",
    "Detect app usage in the background":
        "Arkaplanda uygulama kullanımını algıla",
    "Without this, app usage isn't updated while PackWarden is closed, "
    "so the Unused Programs list can be inaccurate":
        "Bu kapalıyken, PackWarden kapalı olduğu sürece uygulama "
        "kullanımı güncellenmez, bu da Kullanılmayan Programlar "
        "listesinin yanlış sonuçlar vermesine yol açabilir",
    "Background usage detection isn't available":
        "Arkaplanda kullanım algılama kullanılamıyor",
    "This needs PackWarden's own installer script. It isn't available "
    "for a Flatpak or distro-package install.":
        "Bu özellik PackWarden'ın kendi kurulum betiğini gerektiriyor. "
        "Flatpak veya dağıtım paketiyle yapılan kurulumlarda kullanılamaz.",
    "Enable background detection for more accurate results":
        "Daha doğru sonuçlar için Ayarlar'dan arka plan algılamayı aç",
    "Open Settings": "Ayarları Aç",
    "Could not change this setting": "Bu ayar değiştirilemedi",
    "Service unit not found — run install.sh to install PackWarden "
    "properly before enabling this.":
        "Servis birimi bulunamadı — bunu etkinleştirmeden önce "
        "PackWarden'ı install.sh ile düzgün kurman gerekiyor.",
    "Language": "Dil",
    "Interface language": "Arayüz dili",
    "Automatic (system)": "Otomatik (sistem)",
    "Takes effect after restarting the app":
        "Uygulama yeniden başlatılınca uygulanır",

    "Appearance": "Görünüm",
    "Theme": "Tema",
    "Choose application appearance": "Uygulama görünümünü seç",
    "System default": "Sistem varsayılanı",
    "Light": "Açık",
    "Dark": "Koyu",

    "Restart to apply?": "Uygulamak için yeniden mi başlatılsın?",
    "The interface language changes after the app restarts.":
        "Arayüz dili uygulama yeniden başlatılınca değişir.",
    "Later": "Sonra",
    "Show applications only": "Sadece uygulamaları göster",
    "Hides libraries and system packages":
        "Kütüphaneleri ve sistem paketlerini gizler",
    "Select all": "Tümünü seç",
    "{count} selected • {size}": "{count} seçildi • {size}",
    "Confirm Removal": "Kaldırma Onayı",
    "Packages to remove": "Kaldırılacak paketler",
    "{count} packages • {size}": "{count} paket • {size}",
    "Scanning leftovers…": "Kalıntılar taranıyor…",
    "These packages keep no extra files behind":
        "Bu paketler geride ek dosya bırakmıyor",
    "Back up and Remove": "Yedekle ve Kaldır",
    "Remove without Backup": "Yedeksiz Kaldır",
    "Choose where to save the backup": "Yedeğin kaydedileceği yeri seç",
    "Uninstall…": "Kaldır…",
    "Launch": "Çalıştır",
    "Copy package ID": "Paket kimliğini kopyala",
    "Delete leftover files…": "Kalıntı dosyalarını sil…",
    "Properties": "Özellikler",
    "The recorded install directory was not found. The game "
    "may have been moved or deleted.":
        "Kayıtlı kurulum dizini bulunamadı. Oyun taşınmış veya "
        "silinmiş olabilir.",
    "Additional game locations detected": "Ek oyun konumları bulundu",
    "Path": "Yol",
    "Reported size": "Bildirilen boyut",
    "This information comes from the Epic Games Launcher "
    "manifest, not a real disk scan.":
        "Bu bilgi Epic Games Launcher manifestinden alınmıştır, "
        "gerçek bir disk taraması değildir.",
    "These extra game locations are not removed by this removal.":
        "Bu ek oyun konumları Lutris kaldırma işlemiyle silinmez.",
    "Reported size (from Epic Games Launcher, not measured)":
        "Bildirilen boyut (Epic Games Launcher'dan, ölçülmedi)",
    "Detected through the Wine prefix of the Lutris entry "
    "\"{name}\" (Epic Games Launcher manifest).":
        "\"{name}\" Lutris kaydının Wine öneği üzerinden tespit edildi "
        "(Epic Games Launcher manifesti).",
    "Removing Epic games detected through a Lutris Wine "
    "prefix is not supported yet. Remove the Lutris entry "
    "itself if you want to clean up its Wine prefix.":
        "Lutris Wine öneği üzerinden tespit edilen Epic oyunlarının "
        "kaldırılması henüz desteklenmiyor. Wine öneğini temizlemek "
        "istiyorsan Lutris kaydının kendisini kaldır.",
    "The recorded install directory cannot currently be reached. "
    "The disk may not be connected, or the game may have been "
    "moved. If you continue, only the Lutris record will be "
    "removed — the game files will not be touched.":
        "Kayıtlı kurulum dizinine şu anda ulaşılamıyor. Disk bağlı "
        "olmayabilir veya oyun taşınmış olabilir. Devam edilirse "
        "yalnızca Lutris kaydı kaldırılacak; oyun dosyalarına "
        "dokunulmayacak.",
    "{name} has no launchable window": "{name} çalıştırılabilir pencereye sahip değil",
    "Selected apps have no launchable window":
        "Seçilen uygulamaların çalıştırılabilir penceresi yok",
    "Launching {name}…": "{name} başlatılıyor…",
    "Launching {count} apps…": "{count} uygulama başlatılıyor…",
    "Could not launch {name}": "{name} başlatılamadı",
    "Could not launch {name}: {detail}": "{name} başlatılamadı: {detail}",
    "Could not launch selected apps": "Seçilen uygulamalar başlatılamadı",
    "Create desktop shortcut": "Masaüstü kısayolu oluştur",
    "Desktop shortcut created for {name}": "{name} için masaüstü kısayolu oluşturuldu",
    "Desktop shortcut already exists for {name}": "{name} için masaüstü kısayolu zaten mevcut",
    "Desktop shortcuts already exist": "Masaüstü kısayolları zaten mevcut",
    "Created {count} desktop shortcuts": "{count} masaüstü kısayolu oluşturuldu",
    "{name} has no desktop entry to copy": "{name} kopyalanacak bir masaüstü girdisine sahip değil",
    "Selected apps have no desktop entry to copy":
        "Seçilen uygulamaların kopyalanacak masaüstü girdisi yok",
    "Could not create shortcut for {name}": "{name} için kısayol oluşturulamadı",
    "Could not create shortcuts for selected apps":
        "Seçilen uygulamalar için kısayol oluşturulamadı",
    "Copied: {text}": "Kopyalandı: {text}",
    "No action taken": "Hiçbir işlem yapılmadı",
    "Delete leftovers of {name}?": "{name} kalıntıları silinsin mi?",
    "Total: {size}": "Toplam: {size}",
    "Delete": "Sil",
    "Package ID": "Paket kimliği",
    "Version": "Sürüm",
    "Percent": "Yüzde",
    "Size": "Boyut",
    "Source": "Kaynak",
    "Repository": "Depo",
    "Publisher": "Yayıncı",
    "Installed": "Kurulum",
    "Location": "Konum",
    "Reason": "Neden",
    "Required by": "Bağımlı",
    "License": "Lisans",
    "Closed Source": "Kapalı Kaynak",
    "Category": "Kategori",
    "Explicit": "Elle kuruldu",
    "Dependency": "Bağımlılık",
    "Audio & Video": "Ses ve Görüntü",
    "Audio": "Ses",
    "Video": "Görüntü",
    "Development": "Geliştirme",
    "Education": "Eğitim",
    "Game": "Oyun",
    "Graphics": "Grafik",
    "Internet": "İnternet",
    "Office": "Ofis",
    "Science": "Bilim",
    "Settings": "Ayarlar",
    "System": "Sistem",
    "Utility": "Araç",
    "Description": "Açıklama",
    "Bulk application manager (this app)": "Toplu uygulama kaldırıcı (bu uygulama)",
    "Cache": "Önbellek",
    "App data": "Uygulama verileri",
    "State logs": "Durum kayıtları",
    "Flatpak data": "Flatpak verileri",
    "Snap data": "Snap verileri",
    "Installer file": "Kurulum dosyası",
    "Shortcut": "Kısayol",
    "Icon cache": "Simge önbelleği",
    "Registry entry": "Kayıt Defteri girdisi",
    "Android SDK": "Android SDK",
    "Filtering": "Filtreleme",
    "Clear All Filters": "Tümünü Temizle",
    "Select All": "Tümünü Seç",
    "Apply": "Uygula",
    "{letter} ({count} items)": "{letter} ({count} öğe)",
    "Updates": "Güncellemeler",
    "You are running the latest version.": "En güncel sürümü kullanıyorsun.",
    "Running version": "Çalışan sürüm",
    "Check for Updates": "Güncellemeleri Denetle",
    "Could not check for updates": "Güncellemeler denetlenemedi",
    "Please check your internet connection and try again.":
        "İnternet bağlantını kontrol edip tekrar dene.",
    "You are up to date": "Güncelsin",
    "PackWarden Update": "PackWarden Güncellemesi",
    "PackWarden {version} is ready": "PackWarden {version} hazır",
    "Current version: {version}": "Şu anki sürüm: {version}",
    "Details": "Ayrıntılar",
    "Release notes": "Güncelleme notları",
    "Update": "Güncelle",
    "Restart Now": "Şimdi Yeniden Başlat",
    "Close": "Kapat",
    "Downloading update…": "Güncelleme indiriliyor…",
    "Download finished.": "İndirme tamamlandı.",
    "Extracting…": "Arşiv açılıyor…",
    "Installing…": "Kuruluyor…",
    "Update installed.": "Güncelleme kuruldu.",
    "Update installed. Restart the app to use it.":
        "Güncelleme kuruldu. Kullanmak için uygulamayı yeniden başlat.",
    "Update cancelled.": "Güncelleme iptal edildi.",
    "Update failed: {error}": "Güncelleme başarısız: {error}",
    "Error: archive is empty.": "Hata: arşiv boş çıktı.",
    "Unused programs": "Kullanılmayan programlar",
    "Not used for": "Şu süredir kullanılmayanlar",
    "3 months": "3 ay",
    "6 months": "6 ay",
    "1 year": "1 yıl",
    "Custom": "Özel",
    "Custom (days)": "Özel (gün)",
    "Scanning programs…": "Programlar taranıyor…",
    "No unused programs found": "Kullanılmayan program bulunamadı",
    "Every scanned program was used within the threshold":
        "Taranan tüm programlar seçilen süre içinde kullanılmış",
    "Don't show again": "Bir daha gösterme",
    "Ignored ({count})": "Yoksayılanlar ({count})",
    "Show again": "Tekrar göster",
    "{name} won't be shown in the Unused programs list again":
        "{name} artık Kullanılmayan programlar listesinde gösterilmeyecek",
    "{name} will be shown in the Unused programs list again":
        "{name} tekrar Kullanılmayan programlar listesinde gösterilecek",
    "Undo": "Geri al",
    "No packages match": "Eşleşen paket yok",
    "Try a different search or source filter":
        "Farklı bir arama veya kaynak filtresi deneyin",
    "Unknown": "Bilinmiyor",
    "approximate": "yaklaşık",
    "{days} day ago": "{days} gün önce",
    "{days} days ago": "{days} gün önce",
    "{months} month ago": "{months} ay önce",
    "{months} months ago": "{months} ay önce",
    "{years} year ago": "{years} yıl önce",
    "{years} years ago": "{years} yıl önce",
    "Uninstall selected…": "Seçilenleri kaldır…",
    "Disk map": "Disk haritası",
    "{name} — {size} ({percent}%)": "{name} — {size} (%{percent})",
    "Other": "Diğer",
    "Native packages": "Yerel paketler",
    "Games": "Oyunlar",
    "Distribution-independent packages": "Dağıtımdan bağımsız paketler",
    "Manual installation": "Manuel kurulum",
    "Automatic Updates": "Otomatik Güncellemeler",
    "Automatically checks for a new version on startup and opens the "
    "update dialog when one is found":
        "Açılışta arkaplanda yeni sürüm olup olmadığını denetler, "
        "bulunursa güncelleme penceresini kendiliğinden açar",
    "PackWarden is a bulk application manager for Linux. It shows all "
    "the applications installed on your system in one window and lets "
    "you remove the ones you no longer need, cleanly and safely, on "
    "any distribution.":
        "PackWarden, Linux için toplu uygulama yöneticisidir. Sisteminde "
        "kurulu tüm uygulamaları tek pencerede gösterir ve artık ihtiyaç "
        "duymadıklarını her dağıtımda temiz ve güvenli şekilde kaldırmanı "
        "sağlar.",

    # --- 0.14.1: arka plan kullanım tespiti + Flatpak artık temizliği ---
    "Unused programs": "Kullanılmayan programlar",
    "Scanning programs…": "Programlar taranıyor…",
    "No unused programs found": "Kullanılmayan program bulunamadı",
    "Every scanned program was used within the threshold":
        "Taranan tüm programlar seçilen süre içinde kullanılmış",
    "{days} day ago": "{days} gün önce",
    "{months} month ago": "{months} ay önce",
    "{years} year ago": "{years} yıl önce",
    "Privacy": "Gizlilik",
    "Off by default. Fully local, no network access. Only a "
    "package id and a timestamp are stored, never process "
    "names or window titles.":
        "Varsayılan olarak kapalıdır. Her şey bu cihazda kalır, ağa erişim "
        "olmaz, süreç adı ya da pencere başlığı saklanmaz, yalnızca bir "
        "paket kimliği ve zaman damgası tutulur.",
    "Detect app usage in the background":
        "Arkaplanda uygulama kullanımını algıla",
    "Without this, app usage isn't updated while PackWarden is closed, "
    "so the Unused Programs list can be inaccurate":
        "Bu kapalıyken, PackWarden kapalı olduğu sürece uygulama "
        "kullanımı güncellenmez, bu da Kullanılmayan Programlar "
        "listesinin yanlış sonuçlar vermesine yol açabilir",
    "Background usage detection isn't available":
        "Arkaplanda kullanım algılama kullanılamıyor",
    "This needs PackWarden's own installer script. It isn't available "
    "for a Flatpak or distro-package install.":
        "Bu özellik PackWarden'ın kendi kurulum betiğini gerektiriyor. "
        "Flatpak veya dağıtım paketiyle yapılan kurulumlarda kullanılamaz.",
    "Enable background detection for more accurate results":
        "Daha doğru sonuçlar için Ayarlar'dan arka plan algılamayı aç",
    "Open Settings": "Ayarları Aç",
    "Could not change this setting": "Bu ayar değiştirilemedi",
    "Service unit not found — run install.sh to install PackWarden "
    "properly before enabling this.":
        "Servis birimi bulunamadı — bunu etkinleştirmeden önce "
        "PackWarden'ı install.sh ile düzgün kurman gerekiyor.",
    "Closed {count} running app(s) before removal":
        "Kaldırmadan önce {count} çalışan uygulama kapatıldı",
    "Installed apps were affected": "Kurulu uygulamalar etkilendi",
    "Cleaning up unused Flatpak data also removed these "
    "installed apps as a side effect. You may want to "
    "reinstall them:":
        "Kullanılmayan Flatpak verilerini temizlemek, yan etki olarak şu "
        "kurulu uygulamaları da kaldırdı. Yeniden kurmak isteyebilirsin:",
    "Bulk application manager (this app)":
        "Toplu uygulama kaldırıcı (bu uygulama)",
}


def _detect_lang() -> str:
    # Kullanıcı Ayarlar'dan dil seçtiyse o kazanır; "auto" sistem diline bakar
    try:
        from . import prefs
        chosen = prefs.get("language")
        if chosen in ("tr", "en"):
            return chosen
    except Exception:
        pass
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var)
        if value:
            return value.split(":")[0].split(".")[0].split("_")[0].lower()
    return "en"


_LANG = _detect_lang()


def _(text: str) -> str:
    if _LANG == "tr":
        return TR.get(text, text)
    return text


def current_language() -> str:
    """Arayüzün kullandığı ISO dil kodu (ör. 'tr', 'en', 'de')."""
    return _LANG
