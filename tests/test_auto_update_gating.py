"""application.py: _auto_update_check_is_supported() - açılıştaki
sessiz otomatik güncelleme denetiminin, settings.py'nin "Otomatik
Güncellemeler" anahtarını zaten GİZLEDİĞİ kurulum türlerinde
(Flatpak, dağıtım paketi) tetiklenmediğini doğrular.

PackWarden 0.15.3 güncelleme-mekanizması incelemesi bulgusu: bu
kontrol öncesinde `do_activate()`, `prefs.get("auto_update")`'e
KÖRÜ KÖRÜNE güveniyordu - kurulum türünü hiç tekrar sormuyordu.
Flatpak manifestosu `--filesystem=host` izni verdiği için
($XDG_CONFIG_HOME gerçek ev dizinine haritalanabilir), bir
self-install'dan miras kalmış "auto_update: true" değeri, Flatpak
içinde çalışırken de sessizce download_and_install()'i tetikleyip
~/.local/share/packwarden'i (çalışan Flatpak kopyasıyla hiç ilgisi
olmayan bir dizin) oluşturabilirdi.

Çalıştırma (GTK gerekmez, bare sandbox'ta çalışır):
    PYTHONPATH=src python3 -m unittest tests.test_auto_update_gating -v
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bulkuninstaller import application  # noqa: E402


class AutoUpdateCheckIsSupportedTests(unittest.TestCase):
    def _check(self, *, auto_update, in_flatpak, self_install_available):
        with mock.patch(
            "bulkuninstaller.application.prefs.get",
            side_effect=lambda key: auto_update if key == "auto_update" else None,
        ), mock.patch(
            "bulkuninstaller.application.host.IN_FLATPAK", in_flatpak,
        ), mock.patch(
            "bulkuninstaller.application.SelfInstallBackend.is_available",
            return_value=self_install_available,
        ):
            return application._auto_update_check_is_supported()

    def test_true_for_a_real_self_install_with_the_preference_on(self):
        self.assertTrue(
            self._check(
                auto_update=True, in_flatpak=False, self_install_available=True,
            )
        )

    def test_false_when_the_preference_is_off(self):
        self.assertFalse(
            self._check(
                auto_update=False, in_flatpak=False, self_install_available=True,
            )
        )

    def test_false_inside_flatpak_even_if_the_preference_was_inherited_as_on(self):
        self.assertFalse(
            self._check(
                auto_update=True, in_flatpak=True, self_install_available=True,
            )
        )

    def test_false_when_not_actually_a_self_install_even_if_the_preference_is_on(self):
        self.assertFalse(
            self._check(
                auto_update=True, in_flatpak=False, self_install_available=False,
            )
        )


if __name__ == "__main__":
    unittest.main()
