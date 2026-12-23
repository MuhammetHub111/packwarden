"""games/steam.py:SteamGameBackend.list_packages() - `.acf` manifest'teki
`installdir` alanının `steamapps/common/` kütüphane kökünün DIŞINA
çıkamadığının doğrulanması.

Kök neden (düzeltmeden önce): `candidate = os.path.join(steamapps,
"common", installdir)` hiç doğrulanmadan `install_path` olarak
kullanılıyordu - `installdir` içinde "../.." geçen bozuk/kurcalanmış bir
.acf, candidate'i steamapps/common'un dışına çıkarabiliyordu (izole bir
probla kanıtlandı). Bu alan yalnızca GÖRÜNTÜLEME için kullanıldığından
(remove() hiç okumuyor) risk sınırlıydı, ama yanlış/yanıltıcı bir yol
gösterilmemeli.

Gerçek Steam kurulumuna hiç dokunulmaz - sahte, geçici bir steamapps
ağacıyla çalışılır.

Çalıştırma:
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_steam_install_path_safety -v
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import steam  # noqa: E402


def _write_acf(steamapps, appid, name, installdir):
    path = os.path.join(steamapps, f"appmanifest_{appid}.acf")
    with open(path, "w", encoding="utf-8") as f:
        f.write(
            '"AppState"\n{\n'
            f'\t"appid"\t\t"{appid}"\n'
            f'\t"name"\t\t"{name}"\n'
            f'\t"installdir"\t\t"{installdir}"\n'
            '\t"StateFlags"\t\t"4"\n'
            '\t"SizeOnDisk"\t\t"100"\n'
            '}\n'
        )


class SteamInstallPathTraversalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.steamapps = os.path.join(self.tmp.name, "steamapps")
        os.makedirs(os.path.join(self.steamapps, "common"))
        self.patcher = mock.patch.object(
            steam, "_all_steamapps_dirs", return_value=[self.steamapps]
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        # studios_for() gercek bir ag istegi atmasin.
        self.studios_patcher = mock.patch.object(
            steam, "studios_for", return_value={}
        )
        self.studios_patcher.start()
        self.addCleanup(self.studios_patcher.stop)

    def test_traversal_installdir_does_not_escape_common(self):
        # Hedefin KENDISI gercekten var olmali ki (os.path.isdir kontrolu
        # gecsin) traversal'in sonucu test edilebilsin.
        outside = os.path.join(self.tmp.name, "OUTSIDE_SECRET")
        os.makedirs(outside)
        _write_acf(self.steamapps, "100", "Traversal Game", "../../OUTSIDE_SECRET")

        packages = steam.SteamGameBackend().list_packages()
        self.assertEqual(len(packages), 1)
        self.assertEqual(
            packages[0].install_path, "",
            "traversal eden installdir icin install_path BOS olmaliydi",
        )

    def test_absolute_installdir_does_not_escape_common(self):
        outside = os.path.join(self.tmp.name, "AbsoluteElsewhere")
        os.makedirs(outside)
        _write_acf(self.steamapps, "101", "Absolute Game", outside)

        packages = steam.SteamGameBackend().list_packages()
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].install_path, "")

    def test_valid_installdir_is_accepted_normally(self):
        valid_dir = os.path.join(self.steamapps, "common", "RealGame")
        os.makedirs(valid_dir)
        _write_acf(self.steamapps, "102", "Real Game", "RealGame")

        packages = steam.SteamGameBackend().list_packages()
        self.assertEqual(len(packages), 1)
        self.assertEqual(
            os.path.realpath(packages[0].install_path), os.path.realpath(valid_dir)
        )

    def test_missing_installdir_target_results_in_empty_install_path(self):
        _write_acf(self.steamapps, "103", "Missing Game", "DoesNotExist")
        packages = steam.SteamGameBackend().list_packages()
        self.assertEqual(len(packages), 1)
        self.assertEqual(packages[0].install_path, "")


if __name__ == "__main__":
    unittest.main()
