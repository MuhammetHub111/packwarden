"""games/heroic.py:epic_launch_argv()/gog_launch_argv()/amazon_launch_argv()
ve window.py:_launch_argv()'ın bu üçünü doğru yönlendirmesi.

Kök neden (gerçek bir kullanıcı raporuyla doğrulandı): Heroic'in
oluşturduğu oyun kısayolları "heroic://launch?appName=...&runner=..."
derin bağlantısını `xdg-open` ile sistemin x-scheme-handler/heroic
kaydına yönlendiriyor. Bu makinede CANLI doğrulandı: hem native
(pacman) hem Flatpak Heroic AYNI "com.heroicgameslauncher.hgl.desktop"
kimliğiyle bu şemayı kaydediyor; `$XDG_DATA_DIRS` sırası (Flatpak'ın
dışa aktarma dizini `/usr/share`'den ÖNCE geliyor) yüzünden `heroic://`
HER ZAMAN Flatpak'a gidiyor - oyun native tarafta kurulu olsa bile. Bu,
`appicons.py:build_maps()`'in KENDİ dokümantasyonunda tanımlanan AYNI
hastalık sınıfı (Heroic uygulamasının kendisi için zaten çözülmüş) -
burada Heroic İÇİNDEKİ oyunları etkileyen varyantı çözülüyor: sistemin
ambigü çözümlemesine hiç güvenmeden, PackWarden'ın zaten bildiği kökten
doğru Heroic kopyası doğrudan hedefleniyor.

Gerçek Heroic kurulumuna/GTK'ya hiç dokunulmaz - `_config_roots()` ve
app_name arama fonksiyonları taklit edilir, hiçbir gerçek `heroic`/
`flatpak` süreci başlatılmaz.

Çalıştırma (window.py testleri GTK gerektirdiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_heroic_launch -v
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller.games import heroic  # noqa: E402


class EpicLaunchArgvTests(unittest.TestCase):
    def test_bare_id_resolves_via_the_single_root_that_has_it(self):
        with mock.patch.object(
            heroic, "_config_roots",
            return_value=[("native", "/n"), ("flatpak", "/f")],
        ), mock.patch.object(
            heroic.HeroicEpicBackend, "_epic_app_names",
            side_effect=lambda root: {"GTA5"} if root == "/n" else set(),
        ):
            argv = heroic.epic_launch_argv("GTA5")
        self.assertEqual(argv, ["heroic", "heroic://launch?appName=GTA5&runner=legendary"])

    def test_bare_id_found_only_in_flatpak_root_uses_flatpak_run(self):
        with mock.patch.object(
            heroic, "_config_roots",
            return_value=[("native", "/n"), ("flatpak", "/f")],
        ), mock.patch.object(
            heroic.HeroicEpicBackend, "_epic_app_names",
            side_effect=lambda root: {"Fortnite"} if root == "/f" else set(),
        ):
            argv = heroic.epic_launch_argv("Fortnite")
        self.assertEqual(argv, [
            "flatpak", "run", "com.heroicgameslauncher.hgl",
            "heroic://launch?appName=Fortnite&runner=legendary",
        ])

    def test_tagged_native_id_goes_straight_to_the_native_binary_no_search_needed(self):
        with mock.patch.object(
            heroic, "_config_roots",
            return_value=[("native", "/n"), ("flatpak", "/f")],
        ), mock.patch.object(
            heroic.HeroicEpicBackend, "_epic_app_names",
        ) as mocked_names:
            argv = heroic.epic_launch_argv("native:Curry")
        mocked_names.assert_not_called()  # etiketli id icin arama hic gerekmiyor
        self.assertEqual(argv, ["heroic", "heroic://launch?appName=Curry&runner=legendary"])

    def test_tagged_flatpak_id_goes_straight_to_flatpak_run(self):
        with mock.patch.object(
            heroic, "_config_roots",
            return_value=[("native", "/n"), ("flatpak", "/f")],
        ):
            argv = heroic.epic_launch_argv("flatpak:Curry")
        self.assertEqual(argv, [
            "flatpak", "run", "com.heroicgameslauncher.hgl",
            "heroic://launch?appName=Curry&runner=legendary",
        ])

    def test_unresolvable_app_name_returns_none_not_a_guess(self):
        with mock.patch.object(
            heroic, "_config_roots", return_value=[("native", "/n")],
        ), mock.patch.object(
            heroic.HeroicEpicBackend, "_epic_app_names", return_value=set(),
        ):
            self.assertIsNone(heroic.epic_launch_argv("ghost-app"))

    def test_no_roots_at_all_returns_none(self):
        with mock.patch.object(heroic, "_config_roots", return_value=[]):
            self.assertIsNone(heroic.epic_launch_argv("anything"))


class GogAndAmazonLaunchArgvTests(unittest.TestCase):
    """GOG'un "runner=gog" degeri canli bir Heroic kisayolundan
    (Beneath a Steel Sky) dogrulandi - Amazon icin "nile" degeri
    dogrulanamadi (bu makinede kurulu Amazon oyunu yok), bkz.
    amazon_launch_argv()'nin kendi docstring'i."""

    def test_gog_bare_id_resolves_with_gog_runner(self):
        with mock.patch.object(
            heroic, "_config_roots", return_value=[("native", "/n")],
        ), mock.patch.object(
            heroic.HeroicGogBackend, "_gog_app_names", return_value={"1207658695"},
        ):
            argv = heroic.gog_launch_argv("1207658695")
        self.assertEqual(
            argv, ["heroic", "heroic://launch?appName=1207658695&runner=gog"]
        )

    def test_gog_tagged_flatpak_id_uses_flatpak_run(self):
        with mock.patch.object(
            heroic, "_config_roots",
            return_value=[("native", "/n"), ("flatpak", "/f")],
        ):
            argv = heroic.gog_launch_argv("flatpak:g1")
        self.assertEqual(argv, [
            "flatpak", "run", "com.heroicgameslauncher.hgl",
            "heroic://launch?appName=g1&runner=gog",
        ])

    def test_amazon_bare_id_resolves_with_nile_runner(self):
        with mock.patch.object(
            heroic, "_config_roots", return_value=[("native", "/n")],
        ), mock.patch.object(
            heroic.HeroicAmazonBackend, "_amazon_app_names", return_value={"a1"},
        ):
            argv = heroic.amazon_launch_argv("a1")
        self.assertEqual(
            argv, ["heroic", "heroic://launch?appName=a1&runner=nile"]
        )

    def test_amazon_unresolvable_returns_none(self):
        with mock.patch.object(
            heroic, "_config_roots", return_value=[("native", "/n")],
        ), mock.patch.object(
            heroic.HeroicAmazonBackend, "_amazon_app_names", return_value=set(),
        ):
            self.assertIsNone(heroic.amazon_launch_argv("ghost"))


class WindowLaunchArgvRoutingTests(unittest.TestCase):
    """window.py:_launch_argv()'ın üç Heroic kaynağını doğru
    çözümleyicilere yönlendirdiğinin, ve MEVCUT (flatpak/snap/
    appimage/wine/jenerik) dallarının ETKİLENMEDİĞİNİN doğrulanması."""

    def setUp(self):
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from bulkuninstaller import window
        self.window_module = window

    def _pkg(self, **overrides):
        from bulkuninstaller.backends.base import Package
        base = dict(id="x", name="X", version="", size=0, description="", source="flatpak")
        base.update(overrides)
        return Package(**base)

    class _FakeWindow:
        def __init__(self):
            self._launcher_paths = {}
            self._launcher_map = {}

    def test_heroic_epic_routes_through_epic_launch_argv(self):
        fake = self._FakeWindow()
        pkg = self._pkg(source="heroic-epic", id="GTA5", name="GTA V")
        with mock.patch.object(
            heroic, "epic_launch_argv", return_value=["heroic", "heroic://launch?appName=GTA5&runner=legendary"]
        ) as mocked:
            argv = self.window_module.MainWindow._launch_argv(fake, pkg)
        mocked.assert_called_once_with("GTA5")
        self.assertEqual(argv, ["heroic", "heroic://launch?appName=GTA5&runner=legendary"])

    def test_heroic_gog_routes_through_gog_launch_argv(self):
        fake = self._FakeWindow()
        pkg = self._pkg(source="heroic-gog", id="1207658695", name="Beneath a Steel Sky")
        with mock.patch.object(heroic, "gog_launch_argv", return_value=["heroic", "url"]) as mocked:
            argv = self.window_module.MainWindow._launch_argv(fake, pkg)
        mocked.assert_called_once_with("1207658695")
        self.assertEqual(argv, ["heroic", "url"])

    def test_heroic_amazon_routes_through_amazon_launch_argv(self):
        fake = self._FakeWindow()
        pkg = self._pkg(source="heroic-amazon", id="a1", name="Amazon Game")
        with mock.patch.object(heroic, "amazon_launch_argv", return_value=["heroic", "url"]) as mocked:
            argv = self.window_module.MainWindow._launch_argv(fake, pkg)
        mocked.assert_called_once_with("a1")
        self.assertEqual(argv, ["heroic", "url"])

    def test_lutris_epic_routes_through_lutris_epic_launch_argv(self):
        from bulkuninstaller.games import lutris_epic
        fake = self._FakeWindow()
        pkg = self._pkg(source="lutris-epic", id="1:app-amongus", name="Among Us")
        with mock.patch.object(
            lutris_epic, "launch_argv",
            return_value=["env", "WINEPREFIX=/prefix", "wine", "/prefix/Among Us.exe"],
        ) as mocked:
            argv = self.window_module.MainWindow._launch_argv(fake, pkg)
        mocked.assert_called_once_with("1:app-amongus")
        self.assertEqual(argv, ["env", "WINEPREFIX=/prefix", "wine", "/prefix/Among Us.exe"])

    def test_heroic_resolution_failure_returns_none_not_a_fallback_guess(self):
        fake = self._FakeWindow()
        fake._launcher_map = {"gta v": "some-other.desktop"}  # yanlissa KULLANILMAMALI
        pkg = self._pkg(source="heroic-epic", id="GTA5", name="GTA V")
        with mock.patch.object(heroic, "epic_launch_argv", return_value=None):
            argv = self.window_module.MainWindow._launch_argv(fake, pkg)
        self.assertIsNone(argv)  # jenerik .desktop geri donuşune HIC duşulmuyor

    def test_flatpak_source_is_unaffected(self):
        fake = self._FakeWindow()
        pkg = self._pkg(source="flatpak", id="org.example.App")
        argv = self.window_module.MainWindow._launch_argv(fake, pkg)
        self.assertEqual(argv, ["flatpak", "run", "org.example.App"])

    def test_snap_source_is_unaffected(self):
        fake = self._FakeWindow()
        pkg = self._pkg(source="snap", id="some-snap")
        argv = self.window_module.MainWindow._launch_argv(fake, pkg)
        self.assertEqual(argv, ["snap", "run", "some-snap"])

    def test_generic_source_still_falls_back_to_the_desktop_lookup(self):
        fake = self._FakeWindow()
        fake._launcher_map = {"x": "some.desktop"}
        pkg = self._pkg(source="pacman", id="x", name="X")
        argv = self.window_module.MainWindow._launch_argv(fake, pkg)
        self.assertEqual(argv, ["gtk-launch", "some.desktop"])


if __name__ == "__main__":
    unittest.main()
