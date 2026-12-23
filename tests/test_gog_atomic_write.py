"""games/heroic.py:_write_json_atomic() - GOG installed.json yazımının
artık ATOMİK olduğunun doğrulanması (prefs.py:set() ile aynı desen).

Kök neden (düzeltmeden önce): `open(path, "w"); json.dump(...)` -
yazma SIRASINDA (süreç öldürülür/güç kesilir) kesilirse dosya yarım/
bozuk kalırdı; bir sonraki taramada TÜM GOG kütüphanesi (yalnızca
kaldırılan oyun değil) sessizce kaybolurdu (list_packages()
`isinstance(data, dict)` değilse `[]` döner).

Gerçek Heroic kurulumuna hiç dokunulmaz - izole, geçici dosyalarla
çalışılır.

Çalıştırma:
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_gog_atomic_write -v
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games.heroic import _write_json_atomic  # noqa: E402


class AtomicWriteSucceedsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "installed.json")

    def test_write_creates_file_with_correct_content(self):
        _write_json_atomic(self.path, {"installed": [{"appName": "x"}]})
        with open(self.path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data, {"installed": [{"appName": "x"}]})

    def test_no_leftover_temp_file_after_successful_write(self):
        _write_json_atomic(self.path, {"installed": []})
        entries = os.listdir(self.tmp.name)
        self.assertEqual(entries, ["installed.json"])

    def test_existing_file_permissions_are_preserved(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"installed": []}, f)
        os.chmod(self.path, 0o640)
        _write_json_atomic(self.path, {"installed": [{"appName": "y"}]})
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o640)


class AtomicWriteFailureKeepsOldFileTests(unittest.TestCase):
    """Madde: yazma, kapatma ve değiştirme hatalarında eski dosyanın
    korunması; geçici dosyanın temizlenmesi."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "installed.json")
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"installed": [{"appName": "original"}]}, f)

    def _original_content(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def test_fsync_failure_keeps_old_file_and_cleans_temp(self):
        with mock.patch("os.fsync", side_effect=OSError("disk error")):
            buf = io.StringIO()
            with redirect_stderr(buf):
                _write_json_atomic(self.path, {"installed": [{"appName": "new"}]})
        self.assertEqual(self._original_content(), {"installed": [{"appName": "original"}]})
        self.assertEqual(os.listdir(self.tmp.name), ["installed.json"])
        self.assertIn("güncellenemedi", buf.getvalue())

    def test_replace_failure_keeps_old_file_and_cleans_temp(self):
        with mock.patch("os.replace", side_effect=OSError("rename failed")):
            buf = io.StringIO()
            with redirect_stderr(buf):
                _write_json_atomic(self.path, {"installed": [{"appName": "new"}]})
        self.assertEqual(self._original_content(), {"installed": [{"appName": "original"}]})
        self.assertEqual(os.listdir(self.tmp.name), ["installed.json"])
        self.assertIn("güncellenemedi", buf.getvalue())

    def test_mkstemp_failure_keeps_old_file(self):
        with mock.patch("tempfile.mkstemp", side_effect=OSError("no space left")):
            buf = io.StringIO()
            with redirect_stderr(buf):
                _write_json_atomic(self.path, {"installed": [{"appName": "new"}]})
        self.assertEqual(self._original_content(), {"installed": [{"appName": "original"}]})

    def test_json_dump_failure_keeps_old_file_and_cleans_temp(self):
        class Unserializable:
            pass
        buf = io.StringIO()
        with redirect_stderr(buf):
            _write_json_atomic(self.path, {"installed": [Unserializable()]})
        self.assertEqual(self._original_content(), {"installed": [{"appName": "original"}]})
        self.assertEqual(os.listdir(self.tmp.name), ["installed.json"])


if __name__ == "__main__":
    unittest.main()
