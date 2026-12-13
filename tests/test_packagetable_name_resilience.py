"""backends/base.py:Package.__post_init__ ve packagetable.py:
PackageTableArea._rebuild()/_safe_name_sort_key() - tek bir paketin
beklenmeyen/bozuk `name` alanı taşıması durumunda TÜM listenin
görünmez kalmaması için eklenen iki katmanlı savunma.

Gerçek bir kullanıcı raporunda (Kubuntu), name=None veya name=42 gibi
tek bir paket, apps_only filtresinden geçen 70 paketin TAMAMINI
görünmez kılmıştı - PackageTableArea._rebuild()'in korumasız
`sorted(..., key=lambda it: it.pkg.name.lower())` çağrısı yüzünden.
Bu dosya hem kök nedeni (düzeltmeden önceki hâliyle DEĞİL, düzeltilmiş
hâliyle) hem de düzeltmenin mevcut alfabetik sıralama davranışını
BOZMADIĞINI doğruluyor.

Gerçek GTK widget'ları kullanılıyor (sahte/mock DEĞİL) - sadece gerçek
komutlar/dosya sistemi hiç çağrılmıyor (bu dosyada zaten hiç yok).

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_packagetable_name_resilience -v
"""

import io
import os
import sys
import unittest
from contextlib import redirect_stderr

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")

from bulkuninstaller.backends.base import Package  # noqa: E402
from bulkuninstaller.packagetable import Column, PackageTableArea  # noqa: E402


class _Item:
    """window.py:PackageItem'ın minimal karşılığı - PackageTableArea
    sadece `.pkg` özniteliğine bakıyor, GObject makinesine ihtiyacı yok."""

    def __init__(self, pkg):
        self.pkg = pkg


def _pkg(name, **overrides):
    base = dict(
        id=name if isinstance(name, str) else "fallback-id",
        name=name, version="1.0", size=1024, description="",
        source="apt", publisher="pub", required_by=0,
    )
    base.update(overrides)
    return Package(**base)


def _make_table(*, with_extra_columns=False):
    """window.py'nin GERÇEK "Ad" sütun tanımıyla (aynı sort_key/section_key
    deseni) birebir aynı - ayrıca madde 7/8 için window.py'nin diğer
    sütunlarının AYNI None-güvenli sort_key desenini taşıyan birkaç
    örneğini de ekliyor."""
    table = PackageTableArea()
    table.add_column(Column(
        id="name", title="Name", width=320, min_width=4,
        sort_key=lambda it: it.pkg.name.lower(),
        section_key=lambda it: (
            it.pkg.name.strip()[:1].upper() if it.pkg.name.strip() else "#"
        ),
    ))
    if with_extra_columns:
        table.add_column(Column(
            id="install_date", title="Installed", width=120,
            sort_key=lambda it: (it.pkg.install_date or 0, it.pkg.name.lower()),
        ))
        table.add_column(Column(
            id="required_by", title="Required by", width=110,
            sort_key=lambda it: (
                it.pkg.required_by if it.pkg.required_by is not None else -1,
                it.pkg.name.lower(),
            ),
        ))
    return table


class PackageNameNormalizationTests(unittest.TestCase):
    """backends/base.py:Package.__post_init__ - tek, ortak doğrulama
    noktası. Burada hiç PackageTableArea'ya dokunulmuyor, sadece
    Package'ın kendisi test ediliyor."""

    def test_none_name_is_normalized_to_empty_string(self):
        pkg = _pkg(None)
        self.assertIsInstance(pkg.name, str)
        self.assertEqual(pkg.name, "")

    def test_non_string_name_is_normalized_via_str(self):
        pkg = _pkg(42)
        self.assertIsInstance(pkg.name, str)
        self.assertEqual(pkg.name, "42")

    def test_normal_string_name_is_left_untouched(self):
        pkg = _pkg("firefox")
        self.assertEqual(pkg.name, "firefox")

    def test_empty_string_name_is_valid_and_not_touched(self):
        # Boş dize GEÇERLİ bir str - normalize edilmemeli, uyarı da
        # basılmamalı (sadece str OLMAYAN değerler için uyarı var).
        buf = io.StringIO()
        with redirect_stderr(buf):
            pkg = _pkg("")
        self.assertEqual(pkg.name, "")
        self.assertEqual(buf.getvalue(), "")

    def test_a_diagnostic_message_is_printed_not_silently_swallowed(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            _pkg(None)
        self.assertIn("name", buf.getvalue())
        self.assertIn("fallback-id", buf.getvalue())


class RebuildDoesNotLoseHealthyPackagesTests(unittest.TestCase):
    """Madde 1-3/9: gerçek PackageTableArea._rebuild() üzerinden, bozuk
    paket(ler) olsa bile SAĞLIKLI paketlerin TAMAMININ görüntülenmeye
    devam ettiğini doğruluyor - bu, Kubuntu raporundaki TAM senaryo."""

    def test_entirely_healthy_list_is_unaffected(self):
        items = [_Item(_pkg(f"pkg{i:02d}")) for i in range(69)]
        table = _make_table()
        table.set_items(items)
        self.assertEqual(len(table._flat_items), 69)

    def test_one_none_named_package_does_not_empty_the_other_69(self):
        items = [_Item(_pkg(f"pkg{i:02d}")) for i in range(69)]
        items.append(_Item(_pkg(None)))
        table = _make_table()
        table.set_items(items)
        # 69 sağlıklı + normalize edilmiş 1 (name="") = 70
        self.assertEqual(len(table._flat_items), 70)
        self.assertGreater(len(table._rows), 0)

    def test_one_int_named_package_does_not_empty_the_other_69(self):
        items = [_Item(_pkg(f"pkg{i:02d}")) for i in range(69)]
        items.append(_Item(_pkg(42)))
        table = _make_table()
        table.set_items(items)
        self.assertEqual(len(table._flat_items), 70)

    def test_multiple_broken_packages_at_once_do_not_interfere(self):
        items = [_Item(_pkg(f"pkg{i:02d}")) for i in range(69)]
        items.append(_Item(_pkg(None)))
        items.append(_Item(_pkg(42)))
        items.append(_Item(_pkg(3.14)))
        table = _make_table()
        table.set_items(items)
        self.assertEqual(len(table._flat_items), 72)
        names = [it.pkg.name for it in table._flat_items]
        self.assertEqual(names.count("pkg00"), 1)
        self.assertIn("", names)
        self.assertIn("42", names)
        self.assertIn("3.14", names)


class SortOrderIsPreservedTests(unittest.TestCase):
    """Kabul kriteri: "Mevcut alfabetik sıralama davranışı korunmalı" -
    sağlıklı paketlerin GÖRELİ sırası, bozuk bir paket eklenmeden ÖNCE
    ve SONRA birebir aynı kalmalı."""

    def test_healthy_relative_order_is_unchanged_when_a_broken_package_is_added(self):
        items = [_Item(_pkg(name)) for name in
                 ["zebra", "apple", "mango", "banana"]]
        baseline_table = _make_table()
        baseline_table.set_items(items)
        baseline_order = [it.pkg.name for it in baseline_table._flat_items]
        self.assertEqual(baseline_order, ["apple", "banana", "mango", "zebra"])

        with_broken = list(items) + [_Item(_pkg(None))]
        table = _make_table()
        table.set_items(with_broken)
        order_minus_broken = [
            it.pkg.name for it in table._flat_items if it.pkg.name != ""
        ]
        self.assertEqual(order_minus_broken, baseline_order)


class UnusualButValidNamesTests(unittest.TestCase):
    """Madde 4-6: boş ad, Unicode/emoji, aşırı uzun ad - bunlar GEÇERSİZ
    değil, sadece SIRA DIŞI; hiçbirinin çökmeye yol açmaması gerekiyor
    (ve açmıyor - Package.__post_init__ sadece str-OLMAYAN türleri
    normalize ediyor, bunların hiçbiri dokunulmadan geçer)."""

    def test_empty_package_name_does_not_crash(self):
        items = [_Item(_pkg(f"pkg{i:02d}")) for i in range(5)]
        items.append(_Item(_pkg("")))
        table = _make_table()
        table.set_items(items)
        self.assertEqual(len(table._flat_items), 6)

    def test_unicode_and_emoji_name_does_not_crash(self):
        items = [_Item(_pkg(f"pkg{i:02d}")) for i in range(5)]
        items.append(_Item(_pkg("Üçgen Paket 日本語 🎉")))
        table = _make_table()
        table.set_items(items)
        self.assertEqual(len(table._flat_items), 6)
        self.assertIn("Üçgen Paket 日本語 🎉", [it.pkg.name for it in table._flat_items])

    def test_extremely_long_name_does_not_crash(self):
        long_name = "a" * 500
        items = [_Item(_pkg(f"pkg{i:02d}")) for i in range(5)]
        items.append(_Item(_pkg(long_name)))
        table = _make_table()
        table.set_items(items)
        self.assertEqual(len(table._flat_items), 6)


class OtherFieldsBeingNoneDoesNotCrashTests(unittest.TestCase):
    """Madde 7: diğer alanların (install_date, required_by) None olması
    - bu alanlar için sort_key'ler zaten window.py'deki GERÇEK desenle
    (`it.pkg.install_date or 0` gibi) None-güvenli; burada bu güvenin
    PackageTableArea üzerinden de gerçekten çalıştığı doğrulanıyor."""

    def test_none_install_date_does_not_crash_when_that_column_is_sorted(self):
        items = [_Item(_pkg(f"pkg{i:02d}", install_date=float(i)))
                 for i in range(5)]
        items.append(_Item(_pkg("pkgX", install_date=None)))
        table = _make_table(with_extra_columns=True)
        table.set_items(items)
        table.sort_by("install_date")
        self.assertEqual(len(table._flat_items), 6)

    def test_none_required_by_does_not_crash_when_that_column_is_sorted(self):
        items = [_Item(_pkg(f"pkg{i:02d}", required_by=i)) for i in range(5)]
        items.append(_Item(_pkg("pkgX", required_by=None)))
        table = _make_table(with_extra_columns=True)
        table.set_items(items)
        table.sort_by("required_by")
        self.assertEqual(len(table._flat_items), 6)


class ColumnHeaderClickSortingTests(unittest.TestCase):
    """Madde 8: kullanıcı bir sütun başlığına tıkladığında (sort_by())
    tetiklenen İKİNCİ sıralama adımı da - normalize edilmiş bir paket
    dahil - çökmeden çalışmalı."""

    def test_clicking_the_name_column_header_resorts_without_crashing(self):
        items = [_Item(_pkg(name)) for name in ["zebra", "apple", "mango"]]
        items.append(_Item(_pkg(None)))
        table = _make_table()
        table.set_items(items)
        # add_column(), sort_key taşıyan İLK sütunu ("name") otomatik
        # olarak aktif (artan) sıralama yapıyor - set_items() zaten bunu
        # kullanıyor, bu yüzden table._flat_items hâlâ artan durumda.
        ascending_before_click = [it.pkg.name for it in table._flat_items]
        self.assertEqual(ascending_before_click, ["", "apple", "mango", "zebra"])

        # Kullanıcı ZATEN aktif olan "Ad" başlığına tıklıyor -> yön
        # tersine döner (azalan).
        table.sort_by("name")
        descending = [it.pkg.name for it in table._flat_items]
        self.assertEqual(descending, ["zebra", "mango", "apple", ""])

        # Tekrar tıklama -> artana geri döner.
        table.sort_by("name")
        ascending_again = [it.pkg.name for it in table._flat_items]
        self.assertEqual(ascending_again, ["", "apple", "mango", "zebra"])

    def test_sorting_by_a_different_column_does_not_lose_the_broken_package(self):
        items = [_Item(_pkg(f"pkg{i:02d}", install_date=float(i)))
                 for i in range(5)]
        items.append(_Item(_pkg(42, install_date=100.0)))
        table = _make_table(with_extra_columns=True)
        table.set_items(items)
        table.sort_by("install_date")
        self.assertEqual(len(table._flat_items), 6)
        self.assertIn("42", [it.pkg.name for it in table._flat_items])


if __name__ == "__main__":
    unittest.main()
