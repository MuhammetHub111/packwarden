"""install.sh: Python/GTK4/libadwaita/GI-Cairo bağımlılık kontrolü.

Gerçek bir Kubuntu kullanıcı raporunda doğrulandı: `python3-gi`/GTK4/
libadwaita kurulu olsa bile, Debian ailesinde `python3-gi-cairo`
(PyGObject'in `cairo.Context` <-> GObject-Introspection köprüsü) AYRI,
zorunlu olmayan bir pakettir - eksikken `packagetable.py`'nin her çizim
çağrısı (`PangoCairo.create_layout(cr)`, `Gdk.cairo_set_source_pixbuf`)
GI sınırında başarısız olur: ana paket listesi boş/çizilmemiş görünür,
ama veri modeli ve fare etkileşimi (hover) etkilenmeden çalışmaya devam
eder - çünkü bunlar cairo'ya hiç dokunmaz. Arch'ta bu köprü
`python-gobject` paketinin İÇİNDE geldiği için (pacman -Ql ile
doğrulandı) bu makinede hiç görülmedi; bu yüzden kontrol yalnızca
Debian satırına `python3-gi-cairo` ekliyor, Arch/Fedora satırlarına
dokunmuyor.

Bu testler install.sh'ın GERÇEK, o anki bağımlılık kontrol bloğunu
(dosyadan doğrudan ayrıştırılarak) gerçek bir `sh` ile çalıştırır -
sahte/kopyalanmış bir kod parçası değil. Gerçek python3/GTK4/cairo hiç
gerekmez - PATH'e sahte bir `python3` ikilisi eklenerek gölgelenir, bu
yüzden GTK kurulu olmayan bare bir sandbox'ta bile çalışır.

Çalıştırma (GTK gerekmez, bare sandbox'ta çalışır):
    PYTHONPATH=src python3 -m unittest tests.test_install_sh_dependency_check -v
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = ROOT / "install.sh"


def _extract_dependency_check_block() -> str:
    """install.sh'taki Python/GTK4/libadwaita/GI-Cairo bağımlılık kontrol
    bloğunun (`if ! python3 -c "..." ...; then ... fi`) GERÇEK, o anki
    gövdesini doğrudan dosyadan ayrıştırır - testin kendisi, dosyada ne
    varsa onu test eder, elle kopyalanmış bir kopyayı değil."""
    text = INSTALL_SH.read_text(encoding="utf-8")
    marker = 'if ! python3 -c "\n'
    start = text.index(marker)
    end = text.index("\nfi\n", start) + len("\nfi\n")
    return text[start:end]


def _fake_python_dir(tmp: str, exit_code: int) -> str:
    """Gerçek python3'ü PATH'te GÖLGELEYEN sahte bir ikili - gerçek
    GTK4/libadwaita/cairo hiç kurulu olmasa bile, verilen çıkış koduyla
    (var/yok senaryosunu simüle ederek) döner."""
    fake_bin = os.path.join(tmp, "fakepython")
    os.makedirs(fake_bin, exist_ok=True)
    script_path = os.path.join(fake_bin, "python3")
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(f"#!/bin/sh\nexit {exit_code}\n")
    os.chmod(script_path, 0o755)
    return fake_bin


def _run_dependency_check(exit_code: int, tmp: str) -> subprocess.CompletedProcess:
    """Gerçek bağımlılık kontrol bloğunu, verilen `exit_code`'u dönen
    sahte bir `python3` ile çalıştırır. Blok başarıyla geçerse (exit 0)
    akışın GERÇEKTEN devam ettiğini kanıtlamak için bloğun hemen
    ardından bir işaret satırı basılır - bu, install.sh'ın kendisinde
    yok, sadece bu testin akışı doğrulamak için eklediği bir iz."""
    block = _extract_dependency_check_block()
    driver = block + "\necho REACHED_AFTER_CHECK\n"
    fake_python = _fake_python_dir(tmp, exit_code)
    env = dict(os.environ)
    env["PATH"] = fake_python + os.pathsep + env.get("PATH", "")
    return subprocess.run(
        ["sh", "-c", driver], capture_output=True, text=True, env=env, timeout=10,
    )


class SuccessfulDependencyCheckTests(unittest.TestCase):
    """Tüm bağımlılıklar (Gtk4, libadwaita, GI-Cairo köprüsü) mevcutken
    - sahte python3'ün exit 0 dönmesiyle simüle edilir - kurulum akışı
    hatasız devam etmeli."""

    def test_all_dependencies_present_continues_without_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = _run_dependency_check(exit_code=0, tmp=tmp)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("REACHED_AFTER_CHECK", result.stdout)
        self.assertEqual(result.stderr.strip(), "")


class MissingDependencyFailsCleanlyTests(unittest.TestCase):
    """Bir bağımlılık (ör. GI-Cairo köprüsü) eksikken - sahte python3'ün
    exit 1 dönmesiyle simüle edilir - kurulum akışı anlaşılır bir hata
    mesajıyla, devam etmeden durmalı."""

    def setUp(self):
        self.tmp_ctx = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_ctx.cleanup)
        self.result = _run_dependency_check(exit_code=1, tmp=self.tmp_ctx.name)

    def test_script_exits_with_nonzero_status(self):
        self.assertNotEqual(self.result.returncode, 0)

    def test_does_not_continue_past_the_check(self):
        self.assertNotIn("REACHED_AFTER_CHECK", self.result.stdout)

    def test_error_message_mentions_the_gi_cairo_bridge(self):
        self.assertIn("GI-Cairo", self.result.stderr)

    def test_debian_line_recommends_python3_gi_cairo(self):
        lines = self.result.stderr.splitlines()
        debian_line = next((line for line in lines if "Debian:" in line), None)
        self.assertIsNotNone(debian_line, self.result.stderr)
        self.assertIn("python3-gi-cairo", debian_line)

    def test_arch_line_does_not_mention_python3_gi_cairo(self):
        # Arch'ta GI-Cairo köprüsü python-gobject paketinin İÇİNDE
        # geliyor (pacman -Ql python-gobject ile doğrulandı) - ayrı bir
        # paket önerisi eklenmemeli, satır olduğu gibi kalmalı.
        lines = self.result.stderr.splitlines()
        arch_line = next((line for line in lines if "Arch:" in line), None)
        self.assertIsNotNone(arch_line, self.result.stderr)
        self.assertNotIn("python3-gi-cairo", arch_line)
        self.assertIn("python-gobject", arch_line)

    def test_fedora_line_is_unchanged(self):
        # Fedora'da bu ayrımın var olup olmadığı doğrulanmadığı için
        # bilerek dokunulmadı - satır eskisiyle birebir aynı kalmalı.
        lines = self.result.stderr.splitlines()
        fedora_line = next((line for line in lines if "Fedora:" in line), None)
        self.assertIsNotNone(fedora_line, self.result.stderr)
        self.assertNotIn("python3-gi-cairo", fedora_line)
        self.assertIn("python3-gobject", fedora_line)


class DependencyCheckBlockContentTests(unittest.TestCase):
    """Alt süreç çalıştırmaya hiç gerek kalmadan, bloğun GERÇEKTEN
    GI-Cairo köprüsünü (ve mevcut Gtk4/libadwaita kontrolünü) denediğini
    doğrudan metin üzerinden doğrular - yukarıdaki subprocess tabanlı
    testlerin üstüne ek bir güvence katmanı."""

    def test_block_actually_probes_the_cairo_gi_bridge(self):
        block = _extract_dependency_check_block()
        self.assertIn("import cairo", block)
        self.assertIn("PangoCairo.create_layout", block)

    def test_block_still_checks_gtk4_and_libadwaita(self):
        block = _extract_dependency_check_block()
        self.assertIn("gi.require_version('Gtk', '4.0')", block)
        self.assertIn("gi.require_version('Adw', '1')", block)


if __name__ == "__main__":
    unittest.main()
