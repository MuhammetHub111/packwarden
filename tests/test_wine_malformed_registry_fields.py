"""backends/wine.py: InstallLocation/DisplayIcon registry alanlarının
beklenmeyen bir türde (özellikle REG_DWORD/int) olması durumunda
`WineBackend.list_packages()`'ın ÇÖKMEMESİ.

Kök neden (düzeltmeden önce): `_windows_path_to_unix()`, kendisine
verilen değerin HER ZAMAN str olduğunu varsayıp doğrudan `.split(",")`
çağırıyordu. Bazı installer'lar InstallLocation/DisplayIcon'u REG_DWORD
(int) olarak yazabiliyor (`_parse_uninstall_entries()` zaten
EstimatedSize için bu riski bilip ayrıca kontrol ediyordu, ama bu iki
alan için hiç kontrol yoktu) - TEK böyle bir kayıt, `list_packages()`'ın
döngüsünde (hiçbir try/except olmadan) `AttributeError` fırlatıp o
prefix'teki (hatta TÜM prefix'lerdeki) TÜM Wine paketlerinin sessizce
kaybolmasına yol açıyordu.

Gerçek bir Wine prefix'ine/komuta hiç dokunulmaz - sahte, geçici
`system.reg` dosyaları ve izole fonksiyon çağrılarıyla çalışılır.

Çalıştırma:
    PYTHONPATH=src python3 -m unittest discover -s tests -v
"""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.backends import wine  # noqa: E402


def _write_reg(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


# Gerçekçi, ayrıştırılabilir bir system.reg parçası - her girdi gerçek
# Wine biçimiyle (anahtar + zaman damgası, ardından "alan"="değer"
# satırları) birebir aynı.
def _uninstall_block(key_name, timestamp, fields_text):
    return (
        "[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\"
        f"{key_name}] {timestamp}\n{fields_text}\n"
    )


class WindowsPathToUnixTypeSafetyTests(unittest.TestCase):
    """`_windows_path_to_unix()`'in kendisi - saf fonksiyon seviyesinde."""

    def test_valid_string_path_resolves_normally(self):
        result = wine._windows_path_to_unix(
            "/prefix", r'C:\Program Files\Foo'
        )
        self.assertEqual(result, "/prefix/drive_c/Program Files/Foo")

    def test_dword_integer_value_does_not_crash_and_returns_none(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            result = wine._windows_path_to_unix("/prefix", 5)
        self.assertIsNone(result)
        self.assertIn("beklenmeyen", buf.getvalue())

    def test_none_value_does_not_crash_and_returns_none(self):
        # _resolve_install_path zaten `if location:` ile None'ı hiç
        # çağırmıyor ama _windows_path_to_unix'in KENDİSİ de (DisplayIcon
        # yolunda None gelebilir) None'a karşı güvenli olmalı.
        buf = io.StringIO()
        with redirect_stderr(buf):
            result = wine._windows_path_to_unix("/prefix", None)
        self.assertIsNone(result)
        # None icin ayri bir tani mesaji basilmasi sart degil ama
        # cokmemis olmasi yeterli - bare assertIsNone yukarida zaten var.

    def test_unexpected_object_type_does_not_crash(self):
        # Kayıt ayrıştırıcısının bugün ürettiği tek tipler str/int, ama
        # tür kontrolü HERHANGİ bir str-olmayan değere karşı genel
        # olmalı - burada bilerek bambaşka bir tür (liste) deneniyor.
        buf = io.StringIO()
        with redirect_stderr(buf):
            result = wine._windows_path_to_unix("/prefix", ["C:", "Foo"])
        self.assertIsNone(result)
        self.assertIn("beklenmeyen", buf.getvalue())

    def test_empty_string_is_handled_like_before_no_crash(self):
        result = wine._windows_path_to_unix("/prefix", "")
        self.assertIsNone(result)


class ResolveInstallPathFallbackTests(unittest.TestCase):
    """`_resolve_install_path()` - DWORD InstallLocation durumunda
    GERÇEK Windows davranışıyla aynı şekilde exe yoluna düşmesi."""

    def test_dword_install_location_falls_back_to_exe_dir(self):
        entry = {"InstallLocation": 5}
        result = wine._resolve_install_path(
            "/prefix", entry, "/prefix/drive_c/Program Files/Foo/app.exe"
        )
        self.assertEqual(result, "/prefix/drive_c/Program Files/Foo")

    def test_dword_install_location_with_no_exe_path_is_empty_string(self):
        entry = {"InstallLocation": 5}
        result = wine._resolve_install_path("/prefix", entry, None)
        self.assertEqual(result, "")

    def test_none_install_location_is_unaffected_as_before(self):
        entry = {}
        result = wine._resolve_install_path(
            "/prefix", entry, "/prefix/drive_c/Foo/app.exe"
        )
        self.assertEqual(result, "/prefix/drive_c/Foo")

    def test_valid_string_install_location_is_unaffected_as_before(self):
        entry = {"InstallLocation": r"C:\Program Files\Foo"}
        result = wine._resolve_install_path("/prefix", entry, None)
        self.assertEqual(result, "/prefix/drive_c/Program Files/Foo")


class ListPackagesSurvivesMalformedEntriesTests(unittest.TestCase):
    """Madde 6/7: WineBackend.list_packages() uçtan uca - bozuk bir
    kayıt, AYNI taramadaki diğer sağlıklı kayıtların kaybolmasına yol
    açmamalı."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefix = self.tmp.name
        os.makedirs(
            os.path.join(self.prefix, "drive_c", "Program Files", "GoodApp"),
            exist_ok=True,
        )

    def _backend_with_reg(self, reg_text):
        reg_path = os.path.join(self.prefix, "system.reg")
        _write_reg(reg_path, "WINE REGISTRY Version 2\n\n" + reg_text)
        wine._entries_cache.clear()
        backend = wine.WineBackend()
        patches = [
            mock.patch.object(wine, "_prefixes", return_value=[self.prefix]),
            mock.patch.object(wine, "_extract_icon", return_value=""),
        ]
        for p in patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in patches])
        return backend

    def test_dword_install_location_among_healthy_entries_does_not_crash_the_scan(self):
        reg_text = (
            _uninstall_block(
                "GoodApp", 1700000000,
                '"DisplayName"="Good App"\n'
                '"UninstallString"="C:\\\\Program Files\\\\GoodApp\\\\uninst.exe"\n'
                '"InstallLocation"="C:\\\\Program Files\\\\GoodApp"\n'
                '"DisplayVersion"="1.0"\n'
            )
            + _uninstall_block(
                "BadApp", 1700000001,
                '"DisplayName"="Bad App"\n'
                '"UninstallString"="C:\\\\Program Files\\\\BadApp\\\\uninst.exe"\n'
                '"InstallLocation"=dword:00000005\n'
                '"DisplayVersion"="2.0"\n'
            )
            + _uninstall_block(
                "AnotherGoodApp", 1700000002,
                '"DisplayName"="Another Good App"\n'
                '"UninstallString"="C:\\\\Program Files\\\\AnotherGoodApp\\\\uninst.exe"\n'
                '"InstallLocation"="C:\\\\Program Files\\\\AnotherGoodApp"\n'
                '"DisplayVersion"="3.0"\n'
            )
        )
        backend = self._backend_with_reg(reg_text)

        buf = io.StringIO()
        with redirect_stderr(buf):
            packages = backend.list_packages()

        names = {p.name for p in packages}
        self.assertEqual(names, {"Good App", "Bad App", "Another Good App"})
        self.assertIn("beklenmeyen", buf.getvalue())

        by_name = {p.name: p for p in packages}
        self.assertEqual(
            by_name["Good App"].install_path,
            os.path.join(self.prefix, "drive_c", "Program Files", "GoodApp"),
        )
        # Bozuk kayıt çökmedi, güvenli (boş) bir install_path'e düştü.
        self.assertEqual(by_name["Bad App"].install_path, "")

    def test_only_healthy_entries_still_behave_exactly_as_before(self):
        reg_text = _uninstall_block(
            "GoodApp", 1700000000,
            '"DisplayName"="Good App"\n'
            '"UninstallString"="C:\\\\Program Files\\\\GoodApp\\\\uninst.exe"\n'
            '"InstallLocation"="C:\\\\Program Files\\\\GoodApp"\n'
            '"DisplayVersion"="1.0"\n'
        )
        backend = self._backend_with_reg(reg_text)
        packages = backend.list_packages()
        self.assertEqual(len(packages), 1)
        self.assertEqual(
            packages[0].install_path,
            os.path.join(self.prefix, "drive_c", "Program Files", "GoodApp"),
        )


class UninstallStringTypeSafetyTests(unittest.TestCase):
    """`_uninstall_string()` - QuietUninstallString/UninstallString'in
    de (InstallLocation/DisplayIcon gibi) REG_DWORD olarak yazılabildiği
    durumda güvenli davranış. Kök neden: `_split_uninstall_string()`'in
    KENDİ `raw.strip()` çağrısı (_windows_path_to_unix'e ulaşmadan ÖNCE)
    bir DWORD'da çökerdi; remove()'da `argv = self._wine_argv(...)` try
    bloğunun DIŞINDA olduğu için bu, TEK bozuk kayıt yüzünden TÜM toplu
    kaldırmayı durdurabiliyordu."""

    def test_valid_uninstall_string_is_unaffected(self):
        result = wine._uninstall_string({"UninstallString": r"C:\app\uninst.exe"})
        self.assertEqual(result, r"C:\app\uninst.exe")

    def test_dword_uninstall_string_does_not_crash_and_returns_none(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            result = wine._uninstall_string({"UninstallString": 5})
        self.assertIsNone(result)
        self.assertIn("beklenmeyen", buf.getvalue())

    def test_none_and_empty_uninstall_string_are_handled_like_before(self):
        self.assertIsNone(wine._uninstall_string({}))
        self.assertEqual(wine._uninstall_string({"UninstallString": ""}), "")

    def test_unexpected_object_type_does_not_crash(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            result = wine._uninstall_string({"UninstallString": ["x"]})
        self.assertIsNone(result)
        self.assertIn("beklenmeyen", buf.getvalue())

    def test_valid_quiet_uninstall_string_is_preferred_as_before(self):
        result = wine._uninstall_string({
            "QuietUninstallString": r"C:\q.exe",
            "UninstallString": r"C:\u.exe",
        })
        self.assertEqual(result, r"C:\q.exe")

    def test_dword_quiet_uninstall_string_falls_back_to_valid_plain_one(self):
        # Quiet alanı bozuk ama DÜZ UninstallString saglikli - iyi bir
        # yedek KAYBEDILMEMELI, hala kullanilabilmeli.
        buf = io.StringIO()
        with redirect_stderr(buf):
            result = wine._uninstall_string({
                "QuietUninstallString": 7,
                "UninstallString": r"C:\u.exe",
            })
        self.assertEqual(result, r"C:\u.exe")
        self.assertIn("beklenmeyen", buf.getvalue())

    def test_both_fields_malformed_returns_none(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            result = wine._uninstall_string({
                "QuietUninstallString": 7,
                "UninstallString": 9,
            })
        self.assertIsNone(result)
        self.assertEqual(buf.getvalue().count("beklenmeyen"), 2)


class RemoveSurvivesMalformedUninstallStringTests(unittest.TestCase):
    """Madde 8/9: WineBackend.remove() uçtan uca - bozuk bir kaldırma
    komutu, AYNI toplu kaldırmadaki diğer sağlıklı paketlerin
    kaldırılmasını engellememeli. Gerçek paket kaldırma/wine komutu
    ÇALIŞTIRILMAZ - host.run() taklit edilir."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefix = self.tmp.name

    def _write_entries(self, reg_text):
        reg_path = os.path.join(self.prefix, "system.reg")
        _write_reg(reg_path, "WINE REGISTRY Version 2\n\n" + reg_text)
        wine._entries_cache.clear()

    def test_dword_uninstall_string_among_healthy_entries_does_not_crash_the_batch(self):
        reg_text = (
            _uninstall_block(
                "GoodApp", 1700000000,
                '"DisplayName"="Good App"\n'
                '"UninstallString"="C:\\\\Program Files\\\\GoodApp\\\\uninst.exe"\n',
            )
            + _uninstall_block(
                "BadApp", 1700000001,
                '"DisplayName"="Bad App"\n'
                '"UninstallString"=dword:00000005\n',
            )
            + _uninstall_block(
                "AnotherGoodApp", 1700000002,
                '"DisplayName"="Another Good App"\n'
                '"UninstallString"="C:\\\\Program Files\\\\AnotherGoodApp\\\\uninst.exe"\n',
            )
        )
        self._write_entries(reg_text)
        backend = wine.WineBackend()

        # _key_exists/_force_remove geriye kalan dogrulama/yeniden-deneme
        # zinciri bu gorevin kapsami DISINDA (onceki Kritik duzeltmeler ve
        # bu gorev oncesinden degismeden kalan mantik) - burada basarili
        # bir kaldirmayi simule etmek icin sabit False donduruluyor, boylece
        # test SADECE _uninstall_string()'in bozuk alanlari nasil ele aldigini
        # olcuyor.
        with mock.patch(
            "bulkuninstaller.backends.wine.host.run",
            return_value=mock.Mock(stdout="ok", stderr=""),
        ) as run_mock, mock.patch.object(wine, "_key_exists", return_value=False):
            buf = io.StringIO()
            with redirect_stderr(buf):
                result = backend.remove([
                    f"{self.prefix}::GoodApp",
                    f"{self.prefix}::BadApp",
                    f"{self.prefix}::AnotherGoodApp",
                ])

        # Cokme YOK - fonksiyon normal donuyor, GoodApp/AnotherGoodApp
        # icin GERCEKTEN host.run() cagrildi (wine ile kaldirma denendi),
        # BadApp icin ise hic cagrilmadi (guvenli "kullanilamaz" yolu).
        self.assertEqual(run_mock.call_count, 2)
        self.assertIn("beklenmeyen", buf.getvalue())
        self.assertIsInstance(result.failed_ids, list)
        self.assertIn(f"{self.prefix}::BadApp", result.failed_ids)
        self.assertNotIn(f"{self.prefix}::GoodApp", result.failed_ids)
        self.assertNotIn(f"{self.prefix}::AnotherGoodApp", result.failed_ids)

    def test_only_healthy_entries_still_behave_exactly_as_before(self):
        reg_text = _uninstall_block(
            "GoodApp", 1700000000,
            '"DisplayName"="Good App"\n'
            '"UninstallString"="C:\\\\Program Files\\\\GoodApp\\\\uninst.exe"\n',
        )
        self._write_entries(reg_text)
        backend = wine.WineBackend()

        with mock.patch(
            "bulkuninstaller.backends.wine.host.run",
            return_value=mock.Mock(stdout="ok", stderr=""),
        ) as run_mock, mock.patch.object(wine, "_key_exists", return_value=False):
            result = backend.remove([f"{self.prefix}::GoodApp"])

        run_mock.assert_called_once()
        self.assertEqual(result.failed_ids, [])


if __name__ == "__main__":
    unittest.main()
