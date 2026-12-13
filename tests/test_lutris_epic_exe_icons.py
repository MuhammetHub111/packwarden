"""games/_icons.py:_extract_exe_icon() - Faz 6H: oyunun KENDİ .exe'sinden
gömülü PE ikon kaynağının (`icoutils`: `wrestool`+`icotool`) güvenli
biçimde çıkarılması - 1. öncelik katmanı, Heroic/Epic katalog görselinden
(Faz 6F, 2. katman) ÖNCE denenir. Bu fonksiyon artık `lutris_epic.py`'de
DEĞİL, `_icons.py`'de - Heroic Epic'in de aynı mekanizmayı paylaşması
için taşındı (davranış/imza DEĞİŞMEDİ, sadece konum). `lutris_epic.py`
bu testlerde hâlâ `lutris_epic._extract_exe_icon` olarak çağrılıyor
çünkü modül onu kendi isim alanına içe aktarıyor (`from ._icons import
_extract_exe_icon, ...`) - gereksiz bir API değişikliği yapılmadı.

`shutil.which`/`subprocess.run` TAMAMEN mock'lanıyor - bu testler
`icoutils`'in bu test makinesinde kurulu olup OLMAMASINDAN TAMAMEN
BAĞIMSIZ, her zaman aynı sonucu vermeli. Gerçek wrestool/icotool
davranışı (bu makinede canlı doğrulandı: Among Us.exe ve
MinutesTillDawn.exe'den gerçek, kare, 256x256 ikonlar başarıyla
çıkarıldı) ayrıca, bu dosyanın DIŞINDA, elle test edildi.

EXE HİÇBİR KOŞULDA ÇALIŞTIRILMAZ - subprocess.run çağrıları HER ZAMAN
argüman LİSTESİYLE (shell=True YOK), ve sadece wrestool/icotool'u
çağırıyor, exe'nin kendisini değil.

Çalıştırma (GTK zinciri üzerinden geldiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_lutris_epic_exe_icons -v
"""

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import _icons, lutris_epic  # noqa: E402


def _fake_tool_paths():
    """shutil.which()'in HER İKİ aracı da "kurulu" göstermesi için."""
    return lambda name: f"/usr/bin/{name}" if name in ("wrestool", "icotool") else None


def _fake_subprocess_run(ico_name="icon.ico", png_name="icon_1_256x256x32.png",
                          wrestool_ok=True, icotool_ok=True,
                          png_content=b"\x89PNGfakedata"):
    """Gerçek wrestool/icotool'un dosya-yazma YAN ETKİSİNİ simüle eder -
    çağıranın `os.listdir(tmp_dir)` ile bulacağı dosyaları GERÇEKTEN
    (geçici dizine) yazar, tıpkı gerçek araçlar gibi."""
    def run(args, capture_output=True, timeout=None):
        assert isinstance(args, list)  # ASLA bir shell string DEĞİL
        if args[0] == "wrestool":
            out_dir = args[args.index("-o") + 1]
            if wrestool_ok and ico_name:
                with open(os.path.join(out_dir, ico_name), "wb") as f:
                    f.write(b"sahte ico baytlari")
            return subprocess.CompletedProcess(args, 0 if wrestool_ok else 1)
        if args[0] == "icotool":
            out_dir = args[args.index("-o") + 1]
            if icotool_ok and png_name:
                with open(os.path.join(out_dir, png_name), "wb") as f:
                    f.write(png_content)
            return subprocess.CompletedProcess(args, 0 if icotool_ok else 1)
        raise AssertionError(f"beklenmeyen komut: {args}")
    return run


class ExeIconExtractionTestsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache_dir = os.path.join(self.tmp.name, "icon-cache")
        self.cache_patcher = mock.patch.object(_icons, "_CACHE_DIR", self.cache_dir)
        self.cache_patcher.start()
        self.addCleanup(self.cache_patcher.stop)

    def _make_game(self, exe_name="Game.exe"):
        host_path = os.path.join(self.tmp.name, "install")
        os.makedirs(host_path)
        with open(os.path.join(host_path, exe_name), "wb") as f:
            f.write(b"PE\x00\x00 sahte exe icerigi")
        return host_path


class SuccessfulExtractionTests(ExeIconExtractionTestsBase):
    def test_icon_is_extracted_and_copied_into_packwarden_s_own_cache(self):
        host_path = self._make_game("Among Us.exe")
        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run", side_effect=_fake_subprocess_run()):
            icon_path = lutris_epic._extract_exe_icon(host_path, "Among Us.exe")
        self.assertTrue(icon_path)
        self.assertTrue(icon_path.startswith(self.cache_dir))
        self.assertTrue(os.path.isfile(icon_path))
        with open(icon_path, "rb") as f:
            self.assertEqual(f.read(), b"\x89PNGfakedata")

    def test_the_largest_resolution_png_is_chosen(self):
        host_path = self._make_game("Game.exe")

        def run(args, capture_output=True, timeout=None):
            if args[0] == "wrestool":
                out_dir = args[args.index("-o") + 1]
                with open(os.path.join(out_dir, "icon.ico"), "wb") as f:
                    f.write(b"x")
                return subprocess.CompletedProcess(args, 0)
            if args[0] == "icotool":
                out_dir = args[args.index("-o") + 1]
                for name, content in (
                    ("g_1_16x16x32.png", b"kucuk"),
                    ("g_2_256x256x32.png", b"BUYUK-SECILMELI"),
                    ("g_3_48x48x32.png", b"orta"),
                ):
                    with open(os.path.join(out_dir, name), "wb") as f:
                        f.write(content)
                return subprocess.CompletedProcess(args, 0)
            raise AssertionError

        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run", side_effect=run):
            icon_path = lutris_epic._extract_exe_icon(host_path, "Game.exe")
        with open(icon_path, "rb") as f:
            self.assertEqual(f.read(), b"BUYUK-SECILMELI")

    def test_result_is_cached_second_call_does_not_invoke_subprocess_again(self):
        host_path = self._make_game("Game.exe")
        call_count = 0

        def counting_run(args, capture_output=True, timeout=None):
            nonlocal call_count
            call_count += 1
            return _fake_subprocess_run()(args, capture_output, timeout)

        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run", side_effect=counting_run):
            first = lutris_epic._extract_exe_icon(host_path, "Game.exe")
            calls_after_first = call_count
            second = lutris_epic._extract_exe_icon(host_path, "Game.exe")

        self.assertEqual(first, second)
        self.assertEqual(call_count, calls_after_first)  # ikinci cagriya HIC yeni subprocess yok


class PriorityOrderTests(ExeIconExtractionTestsBase):
    def test_exe_icon_is_preferred_over_catalog_icon_when_both_available(self):
        host_path = self._make_game("Game.exe")
        epic_library = {
            "app-x": {"art_square": "https://cdn1.epicgames.com/x.jpg", "developer": ""},
        }
        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run", side_effect=_fake_subprocess_run()), \
             mock.patch.object(lutris_epic, "cached_icon") as mocked_catalog:
            icon_path = lutris_epic._resolve_icon_path(
                "app-x", host_path, "Game.exe", epic_library
            )
        self.assertTrue(icon_path)
        mocked_catalog.assert_not_called()  # 1. katman basarili oldugu icin 2.ye HIC inilmedi

    def test_falls_back_to_catalog_icon_when_exe_icon_unavailable(self):
        host_path = self._make_game("Game.exe")
        epic_library = {
            "app-x": {"art_square": "https://cdn1.epicgames.com/x.jpg", "developer": ""},
        }
        with mock.patch("shutil.which", return_value=None), \
             mock.patch.object(lutris_epic, "cached_icon", return_value="/cache/catalog.jpg") as mocked:
            icon_path = lutris_epic._resolve_icon_path(
                "app-x", host_path, "Game.exe", epic_library
            )
        self.assertEqual(icon_path, "/cache/catalog.jpg")
        mocked.assert_called_once_with("https://cdn1.epicgames.com/x.jpg")

    def test_falls_back_to_blank_when_neither_tier_has_anything(self):
        host_path = self._make_game("Game.exe")
        with mock.patch("shutil.which", return_value=None):
            icon_path = lutris_epic._resolve_icon_path("app-x", host_path, "Game.exe", {})
        self.assertEqual(icon_path, "")


class ToolAvailabilityTests(ExeIconExtractionTestsBase):
    def test_missing_wrestool_falls_back_without_calling_subprocess(self):
        host_path = self._make_game("Game.exe")
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("subprocess.run") as mocked_run:
            icon_path = lutris_epic._extract_exe_icon(host_path, "Game.exe")
        self.assertEqual(icon_path, "")
        mocked_run.assert_not_called()

    def test_missing_icotool_only_also_falls_back(self):
        host_path = self._make_game("Game.exe")
        with mock.patch(
            "shutil.which",
            side_effect=lambda name: "/usr/bin/wrestool" if name == "wrestool" else None,
        ), mock.patch("subprocess.run") as mocked_run:
            icon_path = lutris_epic._extract_exe_icon(host_path, "Game.exe")
        self.assertEqual(icon_path, "")
        mocked_run.assert_not_called()

    def test_no_launch_executable_returns_blank_without_any_tool_check(self):
        host_path = self._make_game("Game.exe")
        with mock.patch("shutil.which") as mocked_which:
            icon_path = lutris_epic._extract_exe_icon(host_path, None)
        self.assertEqual(icon_path, "")
        mocked_which.assert_not_called()


class SecurityTests(ExeIconExtractionTestsBase):
    """LaunchExecutable, manifestten gelen GÜVENİLMEYEN bir veri -
    kurulum klasörünün dışına çıkmaya çalışırsa reddedilmeli."""

    def test_path_traversal_with_relative_dotdot_is_rejected(self):
        host_path = self._make_game("Game.exe")
        outside_marker = os.path.join(self.tmp.name, "disaridaki_dosya.txt")
        with open(outside_marker, "w") as f:
            f.write("burada olmamaliydi")
        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run") as mocked_run:
            icon_path = lutris_epic._extract_exe_icon(
                host_path, "../disaridaki_dosya.txt"
            )
        self.assertEqual(icon_path, "")
        mocked_run.assert_not_called()  # disari cikan bir yol icin HIC calistirilmadi

    def test_absolute_path_launch_executable_is_rejected(self):
        # os.path.join'in "ikinci parca mutlaksa ilkini yok sayar" tuzagi -
        # is_within() bunu yakalamali.
        host_path = self._make_game("Game.exe")
        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run") as mocked_run:
            icon_path = lutris_epic._extract_exe_icon(host_path, "/etc/passwd")
        self.assertEqual(icon_path, "")
        mocked_run.assert_not_called()

    def test_exe_is_never_executed_only_wrestool_icotool_are(self):
        host_path = self._make_game("Game.exe")
        executed = []

        def spying_run(args, capture_output=True, timeout=None):
            executed.append(args[0])
            return _fake_subprocess_run()(args, capture_output, timeout)

        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run", side_effect=spying_run):
            lutris_epic._extract_exe_icon(host_path, "Game.exe")
        self.assertEqual(set(executed), {"wrestool", "icotool"})
        self.assertNotIn(os.path.join(host_path, "Game.exe"), executed)


class FailureModeTests(ExeIconExtractionTestsBase):
    def test_missing_exe_file_falls_back(self):
        host_path = os.path.join(self.tmp.name, "install")
        os.makedirs(host_path)  # exe hic olusturulmadi
        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run") as mocked_run:
            icon_path = lutris_epic._extract_exe_icon(host_path, "Game.exe")
        self.assertEqual(icon_path, "")
        mocked_run.assert_not_called()

    def test_wrestool_failure_exit_code_falls_back_without_crashing(self):
        host_path = self._make_game("Game.exe")
        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run", side_effect=_fake_subprocess_run(wrestool_ok=False)):
            icon_path = lutris_epic._extract_exe_icon(host_path, "Game.exe")
        self.assertEqual(icon_path, "")

    def test_no_ico_resource_in_exe_falls_back(self):
        host_path = self._make_game("Game.exe")
        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run", side_effect=_fake_subprocess_run(ico_name=None)):
            icon_path = lutris_epic._extract_exe_icon(host_path, "Game.exe")
        self.assertEqual(icon_path, "")

    def test_icotool_failure_exit_code_falls_back(self):
        host_path = self._make_game("Game.exe")
        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run", side_effect=_fake_subprocess_run(icotool_ok=False)):
            icon_path = lutris_epic._extract_exe_icon(host_path, "Game.exe")
        self.assertEqual(icon_path, "")

    def test_no_png_produced_falls_back(self):
        host_path = self._make_game("Game.exe")
        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run", side_effect=_fake_subprocess_run(png_name=None)):
            icon_path = lutris_epic._extract_exe_icon(host_path, "Game.exe")
        self.assertEqual(icon_path, "")

    def test_subprocess_timeout_falls_back_without_crashing(self):
        host_path = self._make_game("Game.exe")
        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch(
                 "subprocess.run",
                 side_effect=subprocess.TimeoutExpired(cmd=["wrestool"], timeout=10),
             ):
            icon_path = lutris_epic._extract_exe_icon(host_path, "Game.exe")
        self.assertEqual(icon_path, "")

    def test_subprocess_os_error_falls_back_without_crashing(self):
        # shutil.which "var" dese bile, calistirma aninda (ör. izin
        # sorunu/yarış durumu) OSError firlarsa bile cokmemeli.
        host_path = self._make_game("Game.exe")
        with mock.patch("shutil.which", side_effect=_fake_tool_paths()), \
             mock.patch("subprocess.run", side_effect=OSError("Permission denied")):
            icon_path = lutris_epic._extract_exe_icon(host_path, "Game.exe")
        self.assertEqual(icon_path, "")


if __name__ == "__main__":
    unittest.main()
