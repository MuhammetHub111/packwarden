"""games/_icons.py:cached_icon()/_is_downloadable_url() - yalnızca
http(s) şemalarının kabul edildiğinin, `file://`/`ftp://`/bozuk URL'lerin
reddedildiğinin ve bu reddin GERÇEK ağ isteğinden ÖNCE yapıldığının
doğrulanması.

Kök neden (düzeltmeden önce): `urllib.request.urlopen(url)` herhangi bir
şemayı (file:// dahil) kabul ediyordu - Heroic'in kendi store_cache/
*.json önbelleği kurcalanırsa, bu PackWarden'ı yerel bir dosyanın
içeriğini ikon önbelleğine KOPYALAYAN bir okuma gadget'ına çevirebilirdi
(canlı doğrulandı - PRoD denetiminde).

Gerçek ağa hiç istek gitmez (http(s) durumları `urllib.request.urlopen`
mock'lanarak test edilir) - sadece GEÇERLİ şemalarda indirme denemesi
BAŞLADIĞI, geçersizlerde HİÇ başlamadığı doğrulanır.

Çalıştırma:
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_heroic_icon_url_safety -v
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import _icons  # noqa: E402


class _FakeResponse:
    def __init__(self, data=b"fake-image-bytes"):
        self._data = data

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class IsDownloadableUrlTests(unittest.TestCase):
    """Saf fonksiyon seviyesinde - hiç ağ/disk erişimi yok."""

    def test_http_is_accepted(self):
        self.assertTrue(_icons._is_downloadable_url("http://example.com/icon.png"))

    def test_https_is_accepted(self):
        self.assertTrue(_icons._is_downloadable_url("https://example.com/icon.png"))

    def test_scheme_is_case_insensitive(self):
        self.assertTrue(_icons._is_downloadable_url("HTTPS://example.com/icon.png"))
        self.assertTrue(_icons._is_downloadable_url("HtTp://example.com/icon.png"))

    def test_file_scheme_is_rejected(self):
        self.assertFalse(_icons._is_downloadable_url("file:///etc/passwd"))
        self.assertFalse(_icons._is_downloadable_url("file:///home/user/.ssh/id_rsa"))

    def test_ftp_scheme_is_rejected(self):
        self.assertFalse(_icons._is_downloadable_url("ftp://example.com/icon.png"))

    def test_scheme_with_no_host_is_rejected(self):
        self.assertFalse(_icons._is_downloadable_url("http://"))
        self.assertFalse(_icons._is_downloadable_url("https:///just/a/path"))

    def test_malformed_url_does_not_crash(self):
        self.assertFalse(_icons._is_downloadable_url("not a url at all :: ///"))
        self.assertFalse(_icons._is_downloadable_url("http:///\x00bad"))

    def test_empty_and_none_are_rejected(self):
        self.assertFalse(_icons._is_downloadable_url(""))
        self.assertFalse(_icons._is_downloadable_url(None))

    def test_scheme_missing_entirely_is_rejected(self):
        self.assertFalse(_icons._is_downloadable_url("example.com/icon.png"))
        self.assertFalse(_icons._is_downloadable_url("//example.com/icon.png"))


class CachedIconRejectsUnsafeSchemesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.patcher = mock.patch.object(_icons, "_CACHE_DIR", self.tmp.name)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_file_url_is_rejected_before_any_network_call(self):
        with mock.patch("urllib.request.urlopen") as urlopen_mock:
            result = _icons.cached_icon("file:///etc/passwd")
        self.assertIsNone(result)
        urlopen_mock.assert_not_called()

    def test_file_url_does_not_copy_local_file_into_cache(self):
        secret = os.path.join(self.tmp.name, "..", "secret.txt")
        secret = os.path.abspath(secret)
        with open(secret, "w") as f:
            f.write("gizli-veri")
        self.addCleanup(os.remove, secret)
        with mock.patch("urllib.request.urlopen") as urlopen_mock:
            result = _icons.cached_icon(f"file://{secret}")
        self.assertIsNone(result)
        urlopen_mock.assert_not_called()
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_ftp_url_is_rejected_before_any_network_call(self):
        with mock.patch("urllib.request.urlopen") as urlopen_mock:
            result = _icons.cached_icon("ftp://example.com/icon.png")
        self.assertIsNone(result)
        urlopen_mock.assert_not_called()

    def test_malformed_url_does_not_crash_and_returns_none(self):
        with mock.patch("urllib.request.urlopen") as urlopen_mock:
            result = _icons.cached_icon("not-a-url-::://")
        self.assertIsNone(result)
        urlopen_mock.assert_not_called()

    def test_missing_host_is_rejected(self):
        with mock.patch("urllib.request.urlopen") as urlopen_mock:
            result = _icons.cached_icon("http://")
        self.assertIsNone(result)
        urlopen_mock.assert_not_called()


class CachedIconAcceptsHttpAndHttpsTests(unittest.TestCase):
    """Mevcut davranış (http(s) indirip önbellekleme) korunuyor mu -
    gerçek ağa hiç dokunmadan, urlopen taklit edilerek."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.patcher = mock.patch.object(_icons, "_CACHE_DIR", self.tmp.name)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_https_url_is_downloaded_and_cached(self):
        with mock.patch("urllib.request.urlopen", return_value=_FakeResponse()) as m:
            result = _icons.cached_icon("https://example.com/cover.jpg")
        self.assertIsNotNone(result)
        self.assertTrue(os.path.isfile(result))
        m.assert_called_once()

    def test_http_url_is_downloaded_and_cached(self):
        with mock.patch("urllib.request.urlopen", return_value=_FakeResponse()):
            result = _icons.cached_icon("http://example.com/cover.jpg")
        self.assertIsNotNone(result)
        self.assertTrue(os.path.isfile(result))

    def test_already_cached_https_icon_does_not_redownload(self):
        with mock.patch("urllib.request.urlopen", return_value=_FakeResponse()) as m:
            first = _icons.cached_icon("https://example.com/cover2.jpg")
        self.assertEqual(m.call_count, 1)
        with mock.patch("urllib.request.urlopen") as m2:
            second = _icons.cached_icon("https://example.com/cover2.jpg")
        self.assertEqual(first, second)
        m2.assert_not_called()

    def test_network_failure_returns_none_without_crashing(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("timeout")):
            result = _icons.cached_icon("https://example.com/unreachable.jpg")
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
