"""appicons.py:build_maps() - .desktop dosyalarından ikon/başlatıcı/
kategori eşlemesi kurulumu.

Gerçek bir kullanıcı raporunda doğrulandı: Flatpak'ın HER uygulaması
"Exec=/usr/bin/flatpak run ..." ile başlatıldığı için, sezgisel
eşlemenin exec_base (Exec='in ilk kelimesi) anahtarı HER ZAMAN
"flatpak" oluyordu - hangi Flatpak uygulaması önce taranırsa o,
gerçek `flatpak` paketinin (pacman'daki CLI aracı, kendi .desktop
dosyası olmadığı için pacman'ın kesin eşlemesiyle de düzeltilemeyen)
ikonunu/kategorisini/başlatıcısını çalıyordu (Spotify örneği canlı
gözlemlendi). Bu dosya hem bu kök nedeni yeniden üreten testleri, hem
düzeltmenin mevcut, doğru davranışları (yerel uygulama eşlemesi,
pacman kesin eşlemesi) bozmadığını doğruluyor.

Gerçek sisteme hiç dokunulmaz - APP_DIRS/_EXTRA_APP_DIRS geçici
klasörlere taklit edilir, host.run (pacman) taklit edilir.

Çalıştırma:
    PYTHONPATH=src python3 -m unittest tests.test_appicons_build_maps -v
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller import appicons  # noqa: E402


def _write_desktop(path, *, icon=None, exec_line=None, name=None, categories=None):
    lines = ["[Desktop Entry]"]
    if icon is not None:
        lines.append(f"Icon={icon}")
    if exec_line is not None:
        lines.append(f"Exec={exec_line}")
    if name is not None:
        lines.append(f"Name={name}")
    if categories is not None:
        lines.append(f"Categories={categories}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


class BuildMapsTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.native_dir = os.path.join(self.tmp.name, "applications")
        self.flatpak_dir = os.path.join(self.tmp.name, "flatpak-exports")
        os.makedirs(self.native_dir)
        os.makedirs(self.flatpak_dir)

        self.app_dirs_patcher = mock.patch.object(
            appicons, "APP_DIRS", (self.native_dir,)
        )
        self.extra_dirs_patcher = mock.patch.object(
            appicons, "_EXTRA_APP_DIRS", (self.flatpak_dir,)
        )
        self.app_dirs_patcher.start()
        self.extra_dirs_patcher.start()
        self.addCleanup(self.app_dirs_patcher.stop)
        self.addCleanup(self.extra_dirs_patcher.stop)

    def _build_maps_with_no_pacman_match(self):
        """pacman kesin eşlemesini devre dışı bırakır (boş çıktı) - testin
        SADECE sezgisel/exec_base katmanını izole etmesi için."""
        with mock.patch.object(
            appicons.host, "run",
            return_value=mock.Mock(returncode=0, stdout=""),
        ):
            return appicons.build_maps()


class FlatpakSharedLauncherDoesNotPoisonThePackageTests(BuildMapsTestBase):
    """Gerçek kullanıcı raporu: tek bir Flatpak uygulaması bile (çakışma
    sayısı 1 olsa da) gerçek `flatpak` paketinin ikonunu/kategorisini/
    başlatıcısını çalmamalı - bu yüzden düzeltme SADECE çakışma sayımına
    değil, bilinen genel başlatıcıların sabit bir listesine de dayanıyor."""

    def test_single_flatpak_app_does_not_poison_the_flatpak_package_icon(self):
        _write_desktop(
            os.path.join(self.flatpak_dir, "com.spotify.Client.desktop"),
            icon="spotify", exec_line="/usr/bin/flatpak run com.spotify.Client",
            name="Spotify", categories="AudioVideo;Audio;",
        )
        icons, launchers, categories, _paths = self._build_maps_with_no_pacman_match()
        self.assertNotIn("flatpak", icons)
        self.assertNotIn("flatpak", launchers)
        self.assertNotIn("flatpak", categories)

    def test_spotify_itself_still_gets_its_own_icon_via_desktop_id_and_name(self):
        _write_desktop(
            os.path.join(self.flatpak_dir, "com.spotify.Client.desktop"),
            icon="spotify", exec_line="/usr/bin/flatpak run com.spotify.Client",
            name="Spotify", categories="AudioVideo;Audio;",
        )
        icons, launchers, categories, _paths = self._build_maps_with_no_pacman_match()
        self.assertEqual(icons.get("com.spotify.client"), "spotify")
        self.assertEqual(icons.get("spotify"), "spotify")
        self.assertEqual(launchers.get("spotify"), "com.spotify.Client")
        self.assertEqual(categories.get("spotify"), "Audio & Video")


class NativeAppExecBaseMatchingStillWorksTests(BuildMapsTestBase):
    """Yerel bir uygulamanın (dolphin gibi) ikili adı paket adıyla birebir
    aynıysa, exec_base üzerinden eşleme hâlâ çalışmalı - düzeltme SADECE
    bilinen genel başlatıcıları/çakışan anahtarları engelliyor, genel
    sezgisel mekanizmayı bozmuyor."""

    def test_dolphin_binary_name_still_matches_the_dolphin_package(self):
        _write_desktop(
            os.path.join(self.native_dir, "org.kde.dolphin.desktop"),
            icon="system-file-manager", exec_line="/usr/bin/dolphin %u",
            name="Dolphin", categories="System;",
        )
        icons, launchers, _categories, _paths = self._build_maps_with_no_pacman_match()
        self.assertEqual(icons.get("dolphin"), "system-file-manager")
        self.assertEqual(launchers.get("dolphin"), "org.kde.dolphin")


class UnknownSharedExecBaseCollisionTests(BuildMapsTestBase):
    """Önceden bilinmeyen (sabit listede olmayan) bir exec_base, iki
    FARKLI .desktop dosyası tarafından paylaşılırsa, bu da güvenilmez
    sayılıp hiç kullanılmamalı - sabit listeye ek bir güvenlik katmanı."""

    def test_two_different_apps_sharing_an_unlisted_wrapper_neither_gets_it(self):
        _write_desktop(
            os.path.join(self.native_dir, "app-one.desktop"),
            icon="icon-one", exec_line="somewrapper --launch app-one",
            name="App One",
        )
        _write_desktop(
            os.path.join(self.native_dir, "app-two.desktop"),
            icon="icon-two", exec_line="somewrapper --launch app-two",
            name="App Two",
        )
        icons, launchers, _categories, _paths = self._build_maps_with_no_pacman_match()
        self.assertNotIn("somewrapper", icons)
        self.assertNotIn("somewrapper", launchers)
        # Kendi desktop_id/Name'leri hâlâ sağlam - sadece paylaşılan
        # exec_base anahtarı devre dışı kaldı.
        self.assertEqual(icons.get("app-one"), "icon-one")
        self.assertEqual(icons.get("app-two"), "icon-two")

    def test_a_wrapper_claimed_by_only_one_app_is_still_used(self):
        # Negatif kontrol: çoklu-iddia YOKKEN exec_base hâlâ çalışmalı.
        _write_desktop(
            os.path.join(self.native_dir, "app-one.desktop"),
            icon="icon-one", exec_line="onlyoneclaims app-one",
            name="App One",
        )
        icons, _launchers, _categories, _paths = self._build_maps_with_no_pacman_match()
        self.assertEqual(icons.get("onlyoneclaims"), "icon-one")


class PacmanExactMatchTests(BuildMapsTestBase):
    """pacman'ın kesin eşlemesi hem sezgisel eşlemeyi (yanlış bir exec_base
    çakışması dahil) EZMELİ hem de pacman komutu başarısız olunca
    ÇÖKMEDEN sezgisel sonuca düşmeli."""

    def test_pacman_exact_match_overrides_a_conflicting_heuristic_guess(self):
        # Sezgisel katman, ALAKASIZ bir uygulamanın exec_base'i yüzünden
        # "realapp-pkg" anahtarını yanlış bir ikonla doldurmuş olabilir -
        # pacman'ın kesin eşlemesi bunu EZMELİ.
        _write_desktop(
            os.path.join(self.native_dir, "decoy.desktop"),
            icon="decoy-icon", exec_line="/usr/bin/realapp-pkg",
            name="Decoy",
        )
        correct_desktop = os.path.join(self.native_dir, "correct.desktop")
        _write_desktop(
            correct_desktop,
            icon="correct-icon", exec_line="/usr/bin/somethingelse",
            name="Correct App",
        )
        fake_stdout = f"realapp-pkg {correct_desktop}\n"
        with mock.patch.object(
            appicons.host, "run",
            return_value=mock.Mock(returncode=0, stdout=fake_stdout),
        ):
            icons, launchers, _categories, _paths = appicons.build_maps()
        self.assertEqual(icons.get("realapp-pkg"), "correct-icon")
        self.assertEqual(launchers.get("realapp-pkg"), "correct")

    def test_pacman_failure_falls_back_to_heuristic_without_crashing(self):
        _write_desktop(
            os.path.join(self.native_dir, "org.kde.dolphin.desktop"),
            icon="system-file-manager", exec_line="/usr/bin/dolphin %u",
            name="Dolphin",
        )
        with mock.patch.object(
            appicons.host, "run", side_effect=OSError("pacman bulunamadı"),
        ):
            icons, _launchers, _categories, _paths = appicons.build_maps()
        self.assertEqual(icons.get("dolphin"), "system-file-manager")


class LauncherPathsTests(BuildMapsTestBase):
    """`launcher_paths` - SADECE pacman'ın sahipliğini doğruladığı
    paketler için .desktop dosyasının MUTLAK yolunu taşıyan 4. eşleme.
    Gerçek bir kullanıcı raporunda doğrulandı: pacman'dan kurulu Heroic
    ile aynı desktop ID'yi paylaşan bir Flatpak kurulumu varken,
    `gtk-launch <id>` `$XDG_DATA_DIRS` sırasına göre YANLIŞ (Flatpak'ın)
    dosyasını buluyordu - MUTLAK yol bu belirsizliği ortadan kaldırıyor
    (bkz. window.py:_launch_argv())."""

    def test_pacman_owned_desktop_file_path_is_recorded(self):
        owned_desktop = os.path.join(self.native_dir, "com.heroicgameslauncher.hgl.desktop")
        _write_desktop(
            owned_desktop,
            icon="heroic-icon", exec_line="/usr/bin/heroic %U",
            name="Heroic Games Launcher",
        )
        fake_stdout = f"heroic-games-launcher {owned_desktop}\n"
        with mock.patch.object(
            appicons.host, "run",
            return_value=mock.Mock(returncode=0, stdout=fake_stdout),
        ):
            _icons, _launchers, _categories, paths = appicons.build_maps()
        self.assertEqual(paths.get("heroic-games-launcher"), owned_desktop)

    def test_heuristic_only_match_does_not_populate_launcher_paths(self):
        # pacman eslemesi DEVRE DISI (bos cikti) - sadece sezgisel
        # eslesme var. launcher_paths HICBIR anahtar icin dolmamali,
        # cunku sahiplik hic DOGRULANMADI.
        _write_desktop(
            os.path.join(self.native_dir, "org.kde.dolphin.desktop"),
            icon="system-file-manager", exec_line="/usr/bin/dolphin %u",
            name="Dolphin",
        )
        _icons, _launchers, _categories, paths = self._build_maps_with_no_pacman_match()
        self.assertEqual(paths, {})

    def test_launcher_path_is_recorded_even_without_an_icon_field(self):
        # Ikon alani bos olsa bile sahiplik GECERLI - launcher_paths bu
        # bilgiye (ikon varligina) bagimli olmamali, sadece gercekten
        # ayristirilabilen bir .desktop dosyasina bagimli.
        owned_desktop = os.path.join(self.native_dir, "no-icon-app.desktop")
        _write_desktop(owned_desktop, exec_line="/usr/bin/no-icon-app", name="No Icon App")
        fake_stdout = f"no-icon-pkg {owned_desktop}\n"
        with mock.patch.object(
            appicons.host, "run",
            return_value=mock.Mock(returncode=0, stdout=fake_stdout),
        ):
            _icons, _launchers, _categories, paths = appicons.build_maps()
        self.assertEqual(paths.get("no-icon-pkg"), owned_desktop)


class ExecBaseCollisionIsOrderIndependentTests(BuildMapsTestBase):
    """İlk .desktop dosyasının talep ettiği bir exec_base, `icons`/
    `launchers`/`categories` sözlüklerine HİÇBİR ZAMAN erken yazılmıyor -
    build_maps() TÜM taramayı bitirip exec_base_claimants'ı tamamen
    doldurana kadar bu üç sözlüğe exec_base üzerinden hiç yazmıyor (bkz.
    appicons.py: yazma işlemi ayrı, tarama bittikten SONRA çalışan bir
    döngüde, satır ~231-237). Bu yüzden "önce eklenip sonra kaldırılma"
    diye bir durum yok - hiç eklenmiyor ki kaldırılsın. Bu test,
    os.listdir()'in döndürdüğü sırayı TERS çevirerek sonucun
    değişmediğini kanıtlıyor."""

    def test_result_is_identical_regardless_of_scan_order(self):
        _write_desktop(
            os.path.join(self.native_dir, "app-one.desktop"),
            icon="icon-one", exec_line="somewrapper --launch app-one",
            name="App One",
        )
        _write_desktop(
            os.path.join(self.native_dir, "app-two.desktop"),
            icon="icon-two", exec_line="somewrapper --launch app-two",
            name="App Two",
        )
        real_listdir = os.listdir

        def reversed_listdir(path):
            return list(reversed(real_listdir(path)))

        with mock.patch.object(appicons.os, "listdir", side_effect=reversed_listdir):
            icons, launchers, _categories, _paths = self._build_maps_with_no_pacman_match()

        self.assertNotIn("somewrapper", icons)
        self.assertNotIn("somewrapper", launchers)
        self.assertEqual(icons.get("app-one"), "icon-one")
        self.assertEqual(icons.get("app-two"), "icon-two")

    def test_result_is_identical_when_the_conflicting_claim_is_scanned_first(self):
        # Ayni senaryo, ama bu sefer gercek dosya sistemi sirasina
        # GUVENMEDEN, iki uygulamayi FARKLI klasorlerde (APP_DIRS'teki
        # farkli sira) olusturup build_maps()'in onlari hangi sirayla
        # tarayacagini kontrol ediyoruz - "once gelen kazanir" diye bir
        # mantik olsaydi bu iki test FARKLI sonuc verirdi.
        first_dir = os.path.join(self.tmp.name, "first")
        second_dir = os.path.join(self.tmp.name, "second")
        os.makedirs(first_dir)
        os.makedirs(second_dir)
        _write_desktop(
            os.path.join(first_dir, "app-two.desktop"),
            icon="icon-two", exec_line="somewrapper --launch app-two",
            name="App Two",
        )
        _write_desktop(
            os.path.join(second_dir, "app-one.desktop"),
            icon="icon-one", exec_line="somewrapper --launch app-one",
            name="App One",
        )
        with mock.patch.object(appicons, "APP_DIRS", (first_dir, second_dir)), \
             mock.patch.object(appicons, "_EXTRA_APP_DIRS", ()):
            icons, launchers, _categories, _paths = self._build_maps_with_no_pacman_match()

        self.assertNotIn("somewrapper", icons)
        self.assertNotIn("somewrapper", launchers)
        self.assertEqual(icons.get("app-one"), "icon-one")
        self.assertEqual(icons.get("app-two"), "icon-two")


if __name__ == "__main__":
    unittest.main()
