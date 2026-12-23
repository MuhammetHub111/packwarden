"""backup.py/removal.py: bir dizindeki TEK okunamayan dosyanın, o
dizindeki DİĞER sağlıklı dosyaların yedeklenmesini engellememesi VE
yedeklenemeyen bir Leftover'ın asla silinmemesi.

Kök neden (düzeltmeden önce): `_archive()`, her Leftover'ı TEK bir
özyinelemeli `tar.add(item.path, ...)` çağrısıyla ekliyordu. tarfile'ın
özyinelemeli add()'i bir alt öğede istisna fırlayınca üst çağrıya kadar
yayılıyor — bu, bir dizindeki TEK bozuk dosyanın o dizinin TAMAMINI
(sağlıklı kardeşleri dahil) yedeksiz bırakmasına yol açıyordu, ÜSTELİK
`removal.py` bunu hiç fark etmeden aynı dizini (yedeklenmemiş haliyle)
siliyordu. Bu dosya hem kök nedeni (düzeltilmiş hâliyle) hem de
düzeltmenin GERÇEK veri kaybını önlediğini kanıtlıyor.

Gerçek paket kaldırma/sistem değişikliği YAPILMAZ - backup.create_backup()
gerçek (ama tamamen geçici, /tmp altında) dosyalarla çağrılır;
removal.py seviyesindeki testlerde create_backup/remove_leftovers taklit
edilir (gerçek ~ dizinine hiç dokunulmaz - remove_leftovers()'ın kendi
güvenlik kontrolü zaten yalnızca ev dizini altındaki yolları kabul
ediyor, bu yüzden removal.py seviyesinde gerçek silme test edilmiyor,
SADECE "doğru öğelerle çağrıldı mı" doğrulanıyor).

Çalıştırma (GTK gerektiği için ana sistemde):
    flatpak-spawn --host env PYTHONPATH=/mnt/D/packwarden/src \
        python3 -m unittest tests.test_backup_partial_failure -v
"""

import os
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from bulkuninstaller import backup as backup_mod  # noqa: E402
from bulkuninstaller.backends.base import Package, RemoveResult  # noqa: E402
from bulkuninstaller.leftovers import Leftover  # noqa: E402
from bulkuninstaller import removal  # noqa: E402


def _pkg(name="Foo", source="apt"):
    return Package(
        id=name, name=name, version="1.0", size=0, description="",
        source=source,
    )


def _make_dir_leftover(root, name, files):
    """`root` altında `name` adlı bir dizin kurar, içine `files`
    (ad -> içerik) sözlüğündeki düz dosyaları yazar; o dizini temsil
    eden bir Leftover döner."""
    path = os.path.join(root, name)
    os.makedirs(path, exist_ok=True)
    for fname, content in files.items():
        with open(os.path.join(path, fname), "w", encoding="utf-8") as f:
            f.write(content)
    return Leftover(path=path, size=0)


class ArchivePartialFailureIsolationTests(unittest.TestCase):
    """Madde 1/4/5: _archive()'in kendisi, gerçek /tmp altında gerçek
    izin hatalarıyla."""

    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.dest = tempfile.mkdtemp(prefix="pw-backup-dest-")
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.dest, ignore_errors=True
        ))

    def _archive_names(self):
        archive_path = os.path.join(self.dest, "dosyalar.tar.gz")
        with tarfile.open(archive_path) as tar:
            return tar.getnames()

    def test_two_healthy_files_survive_one_unreadable_sibling(self):
        leftover = _make_dir_leftover(
            self.root.name, "app1",
            {"good1.txt": "saglikli-1", "good2.txt": "saglikli-2"},
        )
        bad = os.path.join(leftover.path, "bad.txt")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("okunamaz")
        os.chmod(bad, 0o000)
        self.addCleanup(lambda: os.chmod(bad, 0o644))

        failures = backup_mod._archive(self.dest, [leftover])

        self.assertIn(leftover.path, failures)
        self.assertEqual(failures[leftover.path], [bad])

        names = self._archive_names()
        self.assertTrue(any(n.endswith("good1.txt") for n in names))
        self.assertTrue(any(n.endswith("good2.txt") for n in names))
        self.assertFalse(any(n.endswith("bad.txt") for n in names))

    def test_an_unreadable_subdirectory_is_reported_and_does_not_hide_siblings(self):
        leftover = _make_dir_leftover(
            self.root.name, "app2", {"good.txt": "saglikli"},
        )
        bad_subdir = os.path.join(leftover.path, "locked_subdir")
        os.makedirs(bad_subdir)
        with open(os.path.join(bad_subdir, "secret.txt"), "w") as f:
            f.write("gizli")
        os.chmod(bad_subdir, 0o000)
        self.addCleanup(lambda: os.chmod(bad_subdir, 0o755))

        failures = backup_mod._archive(self.dest, [leftover])

        self.assertIn(leftover.path, failures)
        # os.walk'ın kendi onerror'u erişilemeyen dizini bildirmeli.
        self.assertTrue(
            any("locked_subdir" in p for p in failures[leftover.path]),
            failures,
        )
        names = self._archive_names()
        self.assertTrue(any(n.endswith("good.txt") for n in names))

    def test_symlinked_file_is_archived_as_a_link_not_its_target_content(self):
        leftover_dir = os.path.join(self.root.name, "app3")
        os.makedirs(leftover_dir)
        real_target = os.path.join(self.root.name, "real_target.txt")
        with open(real_target, "w") as f:
            f.write("hedef icerik - bu ARSIVE GIRMEMELI")
        link_path = os.path.join(leftover_dir, "link.txt")
        os.symlink(real_target, link_path)
        leftover = Leftover(path=leftover_dir, size=0)

        failures = backup_mod._archive(self.dest, [leftover])
        self.assertEqual(failures, {})

        archive_path = os.path.join(self.dest, "dosyalar.tar.gz")
        with tarfile.open(archive_path) as tar:
            link_member = next(
                m for m in tar.getmembers() if m.name.endswith("link.txt")
            )
            self.assertTrue(link_member.issym())
            self.assertEqual(link_member.linkname, real_target)

    def test_fully_successful_backup_preserves_existing_archive_layout(self):
        # Madde 7/8: tam başarı senaryosunda arşiv düzeni (arcname'ler,
        # paketler.txt biçimi) ESKİSİYLE AYNI kalmalı - geri yükleme
        # uyumluluğu bozulmamalı.
        leftover = _make_dir_leftover(
            self.root.name, "app4", {"settings.conf": "a=1"},
        )
        result = backup_mod.create_backup(
            [_pkg("Foo")], [leftover], base=self.dest
        )
        self.assertEqual(result.failed_leftovers, {})

        with open(os.path.join(result.dest, "paketler.txt"), encoding="utf-8") as f:
            content = f.read()
        self.assertIn("apt\tFoo\t1.0", content)

        archive_path = os.path.join(result.dest, "dosyalar.tar.gz")
        with tarfile.open(archive_path) as tar:
            names = tar.getnames()
        # arcname, mevcut davranışla aynı şekilde baştaki "/" olmadan
        # tutuluyor (path.lstrip(os.sep)).
        self.assertTrue(any(n.endswith("app4/settings.conf") for n in names))
        self.assertFalse(any(n.startswith("/") for n in names))

    def test_empty_directory_leftover_is_still_archived_as_one_entry(self):
        empty_dir = os.path.join(self.root.name, "empty_app")
        os.makedirs(empty_dir)
        leftover = Leftover(path=empty_dir, size=0)

        failures = backup_mod._archive(self.dest, [leftover])
        self.assertEqual(failures, {})
        names = self._archive_names()
        self.assertTrue(any(n.endswith("empty_app") for n in names))

    def test_registry_kind_leftover_is_never_archived_and_never_reported_as_failed(self):
        # Wine registry anahtarı gerçek bir dosya yolu DEĞİL - hiç
        # arşivlenmeye çalışılmamalı, bu yüzden "başarısız" da
        # sayılmamalı (aksi hâlde registry kalıntıları artık HİÇBİR
        # ZAMAN silinemezdi - gerileme olurdu).
        registry_item = Leftover(
            path="Windows Registry/Foo", size=0, kind="registry",
            registry_prefix="/tmp/some-prefix", registry_key="HKLM\\Software\\Foo",
        )
        failures = backup_mod._archive(self.dest, [registry_item])
        self.assertEqual(failures, {})


class ArchiveWriteFailureMeansTotalFailureTests(unittest.TestCase):
    """Madde 6: arşivin KENDİSİ (tarfile.open/close) başarısız olursa
    yedekleme TAMAMEN başarısız sayılmalı, hiçbir kalıntı silinmemeli."""

    def test_tarfile_open_failure_propagates_out_of_create_backup(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        dest_base = tempfile.mkdtemp(prefix="pw-backup-dest-")
        self.addCleanup(lambda: __import__("shutil").rmtree(
            dest_base, ignore_errors=True
        ))
        leftover = _make_dir_leftover(root.name, "app", {"a.txt": "x"})

        with mock.patch(
            "bulkuninstaller.backup.tarfile.open",
            side_effect=OSError("disk doldu"),
        ):
            with self.assertRaises(OSError):
                backup_mod.create_backup([_pkg()], [leftover], base=dest_base)

    def test_total_backup_failure_in_removal_flow_deletes_nothing(self):
        pkg = _pkg(source="apt")
        backend = _ScriptedBackend("apt", "APT", ok=True)
        main_win = Gtk.Window()
        main_win._backends = [backend]
        main_win._launcher_map = {}
        win = removal.RemovalWindow(main_win, [_Item(pkg)])
        win._checks = [(_CheckStub(), Leftover(path="/home/x/.config/foo", size=0))]

        with mock.patch(
            "bulkuninstaller.removal.threading.Thread",
            side_effect=lambda target=None, daemon=None: _ImmediateThread(target),
        ), mock.patch(
            "bulkuninstaller.removal.create_backup",
            side_effect=Exception("yedekleme tamamen basarisiz"),
        ), mock.patch(
            "bulkuninstaller.removal.remove_leftovers"
        ) as remove_mock, mock.patch(
            "bulkuninstaller.removal.GLib.idle_add",
            side_effect=lambda func, *a: func(*a),
        ), mock.patch.object(
            win, "_on_backup_failed", wraps=win._on_backup_failed,
        ) as backup_failed_spy:
            win._start(backup_base="/tmp/irrelevant")

        backup_failed_spy.assert_called_once()
        remove_mock.assert_not_called()


_GOOD_PATH = "/home/x/.config/good_app"
_BAD_PATH = "/home/x/.config/bad_app"


class RemovalExcludesUnbackedUpLeftoversTests(unittest.TestCase):
    """Madde 2/3: removal.py seviyesinde - bir Leftover'ın yedeklenemeyen
    bir parçası varsa o Leftover'ın TAMAMI remove_leftovers()'a hiç
    gönderilmemeli; BAĞIMSIZ, sağlıklı yedeklenen başka bir Leftover ise
    normal şekilde silinmeye devam etmeli."""

    def setUp(self):
        self.good_leftover = Leftover(path=_GOOD_PATH, size=0)
        self.bad_leftover = Leftover(path=_BAD_PATH, size=0)

    def _run(self, failed_leftovers):
        pkg = _pkg(source="apt")
        backend = _ScriptedBackend("apt", "APT", ok=True)
        main_win = Gtk.Window()
        main_win._backends = [backend]
        main_win._launcher_map = {}
        main_win._toast_overlay = Adw.ToastOverlay()
        win = removal.RemovalWindow(main_win, [_Item(pkg)])
        win._checks = [
            (_CheckStub(), self.good_leftover),
            (_CheckStub(), self.bad_leftover),
        ]

        backup_result = backup_mod.BackupResult(
            dest="/tmp/fake-backup-dest",
            failed_leftovers=failed_leftovers,
        )

        with mock.patch(
            "bulkuninstaller.removal.threading.Thread",
            side_effect=lambda target=None, daemon=None: _ImmediateThread(target),
        ), mock.patch(
            "bulkuninstaller.removal.create_backup",
            return_value=backup_result,
        ), mock.patch(
            "bulkuninstaller.removal.remove_leftovers", return_value=[],
        ) as remove_mock, mock.patch(
            # remove_leftovers() zaten idle_add'DEN ÖNCE, worker()
            # içinde senkron çağrılıyor - _on_done'ın GERÇEKTEN
            # çalışmasına (ve main_win.refresh()/_toast_overlay gibi
            # bu testte ilgisiz GTK detaylarına) hiç gerek yok, bu
            # yüzden çağrıyı GERÇEKTEN yürütmeyen basit bir Mock
            # yeterli (test_removal_mixed_cancel.py ile aynı desen).
            "bulkuninstaller.removal.GLib.idle_add",
        ):
            win._start(backup_base="/tmp/irrelevant")

        return remove_mock

    def test_leftover_with_a_failed_subpath_is_excluded_from_deletion(self):
        remove_mock = self._run(
            failed_leftovers={_BAD_PATH: [_BAD_PATH + "/secret.txt"]}
        )
        remove_mock.assert_called_once()
        (removed_items,), _kwargs = remove_mock.call_args
        self.assertIn(self.good_leftover, removed_items)
        self.assertNotIn(self.bad_leftover, removed_items)

    def test_an_independent_fully_backed_up_leftover_is_still_removed_normally(self):
        remove_mock = self._run(failed_leftovers={_BAD_PATH: ["irrelevant"]})
        (removed_items,), _kwargs = remove_mock.call_args
        self.assertEqual(removed_items, [self.good_leftover])

    def test_fully_successful_backup_removes_everything_as_before(self):
        remove_mock = self._run(failed_leftovers={})
        (removed_items,), _kwargs = remove_mock.call_args
        self.assertEqual(
            {item.path for item in removed_items}, {_GOOD_PATH, _BAD_PATH}
        )


class _Item:
    def __init__(self, pkg):
        self.pkg = pkg


class _CheckStub:
    def get_active(self):
        return True


class _ImmediateThread:
    def __init__(self, target=None, daemon=None):
        self._target = target

    def start(self):
        self._target()


class _ScriptedBackend:
    """Gerçek bir backend yerine geçer - `self._pkgs`'teki paketin
    GERÇEKTEN kaldırıldığını simüle eder ki removal.py'nin
    `leftovers_to_remove = checked` (tam başarı) yoluna girsin ve bu
    testin odaklandığı YENİ filtre (yedeklenemeyen Leftover'ı çıkarma)
    devreye girebilsin."""

    def __init__(self, backend_id, display_name, ok=True):
        self.id = backend_id
        self.display_name = display_name
        self._ok = ok

    def remove(self, ids):
        # Gercek backend'ler ok=False oldugunda failed_ids'i HER ZAMAN
        # doldurur (bkz. backends/base.py) - removal.py artik bu alanı
        # kullanarak id bazında başarıyı belirlediği için burada da
        # aynı sözleşmeye uyuluyor.
        return RemoveResult(
            ok=self._ok, output="",
            failed_ids=[] if self._ok else list(ids),
        )


if __name__ == "__main__":
    unittest.main()
