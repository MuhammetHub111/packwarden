"""prefs.py: set()'in atomik + dayanıklı dosya yazma davranışı.

Bu dosyanın VAR OLMA SEBEBİ: güvenlik denetimi sırasında bulunan bir
tutarsızlık - prefs.py, usage.py'nin zaten kullandığı geçici-dosya +
os.replace desenini kullanmıyordu, ayar dosyasının üzerine doğrudan
yazıyordu. Düzeltme sonrası davranış: geçici dosyaya yaz -> fsync ->
os.replace -> dizin fsync. Hedef dosya SADECE ~/.config/bulkuninstaller/
settings.json - başka hiçbir dosyaya erişim eklenmedi/genişletilmedi.

Gerçek kullanıcı dizinine HİÇ dokunulmaz - CONFIG_DIR/CONFIG_PATH her
testte geçici bir dizine yönlendirilir (mock.patch).

Çalıştırma:
    PYTHONPATH=src python3 -m unittest tests.test_prefs_atomic_write -v
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller import prefs  # noqa: E402


class _TempConfigFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config_dir = os.path.join(self.tmp.name, "bulkuninstaller")
        self.config_path = os.path.join(self.config_dir, "settings.json")
        self.patchers = [
            mock.patch("bulkuninstaller.prefs.CONFIG_DIR", self.config_dir),
            mock.patch("bulkuninstaller.prefs.CONFIG_PATH", self.config_path),
            mock.patch("bulkuninstaller.prefs._cache", None),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self.patchers):
            p.stop()
        self.tmp.cleanup()

    def _leftover_tmp_files(self):
        if not os.path.isdir(self.config_dir):
            return []
        return [
            name for name in os.listdir(self.config_dir)
            if name != "settings.json"
        ]


class RoundTripTests(_TempConfigFixture):
    def test_set_then_get_returns_the_same_value(self):
        prefs.set("theme", "dark")
        self.assertEqual(prefs.get("theme"), "dark")

    def test_set_actually_persists_to_disk(self):
        prefs.set("theme", "dark")
        with mock.patch("bulkuninstaller.prefs._cache", None):
            self.assertEqual(prefs.get("theme"), "dark")

    def test_no_leftover_temp_file_after_a_successful_write(self):
        prefs.set("theme", "dark")
        self.assertEqual(self._leftover_tmp_files(), [])

    def test_existing_file_permissions_are_preserved_not_narrowed(self):
        # mkstemp() varsayılan olarak 0600 oluşturuyor - os.replace sonrası
        # hedef dosyanın GERÇEK (0644) izninden DAHA DAR kalmamalı.
        prefs.set("theme", "dark")
        prefs.set("theme", "light")  # ikinci yazım - önceki dosyanın üzerine
        mode = os.stat(self.config_path).st_mode & 0o777
        self.assertEqual(mode, 0o644)


class FsyncIsCalledTests(_TempConfigFixture):
    def test_fsync_is_called_on_the_temp_file(self):
        with mock.patch("os.fsync") as fsync_mock:
            prefs.set("theme", "dark")
        self.assertTrue(fsync_mock.called)


class FailureHandlingTests(_TempConfigFixture):
    def test_os_replace_failure_leaves_the_old_file_untouched(self):
        prefs.set("theme", "dark")  # gerçek, sağlıklı bir dosya oluştur
        with open(self.config_path, encoding="utf-8") as f:
            before = f.read()

        with mock.patch(
            "bulkuninstaller.prefs.os.replace",
            side_effect=OSError("disk full"),
        ):
            prefs.set("theme", "light")  # bu yazım başarısız olmalı

        with open(self.config_path, encoding="utf-8") as f:
            after = f.read()
        self.assertEqual(
            before, after,
            "os.replace başarısız olduğunda eski ayar dosyası değişmemeli",
        )

    def test_failed_write_does_not_leave_a_leftover_temp_file(self):
        with mock.patch(
            "bulkuninstaller.prefs.os.replace",
            side_effect=OSError("disk full"),
        ):
            prefs.set("theme", "dark")
        self.assertEqual(self._leftover_tmp_files(), [])

    def test_failed_write_does_not_raise_and_cache_stays_valid(self):
        with mock.patch(
            "bulkuninstaller.prefs.os.replace",
            side_effect=OSError("disk full"),
        ):
            prefs.set("theme", "dark")  # istisna fırlatmamalı
        # Diske yazılamasa da oturum içi önbellek geçerli kalmalı.
        self.assertEqual(prefs.get("theme"), "dark")


if __name__ == "__main__":
    unittest.main()
