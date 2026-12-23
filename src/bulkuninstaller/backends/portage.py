import os
import re
import shlex
import sys

from .. import host
from .base import Backend, Package

_VERSION_RE = re.compile(r"-(\d[^/]*)$")


class PortageBackend(Backend):
    """Gentoo, Funtoo."""

    id = "portage"
    display_name = "Portage"
    needs_root = True

    def is_available(self) -> bool:
        return host.command_exists("emerge")

    @staticmethod
    def _vdb_root() -> str:
        """Sıradan Gentoo'da paket veritabanı /var/db/pkg'dir. Portage'ın
        kendi EROOT tanımı `normalize_path(ROOT + EPREFIX)`'tir - ROOT
        özel bir çapraz derleme/stage kök dizini gösterebilir, EPREFIX
        ise Gentoo Prefix kurulumlarının (emerge'in KENDİSİ de dahil
        her şeyin kullanıcının ev dizini altında, sistem "/" dışında
        yaşadığı kurulumlar) kök önekidir - Prefix'in bootstrap/profil
        betikleri bunu ortam değişkeni olarak dışa aktarır. Bu ikisinin
        herhangi biri ayarlıysa sabit /var/db/pkg ya hiç bulunamaz, ya da
        (daha kötü) ilgisiz, BAŞKA bir kuruluma ait bir veritabanını
        tarayabilir. Her ikisi de boş/"/" ise (sıradan Gentoo) davranış
        tamamen aynı kalır."""
        root = os.environ.get("ROOT", "").rstrip("/")
        eprefix = os.environ.get("EPREFIX", "").rstrip("/")
        combined = f"{root}{eprefix}"
        return f"{combined}/var/db/pkg" if combined else "/var/db/pkg"

    def list_packages(self) -> list[Package]:
        vdb = self._vdb_root()
        quoted = shlex.quote(vdb)
        # Kurulu paket veritabanı: <vdb>/<kategori>/<ad-sürüm>/
        proc = host.run(
            ["sh", "-c", f"ls -d {quoted}/*/* 2>/dev/null"], timeout=120
        )
        if proc.returncode != 0:
            # Boş bir eşleşme de aynı dönüş koduyla sonuçlanır (sıradan,
            # gerçekten paketsiz bir sistemde beklenen durum) - yalnızca
            # dizinin KENDİSİ hiç yoksa (ör. ROOT yanlış/çözümlenemeyen
            # bir konum gösteriyor) bunu sessizce "0 paket" gibi
            # göstermek yerine açıkça bildiriyoruz.
            exists = host.run(["sh", "-c", f"[ -d {quoted} ]"], timeout=30)
            if exists.returncode != 0:
                print(
                    f"PackWarden: Portage paket veritabanı {vdb!r} "
                    "konumunda bulunamadı - ROOT ve/veya EPREFIX ortam "
                    "değişkenleri özel bir yapılandırma (Gentoo Prefix "
                    "veya çapraz kurulum) gösteriyor olabilir; paket "
                    "listesi bu yapılandırmada boş görünecek.",
                    file=sys.stderr,
                )
            return []

        rows = []
        for line in proc.stdout.splitlines():
            dir_path = line.rstrip("/")
            parts = dir_path.split("/")
            if len(parts) < 2:
                continue
            category, pkgver = parts[-2], parts[-1]
            match = _VERSION_RE.search(pkgver)
            if match:
                name = pkgver[: match.start()]
                version = match.group(1)
            else:
                name, version = pkgver, ""
            rows.append((dir_path, category, name, version))

        # SLOT: Gentoo'da aynı category/name'in birden fazla sürümü
        # (slotu) aynı anda kurulu kalabilir (ör. dev-lang/spidermonkey
        # hem :78 hem :115 ile) - version dizin adından geldiği için bu
        # satırlar birbirinden ayrı kalır, ama id yalnızca category/name
        # olduğundan İKİSİ DE AYNI id'yi üretirdi; kaldırma komutuna
        # slot'suz bir atom gidince emerge hangi slotu hedefleyeceğini
        # bilemez. SLOT bilgisi dizin ADINDA değil, dizinin İÇİNDEKİ ayrı
        # bir "SLOT" dosyasında tutulur (CONTENTS/CATEGORY/PF gibi diğer
        # VDB dosyalarıyla aynı yerde). Yalnızca GERÇEKTEN çakışan
        # (name_counts > 1) adlarda VE slot dosyası güvenilir biçimde
        # okunabildiğinde "category/name:slot" biçimine geçiliyor -
        # tek-slotlu sıradan paketlerin id'si hiç değişmiyor. Slot
        # okunamazsa/boşsa uydurma bir "ad:" kimliği ÜRETİLMİYOR - bu
        # satır eski (çakışan ama en azından var olan) haline düşer;
        # emerge'in slot'suz atomu nasıl çözümlediği (bkz. inceleme
        # raporu) bu turda değiştirilmiyor.
        name_counts: dict[str, int] = {}
        for _dir_path, category, name, _version in rows:
            candidate = f"{category}/{name}"
            name_counts[candidate] = name_counts.get(candidate, 0) + 1

        packages = []
        for dir_path, category, name, version in rows:
            candidate = f"{category}/{name}"
            display_id = candidate
            if name_counts[candidate] > 1:
                slot = self._read_slot(dir_path)
                if slot:
                    display_id = f"{candidate}:{slot}"
            try:
                # Paketin veritabanı kaydı emerge sırasında oluşturulur;
                # dizin mtime'ı kurulum zamanının en yakın karşılığı
                install_date = os.stat(dir_path).st_mtime
            except OSError:
                install_date = None
            packages.append(Package(
                id=display_id,
                name=display_id,
                version=version,
                size=0,
                description="",
                source=self.id,
                origin=category,
                install_date=install_date,
            ))
        return packages

    @staticmethod
    def _read_slot(dir_path: str) -> str:
        # SLOT dosyası bazen "0/4" gibi bir alt-slot de içerebilir - bu
        # ayrıca YORUMLANMAYA/BÖLÜNMEYE çalışılmıyor, dosyanın içeriği
        # ham hâliyle kullanılıyor. Bunu kendimiz ayrıştırıp yanlış
        # kısaltırsak (doğrulamadan) yanlış bir atom üretme riski
        # taşırdı - emerge zaten "slot/alt-slot" söz dizimini kendi atom
        # biçiminde destekliyor.
        try:
            with open(
                os.path.join(dir_path, "SLOT"), encoding="utf-8", errors="replace"
            ) as f:
                return f.read().strip()
        except OSError:
            return ""

    def remove_argv(self, ids: list[str]) -> list[str]:
        return ["emerge", "--unmerge", "--ask=n"] + ids
