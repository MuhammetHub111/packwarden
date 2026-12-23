"""data/*.metainfo.xml'in geçerli XML olduğunun ve güncel özellikleri
yansıttığının, ve data/*.desktop ile install.sh'in ürettiği masaüstü
girdisinin KASITLI OLARAK farklı tutulan Exec=/Icon= dışındaki tüm
alanlarda birebir aynı olduğunun doğrulanması.

Gerçek sisteme hiç dokunulmaz - repodaki dosyalar salt okunur açılır.

Çalıştırma:
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_release_metadata_consistency -v
"""

import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

ROOT = os.path.join(os.path.dirname(__file__), "..")
METAINFO_PATH = os.path.join(
    ROOT, "data", "io.github.muhammethub111.PackWarden.metainfo.xml"
)
DESKTOP_PATH = os.path.join(
    ROOT, "data", "io.github.muhammethub111.PackWarden.desktop"
)
INSTALL_SH_PATH = os.path.join(ROOT, "install.sh")


class MetainfoXmlValidityTests(unittest.TestCase):
    def test_file_exists(self):
        self.assertTrue(os.path.isfile(METAINFO_PATH))

    def test_is_well_formed_xml(self):
        try:
            ET.parse(METAINFO_PATH)
        except ET.ParseError as exc:
            self.fail(f"metainfo.xml gecerli XML degil: {exc}")

    def test_component_root_and_required_elements_present(self):
        tree = ET.parse(METAINFO_PATH)
        root = tree.getroot()
        self.assertEqual(root.tag, "component")
        for tag in ("id", "name", "summary", "description", "releases"):
            self.assertIsNotNone(
                root.find(tag), f"<{tag}> elementi metainfo.xml'de yok"
            )

    def test_description_mentions_actual_supported_backends(self):
        tree = ET.parse(METAINFO_PATH)
        description = tree.getroot().find("description")
        text = "".join(description.itertext())
        for backend_name in (
            "pacman", "APT", "DNF", "Zypper", "Flatpak", "Snap", "AppImage",
        ):
            self.assertIn(
                backend_name, text,
                f"description artik '{backend_name}' destegini belirtmiyor",
            )

    def test_description_mentions_wine_and_game_launchers(self):
        tree = ET.parse(METAINFO_PATH)
        description = tree.getroot().find("description")
        text = "".join(description.itertext())
        for name in ("Wine", "Steam", "Heroic", "Lutris"):
            self.assertIn(name, text)

    def test_latest_release_version_matches_init_py(self):
        tree = ET.parse(METAINFO_PATH)
        releases = tree.getroot().find("releases")
        first_release = releases.find("release")
        xml_version = first_release.get("version")

        init_path = os.path.join(ROOT, "src", "bulkuninstaller", "__init__.py")
        with open(init_path, encoding="utf-8") as f:
            init_text = f.read()
        match = re.search(r'VERSION\s*=\s*"([^"]+)"', init_text)
        self.assertIsNotNone(match, "VERSION tanimi __init__.py'de bulunamadi")
        self.assertEqual(xml_version, match.group(1))


class DesktopFileConsistencyTests(unittest.TestCase):
    """Statik data/*.desktop ile install.sh'in ürettiği heredoc - Exec=/
    Icon= disindaki TUM alanlar birebir ayni olmali (bkz. her iki
    dosyadaki aciklayici yorum - bu iki alanin farkli olmasi KASITLI)."""

    @staticmethod
    def _parse_desktop_text(text: str) -> dict:
        fields = {}
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("["):
                continue
            if "=" in line:
                key, _, value = line.partition("=")
                fields[key.strip()] = value.strip()
        return fields

    def _static_fields(self) -> dict:
        with open(DESKTOP_PATH, encoding="utf-8") as f:
            return self._parse_desktop_text(f.read())

    def _generated_fields(self) -> dict:
        with open(INSTALL_SH_PATH, encoding="utf-8") as f:
            script = f.read()
        match = re.search(
            r'cat > "\$APPS/io\.github\.muhammethub111\.PackWarden\.desktop" << DESKTOP\n'
            r'(.*?)\nDESKTOP',
            script,
            re.DOTALL,
        )
        self.assertIsNotNone(match, "install.sh'de desktop heredoc bloğu bulunamadı")
        return self._parse_desktop_text(match.group(1))

    def test_static_file_exists_and_parses(self):
        fields = self._static_fields()
        self.assertIn("Name", fields)
        self.assertIn("Exec", fields)

    def test_install_sh_heredoc_parses(self):
        fields = self._generated_fields()
        self.assertIn("Name", fields)
        self.assertIn("Exec", fields)

    def test_non_deployment_specific_fields_match_exactly(self):
        static = self._static_fields()
        generated = self._generated_fields()
        # Exec=/Icon= KASITLI olarak farkli (bkz. dosya basindaki yorumlar) -
        # biri mutlak SVG/binary yolu kullaniyor (install.sh, tema kaydi
        # YAPMIYOR), digeri tema adi/PATH'e güveniyor (statik, paketleme
        # referansi). Diger TUM alanlar birebir ayni OLMALI.
        for key in ("Type", "Name", "Comment", "Comment[tr]", "Terminal",
                    "Categories", "Keywords"):
            self.assertIn(key, static, f"{key} statik dosyada yok")
            self.assertIn(key, generated, f"{key} install.sh'de yok")
            self.assertEqual(
                static[key], generated[key],
                f"{key} alani iki dosya arasinda farkli",
            )

    def test_exec_and_icon_are_each_internally_sensible(self):
        static = self._static_fields()
        generated = self._generated_fields()
        # Statik (paketleme referansi): PATH'e güvenen cıplak komut +
        # tema adı (mutlak yol DEĞİL).
        self.assertEqual(static["Exec"], "packwarden")
        self.assertFalse(os.path.isabs(static["Icon"]))
        # install.sh (tema kaydı yapmayan ~/.local kurulumu): ikisi de
        # mutlak yol olmalı - PATH/tema varsayımına güvenmeden çalışsın.
        self.assertIn("$BIN/packwarden", generated["Exec"])
        self.assertIn(".svg", generated["Icon"])


if __name__ == "__main__":
    unittest.main()
