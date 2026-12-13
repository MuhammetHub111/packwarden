"""backends/wine.py: WineBackend.remove() GERÇEK bir kaldırma başarısızlığı
(bozuk kayıt verisi DEĞİL - uninstaller çalıştı ama registry anahtarı hâlâ
duruyor) ile aynı toplu çağrıdaki diğer, GERÇEKTEN başarılı programı
birbirinden ayırabiliyor mu?

Bu dosya `test_wine_malformed_registry_fields.py`'den farklı bir senaryoyu
hedefler: o dosya "kayıt BOZUK olduğu için hiç denenemedi" durumunu test
ediyor, burada ise "kaldırma GERÇEKTEN denendi ama program hâlâ sistemde"
durumu (removal.py'nin artık `result.ok`'a değil `result.failed_ids`'e
bakarak her id'yi AYRI değerlendirdiği düzeltmenin, Wine'ın GERÇEK
remove() kodunda da doğru veri ürettiğini doğrulamak için).

Gerçek bir Wine prefix'ine/komuta hiç dokunulmaz - sahte, geçici
`system.reg` dosyası ve taklit edilmiş `host.run`/`_key_exists`/
`_force_remove` ile çalışılır.

Çalıştırma:
    PYTHONPATH=src python3 -m unittest tests.test_wine_multi_id_mixed_outcome -v
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.backends import wine  # noqa: E402


def _uninstall_block(key_name, timestamp, fields_text):
    return (
        "[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\"
        f"{key_name}] {timestamp}\n{fields_text}\n"
    )


class GenuineFailureAmongRealSuccessesTests(unittest.TestCase):
    """Madde B4 (takip): REAL WineBackend.remove() - uydurma bir test
    çiftinin DEĞİL, gerçek kodun kendisinin çoklu-id'li tek bir çağrıda
    kısmi başarıyı doğru üretip üretmediği."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefix = self.tmp.name
        reg_text = (
            _uninstall_block(
                "GoodApp", 1700000000,
                '"DisplayName"="Good App"\n'
                '"UninstallString"="C:\\\\Program Files\\\\GoodApp\\\\uninst.exe"\n',
            )
            + _uninstall_block(
                "BadApp", 1700000001,
                '"DisplayName"="Bad App"\n'
                '"UninstallString"="C:\\\\Program Files\\\\BadApp\\\\uninst.exe"\n',
            )
        )
        reg_path = os.path.join(self.prefix, "system.reg")
        with open(reg_path, "w", encoding="utf-8") as f:
            f.write("WINE REGISTRY Version 2\n\n" + reg_text)
        wine._entries_cache.clear()

    def test_one_genuine_failure_does_not_hide_the_other_real_success(self):
        # GoodApp'in anahtari kaldirma denemesinden SONRA artik yok
        # (gercekten basarili) - BadApp'inki ise HALA duruyor (wine'in
        # kendi kaldiricisi calisti ama GERCEKTEN basarisiz oldu, bozuk
        # veri YOK - canli: "wine" surecinin cikis kodu guvenilir degil,
        # bu yuzden nihai basari HER ZAMAN registry'nin son haline
        # bakilarak belirleniyor, bkz. backends/wine.py remove()).
        def fake_key_exists(reg_path_file, key):
            return key == "BadApp"

        backend = wine.WineBackend()
        with mock.patch(
            "bulkuninstaller.backends.wine.host.run",
            return_value=mock.Mock(stdout="ok", stderr=""),
        ) as run_mock, mock.patch.object(
            wine, "_key_exists", side_effect=fake_key_exists
        ), mock.patch.object(wine, "_force_remove"):
            result = backend.remove([
                f"{self.prefix}::GoodApp",
                f"{self.prefix}::BadApp",
            ])

        # Her iki program icin de GERCEKTEN kaldirma denendi (wine ile) -
        # BadApp'in basarisizligi GoodApp'e hic ulasilmadan durmasina
        # yol acmadi.
        self.assertEqual(run_mock.call_count, 2)
        self.assertFalse(result.ok)
        self.assertEqual(result.failed_ids, [f"{self.prefix}::BadApp"])
        self.assertNotIn(f"{self.prefix}::GoodApp", result.failed_ids)

    def test_both_genuinely_succeed_reports_no_failures(self):
        backend = wine.WineBackend()
        with mock.patch(
            "bulkuninstaller.backends.wine.host.run",
            return_value=mock.Mock(stdout="ok", stderr=""),
        ), mock.patch.object(wine, "_key_exists", return_value=False):
            result = backend.remove([
                f"{self.prefix}::GoodApp",
                f"{self.prefix}::BadApp",
            ])
        self.assertTrue(result.ok)
        self.assertEqual(result.failed_ids, [])

    def test_both_genuinely_fail_lists_both_as_failed(self):
        backend = wine.WineBackend()
        with mock.patch(
            "bulkuninstaller.backends.wine.host.run",
            return_value=mock.Mock(stdout="ok", stderr=""),
        ), mock.patch.object(
            wine, "_key_exists", return_value=True
        ), mock.patch.object(wine, "_force_remove"):
            result = backend.remove([
                f"{self.prefix}::GoodApp",
                f"{self.prefix}::BadApp",
            ])
        self.assertFalse(result.ok)
        self.assertEqual(
            sorted(result.failed_ids),
            sorted([f"{self.prefix}::GoodApp", f"{self.prefix}::BadApp"]),
        )


if __name__ == "__main__":
    unittest.main()
