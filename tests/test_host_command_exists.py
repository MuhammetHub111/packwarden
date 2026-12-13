"""host.py: command_exists()'in enjeksiyon-sız, host/Flatpak-uyumlu
komut kontrolü.

PackWarden güvenlik denetimi bulgusu (E4): `name`, bir shell string'ine
f-string ile gömülüyordu (`f"command -v {name}"`) - şu an bu fonksiyonu
çağıran 14 yerin tamamı sabit string olduğu için bugün sömürülebilir
değil, ama ileriye dönük bir risk. Düzeltme: `name` artık `$1` konumsal
parametresi olarak geçiyor, shell komutunun kendisi sabit kalıyor.

Gerçek sistem komutlarına (gerçekten var olan "sh" ve kesinlikle var
olmayan bir ad) bakılır - bunlar salt okunur kontroller, hiçbir paket
kurulmaz/kaldırılmaz.

Çalıştırma:
    PYTHONPATH=src python3 -m unittest tests.test_host_command_exists -v
"""

import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller import host  # noqa: E402


class RealCommandDetectionTests(unittest.TestCase):
    """1 ve 2: gerçekten var olan / olmayan komutlar için doğru sonuç."""

    def test_a_command_that_really_exists_returns_true(self):
        # "sh" her Linux sisteminde var olmak zorunda - host.py'nin
        # kendisi zaten bunu çalıştırmak için kullanıyor.
        self.assertTrue(host.command_exists("sh"))

    def test_a_command_that_does_not_exist_returns_false(self):
        self.assertFalse(
            host.command_exists("packwarden-kesinlikle-yok-xyz123")
        )


class ShellInjectionIsNotExecutedTests(unittest.TestCase):
    """3: özel karakter içeren bir "komut adı" shell tarafından ayrı
    bir komut olarak ÇALIŞTIRILMAMALI - sadece (var olmayan) tek bir
    komut adı olarak aranmalı."""

    def test_shell_metacharacters_in_the_name_are_not_executed(self):
        marker_file = "/tmp/packwarden-e4-injection-marker-should-not-exist"
        if os.path.exists(marker_file):
            os.remove(marker_file)
        malicious = f"x; touch {marker_file}; echo"

        result = host.command_exists(malicious)

        self.assertFalse(
            result,
            "Enjeksiyon denemesi içeren bir ad 'komut bulundu' dönmemeli",
        )
        self.assertFalse(
            os.path.exists(marker_file),
            "'; touch ...' asla gerçekten ÇALIŞTIRILMAMALI",
        )
        if os.path.exists(marker_file):
            os.remove(marker_file)  # güvenlik ağı - test başarısız olsa bile temizle


class FlatpakBridgeBehaviorTests(unittest.TestCase):
    """4: IN_FLATPAK=True iken host_argv()'nin hâlâ
    flatpak-spawn --host eklediği - E4 düzeltmesi bu köprüyü
    DEĞİŞTİRMEMELİ."""

    def test_host_argv_still_prefixes_flatpak_spawn_when_in_flatpak(self):
        with mock.patch("bulkuninstaller.host.IN_FLATPAK", True):
            result = host.host_argv(["sh", "-c", "command -v \"$1\"", "_", "wine"])
        self.assertEqual(
            result[:2], ["flatpak-spawn", "--host"],
            "Flatpak içindeyken host_argv() hâlâ flatpak-spawn --host eklemeli",
        )
        self.assertEqual(result[2:], ["sh", "-c", "command -v \"$1\"", "_", "wine"])

    def test_host_argv_does_not_prefix_outside_flatpak(self):
        with mock.patch("bulkuninstaller.host.IN_FLATPAK", False):
            result = host.host_argv(["sh", "-c", "command -v \"$1\"", "_", "wine"])
        self.assertEqual(result, ["sh", "-c", "command -v \"$1\"", "_", "wine"])


class CommandIsPassedAsASeparateArgumentTests(unittest.TestCase):
    """5: `name`'in artık bir shell string'ine gömülmediğinin, gerçek
    bir argv elemanı olarak geçtiğinin doğrudan kanıtı - run()'u
    gözetleyerek gerçek argv listesini inceliyoruz."""

    def test_name_appears_as_its_own_argv_element_not_embedded_in_a_string(self):
        captured = {}

        def fake_run(argv, timeout=None):
            captured["argv"] = argv
            return mock.Mock(returncode=0)

        with mock.patch("bulkuninstaller.host.run", side_effect=fake_run):
            host.command_exists("wine")

        argv = captured["argv"]
        # "wine" argv içinde KENDİ, AYRI bir elemanı olmalı - hiçbir
        # elemanın İÇİNDE bir alt dize olarak gömülü olmamalı (eski
        # f"command -v {name}" deseninde olduğu gibi).
        self.assertIn("wine", argv)
        for element in argv:
            if element == "wine":
                continue
            self.assertNotIn(
                "wine", element,
                f"'wine' bir shell string'inin içine gömülmüş görünüyor: {element!r}",
            )

    def test_the_shell_command_string_itself_is_constant(self):
        captured = {}

        def fake_run(argv, timeout=None):
            captured["argv"] = argv
            return mock.Mock(returncode=0)

        with mock.patch("bulkuninstaller.host.run", side_effect=fake_run):
            host.command_exists("pacman")
        argv_pacman = captured["argv"]

        with mock.patch("bulkuninstaller.host.run", side_effect=fake_run):
            host.command_exists("dnf")
        argv_dnf = captured["argv"]

        # "sh -c <sabit-komut>" kısmı İKİ farklı ad için de BİREBİR AYNI
        # olmalı - değişen tek şey sonundaki argv elemanı.
        self.assertEqual(argv_pacman[:3], argv_dnf[:3])


class RunPrivilegedMissingPkexecTests(unittest.TestCase):
    """Madde A (B1): pkexec kurulu değilse (ör. i3/sway gibi bir polkit
    ajanı olmayan minimal masaüstü), run_privileged() ham bir
    FileNotFoundError sızdırmak yerine anlaşılır bir hata döndürmeli -
    ve bu, backends/base.py:Backend.remove()'ın "cancelled" (126/127)
    olarak ele aldığı koddan AYRI olmalı, çünkü eksik pkexec bir
    kullanıcı iptali değil, gerçek bir yapılandırma sorunudur."""

    def test_missing_pkexec_does_not_raise(self):
        with mock.patch(
            "bulkuninstaller.host.command_exists", return_value=False
        ):
            try:
                result = host.run_privileged(["pacman", "-R", "foo"])
            except FileNotFoundError:
                self.fail("run_privileged() ham FileNotFoundError sızdırdı")
        self.assertIsNotNone(result)

    def test_missing_pkexec_returncode_is_not_126_or_127(self):
        # 126/127 pkexec'in KENDİSİ çalışıp "kullanıcı reddetti/
        # yetkilendirme başarısız" demek içindir - pkexec'in hiç kurulu
        # olmaması bununla KARIŞTIRILMAMALI (sessiz "iptal" sanılmamalı).
        with mock.patch(
            "bulkuninstaller.host.command_exists", return_value=False
        ):
            result = host.run_privileged(["pacman", "-R", "foo"])
        self.assertNotIn(result.returncode, (126, 127))

    def test_missing_pkexec_stderr_mentions_pkexec_and_stdout_is_empty(self):
        with mock.patch(
            "bulkuninstaller.host.command_exists", return_value=False
        ):
            result = host.run_privileged(["pacman", "-R", "foo"])
        self.assertIn("pkexec", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_missing_pkexec_result_is_a_real_completed_process(self):
        # Çağıran taraf (Backend.remove()) proc.returncode/.stdout/.stderr
        # okuyor - dönen nesne gerçek bir CompletedProcess olmalı, özel
        # bir tür değil.
        with mock.patch(
            "bulkuninstaller.host.command_exists", return_value=False
        ):
            result = host.run_privileged(["pacman", "-R", "foo"])
        self.assertIsInstance(result, subprocess.CompletedProcess)

    def test_missing_pkexec_never_actually_invokes_run(self):
        with mock.patch(
            "bulkuninstaller.host.command_exists", return_value=False
        ), mock.patch("bulkuninstaller.host.run") as run_mock:
            host.run_privileged(["pacman", "-R", "foo"])
        run_mock.assert_not_called()


class RunPrivilegedPresentPkexecTests(unittest.TestCase):
    """pkexec kuruluysa davranış tamamen eskisi gibi kalmalı -
    run(["pkexec"] + argv, timeout=...) değişmeden çağrılmalı."""

    def test_present_pkexec_delegates_to_run_unchanged(self):
        with mock.patch(
            "bulkuninstaller.host.command_exists", return_value=True
        ), mock.patch(
            "bulkuninstaller.host.run", return_value="sentinel"
        ) as run_mock:
            result = host.run_privileged(["pacman", "-R", "foo"])
        run_mock.assert_called_once_with(
            ["pkexec", "pacman", "-R", "foo"], timeout=1800
        )
        self.assertEqual(result, "sentinel")

    def test_present_pkexec_forwards_a_custom_timeout(self):
        with mock.patch(
            "bulkuninstaller.host.command_exists", return_value=True
        ), mock.patch("bulkuninstaller.host.run") as run_mock:
            host.run_privileged(["pacman", "-R", "foo"], timeout=42)
        run_mock.assert_called_once_with(
            ["pkexec", "pacman", "-R", "foo"], timeout=42
        )


if __name__ == "__main__":
    unittest.main()
