import os
import shutil
import threading

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk

from . import DEV_BUILD, host, prefs
from .appicons import APP_DIRS, build_maps, resolve_exec_path
from .backends import available_backends, format_install_date, format_size
from .diskmap import DiskMapArea, build_legend, format_percent
from .i18n import _
from .leftovers import find_package_leftovers, remove_leftovers
from .packagetable import Column, PackageTableArea
from .removal import RemovalWindow
from .unusedwindow import UnusedAppsWindow

# _build_name_filter_panel'daki genişlik isteğiyle aynı tutulmalı — sütun
# görünürlüğü popover'ı genişleyince yatay kaymayı iptal etmek için
# kullanılıyor (bkz. _show_column_visibility_popover).
_FILTER_PANEL_WIDTH = 190


class PackageItem(GObject.Object):
    """GObject wrapper so Package rows can live in a Gio.ListStore."""

    __gtype_name__ = "PackageItem"

    def __init__(self, pkg):
        super().__init__()
        self.pkg = pkg


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.set_title("PackWarden")
        self.set_default_size(920, 640)
        self.maximize()
        # _setup_css()'teki köşe/başlık-çubuğu düzleştirmesini SADECE bu
        # pencereye hapsetmek için - bkz. _setup_css().
        self.add_css_class("pw-main-window")

        self._backends = []
        self._items: list[PackageItem] = []
        self._icon_map: dict[str, str] = {}
        self._launcher_map: dict[str, str] = {}
        self._category_map: dict[str, str] = {}
        self._launcher_paths: dict[str, str] = {}
        self._apps_only = bool(prefs.get("apps_only"))
        self._context_item = None  # sağ tık yapılan satırın paketi
        # snap_id -> bu paket için HENÜZ SONUÇLANMAMIŞ _snap_license()
        # sorgusunu bekleyen geri çağırma listesi. Aynı Snap paketi için
        # Özellikler penceresi art arda açılırsa (sorgu bitmeden), İKİNCİ
        # çağrı burada BEKLEYEN bir giriş bulup kendi geri çağırmasını
        # eklemekle yetinir - ayrı bir ağ sorgusu/thread BAŞLATMAZ.
        self._pending_snap_license_queries: dict[str, list] = {}
        self._setup_context_actions()
        self._search_text = ""
        # (backend_id | None, origin | None): (None, None) = tümü
        self._source_filter = (None, None)
        self._source_choices = [(None, None)]
        # None = harf filtresi yok (hepsi görünür); aksi halde sadece bu
        # baş harflerdeki paketler gösterilir (bkz. _section_letter).
        self._name_letter_filter: set[str] | None = None
        self._busy = False
        self._total_size = 1

        self._store = Gio.ListStore(item_type=PackageItem)
        self._filter = Gtk.CustomFilter.new(self._filter_func)
        self._filter_model = Gtk.FilterListModel(model=self._store, filter=self._filter)

        self._setup_icon_theme()
        self._setup_css()
        self._build_ui()
        self.refresh()

    # ---------------- UI construction ----------------

    def _setup_icon_theme(self):
        """Uygulama simgelerini bulmak için Flatpak dışa aktarma
        dizinlerini de simge temasının arama yoluna ekle."""
        self._icon_theme = Gtk.IconTheme.get_for_display(self.get_display())
        for path in (
            "/var/lib/flatpak/exports/share/icons",
            os.path.expanduser("~/.local/share/flatpak/exports/share/icons"),
        ):
            if os.path.isdir(path):
                self._icon_theme.add_search_path(path)

    def _setup_css(self):
        """GNOME/Adwaita'nın yuvarlatılmış pencere köşelerini ve
        gölgeli/kenarsız başlık çubuğunu düzleştirir — geleneksel
        masaüstü uygulaması görünümüne daha yakın, keskin köşeli bir
        çerçeve.

        SADECE ana pencereye uygulanıyor (.pw-main-window) - bu CSS
        provider display için eklendiği için taranmadan önce bare
        "window.background"/"headerbar" kullanılınca Kullanılmayan
        Programlar penceresi (ayrı bir Adw.Window) de köşelerini
        kaybediyordu, Ayarlar/Hakkında (Adw.Dialog - hiç "window" CSS
        düğümü yok) ise etkilenmiyordu - üçü arasında tutarsız bir
        görünüme yol açıyordu."""
        css = b"""
        window.pw-main-window.background {
            border-radius: 0px;
        }
        window.pw-main-window headerbar {
            border-radius: 0px;
            box-shadow: none;
            border-bottom: 1px solid alpha(currentColor, 0.15);
        }
        .pw-popover-close {
            background-color: alpha(currentColor, 0.16);
            transition: background-color 150ms ease, color 150ms ease;
        }
        .pw-popover-close:hover, .pw-popover-close:focus {
            background-color: alpha(currentColor, 0.26);
        }
        .pw-popover-list, .pw-popover-list row {
            background-color: transparent;
            background-image: none;
        }
        .pw-popover-list row:hover {
            background-color: alpha(currentColor, 0.08);
        }
        .pw-popover-header {
            padding-top: 3px;
            padding-bottom: 3px;
        }
        .pw-popover-header:hover {
            background-color: alpha(currentColor, 0.08);
        }
        .pw-columns-popover {
            background-color: @window_bg_color;
            box-shadow: none;
            margin: 0px;
        }
        .pw-columns-popover > contents {
            padding: 0px;
            background-color: @window_bg_color;
        }
        .pw-warning-banner {
            background-color: #f6d32d;
            color: rgba(0, 0, 0, 0.85);
            border-radius: 12px;
            padding: 0px 14px;
        }
        .pw-warning-banner image {
            color: rgba(0, 0, 0, 0.85);
        }
        .pw-warning-btn {
            background-color: transparent;
            background-image: none;
            color: rgba(0, 0, 0, 0.85);
            box-shadow: none;
            border: none;
            border-radius: 8px;
            text-decoration: underline;
            font-weight: bold;
            padding: 8px 14px;
        }
        .pw-warning-btn:hover, .pw-warning-btn:focus {
            background-color: alpha(black, 0.1);
        }
        """
        provider = Gtk.CssProvider()
        provider.load_from_data(css)
        Gtk.StyleContext.add_provider_for_display(
            self.get_display(), provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _icon_name_for(self, pkg) -> str:
        """Paketin uygulama simgesini bul; yoksa genel paket simgesi.

        .desktop dosyasının Icon= değeri bazen aktif ikon temasında hiç
        yok ama "-symbolic" hâli var (doğrulandı: bu sistemde "wine" yok,
        "wine-symbolic" var) — o yüzden her aday için önce düz adı, sonra
        "-symbolic" hâlini deniyoruz, sonra tamamen genele düşüyoruz."""
        if pkg.icon_path and os.path.isfile(pkg.icon_path):
            return pkg.icon_path
        if pkg.source.startswith(("steam", "lutris", "heroic-")):
            return "applications-games"
        mapped = self._icon_map.get(pkg.id.lower()) or self._icon_map.get(
            pkg.name.lower()
        )
        if mapped:
            if os.path.isabs(mapped) and os.path.exists(mapped):
                return mapped
            if self._icon_theme.has_icon(mapped):
                return mapped
            if self._icon_theme.has_icon(f"{mapped}-symbolic"):
                return f"{mapped}-symbolic"
        for candidate in (pkg.id, pkg.name.lower(), pkg.name):
            if candidate and self._icon_theme.has_icon(candidate):
                return candidate
            if candidate and self._icon_theme.has_icon(f"{candidate}-symbolic"):
                return f"{candidate}-symbolic"
        if pkg.source == "wine":
            for name in ("wine", "wine-symbolic"):
                if self._icon_theme.has_icon(name):
                    return name
        return "package-x-generic"

    def _category_for(self, pkg) -> str:
        # Oyun kaynaklarının .desktop dosyası olmayabilir (Steam/Lutris/
        # Heroic'te kurulan oyunlar genelde menüye kayıtlı değildir) —
        # kaynağın kendisi zaten kategoriyi kesin olarak veriyor.
        if pkg.source.startswith(("steam", "lutris", "heroic-")):
            return _("Game")
        raw = self._category_map.get(pkg.id.lower()) or self._category_map.get(
            pkg.name.lower()
        )
        return _(raw) if raw else ""

    def _build_ui(self):
        # Ayrı, sade bir başlık çubuğu — GNOME'un arama/menü/düğmeleri
        # pencere kontrolleriyle aynı satıra gömen "headerbar" tasarımı
        # yerine, klasik masaüstü görünümü: başlık çubuğu sadece pencere
        # kontrollerini taşır, uygulamanın kendi araçları aşağıda ayrı
        # bir araç çubuğunda durur.
        # AdwApplicationWindow düz Gtk.Window.set_titlebar()'ı
        # desteklemiyor (doğrulandı: "gtk_window_set_titlebar() is not
        # supported for AdwApplicationWindow") — libadwaita'nın kendi
        # ToolbarView mekanizması üzerinden, ama SADE bir Gtk.HeaderBar
        # (Adw.HeaderBar değil) üst çubuk olarak eklenir.
        self._titlebar = Gtk.HeaderBar()
        self._titlebar.set_title_widget(Gtk.Label(label="PackWarden"))

        self._search_entry = Gtk.SearchEntry(
            placeholder_text=_("Search packages…"), width_chars=28, hexpand=False,
        )
        self._search_entry.connect("search-changed", self._on_search_changed)

        search_action = Gio.SimpleAction.new("search", None)
        search_action.connect("activate", lambda *_: self._search_entry.grab_focus())
        self.add_action(search_action)

        self._refresh_button = Gtk.Button(
            icon_name="view-refresh-symbolic", tooltip_text=_("Refresh package list")
        )
        self._refresh_button.connect("clicked", lambda *_: self.refresh())

        # Araç çubuğunun solundaki küçük uygulama logosu
        logo_path = os.path.abspath(os.path.join(
            os.path.dirname(__file__), "..", "..",
            "data", "icons", "io.github.muhammethub111.PackWarden.svg",
        ))
        logo = None
        if os.path.exists(logo_path):
            logo = Gtk.Image(pixel_size=24, valign=Gtk.Align.CENTER)
            logo.set_from_file(logo_path)

        # Hamburger menü yerine klasik, üst düzey açılır menü çubuğu
        # (Dosya/Araçlar/Yardım) — Windows/eski masaüstü uygulamalarının
        # alışılmış düzeni. "Yenile" burada da bir menü ögesi olsun diye
        # ayrı bir eylem tanımlanıyor (araç çubuğundaki düğmeyle aynı işi yapar).
        refresh_action = Gio.SimpleAction.new("refresh-list", None)
        refresh_action.connect("activate", lambda *_: self.refresh())
        self.add_action(refresh_action)

        file_menu = Gio.Menu()
        file_menu.append(_("Refresh package list"), "win.refresh-list")
        file_menu.append(_("Quit"), "app.quit")

        tools_menu = Gio.Menu()
        tools_menu.append(_("Unused programs"), "win.unused-apps")
        tools_menu.append(_("Settings"), "app.settings")

        help_menu = Gio.Menu()
        help_menu.append(_("About PackWarden"), "app.about")

        menu_bar_model = Gio.Menu()
        menu_bar_model.append_submenu(_("File"), file_menu)
        menu_bar_model.append_submenu(_("Tools"), tools_menu)
        menu_bar_model.append_submenu(_("Help"), help_menu)
        menu_bar = Gtk.PopoverMenuBar.new_from_model(menu_bar_model)

        self._busy_spinner = Gtk.Spinner()

        toolbar = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=8,
            margin_top=6, margin_bottom=6, margin_start=8, margin_end=8,
        )
        if logo is not None:
            toolbar.append(logo)
        toolbar.append(self._refresh_button)
        toolbar.append(self._search_entry)
        toolbar.append(self._busy_spinner)

        # Filter row under the toolbar: source dropdown
        self._source_dropdown = Gtk.DropDown.new_from_strings([_("All sources")])
        self._source_dropdown.connect("notify::selected", self._on_source_changed)

        toggle_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        toggle_content.append(Gtk.Image(icon_name="drive-harddisk-symbolic"))
        toggle_content.append(Gtk.Label(label=_("Disk map")))
        self._diskmap_toggle = Gtk.ToggleButton(
            child=toggle_content, tooltip_text=_("Disk map"),
        )
        self._diskmap_toggle.connect("toggled", self._on_diskmap_toggled)

        filter_bar = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=8,
            margin_top=8, margin_bottom=8, margin_start=12, margin_end=12,
        )
        filter_bar.append(self._source_dropdown)
        filter_bar.append(self._diskmap_toggle)

        # Alt durum çubuğu (Windows Gezgini tarzı) — paket sayısı ve
        # üzerine gelince ad/boyut/oran bilgisi eskiden filtre satırının
        # sağında duruyordu, artık pencerenin en altında ayrı bir şerit.
        self._count_label = Gtk.Label(css_classes=["dim-label"], hexpand=True, xalign=0)
        # Kutuların üzerine gelince/tıklayınca ad+boyut+oranı burada
        # göster — GTK'nin yerleşik tooltip'i kutular arası hızlı
        # geçişte kararsız davranıyor, kalıcı bir etiket daha güvenilir
        self._diskmap_hover_label = Gtk.Label(css_classes=["dim-label"], xalign=1)
        status_bar = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=12,
            margin_top=4, margin_bottom=4, margin_start=12, margin_end=12,
        )
        status_bar.append(self._count_label)
        status_bar.append(self._diskmap_hover_label)

        # Paket listesi: tamamen özel çizilen bir tablo (PackageTableArea,
        # bkz. packagetable.py) — Gtk.ColumnView'in yerini alıyor çünkü
        # GTK'nin bu widget'ı bir sütun büyük ölçüde genişleyince
        # başlıkla satır hücrelerinin senkronunu kaybediyor — kullanıcının
        # istediği "her sütun tamamen bağımsız sürüklensin" davranışı
        # zaten bu widget'la mümkün değildi. Yeni tablo, diskmap.py'deki
        # DiskMapArea ile aynı deyimi izliyor: Cairo ile elle çizim, elle
        # hit-test, düz Python callback'leri.
        self._table = PackageTableArea()
        self._table.on_hover = self._on_table_hover
        self._table.on_context_menu = self._on_table_context_menu
        self._table.on_selection_changed = self._update_count_label
        self._table.on_columns_reordered = self._on_table_columns_reordered
        self._table.on_header_context_menu = self._on_table_header_context_menu

        self._table.add_column(Column(
            id="name", title=_("Name"), width=320, min_width=4,
            sort_key=lambda it: it.pkg.name.lower(),
            section_key=lambda it: self._section_letter(it.pkg),
            draw_content=self._draw_name_cell,
        ))
        self._table.add_column(Column(
            id="version", title=_("Version"), width=130, min_width=4,
            align="left", sort_key=lambda it: (it.pkg.version.lower(), it.pkg.name.lower()),
            draw_content=self._draw_version_cell,
        ))
        self._table.add_column(Column(
            id="size", title=_("Size"), width=100, min_width=4,
            align="left", sort_key=lambda it: (it.pkg.size, it.pkg.name.lower()),
            draw_content=self._draw_size_cell,
        ))
        self._table.add_column(Column(
            id="percent", title=_("Percent"), width=90, min_width=4,
            # Yüzde, boyutun sabit bir çarpanı olduğu için (pay/toplam)
            # aynı sırayı verir — Boyut ile aynı sort_key'i paylaşıyor.
            align="left", sort_key=lambda it: (it.pkg.size, it.pkg.name.lower()),
            draw_content=self._draw_percent_cell,
        ))
        self._table.add_column(Column(
            id="publisher", title=_("Publisher"), width=200, min_width=4,
            align="left",
            sort_key=lambda it: (it.pkg.publisher.lower(), it.pkg.name.lower()),
            draw_content=self._draw_publisher_cell,
        ))
        self._table.add_column(Column(
            id="install_date", title=_("Installed"), width=120, min_width=4,
            align="left",
            sort_key=lambda it: (it.pkg.install_date or 0, it.pkg.name.lower()),
            draw_content=self._draw_install_date_cell,
        ))
        self._table.add_column(Column(
            id="install_path", title=_("Location"), width=260, min_width=4,
            align="left",
            sort_key=lambda it: (it.pkg.install_path.lower(), it.pkg.name.lower()),
            draw_content=self._draw_install_path_cell,
        ))
        self._table.add_column(Column(
            id="install_reason", title=_("Reason"), width=130, min_width=4,
            align="left",
            sort_key=lambda it: (it.pkg.install_reason, it.pkg.name.lower()),
            draw_content=self._draw_install_reason_cell,
        ))
        self._table.add_column(Column(
            id="required_by", title=_("Required by"), width=110, min_width=4,
            align="left",
            sort_key=lambda it: (it.pkg.required_by if it.pkg.required_by is not None
                                  else -1, it.pkg.name.lower()),
            draw_content=self._draw_required_by_cell,
        ))
        self._table.add_column(Column(
            id="license", title=_("License"), width=160, min_width=4,
            align="left",
            sort_key=lambda it: (it.pkg.license.lower(), it.pkg.name.lower()),
            draw_content=self._draw_license_cell,
        ))
        self._table.add_column(Column(
            id="category", title=_("Category"), width=130, min_width=4,
            align="left",
            sort_key=lambda it: (self._category_for(it.pkg).lower(), it.pkg.name.lower()),
            draw_content=self._draw_category_cell,
        ))

        # Kullanıcı başlıkları sürükleyerek yeniden sıraladıysa (bkz.
        # _on_table_columns_reordered) o sıra kalıcıdır — her açılışta
        # sıfırlanması can sıkıcı olurdu, tıpkı bir dosya yöneticisinde
        # sütun sırasının hatırlanması gibi.
        saved_order = prefs.get("column_order")
        if saved_order:
            self._table.reorder_columns(saved_order)

        # Kullanıcının başlığa sağ tıklayıp kapattığı sütunlar da kalıcı
        # (bkz. _on_column_check_toggled) — sıralamayla aynı mantık.
        for column_id in prefs.get("hidden_columns") or []:
            self._table.set_column_visible(column_id, False)

        self._scrolled = Gtk.ScrolledWindow(child=self._table, vexpand=True)
        scrolled = self._scrolled

        # Orta fare tuşuyla otomatik kaydırma (Windows usulü): basılı
        # tutup işaretçiyi itince liste sürekli akar; uzaklık = hız.
        # İşaretçi ekran kenarına dayansa bile kaydırma devam eder.
        self._pan_tick_id = None
        self._pan_dy = 0.0
        self._pan_last_time = None
        pan = Gtk.GestureDrag(button=Gdk.BUTTON_MIDDLE)
        pan.connect("drag-begin", self._on_pan_begin)
        pan.connect("drag-update", self._on_pan_update)
        pan.connect("drag-end", self._on_pan_end)
        pan.connect("cancel", self._on_pan_end)
        scrolled.add_controller(pan)

        self._loading_page = Adw.StatusPage(
            title=_("Loading packages…"),
            description=_("Reading installed packages from every source"),
        )
        spinner = Gtk.Spinner(spinning=True, width_request=32, height_request=32)
        self._loading_page.set_child(spinner)

        self._list_empty_status = Adw.StatusPage(
            icon_name="edit-find-symbolic",
            title=_("No packages match"),
            description=_("Try a different search or source filter"),
            vexpand=True,
            visible=False,
        )
        list_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        list_page.append(scrolled)
        list_page.append(self._list_empty_status)

        self._stack = Gtk.Stack()
        self._stack.add_named(self._loading_page, "loading")
        self._stack.add_named(list_page, "list")

        self._diskmap_area = DiskMapArea()
        self._diskmap_area.on_select = self._on_diskmap_select
        self._diskmap_area.on_context_menu = self._on_diskmap_context_menu
        self._diskmap_area.on_hover = self._on_diskmap_hover
        self._diskmap_legend = build_legend([])
        self._diskmap_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._diskmap_content.append(self._diskmap_area)
        self._diskmap_content.append(Gtk.Separator())
        self._diskmap_content.append(self._diskmap_legend)

        self._diskmap_empty_status = Adw.StatusPage(
            icon_name="edit-find-symbolic",
            title=_("No packages match"),
            description=_("Try a different search or source filter"),
            vexpand=True,
            visible=False,
        )
        self._diskmap_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._diskmap_page.append(self._diskmap_content)
        self._diskmap_page.append(self._diskmap_empty_status)
        self._stack.add_named(self._diskmap_page, "diskmap")

        content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content_box.append(menu_bar)
        content_box.append(toolbar)
        content_box.append(Gtk.Separator())
        content_box.append(filter_bar)
        content_box.append(Gtk.Separator())
        content_box.append(self._stack)
        content_box.append(Gtk.Separator())
        content_box.append(status_bar)

        toolbar_view = Adw.ToolbarView(content=content_box)
        toolbar_view.add_top_bar(self._titlebar)

        self._toast_overlay = Adw.ToastOverlay(child=toolbar_view)
        self.set_content(self._toast_overlay)

        key_controller = Gtk.EventControllerKey()
        key_controller.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_controller)

    def _on_key_pressed(self, _controller, keyval, _keycode, _state):
        if keyval == Gdk.KEY_Escape and self._table.is_selection_mode():
            self._table.exit_selection_mode()
            return True
        if keyval == Gdk.KEY_F5:
            self.refresh()
            return True
        return False

    def _on_pan_begin(self, _gesture, _x, _y):
        self._pan_dy = 0.0
        self._pan_last_time = None
        if self._pan_tick_id is None:
            self._pan_tick_id = self._scrolled.add_tick_callback(self._on_pan_tick)

    def _on_pan_update(self, _gesture, _dx, dy):
        self._pan_dy = dy  # bağlantı noktasından uzaklık = hız

    def _on_pan_end(self, *_args):
        if self._pan_tick_id is not None:
            self._scrolled.remove_tick_callback(self._pan_tick_id)
            self._pan_tick_id = None

    def _on_pan_tick(self, _widget, frame_clock):
        now = frame_clock.get_frame_time()  # mikrosaniye
        if self._pan_last_time is None:
            self._pan_last_time = now
            return GLib.SOURCE_CONTINUE
        elapsed = (now - self._pan_last_time) / 1_000_000
        self._pan_last_time = now

        # Küçük ölü bölge: tuşa basarken elin titremesi kaydırma sayılmasın
        if abs(self._pan_dy) > 8:
            adjustment = self._scrolled.get_vadjustment()
            adjustment.set_value(
                adjustment.get_value() + self._pan_dy * 8 * elapsed
            )
        return GLib.SOURCE_CONTINUE

    # ---------------- Tablo hücre çizimleri (PackageTableArea) ----------------
    #
    # Her metot Column.draw_content imzasıyla çağrılır:
    # (table, cr, column, item, x, y, width, height, selected). Genel
    # çizim yardımcıları (draw_text_cell, draw_icon_and_text_cell,
    # draw_two_line_cell) packagetable.py'de tanımlı — burada sadece
    # hangi paket alanının hangi yardımcıyla çizileceğine karar veriliyor.

    def _draw_name_cell(self, table, cr, _col, item, x, y, w, h, selected):
        pkg = item.pkg
        # "Ad" sütunu her zaman görünür (diğerleri sağ tıkla kapatılabilir)
        # - bu yüzden iki küçük, isteğe bağlı rozet BURADA çiziliyor: biri
        # kayıtlı kurulum yolunun artık diskte olmadığını (uyarı), diğeri
        # Wine önekinin içinde Epic manifestlerinden ek oyun konumu
        # bulunduğunu (bilgi) gösteriyor. Hiçbiri yoksa (satırların
        # büyük çoğunluğu) badges=[] ile ÖNCEKİ çizimle birebir aynı.
        badges = []
        if pkg.install_path_missing:
            badges.append("dialog-warning-symbolic")
        if pkg.extra_locations:
            badges.append("dialog-information-symbolic")
        table.draw_icon_and_text_cell(
            cr, x, y, w, h, self._icon_name_for(pkg), pkg.name,
            selected=selected, badges=badges,
        )

    def _draw_version_cell(self, table, cr, col, item, x, y, w, h, _selected):
        # Oyun arka uçları (Steam/Lutris/Heroic) sürüm bilgisi
        # sunmuyor, version="" geliyor — boş bırakınca hücre kırık/boş
        # görünüyordu, yer tutucu tire ile dolduruyoruz.
        table.draw_text_cell(cr, x, y, w, h, item.pkg.version or "—",
                              align=self._cell_align(table, col), dim=True)

    def _draw_size_cell(self, table, cr, col, item, x, y, w, h, _selected):
        # format_size(0) boş dize döner (bilinmeyen boyut - ör. Wine
        # Mono Runtime hiç EstimatedSize vermiyor) - diğer TÜM sütunlar
        # (Sürüm, Yayıncı, Konum, Lisans, vb.) bu durumda "—" gösteriyor;
        # Boyut sütunu tek başına boş hücre bırakıyordu, tutarsızdı.
        table.draw_text_cell(cr, x, y, w, h, format_size(item.pkg.size) or "—",
                              align=self._cell_align(table, col), dim=True)

    def _draw_source_cell(self, table, cr, col, item, x, y, w, h, _selected):
        pkg = item.pkg
        badge = f"{pkg.source} · {pkg.origin}" if pkg.origin else pkg.source
        table.draw_two_line_cell(cr, x, y, w, h, badge, pkg.publisher,
                                  align=self._cell_align(table, col))

    def _draw_percent_cell(self, table, cr, col, item, x, y, w, h, _selected):
        percent = item.pkg.size / self._total_size * 100
        table.draw_text_cell(cr, x, y, w, h, f"{format_percent(percent)}%",
                              align=self._cell_align(table, col), dim=True)

    def _draw_publisher_cell(self, table, cr, col, item, x, y, w, h, _selected):
        table.draw_text_cell(cr, x, y, w, h, item.pkg.publisher or "—",
                              align=self._cell_align(table, col), dim=True)

    def _draw_install_date_cell(self, table, cr, col, item, x, y, w, h, _selected):
        table.draw_text_cell(
            cr, x, y, w, h, format_install_date(item.pkg.install_date) or "—",
            align=self._cell_align(table, col), dim=True,
        )

    def _draw_install_path_cell(self, table, cr, col, item, x, y, w, h, _selected):
        table.draw_text_cell(cr, x, y, w, h, item.pkg.install_path or "—",
                              align=self._cell_align(table, col), dim=True)

    _INSTALL_REASON_LABELS = {"explicit": _("Explicit"), "dependency": _("Dependency")}

    def _draw_install_reason_cell(self, table, cr, col, item, x, y, w, h, _selected):
        text = self._INSTALL_REASON_LABELS.get(item.pkg.install_reason, "—")
        table.draw_text_cell(cr, x, y, w, h, text,
                              align=self._cell_align(table, col), dim=True)

    def _draw_required_by_cell(self, table, cr, col, item, x, y, w, h, _selected):
        count = item.pkg.required_by
        text = str(count) if count is not None else "—"
        table.draw_text_cell(cr, x, y, w, h, text,
                              align=self._cell_align(table, col), dim=True)

    def _draw_license_cell(self, table, cr, col, item, x, y, w, h, _selected):
        table.draw_text_cell(cr, x, y, w, h,
                              self._display_license(item.pkg.license) or "—",
                              align=self._cell_align(table, col), dim=True)

    @staticmethod
    def _display_license(raw_license: str) -> str:
        """Ham lisans dizesini kullanıcıya gösterilecek hale getirir.

        "LicenseRef-proprietary..." Flatpak/Flathub'ın kapalı kaynak
        uygulamalar için kullandığı standart SPDX kalıbı (doğrulandı:
        Spotify/VSCode/Sober böyle geliyor) — ham SPDX referansını/URL'i
        göstermek yerine okunabilir bir etikete çevriliyor. Düz
        "proprietary" değeri de aynı şekilde ele alınıyor. Tanınan bir
        SPDX lisansı (GPL-3.0 vb.) veya boşsa olduğu gibi bırakılır."""
        value = (raw_license or "").strip()
        if not value:
            return ""
        lowered = value.lower()
        if lowered.startswith("licenseref-proprietary") or lowered == "proprietary":
            return _("Closed Source")
        return value

    def _draw_category_cell(self, table, cr, col, item, x, y, w, h, _selected):
        table.draw_text_cell(cr, x, y, w, h, self._category_for(item.pkg) or "—",
                              align=self._cell_align(table, col), dim=True)

    def _cell_align(self, table, col) -> str:
        # Sağa yaslı bir sütun (Sürüm/Boyut/Yüzde) sürüklenerek en başa
        # taşınırsa sağa yaslı kalması "ters" görünür — ilk sütun her
        # zaman sol kenardan okunmaya başlanır. En baştaysa sola yasla.
        if table.is_leading_column(col):
            return "left"
        return col.align

    def _on_table_hover(self, item):
        if self._stack.get_visible_child_name() == "diskmap":
            return
        self._diskmap_hover_label.set_label(
            self._single_selection_info([item]) if item is not None else ""
        )

    def _on_table_context_menu(self, items, x, y):
        if not items or self._busy:
            return
        self._context_item = items[0]
        # Seçimde kaldırmayı DESTEKLEMEYEN bir kaynaktan (ör.
        # games/lutris_epic.py) paket varsa "Kaldır" eylemi (menüdeki
        # TEK giriş noktası - bu uygulamada ayrı bir araç çubuğu/kısayol
        # yok) tamamen devre dışı bırakılır - Gio.SimpleAction.enabled
        # False olunca etkinleştirilmesi (tıklama DAHİL, her yoldan)
        # tamamen engellenir, sadece menüde soluk görünmez.
        uninstall_action = self.lookup_action("ctx-uninstall")
        if uninstall_action is not None:
            uninstall_action.set_enabled(
                all(self._is_removable(item.pkg) for item in items)
            )
        self._popup_context_menu(self._table, x, y, len(items))

    def _is_removable(self, pkg) -> bool:
        """pkg'nin kaynağı (backend), kaldırma işlemini destekliyor mu?

        Varsayılan True - mevcut TÜM backend'lerin davranışı DEĞİŞMEDEN
        kalır. Yalnızca backend'in kendisi açıkça
        `supports_removal = False` derse (bkz. backends/base.py,
        games/lutris_epic.py) kaldırma hiç teklif edilmez. Eşleşen bir
        backend bulunamazsa (olağan dışı) güvenli/geriye-uyumlu
        varsayılan yine True'dur - mevcut davranışı asla YENİ bir
        şekilde kısıtlamaz, sadece backend'in KENDİ, açık reddini
        yansıtır."""
        for backend in self._backends:
            if backend.id == pkg.source:
                return backend.supports_removal
        return True

    def _on_table_columns_reordered(self, id_order):
        prefs.set("column_order", id_order)

    # ---------------- Sütun görünürlüğü (başlığa sağ tık) ----------------

    def _on_column_check_toggled(self, check, column_id):
        self._table.set_column_visible(column_id, check.get_active())
        hidden = [
            col.id for col in self._table.all_columns()
            if col.id not in self._table.visible_column_ids()
        ]
        prefs.set("hidden_columns", hidden)

    def _on_table_header_context_menu(self, x, y, column_id):
        self._show_column_visibility_popover(x, y)

    def _show_column_visibility_popover(self, x, y):
        # Gio.Menu tabanlı bir Gtk.PopoverMenu her tıklamada kapanır — bu,
        # arka arkaya birkaç sütunu işaretlemek/kaldırmak isteyen biri için
        # (asıl kullanım şekli bu) her seferinde tekrar sağ tıklamayı
        # gerektirirdi. Bunun yerine düz Gtk.CheckButton'lardan oluşan bir
        # panel: tıklamak kutuyu değiştirir ama pencereyi kapatmaz, kapanış
        # dışarı tıklayınca/Esc ile olur.
        # GTK, zaten açık olan bir popover'ı bu ortamda (Wayland/KWin)
        # sonradan büyütmeyi güvenilir şekilde yapmıyor (doğrulandı: bir
        # çocuğu sonradan visible=True yapmak "çalışıyor" ama popover'ın
        # yüzeyi büyümediği için görünmüyor). Bu yüzden: normalde sadece
        # sütun listesini gösteren KÜÇÜK bir popover açılır; "Filtreleme"
        # satırının üstüne gelince bu popover kapatılıp, aynı noktada,
        # baştan sütun listesi + harf paneliyle birlikte GENİŞ bir popover
        # yeniden açılır — büyütme değil, doğru boyutla yeniden doğum.
        def _open(expanded: bool):
            left_box, _filter_row_content, close_btn, listbox = (
                self._build_columns_left_box()
            )
            # "Filtreleme" her zaman listbox'taki ilk satır — kendi boşluğu
            # (margin) dahil TÜM alanı kapsayan gerçek satır sarmalayıcısı
            # bu. filter_row_content'in kendisi bu boşluk kadar içeride
            # kaldığından, hover dinleyicisini ona değil bu satıra
            # bağlıyoruz (kenara yakın noktalarda "iz" çıkıyor ama
            # filter_row_content'e hiç ulaşmıyordu).
            filter_row = listbox.get_row_at_index(0)
            if expanded:
                filter_panel, apply_or_clear = self._build_name_filter_panel()
                outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
                outer.append(left_box)
                outer.append(filter_panel)
                content = outer
            else:
                apply_or_clear = None
                content = left_box

            popover = Gtk.Popover(
                child=content, has_arrow=False, css_classes=["pw-columns-popover"],
            )
            popover.set_parent(self._table)
            rect = Gdk.Rectangle()
            # GTK popover'ı, işaret ettiği noktanın etrafında YATAY olarak
            # ORTALIYOR — bu yüzden genişleyince (panel eklenince) sol
            # kenar da sola kayıyordu. Panelin genişliğinin yarısı kadar
            # işaret noktasını sağa kaydırarak bu kaymayı iptal ediyoruz;
            # böylece sol taraf (sütun listesi) sabit kalıyor.
            anchor_x = int(x) + (_FILTER_PANEL_WIDTH // 2 if expanded else 0)
            rect.x, rect.y, rect.width, rect.height = anchor_x, int(y), 1, 1
            popover.set_pointing_to(rect)
            close_btn.connect("clicked", lambda b: popover.popdown())
            if apply_or_clear is not None:
                apply_or_clear(lambda: popover.popdown())

            if not expanded:
                # Popover ilk açıldığında fare, sağ tık noktasından
                # "Filtreleme" satırına doğru hareket ediyor — bu, yeni
                # eşlenmiş bir yüzeye ilk giriş olduğundan "enter" olayı
                # bazen kaçıyordu. "motion" ile de aynı tetikleyiciyi
                # dinleyip bir bayrakla tek seferlik çalışmasını
                # garantiliyoruz.
                triggered = [False]

                def _trigger_expand(*_a):
                    if not triggered[0]:
                        triggered[0] = True
                        popover.popdown()
                        _open(True)

                filter_hover = Gtk.EventControllerMotion()
                filter_hover.connect("enter", _trigger_expand)
                filter_hover.connect("motion", _trigger_expand)
                filter_row.add_controller(filter_hover)
            else:
                # Sadece "Filtreleme" satırı VE ABC paneli "güvenli" bölge —
                # Sürüm/Boyut/... gibi diğer sütun satırlarına gelince bile
                # (outer'ın içinde olsa da) küçük popover'a dönülmeli. Küçük
                # bir gecikmeyle: satırdan panele geçerken aradaki anlık
                # "leave" iptal ediliyor, gerçekten ikisinden de çıkınca
                # kapanıyor.
                close_src = [None]

                def _cancel_close():
                    if close_src[0] is not None:
                        GLib.source_remove(close_src[0])
                        close_src[0] = None

                def _schedule_close():
                    _cancel_close()

                    def _do_close():
                        close_src[0] = None
                        popover.popdown()
                        _open(False)
                        return False

                    close_src[0] = GLib.timeout_add(120, _do_close)

                for safe_widget in (filter_row, filter_panel):
                    safe_hover = Gtk.EventControllerMotion()
                    safe_hover.connect("enter", lambda *_a: _cancel_close())
                    safe_hover.connect("leave", lambda *_a: _schedule_close())
                    safe_widget.add_controller(safe_hover)

            popover.connect("closed", lambda p: GLib.idle_add(p.unparent))
            popover.popup()

        _open(False)

    def _build_columns_left_box(self):
        """Sütun görünürlüğü panelini (çarpı + Filtreleme satırı + sütun
        check'leri) kurar. (left_box, filter_row_content, close_btn,
        listbox) döner."""
        # Satırların hover izi tam genişlikte görünsün diye box'ta yan
        # boşluk yok; iç boşluk her satırın kendi check button'unda.
        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        close_icon = Gtk.Image.new_from_icon_name("window-close-symbolic")
        close_icon.set_pixel_size(12)
        close_btn = Gtk.Button(
            child=close_icon, css_classes=["circular", "flat", "pw-popover-close"],
            halign=Gtk.Align.CENTER, hexpand=True, tooltip_text=_("Close"),
        )
        close_btn.set_size_request(20, 20)
        # Sadece çarpının kendi dairesi değil, satırlardaki gibi tüm üst
        # şerit (kenardan kenara, satırlarla aynı hizada) üzerine gelince
        # iz göstersin; çarpı da bu şeridin tam ortasında dursun.
        header_row = Gtk.Box(css_classes=["pw-popover-header"])
        header_row.append(close_btn)
        left_box.append(header_row)

        # "boxed-list" popover'ın kendi arka planından ayrı, ikinci bir
        # kutu/pencere görünümü veriyordu — düz Gtk.ListBox kullanıyoruz;
        # satır vurgusu (hover) zaten tema tarafından sağlanıyor.
        listbox = Gtk.ListBox(
            selection_mode=Gtk.SelectionMode.NONE, css_classes=["pw-popover-list"],
        )

        # "Filtreleme" — çarpı ile Sürüm arasında; üzerine gelince harfe
        # göre filtre paneli sağında açılır.
        filter_row_content = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, hexpand=True,
            margin_top=6, margin_bottom=6, margin_start=8, margin_end=8,
        )
        filter_row_content.append(
            Gtk.Label(label=_("Filtering"), xalign=0, hexpand=True)
        )
        filter_row_content.append(
            Gtk.Image.new_from_icon_name("pan-end-symbolic")
        )
        listbox.append(filter_row_content)

        visible_ids = self._table.visible_column_ids()
        for column in self._table.all_columns():
            if self._table.is_leading_column(column):
                continue
            check = Gtk.CheckButton(
                label=column.title, active=column.id in visible_ids,
                margin_top=6, margin_bottom=6, margin_start=8, margin_end=8,
            )
            check.connect("toggled", self._on_column_check_toggled, column.id)
            listbox.append(check)
        left_box.append(listbox)

        return left_box, filter_row_content, close_btn, listbox

    # ---------------- Ad filtresi (harfe göre, "Ad" başlığına sağ tık) ----

    def _letter_counts_ignoring_name_filter(self) -> dict:
        """Harf filtresi devre dışıymış gibi, diğer filtrelere (kaynak,
        arama, apps_only) uyan öğeleri baş harfe göre sayar."""
        counts: dict[str, int] = {}
        saved = self._name_letter_filter
        self._name_letter_filter = None
        try:
            for i in range(self._store.get_n_items()):
                item = self._store.get_item(i)
                if not self._filter_func(item):
                    continue
                letter = self._section_letter(item.pkg)
                counts[letter] = counts.get(letter, 0) + 1
        finally:
            self._name_letter_filter = saved
        return counts

    def _apply_name_letter_filter(self, letters: set | None):
        self._name_letter_filter = letters
        self._filter.changed(Gtk.FilterChange.DIFFERENT)
        self._refresh_table()
        self._update_count_label()

    def _build_name_filter_panel(self):
        """Sağa bitişik açılan harf filtresi panelini kurar. (panel,
        register) döner — register(on_applied_or_cleared) çağrılarak
        Uygula/Temizle sonrası çalışacak (ör. popover'ı kapatan) bir geri
        çağırma bağlanabilir."""
        counts = self._letter_counts_ignoring_name_filter()
        letters = sorted(counts, key=lambda ltr: (ltr == "#", ltr))
        # Referans örnekteki gibi: filtre uygulanmamışken hiçbir kutu işaretli
        # değil (boş seçim = filtre yok, hepsi görünür); daha önce Uygula'ya
        # basılmışsa yalnızca o harfler işaretli açılır.
        active_letters = self._name_letter_filter or set()

        panel = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=2,
            width_request=_FILTER_PANEL_WIDTH,
            css_classes=["pw-columns-popover"],
        )

        clear_btn = Gtk.Button(
            label=_("Clear All Filters"), css_classes=["flat"], margin_bottom=2,
        )
        panel.append(clear_btn)

        # vexpand=True, propagate_natural_height ile çakışıp GTK'de geçersiz
        # bir adjustment durumuna (Gtk-CRITICAL) yol açtı. Onun yerine sabit
        # ama daha büyük bir üst sınır: sol paneldeki daha uzun sütun
        # listesiyle boyu daha iyi eşleşsin, Uygula altında kalan boşluk
        # küçülsün.
        scroller = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
            max_content_height=380, propagate_natural_height=True,
        )
        listbox = Gtk.ListBox(
            selection_mode=Gtk.SelectionMode.NONE, css_classes=["pw-popover-list"],
        )
        checks: dict[str, Gtk.CheckButton] = {}
        for letter in letters:
            check = Gtk.CheckButton(
                label=_("{letter} ({count} items)").format(
                    letter=letter, count=counts[letter]
                ),
                active=letter in active_letters,
                margin_top=6, margin_bottom=6, margin_start=8, margin_end=8,
            )
            checks[letter] = check
            listbox.append(check)
        scroller.set_child(listbox)
        panel.append(scroller)

        select_all = Gtk.CheckButton(
            label=_("Select All"), active=len(active_letters) == len(letters),
            margin_top=6, margin_bottom=6, margin_start=8, margin_end=8,
        )

        def _on_select_all(chk):
            state = chk.get_active()
            for c in checks.values():
                c.set_active(state)

        select_all.connect("toggled", _on_select_all)
        panel.append(select_all)

        apply_btn = Gtk.Button(
            label=_("Apply"), css_classes=["suggested-action"], margin_top=4,
        )
        panel.append(apply_btn)

        callbacks: list = []

        def _do_apply(_btn):
            chosen = {ltr for ltr, c in checks.items() if c.get_active()}
            # Hiçbiri veya hepsi işaretliyse fiilen filtre yok demektir.
            no_filter = not chosen or chosen == set(letters)
            self._apply_name_letter_filter(None if no_filter else chosen)
            for cb in callbacks:
                cb()

        def _do_clear(_btn):
            self._apply_name_letter_filter(None)
            for cb in callbacks:
                cb()

        apply_btn.connect("clicked", _do_apply)
        clear_btn.connect("clicked", _do_clear)

        return panel, callbacks.append

    # ---------------- Sağ tık menüsü ----------------

    def _setup_context_actions(self):
        actions = {
            "ctx-uninstall": self._ctx_uninstall,
            "ctx-launch": self._ctx_launch,
            "ctx-copy": self._ctx_copy,
            "ctx-leftovers": self._ctx_leftovers,
            "ctx-properties": self._ctx_properties,
            "unused-apps": self._open_unused_apps,
            "ctx-desktop-shortcut": self._ctx_desktop_shortcut,
        }
        for name, handler in actions.items():
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", handler)
            self.add_action(action)

    def _build_context_menu(self, selected_count: int) -> Gio.Menu:
        menu = Gio.Menu()
        if selected_count > 1:
            menu.append(
                _("Uninstall {count} selected…").format(count=selected_count),
                "win.ctx-uninstall",
            )
        else:
            menu.append(_("Uninstall…"), "win.ctx-uninstall")
        menu.append(_("Launch"), "win.ctx-launch")
        menu.append(_("Create desktop shortcut"), "win.ctx-desktop-shortcut")
        menu.append(_("Copy package ID"), "win.ctx-copy")
        menu.append(_("Delete leftover files…"), "win.ctx-leftovers")
        menu.append(_("Properties"), "win.ctx-properties")
        return menu

    def _popup_context_menu(self, parent_widget, x, y, selected_count: int):
        popover = Gtk.PopoverMenu.new_from_model(
            self._build_context_menu(selected_count)
        )
        popover.set_parent(parent_widget)
        popover.set_has_arrow(False)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        popover.set_pointing_to(rect)
        # Kapanınca ebeveynden ayrılmalı; yoksa geri dönüştürülen satırlar
        # görünmez popover'lar biriktirir
        popover.connect("closed", lambda p: GLib.idle_add(p.unparent))
        popover.popup()

    def _ctx_uninstall(self, *_args):
        items = self._table.get_selected_items()
        if not items and self._context_item:
            items = [self._context_item]
        if not items:
            return
        # İkinci savunma katmanı: eylem zaten devre dışı bırakılmış
        # olsa da (bkz. _on_table_context_menu), bu kontrol BAĞIMSIZ
        # olarak tekrarlanıyor - ör. ileride bu metodun başka bir
        # yoldan (doğrudan) çağrılması ihtimaline karşı.
        if not all(self._is_removable(item.pkg) for item in items):
            return
        RemovalWindow(self, items).present()

    def _launch_argv(self, pkg):
        """Bir paketi başlatmak için host komutu; başlatılamıyorsa None."""
        if pkg.source == "flatpak":
            return ["flatpak", "run", pkg.id]
        if pkg.source == "snap":
            return ["snap", "run", pkg.id]
        if pkg.source == "appimage":
            return [pkg.id]  # kimlik = dosya yolu
        if pkg.source == "wine":
            from .backends.wine import launch_argv
            return launch_argv(pkg.id)
        if pkg.source == "lutris-epic":
            # Lutris'in KENDİSİ bu oyunlar için hiçbir .desktop kısayolu
            # oluşturmaz (Lutris'in kütüphanesinde ayrı bir kayıt
            # değiller, bkz. games/lutris_epic.py modül docstring'i) -
            # jenerik geri dönüş bu yüzden her zaman "bulunamadı"
            # sonuçlanırdı. backends/wine.py'deki AYNI basit
            # WINEPREFIX+wine deseni burada da kullanılıyor.
            from .games.lutris_epic import launch_argv
            return launch_argv(pkg.id)
        if pkg.source in ("heroic-epic", "heroic-gog", "heroic-amazon"):
            # Heroic'in KENDİ oluşturduğu kısayollar "heroic://launch?..."
            # derin bağlantısını `xdg-open` üzerinden, sistemin ambigü
            # x-scheme-handler/heroic kaydına yönlendiriyor - gerçek bir
            # kullanıcı raporunda bu HER ZAMAN yanlış Heroic kopyasına
            # (native kurulu olsa bile Flatpak'a) gidiyordu, tıpkı
            # aşağıdaki pacman/.desktop notundaki AYNI hastalık sınıfı
            # gibi. Bu üç kaynak için ambigü sisteme HİÇ güvenilmiyor -
            # PackWarden'ın ZATEN bildiği kökten doğru Heroic kopyası
            # doğrudan hedefleniyor (bkz. games/heroic.py:
            # epic_launch_argv/gog_launch_argv/amazon_launch_argv).
            from .games import heroic
            resolver = {
                "heroic-epic": heroic.epic_launch_argv,
                "heroic-gog": heroic.gog_launch_argv,
                "heroic-amazon": heroic.amazon_launch_argv,
            }[pkg.source]
            return resolver(pkg.id)
        # Sahipliği pacman tarafından doğrulanmış bir .desktop dosyası
        # varsa, çıplak kimlik yerine onun MUTLAK yolu tercih edilir -
        # aksi halde `gtk-launch <id>`, aynı kimliği paylaşan BAŞKA bir
        # kaynağın (ör. bir Flatpak'ın dışa aktardığı aynı app-id'li
        # dosya) `$XDG_DATA_DIRS` sırasına göre öne geçmesi yüzünden
        # yanlış uygulamayı başlatabiliyordu (gerçek bir kullanıcı
        # raporunda, pacman'dan kurulu Heroic yerine Flatpak Beta
        # sürümü açılıyordu — appicons.py:build_maps() dokümantasyonuna
        # bakınız). Dosya taramadan SONRA silinmiş/taşınmış olabileceği
        # için burada tekrar var olduğu doğrulanıyor - aksi halde
        # sessizce aşağıdaki güvenli `gtk-launch` geri dönüşüne düşülür.
        launcher_path = self._launcher_paths.get(
            pkg.id.lower()
        ) or self._launcher_paths.get(pkg.name.lower())
        if launcher_path and os.path.isfile(launcher_path):
            return ["gio", "launch", launcher_path]
        desktop_id = self._launcher_map.get(
            pkg.id.lower()
        ) or self._launcher_map.get(pkg.name.lower())
        if not desktop_id:
            return None
        return ["gtk-launch", desktop_id]

    def _ctx_launch(self, *_args):
        items = self._table.get_selected_items()
        if not items and self._context_item:
            items = [self._context_item]
        if not items:
            return

        no_window = []
        failed = []
        pending = []  # (pkg.name, host.SpawnedProcess)
        for item in items:
            pkg = item.pkg
            argv = self._launch_argv(pkg)
            if argv is None:
                no_window.append(pkg.name)
                continue
            try:
                pending.append((pkg.name, host.spawn(argv)))
            except Exception:
                failed.append(pkg.name)

        if not pending:
            self._show_launch_toast([], no_window, failed)
            return

        # Bir süreç başladıktan hemen sonra sessizce çökebilir (ör. eksik
        # bir grafik eklentisi) — eskiden bu durumda bile hep "Launching…"
        # gösterilir, gerçek hata /dev/null'a gidip kaybolurdu. Kısa bir
        # süre bekleyip gerçekten hâlâ ayakta mı diye bakıyoruz. SADECE
        # sürenin kısalığına bakmıyoruz: bazı başlatıcılar (ör. gtk-launch)
        # gerçek uygulamayı ayrı bir süreç/PID olarak başlatıp kendisi
        # hemen, çıkış kodu 0 ile kapanır — bu normal bir devretme, hata
        # değil (doğrulandı: gtk-launch ~80ms'de kod 0 ile dönüyor, asıl
        # uygulama ayrı bir PID'de devam ediyor). Yalnızca SIFIR OLMAYAN
        # bir çıkış koduyla hızlıca ölen süreçler hataya sayılır.
        def _check_after_grace():
            launched = []
            crashed = []
            for name, proc in pending:
                code = proc.poll()
                if code in (None, 0):
                    launched.append(name)
                else:
                    crashed.append((name, proc.output_tail()))
            self._show_launch_toast(launched, no_window, failed, crashed)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(1000, _check_after_grace)

    def _show_launch_toast(self, launched, no_window, failed, crashed=None):
        crashed = crashed or []
        if launched:
            title = (
                _("Launching {name}…").format(name=launched[0])
                if len(launched) == 1
                else _("Launching {count} apps…").format(count=len(launched))
            )
            self._toast_overlay.add_toast(Adw.Toast(title=title))
        elif no_window and not failed and not crashed:
            title = (
                _("{name} has no launchable window").format(name=no_window[0])
                if len(no_window) == 1
                else _("Selected apps have no launchable window")
            )
            self._toast_overlay.add_toast(Adw.Toast(title=title))
        elif crashed or failed:
            if len(crashed) == 1 and not failed and crashed[0][1]:
                name, detail = crashed[0]
                title = _("Could not launch {name}: {detail}").format(
                    name=name, detail=detail[:120]
                )
            elif len(crashed) + len(failed) == 1:
                name = crashed[0][0] if crashed else failed[0]
                title = _("Could not launch {name}").format(name=name)
            else:
                title = _("Could not launch selected apps")
            self._toast_overlay.add_toast(Adw.Toast(title=title))

    # Flatpak/Snap kendi .desktop dosyalarını APP_DIRS'ın taradığı sıradan
    # sistem klasörlerine değil, kendi dışa aktarma klasörlerine koyar —
    # bu yüzden kısayol için ayrıca aranmaları gerekir.
    _EXTRA_DESKTOP_DIRS = (
        "/var/lib/flatpak/exports/share/applications",
        "~/.local/share/flatpak/exports/share/applications",
        "/var/lib/snapd/desktop/applications",
    )

    def _desktop_file_path(self, desktop_id: str) -> str | None:
        for base in APP_DIRS + self._EXTRA_DESKTOP_DIRS:
            path = os.path.join(os.path.expanduser(base), f"{desktop_id}.desktop")
            if os.path.isfile(path):
                return path
        return None

    def _shortcut_desktop_id(self, pkg) -> str | None:
        if pkg.source == "flatpak":
            # Flatpak .desktop dosyaları her zaman <app-id>.desktop olarak
            # adlandırılır — pkg.id zaten tam olarak bu.
            return pkg.id
        return self._launcher_map.get(
            pkg.id.lower()
        ) or self._launcher_map.get(pkg.name.lower())

    def _wine_desktop_entry(self, pkg) -> str | None:
        """Wine paketleri için .desktop İÇERİĞİNİ SIFIRDAN oluşturur.

        Diğer kaynakların aksine (bkz. _shortcut_desktop_id/_desktop_
        file_path — var olan bir .desktop dosyasını KOPYALAR), Wine
        programlarının çoğu için winemenubuilder hiç .desktop dosyası
        üretmiyor — kullanıcı foobar2000 ile doğruladı: "masaüstü
        girdisine sahip değil" diyordu, oysa program gerçekten kurulu ve
        çalıştırılabiliyordu (bkz. Çalıştır düğmesi, aynı launch_argv()'i
        kullanıyor). Kopyalanacak bir kaynak dosyaya hiç gerek yok -
        gereken her şey (komut, ikon) zaten backends/wine.py'de var."""
        from .backends.wine import launch_argv
        argv = launch_argv(pkg.id)
        if not argv:
            return None
        exec_line = " ".join(
            f'"{part}"' if " " in part else part for part in argv
        )
        lines = [
            "[Desktop Entry]",
            "Type=Application",
            f"Name={pkg.name}",
            f"Exec={exec_line}",
            "Terminal=false",
            "StartupNotify=true",
        ]
        if pkg.icon_path:
            lines.append(f"Icon={pkg.icon_path}")
        return "\n".join(lines) + "\n"

    def _desktop_dir(self) -> str:
        try:
            proc = host.run(["xdg-user-dir", "DESKTOP"], timeout=5)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        except Exception:
            pass
        return os.path.expanduser("~/Desktop")

    def _ctx_desktop_shortcut(self, *_args):
        items = self._table.get_selected_items()
        if not items and self._context_item:
            items = [self._context_item]
        if not items:
            return
        desktop_dir = self._desktop_dir()
        created = []
        existing = []
        unsupported = []
        failed = []
        for item in items:
            pkg = item.pkg
            entry_content = None
            source_path = None
            if pkg.source == "wine":
                entry_content = self._wine_desktop_entry(pkg)
                if entry_content is None:
                    unsupported.append(pkg.name)
                    continue
            else:
                desktop_id = self._shortcut_desktop_id(pkg)
                source_path = (
                    self._desktop_file_path(desktop_id) if desktop_id else None
                )
                if not source_path:
                    unsupported.append(pkg.name)
                    continue
            try:
                os.makedirs(desktop_dir, exist_ok=True)
                # Kaynak dosya adı yerine gerçek uygulama adını kullan —
                # Flatpak/kendi kurulumumuz gibi kaynaklar dosyayı ters-DNS
                # kimliğiyle adlandırır (io.github.foo.Bar.desktop), bu da
                # dosya yöneticisinde çirkin görünür.
                safe_name = pkg.name.replace("/", "_").strip() or pkg.id
                dest_path = os.path.join(desktop_dir, f"{safe_name}.desktop")
                if os.path.lexists(dest_path):
                    existing.append(pkg.name)
                    continue
                if entry_content is not None:
                    with open(dest_path, "w", encoding="utf-8") as f:
                        f.write(entry_content)
                else:
                    shutil.copyfile(source_path, dest_path)
                os.chmod(dest_path, 0o755)
                created.append(pkg.name)
            except OSError:
                failed.append(pkg.name)
        if not created and not existing and not unsupported and not failed:
            self._toast_overlay.add_toast(Adw.Toast(title=_("No action taken")))
        if created:
            title = (
                _("Desktop shortcut created for {name}").format(name=created[0])
                if len(created) == 1
                else _("Created {count} desktop shortcuts").format(count=len(created))
            )
            self._toast_overlay.add_toast(Adw.Toast(title=title))
        elif existing:
            title = (
                _("Desktop shortcut already exists for {name}").format(
                    name=existing[0]
                )
                if len(existing) == 1
                else _("Desktop shortcuts already exist")
            )
            self._toast_overlay.add_toast(Adw.Toast(title=title))

        elif unsupported and not failed:
            title = (
                _("{name} has no desktop entry to copy").format(name=unsupported[0])
                if len(unsupported) == 1
                else _("Selected apps have no desktop entry to copy")
            )
            self._toast_overlay.add_toast(Adw.Toast(title=title))
        elif failed:
            title = (
                _("Could not create shortcut for {name}").format(name=failed[0])
                if len(failed) == 1
                else _("Could not create shortcuts for selected apps")
            )
            self._toast_overlay.add_toast(Adw.Toast(title=title))

    def _ctx_copy(self, *_args):
        item = self._context_item
        if not item:
            return

        
        self.get_clipboard().set(item.pkg.id)
        self._toast_overlay.add_toast(
            Adw.Toast(title=_("Copied: {text}").format(text=item.pkg.id))
        )

    def _ctx_leftovers(self, *_args):
        item = self._context_item
        if not item:
            return
        pkg = item.pkg

        def worker():
            groups = find_package_leftovers([pkg])
            flat = [lo for _c, items in groups for lo in items]
            GLib.idle_add(done, flat)

        def done(flat):
            if not flat:
                self._toast_overlay.add_toast(
                    Adw.Toast(title=_("No leftover files found"))
                )
                return GLib.SOURCE_REMOVE
            total = sum(lo.size for lo in flat)
            listing = "\n".join(f"• {lo.path}" for lo in flat[:10])
            dialog = Adw.AlertDialog(
                heading=_("Delete leftovers of {name}?").format(name=pkg.name),
                body=f"{listing}\n\n"
                + _("Total: {size}").format(size=format_size(total) or "~0"),
            )
            dialog.add_response("cancel", _("Cancel"))
            dialog.add_response("delete", _("Delete"))
            dialog.set_response_appearance(
                "delete", Adw.ResponseAppearance.DESTRUCTIVE
            )
            dialog.set_default_response("cancel")
            dialog.connect("response", confirm, flat)
            dialog.present(self)
            return GLib.SOURCE_REMOVE

        def confirm(_dialog, response, flat):
            if response != "delete":
                return
            errors = remove_leftovers(flat)
            if errors:
                self._toast_overlay.add_toast(Adw.Toast(title=errors[0]))
            else:
                self._toast_overlay.add_toast(Adw.Toast(
                    title=_("Moved {count} leftover items to Trash").format(
                        count=len(flat)
                    )
                ))

        threading.Thread(target=worker, daemon=True).start()

    def _open_unused_apps(self, *_args):
        # Bu pencere VE Ayarlar artik ikisi de gercek, bagimsiz birer
        # Adw.Window (bkz. PackWarden 0.15.3) - eski tek-dialog-slotu
        # cakismasi yapisal olarak ortadan kalkti, ikisi ayni anda
        # acik kalabiliyor; birbirini kapatmaya gerek yok.
        #
        # Eylem art arda iki kez tetiklenirse (ör. menu ogesine cift
        # tiklama) BURADA bir koruma yoksa iki ayri UnusedAppsWindow
        # aciliyordu - D-Bus uzerinden art arda iki Activate cagrisiyla
        # canli olarak dogrulandi ve tekrar uretildi. Zaten acik bir
        # pencere varsa onu one getirip tekrar olusturmuyoruz.
        app = self.get_application()
        if app._unused_window is not None:
            app._unused_window.present()
            return
        win = UnusedAppsWindow(self)
        app._unused_window = win

        def _on_closing(*_a):
            # "destroy" SINYALI DEGIL, kasitli olarak "close-request" -
            # pencere kapanmaya baslarken (WM'den gelen gercek kapanma
            # istegine tepki olarak) EN ERKEN, senkron noktada ateslenir;
            # GObject'in kendi "destroy" sinyali bundan BIRAZ SONRA
            # gelir. Referansi SADECE "destroy"da temizlemek, nadir bir
            # yaris durumuna yol aciyordu: kapanma suruyorken (referans
            # hala eski pencereyi gosterirken) ayni pencereyi yeniden
            # acma istegi gelirse, henuz tam yok edilmemis ama artik
            # kapanmakta olan pencereye .present() cagriliyor - canli
            # testte nadiren (40 dongude 1) "Gtk-WARNING: A window is
            # shown after it has been destroyed" uretti. Referansi
            # BURADA (en erken) temizlemek, bir SONRAKI acma istegine
            # dogru sekilde YENI bir pencere actiriyor. Asagidaki
            # "destroy" baglantisi, ileride bir veto eklenirse (su an
            # close-request hic engellenmiyor) diye sadece bir yedek.
            app._unused_window = None
            return False

        win.connect("close-request", _on_closing)
        win.connect(
            "destroy",
            lambda *_a: setattr(app, "_unused_window", None),
        )
        win.present()

    # ---------------- Disk haritası ----------------

    def _filtered_items(self):
        return [
            self._filter_model.get_item(i)
            for i in range(self._filter_model.get_n_items())
        ]

    def _refresh_diskmap(self):
        items = self._filtered_items()
        empty = not items
        self._diskmap_content.set_visible(not empty)
        self._diskmap_empty_status.set_visible(empty)
        if empty:
            return
        self._diskmap_area.set_items(items, total_size=self._total_size)

        self._diskmap_content.remove(self._diskmap_legend)
        self._diskmap_legend = build_legend(items)
        self._diskmap_content.append(self._diskmap_legend)

    def _on_diskmap_toggled(self, button):
        if self._stack.get_visible_child_name() == "loading":
            button.set_active(False)
            return
        if button.get_active():
            self._refresh_diskmap()
            self._stack.set_visible_child_name("diskmap")
        else:
            self._stack.set_visible_child_name("list")
            self._on_diskmap_hover(None)

    def _on_diskmap_select(self, item):
        self._context_item = item

    def _on_diskmap_hover(self, text):
        self._diskmap_hover_label.set_label(text or "")

    def _on_diskmap_context_menu(self, item, x, y):
        self._context_item = item
        self._popup_context_menu(self._diskmap_area, x, y, 1)

    def _snap_license(self, snap_id: str) -> str:
        """Sadece Özellikler penceresi tek bir Snap paketi için açılınca
        çağrılır — snap info paket başına ~300ms sürdüğü için (mağazaya
        gidiyor) liste yüklenirken hiç kullanılmıyor (bkz. backends/
        snap.py: _installed_size yorumu), sadece burada, tek seferlik."""
        try:
            proc = host.run(["snap", "info", snap_id], timeout=5)
        except Exception:
            return ""
        if proc.returncode != 0:
            return ""
        for line in proc.stdout.splitlines():
            if line.startswith("license:"):
                value = line[len("license:"):].strip()
                return "" if value in ("", "unset") else value
        return ""

    def _properties_body(self, pkg, license_display: str) -> str:
        rows = [
            (_("Package ID"), pkg.id),
            (_("Version"), pkg.version),
            (_("Size"), format_size(pkg.size)),
            (
                _("Reported size (from Epic Games Launcher, not measured)"),
                format_size(pkg.reported_size) if pkg.reported_size else "",
            ),
            (_("Source"), pkg.source),
            (_("Repository"), pkg.origin),
            (_("Publisher"), pkg.publisher),
            (_("Installed"), format_install_date(pkg.install_date)),
            (_("Location"), pkg.install_path),
            (_("Reason"), self._INSTALL_REASON_LABELS.get(pkg.install_reason, "")),
            (_("Required by"), str(pkg.required_by) if pkg.required_by else ""),
            (_("License"), license_display),
            (_("Category"), self._category_for(pkg)),
            (_("Description"), pkg.description),
        ]
        text = "\n".join(f"{label}:  {value}" for label, value in rows if value)

        if pkg.install_path_missing:
            text += "\n\n⚠ " + _(
                "The recorded install directory was not found. The game "
                "may have been moved or deleted."
            )

        if pkg.extra_locations:
            text += "\n\n" + _("Additional game locations detected") + ":"
            for loc in pkg.extra_locations:
                reported = loc.get("reported_size")
                size_text = format_size(reported) if reported else "—"
                text += (
                    f"\n• {loc.get('name', '')}"
                    f"\n   {_('Path')}: {loc.get('path', '')}"
                    f"\n   {_('Reported size')}: {size_text}"
                )
            text += "\n" + _(
                "This information comes from the Epic Games Launcher "
                "manifest, not a real disk scan."
            )

        return text

    def _ctx_properties(self, *_args):
        item = self._context_item
        if not item:
            return
        pkg = item.pkg
        # Lisans zaten doluysa (ya da kaynak Snap değilse) dogrudan
        # goster - hicbir sorgu/thread baslatilmaz, mevcut davranis
        # birebir korunur.
        pending = pkg.source == "snap" and not pkg.license
        initial_license = "…" if pending else self._display_license(pkg.license)

        dialog = Adw.AlertDialog(heading=pkg.name, body=self._properties_body(pkg, initial_license))
        dialog.add_response("ok", _("OK"))
        # Donmuş bir ana döngü yerine: dialog ÖNCE görünür hale gelir,
        # yavaş olabilen (mağazaya gidiyor) lisans sorgusu bu satırdan
        # SONRA, arka planda calisir - bkz. _snap_license() dokümantasyonu.
        dialog.present(self)

        if not pending:
            return

        closed = {"value": False}
        dialog.connect("closed", lambda *_a: closed.__setitem__("value", True))

        def _apply_result(license_value):
            if not closed["value"]:
                dialog.set_body(
                    self._properties_body(pkg, self._display_license(license_value))
                )

        waiters = self._pending_snap_license_queries.get(pkg.id)
        if waiters is not None:
            # Ayni Snap paketi icin BASKA bir Ozellikler penceresi zaten
            # sorguyu baslatmis - gereksiz ikinci bir ag istegi/thread
            # acmadan, sonuc gelince bu dialog da haberdar edilsin diye
            # sadece kuyruga ekleniyor.
            waiters.append(_apply_result)
            return
        self._pending_snap_license_queries[pkg.id] = [_apply_result]

        def worker():
            license_value = self._snap_license(pkg.id)
            if license_value:
                pkg.license = license_value

            def deliver():
                callbacks = self._pending_snap_license_queries.pop(pkg.id, [])
                for callback in callbacks:
                    callback(license_value)
                return GLib.SOURCE_REMOVE
            GLib.idle_add(deliver)

        threading.Thread(target=worker, daemon=True).start()

    # ---------------- Filtering & sorting ----------------

    def _is_app(self, pkg) -> bool:
        """Paket bir son-kullanıcı uygulaması mı (kütüphane/sistem değil)?"""
        if pkg.source == "snap":
            # Snap'te CLI-only paketler de olabiliyor (ör. "hello-world") —
            # gerçek bir .desktop girdisi olup olmadığına bakılır (bkz.
            # backends/snap.py: _has_desktop_entry).
            return pkg.has_desktop_entry is True
        if pkg.source in ("flatpak", "appimage", "wine"):
            return True  # bu kaynaklar zaten yalnızca uygulama barındırır
        if pkg.source.startswith(("steam", "lutris", "heroic-")):
            return True  # oyunlar her zaman uygulama sayılır
        return (
            pkg.id.lower() in self._launcher_map
            or pkg.name.lower() in self._launcher_map
        )

    def _maybe_refresh_diskmap(self):
        """Harita görünümü açıksa filtre değişince içeriğini güncel tutar."""
        if self._diskmap_toggle.get_active():
            self._refresh_diskmap()

    def set_apps_only(self, value: bool) -> None:
        self._apps_only = value
        prefs.set("apps_only", value)
        self._filter.changed(Gtk.FilterChange.DIFFERENT)
        self._rebuild_source_dropdown()
        self._refresh_table()
        self._update_count_label()
        self._maybe_refresh_diskmap()

    def _rebuild_source_dropdown(self, reset: bool = False):
        """Kaynak açılır listesini ve yanındaki paket sayılarını yeniden
        kurar. "Sadece uygulamalar" ayarı kapsam dışı bıraktığı paketler
        de sayıma katılmasın diye görünür kümeye göre hesaplanır."""
        visible = [
            item.pkg for item in self._items
            if not self._apps_only or self._is_app(item.pkg)
        ]

        # Boş kaynaklar (sistemde olup görünür hiç paketi olmayanlar) gösterilmez.
        choices = [(None, None)]
        names = [f'{_("All sources")} ({len(visible)})']
        for backend in self._backends:
            in_backend = [p for p in visible if p.source == backend.id]
            if not in_backend:
                continue
            choices.append((backend.id, None))
            label = _("{name} — all").format(name=backend.display_name)
            names.append(f"{label} ({len(in_backend)})")
            origin_counts: dict[str, int] = {}
            for pkg in in_backend:
                if pkg.origin:
                    origin_counts[pkg.origin] = origin_counts.get(pkg.origin, 0) + 1
            if len(origin_counts) > 1 or (
                origin_counts and sum(origin_counts.values()) < len(in_backend)
            ):
                for origin in sorted(origin_counts):
                    choices.append((backend.id, origin))
                    names.append(
                        f"{backend.display_name} · {origin} ({origin_counts[origin]})"
                    )

        target = (None, None) if reset else self._source_filter
        index = choices.index(target) if target in choices else 0
        self._source_filter = choices[index]
        self._source_choices = choices

        # Model/seçim değişikliği notify::selected'ı tetikleyip
        # _on_source_changed'i ikinci kez çalıştırmasın diye engellenir;
        # yukarıda filtre zaten doğru şekilde belirlendi.
        self._source_dropdown.handler_block_by_func(self._on_source_changed)
        self._source_dropdown.set_model(Gtk.StringList.new(names))
        self._source_dropdown.set_selected(index)
        self._source_dropdown.handler_unblock_by_func(self._on_source_changed)

    def _filter_func(self, item):
        pkg = item.pkg
        if self._apps_only and not self._is_app(pkg):
            return False
        backend_id, origin = self._source_filter
        if backend_id and pkg.source != backend_id:
            return False
        if origin and pkg.origin != origin:
            return False
        if (
            self._name_letter_filter is not None
            and self._section_letter(pkg) not in self._name_letter_filter
        ):
            return False
        if self._search_text:
            haystack = (
                f"{pkg.name} {pkg.id} {pkg.description} "
                f"{pkg.publisher} {pkg.origin}".lower()
            )
            return self._search_text in haystack
        return True

    def _section_letter(self, pkg) -> str:
        name = pkg.name.strip()
        letter = name[:1].upper() if name else "#"
        return letter if letter.isalpha() else "#"

    def _refresh_table(self):
        self._table.set_items(self._filtered_items())

    def _on_search_changed(self, entry):
        self._search_text = entry.get_text().strip().lower()
        self._filter.changed(Gtk.FilterChange.DIFFERENT)
        self._refresh_table()
        self._update_count_label()
        self._maybe_refresh_diskmap()

    def _on_source_changed(self, dropdown, _pspec):
        index = dropdown.get_selected()
        if 0 <= index < len(self._source_choices):
            self._source_filter = self._source_choices[index]
        else:
            self._source_filter = (None, None)
        self._filter.changed(Gtk.FilterChange.DIFFERENT)
        self._refresh_table()
        self._update_count_label()
        self._maybe_refresh_diskmap()

    # ---------------- Loading ----------------

    def refresh(self):
        if self._busy:
            return
        self._set_busy(True)
        self._stack.set_visible_child_name("loading")

        def worker():
            from .games import available_game_backends
            # Oyunlar önce gelir: kaynak dropdown'ında Pacman'ın
            # onlarca repo alt kırılımının arkasında kaybolmasınlar,
            # "Tüm kaynaklar"ın hemen altında görünsünler.
            backends = available_game_backends() + available_backends()
            packages = []
            for backend in backends:
                try:
                    packages.extend(backend.list_packages())
                except Exception:
                    pass  # a broken backend must not take the app down
            try:
                icon_map, launcher_map, category_map, launcher_paths = build_maps()
            except Exception:
                icon_map, launcher_map, category_map, launcher_paths = {}, {}, {}, {}
            # pacman/apt/dnf/zypper "Konum"u hiç doldurmuyor (dosyalar
            # /usr/bin, /usr/lib, /etc gibi onlarca yere yayılıyor, TEK
            # bir kök klasör yok) - ama .desktop girdisi olan gerçek bir
            # uygulamaysa, ana programın kendi yolu hâlâ anlamlı bir
            # "konum". Sadece BOŞ olanlar için, gereksiz iş yapmadan.
            for pkg in packages:
                if pkg.install_path:
                    continue
                desktop_id = launcher_map.get(pkg.id.lower()) or launcher_map.get(
                    pkg.name.lower()
                )
                if desktop_id:
                    pkg.install_path = resolve_exec_path(desktop_id)
            GLib.idle_add(
                self._on_loaded, backends, packages,
                icon_map, launcher_map, category_map, launcher_paths,
            )

        threading.Thread(target=worker, daemon=True).start()

    def _on_loaded(
        self, backends, packages, icon_map, launcher_map, category_map,
        launcher_paths,
    ):
        self._backends = backends
        self._icon_map = icon_map
        self._launcher_map = launcher_map
        self._category_map = category_map
        self._launcher_paths = launcher_paths
        self._items = [PackageItem(pkg) for pkg in packages]
        # Filtreden bağımsız, sabit bir referans: bir uygulamanın toplam
        # disk kullanımındaki payı, hangi kaynak filtresine bakıyor
        # olursanız olun aynı kalmalı — filtrelenmiş listeye göre
        # hesaplanırsa aynı uygulama filtre değişince farklı yüzde
        # gösterir, bu kafa karıştırıcıdır.
        self._total_size = sum(item.pkg.size for item in self._items) or 1

        self._store.remove_all()
        # splice is far faster than thousands of append() calls
        self._store.splice(0, 0, self._items)

        self._rebuild_source_dropdown(reset=True)
        self._refresh_table()

        if self._diskmap_toggle.get_active():
            self._refresh_diskmap()
            self._stack.set_visible_child_name("diskmap")
        else:
            self._stack.set_visible_child_name("list")
        self._set_busy(False)
        self._update_count_label()
        self._fetch_snap_licenses()
        return GLib.SOURCE_REMOVE

    def _fetch_snap_licenses(self):
        """Snap paketlerinin lisansını arka planda, tek tek doldurur.

        list_packages() bunu bilerek atlıyor — snap info paket başına
        ~300-500ms sürüyor (mağazaya gidiyor), tüm listeyi senkron
        yüklerken çağırmak açılışı saniyelerce geciktirirdi (doğrulandı).
        Liste zaten görünür haldeyken burada arka planda dolduruluyor;
        her paketin lisansı geldikçe tablo yeniden çizilir, kullanıcı
        hiç beklemez. Bu sırada yeni bir refresh() çağrılırsa (self._items
        değişirse) bu thread'in elindeki eski Package nesneleri artık
        gösterilmiyor olur — zararsız, sadece boşa giden bir iş."""
        targets = [
            item.pkg for item in self._items
            if item.pkg.source == "snap" and not item.pkg.license
        ]
        if not targets:
            return

        def worker():
            for pkg in targets:
                license_value = self._snap_license(pkg.id)
                if license_value:
                    pkg.license = license_value
                    GLib.idle_add(self._table.queue_draw)

        threading.Thread(target=worker, daemon=True).start()

    # ---------------- Helpers ----------------

    def _set_busy(self, busy):
        self._busy = busy
        self._busy_spinner.set_spinning(busy)
        self._refresh_button.set_sensitive(not busy)

    def _update_count_label(self):
        shown = self._filter_model.get_n_items()
        empty = shown == 0 and len(self._items) > 0
        self._scrolled.set_visible(not empty)
        self._list_empty_status.set_visible(empty)
        text = _("{shown} of {total} packages").format(
            shown=shown, total=len(self._items)
        )
        selected = self._table.get_selected_items()
        if selected:
            total_size = sum(item.pkg.size for item in selected)
            text += "  •  " + _("{count} selected").format(count=len(selected))
            if total_size:
                text += f" ({format_size(total_size)})"
        if self._table.is_selection_mode():
            text = _("Selection mode (Esc to finish)") + "  •  " + text
        self._count_label.set_label(text)

        # Liste görünümünde de tek seçili uygulama için ad/boyut/oran —
        # disk haritasındaki aynı etiket alanı, o görünüm açıkken onun
        # kendi gezinme geri çağrısı tarafından yönetiliyor
        if self._stack.get_visible_child_name() != "diskmap":
            self._diskmap_hover_label.set_label(self._single_selection_info(selected))

    def _single_selection_info(self, selected) -> str:
        if len(selected) != 1:
            return ""
        pkg = selected[0].pkg
        percent = pkg.size / self._total_size * 100
        return _("{name} — {size} ({percent}%)").format(
            name=pkg.name, size=format_size(pkg.size) or "—",
            percent=format_percent(percent),
        )
