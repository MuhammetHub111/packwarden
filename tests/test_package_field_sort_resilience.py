"""backends/base.py:Package.__post_init__ ve packagetable.py üzerinden
`version`/`publisher`/`install_path`/`license` alanlarının beklenmeyen
türde (None, int, float, liste) değer taşıması durumunda ne Package
oluşturmanın ne de PackageTableArea'da bu sütunlara göre sıralamanın
ÇÖKMEMESİ.

Kök neden (düzeltmeden önce): Package.__post_init__ sadece `name`'i
normalize ediyordu; window.py'deki version/publisher/install_path/
license sort_key lambdaları doğrudan `.lower()` çağırıyordu. Gerçek bir
denetimde kanıtlandı: Wine registry'si DisplayVersion/Publisher gibi
alanları da REG_DWORD (int) yazabiliyor - InstallLocation/DisplayIcon/
UninstallString için zaten düzeltilen AYNI tuzak. Bir kullanıcı "Sürüm"
veya "Yayıncı" sütun başlığına tıkladığında bu, `AttributeError` ile
sort_by()/_rebuild()'in çökmesine yol açıyordu.

Düzeltme: Package.__post_init__, name'e uygulanan normalizasyonu bu
dört alana da genişletti - tek, ortak doğrulama noktası. window.py'nin
sort_key lambdaları HİÇ değişmedi (artık her zaman str alıyorlar).

Gerçek GTK widget'ları ve gerçek Package/WineBackend kullanılıyor
(sahte/mock DEĞİL) - sadece gerçek komutlar/dosya sistemi/Wine prefix'i
hiç çağrılmıyor.

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_package_field_sort_resilience -v
"""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")

from bulkuninstaller.backends.base import Package  # noqa: E402
from bulkuninstaller.backends import wine  # noqa: E402
from bulkuninstaller.packagetable import Column, PackageTableArea  # noqa: E402


class _Item:
    """window.py:PackageItem'ın minimal karşılığı - PackageTableArea
    sadece `.pkg` özniteliğine bakıyor, GObject makinesine ihtiyacı yok."""

    def __init__(self, pkg):
        self.pkg = pkg


def _pkg(**overrides):
    base = dict(
        id="pkg", name="pkg", version="1.0", size=1024, description="",
        source="apt", publisher="pub", install_path="/opt/pkg", license="MIT",
    )
    base.update(overrides)
    return Package(**base)


def _write_reg(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _uninstall_block(key_name, timestamp, fields_text):
    return (
        "[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\"
        f"{key_name}] {timestamp}\n{fields_text}\n"
    )


def _make_table():
    """window.py'deki GERÇEK sort_key tanımlarıyla birebir aynı (satır
    336-393 civarı) - hiç değiştirilmedi, aynı ifadeler."""
    table = PackageTableArea()
    table.add_column(Column(
        id="name", title="Ad", width=200,
        sort_key=lambda it: it.pkg.name.lower(),
    ))
    table.add_column(Column(
        id="version", title="Sürüm", width=90,
        sort_key=lambda it: (it.pkg.version.lower(), it.pkg.name.lower()),
    ))
    table.add_column(Column(
        id="publisher", title="Yayıncı", width=140,
        sort_key=lambda it: (it.pkg.publisher.lower(), it.pkg.name.lower()),
    ))
    table.add_column(Column(
        id="install_path", title="Konum", width=200,
        sort_key=lambda it: (it.pkg.install_path.lower(), it.pkg.name.lower()),
    ))
    table.add_column(Column(
        id="license", title="Lisans", width=100,
        sort_key=lambda it: (it.pkg.license.lower(), it.pkg.name.lower()),
    ))
    return table


# ---------------------------------------------------------------------------
# Package normalizasyonu (madde 1-10)
# ---------------------------------------------------------------------------

class PackageFieldNormalizationTests(unittest.TestCase):
    """Package.__post_init__ - version/publisher/install_path/license'ın
    HER ZAMAN str olduğunu garanti eden tek, ortak doğrulama noktası."""

    def test_none_version_is_normalized_to_empty_string(self):
        pkg = _pkg(version=None)
        self.assertEqual(pkg.version, "")

    def test_int_version_is_normalized_via_str(self):
        pkg = _pkg(version=5)
        self.assertEqual(pkg.version, "5")

    def test_none_publisher_is_normalized_to_empty_string(self):
        pkg = _pkg(publisher=None)
        self.assertEqual(pkg.publisher, "")

    def test_int_publisher_is_normalized_via_str(self):
        pkg = _pkg(publisher=7)
        self.assertEqual(pkg.publisher, "7")

    def test_none_install_path_is_normalized_to_empty_string(self):
        pkg = _pkg(install_path=None)
        self.assertEqual(pkg.install_path, "")

    def test_int_install_path_is_normalized_via_str(self):
        pkg = _pkg(install_path=123)
        self.assertEqual(pkg.install_path, "123")

    def test_none_license_is_normalized_to_empty_string(self):
        pkg = _pkg(license=None)
        self.assertEqual(pkg.license, "")

    def test_int_license_is_normalized_via_str(self):
        pkg = _pkg(license=42)
        self.assertEqual(pkg.license, "42")

    def test_float_and_list_values_are_also_normalized_via_str(self):
        pkg = _pkg(version=7.5, license=["GPL", "MIT"])
        self.assertEqual(pkg.version, "7.5")
        self.assertEqual(pkg.license, "['GPL', 'MIT']")

    def test_valid_string_values_are_left_untouched(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            pkg = _pkg(version="2.1.0", publisher="Acme Inc", install_path="/opt/acme",
                       license="GPL-3.0")
        self.assertEqual(pkg.version, "2.1.0")
        self.assertEqual(pkg.publisher, "Acme Inc")
        self.assertEqual(pkg.install_path, "/opt/acme")
        self.assertEqual(pkg.license, "GPL-3.0")
        self.assertEqual(buf.getvalue(), "")

    def test_multiple_broken_fields_on_the_same_package_are_all_normalized(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            pkg = _pkg(version=None, publisher=7, install_path=123, license=42)
        self.assertEqual(pkg.version, "")
        self.assertEqual(pkg.publisher, "7")
        self.assertEqual(pkg.install_path, "123")
        self.assertEqual(pkg.license, "42")
        # Her bozuk alan icin AYRI bir tani mesaji basilmali, sessizce
        # yutulmamali.
        for field_name in ("version", "publisher", "install_path", "license"):
            self.assertIn(field_name, buf.getvalue())

    def test_diagnostic_message_is_printed_not_silently_swallowed(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            _pkg(version=5)
        self.assertIn("version", buf.getvalue())
        self.assertIn("beklenmeyen", buf.getvalue())


# ---------------------------------------------------------------------------
# Paket tablosu sıralaması (madde 11-18)
# ---------------------------------------------------------------------------

class PackageTableFieldSortingTests(unittest.TestCase):
    """Gerçek PackageTableArea + window.py'nin GERÇEK sort_key
    tanımlarıyla - normalizasyon sonrası sıralama çökmeden çalışıyor mu,
    mevcut davranış (artan/azalan, boş değerler, sağlıklı sıra) korunuyor
    mu."""

    def test_version_column_sorts_normally(self):
        items = [_Item(_pkg(id=f"p{i}", name=f"p{i}", version=v))
                 for i, v in enumerate(["2.0", "1.0", "3.0"])]
        table = _make_table()
        table.set_items(items)
        table.sort_by("version")
        self.assertEqual([it.pkg.version for it in table._flat_items], ["1.0", "2.0", "3.0"])

    def test_publisher_column_sorts_normally(self):
        items = [_Item(_pkg(id=f"p{i}", name=f"p{i}", publisher=v))
                 for i, v in enumerate(["Zebra Inc", "Acme Inc", "Mango Inc"])]
        table = _make_table()
        table.set_items(items)
        table.sort_by("publisher")
        self.assertEqual(
            [it.pkg.publisher for it in table._flat_items],
            ["Acme Inc", "Mango Inc", "Zebra Inc"],
        )

    def test_install_path_column_sorts_normally(self):
        items = [_Item(_pkg(id=f"p{i}", name=f"p{i}", install_path=v))
                 for i, v in enumerate(["/opt/zebra", "/opt/apple", "/opt/mango"])]
        table = _make_table()
        table.set_items(items)
        table.sort_by("install_path")
        self.assertEqual(
            [it.pkg.install_path for it in table._flat_items],
            ["/opt/apple", "/opt/mango", "/opt/zebra"],
        )

    def test_license_column_sorts_normally(self):
        items = [_Item(_pkg(id=f"p{i}", name=f"p{i}", license=v))
                 for i, v in enumerate(["MIT", "Apache-2.0", "GPL-3.0"])]
        table = _make_table()
        table.set_items(items)
        table.sort_by("license")
        self.assertEqual(
            [it.pkg.license for it in table._flat_items],
            ["Apache-2.0", "GPL-3.0", "MIT"],
        )

    def test_each_column_supports_ascending_and_descending(self):
        items = [_Item(_pkg(id=f"p{i}", name=f"p{i}", version=v, publisher=v,
                             install_path=v, license=v))
                 for i, v in enumerate(["b", "a", "c"])]
        for column_id in ("version", "publisher", "install_path", "license"):
            table = _make_table()
            table.set_items(items)
            table.sort_by(column_id)  # artan
            ascending = [getattr(it.pkg, column_id) for it in table._flat_items]
            self.assertEqual(ascending, ["a", "b", "c"], column_id)
            table.sort_by(column_id)  # aynı sütun -> azalan
            descending = [getattr(it.pkg, column_id) for it in table._flat_items]
            self.assertEqual(descending, ["c", "b", "a"], column_id)

    def test_previously_broken_type_packages_sort_without_crashing_and_land_as_empty_string(self):
        """Normalizasyon None/int'i "" yapıyor - "" alfabetik olarak en
        başa gelir (ascii'de her karakterden önce), bu BEKLENEN ve
        güvenli bir davranış; önemli olan çökmemesi."""
        items = [_Item(_pkg(id=f"p{i}", name=f"p{i}", version=v))
                 for i, v in enumerate(["2.0", "1.0"])]
        items.append(_Item(_pkg(id="bad1", name="bad1", version=None)))
        items.append(_Item(_pkg(id="bad2", name="bad2", version=5)))
        table = _make_table()
        table.set_items(items)
        table.sort_by("version")
        self.assertEqual(len(table._flat_items), 4)
        versions = [it.pkg.version for it in table._flat_items]
        # Alfabetik siralamada "" < "1.0" < "2.0" < "5" (karakter 5 > 1/2)
        self.assertEqual(versions, ["", "1.0", "2.0", "5"])

    def test_mixed_healthy_and_previously_broken_packages_in_the_same_list(self):
        items = [_Item(_pkg(id=f"p{i}", name=f"p{i}", publisher=v))
                 for i, v in enumerate(["Zebra", "Mango"])]
        items.append(_Item(_pkg(id="bad", name="bad", publisher=None)))
        table = _make_table()
        table.set_items(items)
        table.sort_by("publisher")
        self.assertEqual(len(table._flat_items), 3)
        self.assertEqual(
            [it.pkg.publisher for it in table._flat_items],
            ["", "Mango", "Zebra"],
        )

    def test_empty_string_values_sort_without_crashing(self):
        items = [_Item(_pkg(id=f"p{i}", name=f"p{i}", license=v))
                 for i, v in enumerate(["MIT", "", "GPL-3.0"])]
        table = _make_table()
        table.set_items(items)
        table.sort_by("license")
        self.assertEqual(
            [it.pkg.license for it in table._flat_items],
            ["", "GPL-3.0", "MIT"],
        )

    def test_switching_to_a_different_column_after_sorting_works_cleanly(self):
        items = [_Item(_pkg(id=f"p{i}", name=f"p{i}", version=v, license=l))
                 for i, (v, l) in enumerate([("2.0", "MIT"), ("1.0", "Apache-2.0")])]
        table = _make_table()
        table.set_items(items)
        table.sort_by("version")
        self.assertEqual([it.pkg.version for it in table._flat_items], ["1.0", "2.0"])
        table.sort_by("license")
        self.assertEqual([it.pkg.license for it in table._flat_items], ["Apache-2.0", "MIT"])
        self.assertEqual(table.get_sort_state(), ("license", False))


# ---------------------------------------------------------------------------
# Wine REG_DWORD senaryosu (madde 5) - uçtan uca
# ---------------------------------------------------------------------------

class WineDwordVersionPublisherEndToEndTests(unittest.TestCase):
    """Gerçek WineBackend.list_packages() -> gerçek Package normalizasyonu
    -> gerçek PackageTableArea sıralaması. Hiçbir gerçek Wine prefix'ine/
    komutuna dokunulmaz - sahte, geçici system.reg dosyası kullanılır."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefix = self.tmp.name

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

    def test_list_packages_does_not_crash_on_dword_version_and_publisher(self):
        reg_text = (
            _uninstall_block(
                "GoodApp", 1700000000,
                '"DisplayName"="Good App"\n'
                '"UninstallString"="C:\\\\Program Files\\\\GoodApp\\\\uninst.exe"\n'
                '"DisplayVersion"="2.1.0"\n'
                '"Publisher"="Acme Inc"\n'
            )
            + _uninstall_block(
                "BadApp", 1700000001,
                '"DisplayName"="Bad App"\n'
                '"UninstallString"="C:\\\\Program Files\\\\BadApp\\\\uninst.exe"\n'
                '"DisplayVersion"=dword:00000005\n'
                '"Publisher"=dword:00000007\n'
            )
        )
        backend = self._backend_with_reg(reg_text)

        buf = io.StringIO()
        with redirect_stderr(buf):
            packages = backend.list_packages()

        self.assertEqual({p.name for p in packages}, {"Good App", "Bad App"})
        self.assertIn("beklenmeyen", buf.getvalue())

    def test_package_fields_reaching_the_app_are_normalized_to_str(self):
        reg_text = _uninstall_block(
            "BadApp", 1700000001,
            '"DisplayName"="Bad App"\n'
            '"UninstallString"="C:\\\\Program Files\\\\BadApp\\\\uninst.exe"\n'
            '"DisplayVersion"=dword:00000005\n'
            '"Publisher"=dword:00000007\n'
        )
        backend = self._backend_with_reg(reg_text)
        with redirect_stderr(io.StringIO()):
            packages = backend.list_packages()

        self.assertEqual(len(packages), 1)
        pkg = packages[0]
        self.assertIsInstance(pkg.version, str)
        self.assertIsInstance(pkg.publisher, str)
        self.assertEqual(pkg.version, "5")
        self.assertEqual(pkg.publisher, "7")

    def test_version_and_publisher_sorting_works_with_the_dword_entry_present(self):
        reg_text = (
            _uninstall_block(
                "GoodApp", 1700000000,
                '"DisplayName"="Good App"\n'
                '"UninstallString"="C:\\\\Program Files\\\\GoodApp\\\\uninst.exe"\n'
                '"DisplayVersion"="2.1.0"\n'
                '"Publisher"="Acme Inc"\n'
            )
            + _uninstall_block(
                "BadApp", 1700000001,
                '"DisplayName"="Bad App"\n'
                '"UninstallString"="C:\\\\Program Files\\\\BadApp\\\\uninst.exe"\n'
                '"DisplayVersion"=dword:00000005\n'
                '"Publisher"=dword:00000007\n'
            )
        )
        backend = self._backend_with_reg(reg_text)
        with redirect_stderr(io.StringIO()):
            packages = backend.list_packages()

        table = _make_table()
        table.set_items([_Item(p) for p in packages])
        table.sort_by("version")
        self.assertEqual(len(table._flat_items), 2)
        table.sort_by("publisher")
        self.assertEqual(len(table._flat_items), 2)

    def test_healthy_wine_record_is_unaffected_by_the_fix(self):
        reg_text = _uninstall_block(
            "GoodApp", 1700000000,
            '"DisplayName"="Good App"\n'
            '"UninstallString"="C:\\\\Program Files\\\\GoodApp\\\\uninst.exe"\n'
            '"DisplayVersion"="2.1.0"\n'
            '"Publisher"="Acme Inc"\n'
        )
        backend = self._backend_with_reg(reg_text)
        buf = io.StringIO()
        with redirect_stderr(buf):
            packages = backend.list_packages()

        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].version, "2.1.0")
        self.assertEqual(packages[0].publisher, "Acme Inc")
        self.assertEqual(buf.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
