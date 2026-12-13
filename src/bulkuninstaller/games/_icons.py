"""Uzak kapak/simge görsellerini yerel diske indirip önbelleğe alır.

Yalnızca gerçek yerel ikonu olmayan kaynaklar (ör. Heroic/Epic) için;
Steam gibi zaten yerelde önbelleklenmiş ikonu olan kaynaklar bunu hiç
kullanmaz. İndirme başarısız olursa (çevrimdışı, zaman aşımı vb.)
sessizce None döner — çağıran genel simgeye düşer.

Bu modül ayrıca `_extract_exe_icon()`/`_largest_png()`'yi de barındırır:
bir Windows .exe'sinin KENDİ gömülü PE ikon kaynağını güvenli biçimde
çıkarma mantığı - ilk olarak Faz 6H'de `lutris_epic.py` içinde yazıldı,
Heroic Epic'in de AYNI mekanizmaya (kendi `install_path`/`executable`
alanlarıyla) ihtiyaç duyması üzerine buraya (zaten `cached_icon()`'un
da barındığı paylaşılan ikon modülüne) taşındı - kod TEKRAR YAZILMADI,
olduğu gibi taşındı.
"""

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request

from ._safety import is_within

_CACHE_DIR = os.path.expanduser("~/.cache/bulkuninstaller/game-icons")
_SUBPROCESS_TIMEOUT = 10  # saniye - wrestool/icotool icin cok comert bir ust sinir
_ICOTOOL_SIZE_RE = re.compile(r"_(\d+)x(\d+)x\d+\.png$")


def _is_downloadable_url(url: str) -> bool:
    """url, GERÇEKTEN ağdan indirilebilir bir http(s) adresi mi?

    `url`, Heroic'in KENDİ store_cache/*.json önbelleğinden geliyor -
    bu dosya kurcalanırsa (ya da bir sonraki Heroic sürümü başka bir
    alan eklerse) `urllib.request.urlopen()` `file://`/`ftp://` gibi
    şemaları da sessizce kabul eder - `file://` özellikle, yerel bir
    dosyanın içeriğini (örn. ~/.ssh/id_rsa) önbellek dizinine KOPYALAYAN
    bir okuma gadget'ına dönüşebilir (canlı doğrulandı). `str.startswith`
    yerine `urllib.parse.urlparse` kullanılıyor - böylece şema büyük/
    küçük harf (`HTTPS://` gibi) ve eksik host (`http://` ile başlayıp
    hiç host içermeyen bozuk bir değer) durumları da doğru ele alınır."""
    if not url:
        return False
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


def cached_icon(url: str, timeout: int = 4) -> str | None:
    if not _is_downloadable_url(url):
        return None

    ext = os.path.splitext(url.split("?")[0])[1] or ".jpg"
    digest = hashlib.sha256(url.encode()).hexdigest()
    path = os.path.join(_CACHE_DIR, digest + ext)
    if os.path.isfile(path):
        return path

    try:
        os.makedirs(_CACHE_DIR, exist_ok=True)
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = resp.read()
        with open(path, "wb") as f:
            f.write(data)
    except Exception:
        return None
    return path


def _largest_png(directory: str, names: list[str]) -> str:
    """icotool'un ürettiği birden fazla çözünürlükten EN BÜYÜĞÜNÜ seçer.
    icotool dosya adına çözünürlüğü gömüyor (ör. "..._256x256x32.png",
    bu makinede canlı doğrulandı) - bu, dosya boyutuna göre tahmin
    etmekten daha güvenilir; adı beklenen biçimde değilse (ör. gelecekte
    icotool'un sürümü değişirse) dosya boyutuna düşülür."""
    def size_key(name: str) -> int:
        match = _ICOTOOL_SIZE_RE.search(name)
        if match:
            return int(match.group(1)) * int(match.group(2))
        try:
            return os.path.getsize(os.path.join(directory, name))
        except OSError:
            return 0
    return max(names, key=size_key)


def _extract_exe_icon(host_path: str, launch_executable: str | None) -> str:
    """Bir oyunun KENDİ .exe'sinden (launcher'ın bildirdiği gerçek
    çalıştırılabilir ad - klasördeki "ilk .exe" ASLA tahmin edilmez)
    gömülü PE ikon kaynağını çıkarır. Lutris Epic (`LaunchExecutable`,
    Epic manifestinden) ve Heroic Epic (`executable`, legendary'nin
    installed.json'ından) AYNI imzayla bu fonksiyonu paylaşır.

    `wrestool`/`icotool` (icoutils paketi) sistemde KURULU DEĞİLSE, exe
    bulunamıyorsa/kurulum klasörünün DIŞINDAYSA (bkz. _safety.py:
    is_within - launcher'dan gelen, güvenilmeyen bir ad, os.path.join'in
    mutlak-yol-sessizce-yutma tuzağına karşı HER ZAMAN bu kontrolden
    geçirilir), ya da çıkarmanın herhangi bir adımı başarısız olursa
    "" döner - exe HİÇBİR KOŞULDA ÇALIŞTIRILMAZ, yalnızca wrestool/
    icotool ile PE kaynak tablosu PASİF olarak okunur. Çıkarılan ikon,
    oyunun KENDİ klasörüne değil, PackWarden'ın paylaşılan ikon
    önbelleğine (`_CACHE_DIR`) yazılır."""
    if not launch_executable:
        return ""
    if shutil.which("wrestool") is None or shutil.which("icotool") is None:
        return ""

    exe_path = os.path.join(host_path, launch_executable)
    if not is_within(exe_path, host_path):
        return ""
    real_exe = os.path.realpath(exe_path)
    if not os.path.isfile(real_exe):
        return ""

    cache_key = hashlib.sha256(real_exe.encode()).hexdigest()
    cached_path = os.path.join(_CACHE_DIR, f"{cache_key}.png")
    if os.path.isfile(cached_path):
        return cached_path

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            extract = subprocess.run(
                ["wrestool", "-x", "-t14", "-o", tmp_dir, real_exe],
                capture_output=True, timeout=_SUBPROCESS_TIMEOUT,
            )
            if extract.returncode != 0:
                return ""
            ico_files = sorted(
                name for name in os.listdir(tmp_dir) if name.endswith(".ico")
            )
            if not ico_files:
                return ""

            convert = subprocess.run(
                ["icotool", "-x", os.path.join(tmp_dir, ico_files[0]), "-o", tmp_dir],
                capture_output=True, timeout=_SUBPROCESS_TIMEOUT,
            )
            if convert.returncode != 0:
                return ""
            png_files = [
                name for name in os.listdir(tmp_dir) if name.endswith(".png")
            ]
            if not png_files:
                return ""

            best = _largest_png(tmp_dir, png_files)
            os.makedirs(_CACHE_DIR, exist_ok=True)
            shutil.copyfile(os.path.join(tmp_dir, best), cached_path)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return cached_path
