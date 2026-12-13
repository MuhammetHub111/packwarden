"""Wine önekleri (prefix) içindeki sürücü harfi bağlarının (dosdevices/)
güvenli biçimde okunması ve sınıflandırılması.

Neden gerekli: Lutris/Heroic üzerinden Wine içinde çalışan bir yükleyici
(ör. Epic Games Launcher), kendi "kurulum dizini" olarak Wine'ın
sürücü harfleriyle eşlenmiş HERHANGİ bir host yolunu kullanabilir
(ör. "W:\\D\\Oyun" -> "/mnt/D/Oyun"). Bu makinede canlı doğrulandı:
`dosdevices/w:` "/mnt"e sembolik bağlanıyor ve gerçek bir Epic
manifest'i ("InstallLocation": "W:\\D\\123\\AmongUs") bu harfle,
Lutris'in pga.db'sindeki tek `directory` kaydının tamamen dışında,
ayrı bir fiziksel diskte duran gerçek bir oyunu işaret ediyordu.

Bu modül SADECE tespit/sınıflandırma sağlar - hiçbir silme/değiştirme
işlemi yapmaz ve hiçbir mevcut backend'i etkilemez. Kritik tasarım
kuralı: bir sürücü haritasının (ör. "w: -> /mnt") KENDİ cihazına asla
güvenilmez - asıl ilgilenilen somut, nihai yol (leaf path, ör.
"/mnt/D/123/AmongUs") HER ZAMAN kendi stat() sonucuna göre
sınıflandırılır, çünkü sürücü kökünün altında ayrıca bağlanmış
(mount) başka bir disk/bölüm olabilir.

Güvenlik mantığı tekrar YAZILMAZ: kritik dizin kara listesi için
`_safety.is_critical()` doğrudan kullanılır - burada ayrı, farklılaşan
bir kopyası tutulmaz.

Platforma bağlı not: `rmtree_is_toctou_safe()`, `shutil.rmtree`'nin bu
platformda sembolik-bağ-değiştirme (TOCTOU) saldırılarına karşı
dayanıklı, fd-tabanlı uygulamayı kullanıp kullanmadığını bildirir. Bu
makinede (Linux, dir_fd destekli) `True` - ama bu DEĞER platforma
göre değişir, asla sabit `True` varsayılmamalı.
"""

import os
import shutil
from enum import Enum

from ._safety import is_critical


class MappingKind(Enum):
    """classify_path()'in dönebileceği sınıflandırmalar."""

    MISSING = "missing"  # yol yok ya da erişilemiyor (stat/realpath hatası)
    ROOT = "root"  # tam olarak "/" - her zaman hariç tutulur (örn. "z:")
    CRITICAL = "critical"  # _safety.is_critical() - ev dizini/XDG klasörleri/sistem kökleri
    SAME_DEVICE = "same_device"  # prefix ile aynı st_dev
    EXTERNAL = "external"  # prefix'ten FARKLI st_dev - başka disk/bölüm


def is_wine_prefix(path: str) -> bool:
    """path gerçek bir Wine öneki mi? (dosdevices/ ve drive_c/ varlığı
    yeterli - her gerçek Wine önekinde ikisi de olur, ek bir ağır
    kontrole gerek yok)."""
    return os.path.isdir(os.path.join(path, "dosdevices")) and os.path.isdir(
        os.path.join(path, "drive_c")
    )


def _own_device(path: str) -> tuple[str, int] | None:
    """path'in KENDİSİNİN (gerekirse realpath ile çözülmüş) gerçek
    yolu ve st_dev'i. dosdevices taramasından tamamen bağımsız bir
    soru - "bu dizin hangi cihazda oturuyor" - bu yüzden sürücü
    haritası sınıflandırmasıyla asla karıştırılmamalı (bkz. modül
    docstring'i). Yol yoksa/erişilemiyorsa None döner; çağıran bunu
    "sınıflandırma yapılamaz" olarak ele almalı."""
    try:
        real = os.path.realpath(path)
        return real, os.stat(real).st_dev
    except (OSError, ValueError):
        return None


def _resolve_symlink_target(link_path: str) -> str:
    """Bir dosdevices sembolik bağının HAM (bir sıçramalık) hedefini,
    CWD'ye değil, bağın kendi dizinine (dosdevices/) göre çözer - göreli
    bir hedef (ör. "../drive_c") her zaman bağın bulunduğu dizine
    eklenir, süreç çalışma dizinine değil."""
    target = os.readlink(link_path)
    if not os.path.isabs(target):
        target = os.path.join(os.path.dirname(link_path), target)
    return os.path.normpath(target)


def list_drive_mappings(prefix_path: str) -> dict[str, str]:
    """prefix_path/dosdevices/* içindeki her sembolik bağ için
    harf -> nihai, mümkün olduğunca realpath ile çözülmüş mutlak host
    yolu eşlemesi döner. Hiçbir sınıflandırma yapmaz (bkz. classify_path).

    Bozuk bağlar, döngüler ya da erişim hataları sessizce atlanır -
    tek bir bozuk girdi taramanın tamamını çökertmemeli. dosdevices/
    dizini yoksa boş sözlük döner (Wine öneki değilse ya da bozuksa)."""
    dosdevices = os.path.join(prefix_path, "dosdevices")
    mappings: dict[str, str] = {}
    try:
        entries = os.listdir(dosdevices)
    except OSError:
        return mappings
    for entry in entries:
        link_path = os.path.join(dosdevices, entry)
        if not os.path.islink(link_path):
            continue
        try:
            one_hop = _resolve_symlink_target(link_path)
            final = os.path.realpath(one_hop)
        except (OSError, ValueError):
            continue
        mappings[entry] = final
    return mappings


def classify_path(prefix_dev: int, leaf_path: str) -> MappingKind:
    """leaf_path - asıl ilgilenilen NİHAİ, somut yol (bir sürücü
    harfinin kökü DEĞİL; ör. "/mnt/D/123/AmongUs") - prefix_dev'e
    (prefix'in KENDİ st_dev'i, bkz. _own_device) göre nasıl
    sınıflandırılmalı?

    Sıra kasıtlı: önce "yok/erişilemiyor" (MISSING), sonra kök eşlemesi
    (ROOT) ve kritik dizin (CRITICAL) kontrolleri - st_dev
    KARŞILAŞTIRMASINDAN ÖNCE. Böylece "/" ya da ev dizini gibi bir yol,
    hangi cihazda olduğuna bakılmaksızın asla EXTERNAL/SAME_DEVICE
    olarak "güvenli bir oyun konumu adayı" gibi görünmez."""
    try:
        real = os.path.realpath(leaf_path)
    except (OSError, ValueError):
        return MappingKind.MISSING
    # ROOT/CRITICAL, bir varlık (existence) sorusu değil, bir KİMLİK
    # sorusudur - "/" her zaman vardır, is_critical() de salt path
    # dizesine bakar - bu yüzden ikisi de os.path.exists()/os.stat()
    # çağrılmadan ÖNCE sonuçlanır (exists() kendi içinde os.stat()
    # kullandığı için, sıra sadece st_dev karşılaştırmasını değil,
    # HER TÜRLÜ stat çağrısını bu iki durumun önüne koyar).
    if real == os.path.sep:
        return MappingKind.ROOT
    if is_critical(real):
        return MappingKind.CRITICAL
    if not os.path.exists(real):
        return MappingKind.MISSING
    try:
        dev = os.stat(real).st_dev
    except OSError:
        return MappingKind.MISSING
    return MappingKind.SAME_DEVICE if dev == prefix_dev else MappingKind.EXTERNAL


def rmtree_is_toctou_safe() -> bool:
    """`shutil.rmtree`'nin bu platformda sembolik-bağ-değiştirme
    (TOCTOU) saldırılarına dayanıklı, fd-tabanlı uygulamayı kullanıp
    kullanmadığı. Bu makinede True olduğu canlı doğrulandı (Linux,
    dir_fd destekli) - ama bu bir PLATFORM özelliğidir, sabit True
    varsayılmamalı; ileride silme mantığını sertleştiren kod (Faz 4)
    bu değere göre ek bir ön-kontrol eklemeyi değerlendirmeli."""
    return shutil.rmtree.avoids_symlink_attacks
