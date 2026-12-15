"""Tema visual: neutros, bordes suaves, acentos al estilo macOS. Claro, Oscuro y Tahoe Blue."""
import os
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

_UI_CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "pdfstudio" / "ui"


def _chevrons(color):
    """Flechas SVG uniformes para desplegables y campos numéricos (QSS url())."""
    _UI_CACHE.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, d in (("down", "M3 5.5 L7 9.5 L11 5.5"), ("up", "M3 8.5 L7 4.5 L11 8.5")):
        f = _UI_CACHE / f"chev-{name}-{color.lstrip('#')}.svg"
        if not f.exists():
            f.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 14 14"><path d="{d}" fill="none" '
                         f'stroke="{color}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>')
        out[name] = f.as_posix()
    return out

LIGHT = dict(bg="#f5f5f7", window="#ececee", surface="#ffffff", surface2="#f2f2f4", text="#1d1d1f",
             muted="#6e6e73", line="#dcdce0", hover="#e3e3e8", press="#d6d6dc", accent="#007aff",
             accent_text="#ffffff", canvas="#e4e4e8", selection="#cfe3ff", shadow="#00000026", danger="#ff3b30",
             scroll="rgba(0, 0, 0, 0.24)", scroll_hover="rgba(0, 0, 0, 0.45)")
DARK = dict(bg="#1e1e20", window="#2a2a2d", surface="#2c2c2e", surface2="#333336", text="#f2f2f7",
            muted="#a1a1a6", line="#3d3d41", hover="#3a3a3d", press="#47474b", accent="#0a84ff",
            accent_text="#ffffff", canvas="#161618", selection="#264f78", shadow="#00000080", danger="#ff453a",
            scroll="rgba(255, 255, 255, 0.24)", scroll_hover="rgba(255, 255, 255, 0.48)")

# Tahoe Blue: azul profundo con «vidrio líquido» simulado (degradados y transparencias estáticas, sin desenfoque)
TAHOE = dict(bg="#101C30", window="#203753", surface="#1B304B", surface2="#22395A", text="#DBE8F9",
             muted="#9DB4D3", line="#2F4B70", hover="#294669", press="#33557F", accent="#80B6FA",
             accent_text="#0B1626", canvas="#0B1524", selection="#2E5385", shadow="#00000099", danger="#FF7A7A",
             scroll="rgba(219, 232, 249, 0.24)", scroll_hover="rgba(219, 232, 249, 0.48)", glass=True)
THEMES = {"light": LIGHT, "dark": DARK, "tahoe": TAHOE}
THEME_LABELS = (("light", "Claro"), ("dark", "Oscuro"), ("tahoe", "Tahoe Blue"))

_current = {"name": "light"}


def colors():
    return THEMES[_current["name"]]


def current():
    return _current["name"]


def is_dark():
    return _current["name"] != "light"


def ui_font():
    fams = set(QFontDatabase.families())
    for fam in ("Inter", "SF Pro Text", "Open Sans", "Noto Sans", "Cantarell"):
        if fam in fams:
            f = QFont(fam)
            f.setPointSizeF(10)
            return f
    return QApplication.font()


def stylesheet(c):
    ch = _chevrons(c["muted"])
    return f"""
* {{ outline: 0; }}
QMainWindow, QDialog {{ background: {c['bg']}; color: {c['text']}; }}
QWidget {{ color: {c['text']}; }}
QWidget#TopBar {{ background: {c['window']}; border-bottom: 1px solid {c['line']}; }}
QWidget#Ribbon {{ background: {c['bg']}; border-bottom: 1px solid {c['line']}; }}
QWidget#BottomBar {{ background: {c['window']}; border-top: 1px solid {c['line']}; }}
QFrame#ReaderBar {{ background: {c['surface']}; border-top: 1px solid {c['line']}; }}
QWidget#Sidebar, QWidget#SideRail, QScrollArea#Inspector, QWidget#InspectorBody {{ background: {c['bg']}; }}
QWidget#SideRail {{ border-right: 1px solid {c['line']}; }}
QWidget#Home {{ background: {c['bg']}; }}
QFrame#HomeSide {{ background: {c['window']}; border-right: 1px solid {c['line']}; }}
QFrame#Card {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 14px; }}
QLabel#Muted {{ color: {c['muted']}; }}
QLabel#Title {{ font-size: 20px; font-weight: 600; }}
QLabel#Section {{ font-size: 13px; font-weight: 600; color: {c['muted']}; }}
QLabel#H2 {{ font-size: 15px; font-weight: 600; }}
QLabel#Brand {{ font-size: 15px; font-weight: 700; }}
QLabel#CardTitle {{ font-size: 13px; font-weight: 600; }}
QFrame#QuickCard {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 14px; }}
QFrame#QuickCard:hover {{ border: 1px solid {c['accent']}; }}
QFrame#QuickCard QLabel {{ background: transparent; border: 0; }}
QListWidget#Nav {{ background: transparent; border: 0; padding: 0; }}
QListWidget#Nav::item {{ padding: 7px 8px; border-radius: 8px; margin: 1px 0; }}
QListWidget#Nav::item:selected {{ background: {c['hover']}; color: {c['text']}; font-weight: 600; }}
QTreeWidget#RecentTable {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 12px;
    padding: 4px 6px; }}
QTreeWidget#RecentTable::item {{ padding: 4px 2px; border-radius: 0; border-bottom: 1px solid {c['line']}; }}
QTreeWidget#RecentTable::item:selected {{ background: {c['selection']}; }}
QListWidget#RecentGrid {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 12px; }}

QToolButton {{ border: 0; border-radius: 8px; padding: 4px 6px; background: transparent; color: {c['text']}; }}
QToolButton:hover {{ background: {c['hover']}; }}
QToolButton:pressed, QToolButton:checked {{ background: {c['press']}; }}
QToolButton#RibbonButton {{ padding: 4px 8px; font-size: 12px; border-radius: 7px; }}
QToolButton#RibbonButton:checked {{ background: {c['selection']}; color: {c['text']}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

QPushButton {{ border: 1px solid {c['line']}; border-radius: 8px; padding: 6px 14px; background: {c['surface']}; }}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:pressed {{ background: {c['press']}; }}
QPushButton:default, QPushButton#Primary {{ background: {c['accent']}; color: {c['accent_text']}; border: 0; }}
QPushButton#Primary:hover {{ background: {QColor(c['accent']).lighter(112).name()}; }}
QPushButton#Tile {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 14px;
    text-align: left; padding: 12px 14px; font-size: 13px; }}
QPushButton#Tile:hover {{ border-color: {c['accent']}; }}
QPushButton#Flat {{ border: 0; background: transparent; color: {c['accent']}; padding: 4px 8px; }}

QTabBar#Segments {{ background: transparent; }}
QTabBar#Segments::tab {{ background: transparent; color: {c['muted']}; padding: 5px 14px; margin: 3px 2px;
    border-radius: 13px; border: 0; }}
QTabBar#Segments::tab:selected {{ background: {c['surface']}; color: {c['text']}; font-weight: 600;
    border: 1px solid {c['line']}; }}
QTabBar#Segments::tab:hover:!selected {{ background: {c['hover']}; }}
QTabBar#Categories {{ background: transparent; }}
QTabBar#Categories::tab {{ background: transparent; color: {c['muted']}; padding: 6px 12px 5px 12px; margin: 0 4px;
    border: 0; border-bottom: 2px solid transparent; font-size: 13px; }}
QTabBar#Categories::tab:selected {{ color: {c['text']}; font-weight: 600; border-bottom: 2px solid {c['accent']}; }}
QTabBar#Categories::tab:hover:!selected {{ color: {c['text']}; }}
QWidget#NavPill {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 9px; }}
QWidget#NavPill QLineEdit {{ border: 0; background: transparent; }}
QTabBar#DocTabs::tab {{ background: transparent; color: {c['muted']}; padding: 6px 10px; margin: 4px 2px 0 2px;
    border-top-left-radius: 9px; border-top-right-radius: 9px; max-width: 220px; }}
QTabBar#DocTabs::tab:selected {{ background: {c['bg']}; color: {c['text']}; }}
QTabBar#DocTabs::tab:hover:!selected {{ background: {c['hover']}; }}
QTabWidget::pane {{ border: 0; }}
QTabBar::tab {{ padding: 6px 12px; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit#Field {{ background: {c['surface']};
    border: 1px solid {c['line']}; border-radius: 7px; padding: 4px 6px; selection-background-color: {c['accent']}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border: 1px solid {c['accent']}; }}
QComboBox::drop-down {{ border: 0; width: 20px; }}
QComboBox::down-arrow {{ image: url({ch['down']}); width: 12px; height: 12px; }}
QAbstractSpinBox {{ padding-right: 18px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 18px; border: 0;
    background: transparent; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
QAbstractSpinBox::up-arrow {{ image: url({ch['up']}); width: 10px; height: 10px; }}
QAbstractSpinBox::down-arrow {{ image: url({ch['down']}); width: 10px; height: 10px; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {c['hover']}; border-radius: 4px; }}
QComboBox QAbstractItemView {{ background: {c['surface']}; border: 1px solid {c['line']};
    selection-background-color: {c['selection']}; selection-color: {c['text']}; }}

QListView, QTreeView, QListWidget, QTreeWidget {{ background: {c['surface']}; border: 0; border-radius: 10px;
    padding: 4px; alternate-background-color: {c['surface2']}; }}
QListView::item, QTreeView::item {{ border-radius: 6px; padding: 3px; color: {c['text']}; }}
QListView::item:selected, QTreeView::item:selected {{ background: {c['selection']}; color: {c['text']}; }}
QListView::item:hover:!selected, QTreeView::item:hover:!selected {{ background: {c['hover']}; }}
QListView#Thumbs, QListView#Grid {{ background: {c['bg']}; }}
QHeaderView::section {{ background: {c['surface']}; color: {c['muted']}; border: 0; padding: 6px; }}

QMenu {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 10px; padding: 5px; }}
QMenu::item {{ padding: 6px 22px 6px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['accent']}; color: {c['accent_text']}; }}
QMenu::separator {{ height: 1px; background: {c['line']}; margin: 4px 8px; }}
QToolTip {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['line']}; border-radius: 6px;
    padding: 4px 6px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {c['scroll']}; border-radius: 3px; min-height: 30px; min-width: 30px; }}
QScrollBar::handle:hover, QScrollBar::handle:pressed {{ background: {c['scroll_hover']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; background: {c['line']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {c['surface']}; border: 1px solid {c['line']}; width: 14px;
    margin: -6px 0; border-radius: 7px; }}
QProgressBar {{ border: 0; background: {c['line']}; border-radius: 4px; height: 8px; text-align: center; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 4px; }}
QSplitter::handle {{ background: {c['line']}; }}
QStatusBar {{ background: {c['window']}; color: {c['muted']}; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 15px; height: 15px; }}
QFrame#Popup {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 10px; }}
""" + (_glass(c) if c.get("glass") else "")


def _glass(c):
    """Capa «Liquid Glass» simulada: degradados discretos, brillo superior y bordes translúcidos.
    Solo reglas estáticas (sin desenfoque ni animaciones); los colores del PDF no se tocan."""
    hi, edge = "rgba(255, 255, 255, 0.07)", "rgba(128, 182, 250, 0.22)"
    bar = f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #26425F, stop:1 {c['window']})"
    pane = f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1F3655, stop:1 {c['surface']})"
    return f"""
QWidget#TopBar {{ background: {bar}; border-bottom: 1px solid {edge}; }}
QWidget#BottomBar {{ background: {bar}; border-top: 1px solid {edge}; }}
QWidget#Ribbon {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #172A44, stop:1 {c['bg']});
    border-bottom: 1px solid {edge}; }}
QFrame#ReaderBar {{ background: {pane}; border-top: 1px solid {edge}; }}
QFrame#HomeSide {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {c['window']}, stop:1 #1A2F4A);
    border-right: 1px solid {edge}; }}
QFrame#Card, QFrame#QuickCard, QFrame#Popup, QWidget#NavPill {{ background: {pane}; border: 1px solid {edge};
    border-top-color: {hi}; }}
QFrame#QuickCard:hover {{ border: 1px solid {c['accent']}; }}
QPushButton {{ background: {pane}; border: 1px solid {edge}; }}
QPushButton:hover {{ background: {c['hover']}; border-color: rgba(128, 182, 250, 0.45); }}
QPushButton:pressed {{ background: {c['press']}; }}
QPushButton:default, QPushButton#Primary {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #9CC6FB,
    stop:1 {c['accent']}); color: {c['accent_text']}; border: 1px solid #A9CEFC; }}
QToolButton:hover {{ background: rgba(128, 182, 250, 0.14); }}
QToolButton:pressed, QToolButton:checked {{ background: rgba(128, 182, 250, 0.24); }}
QToolButton#RibbonButton:checked {{ background: {c['selection']}; border: 1px solid {edge}; }}
QMenu {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #22395A, stop:1 {c['surface']});
    border: 1px solid {edge}; }}
QDialog {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #142440, stop:1 {c['bg']}); }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit#Field {{ background: #142640;
    border: 1px solid {edge}; }}
QTabBar#Segments::tab:selected, QTabBar#DocTabs::tab:selected {{ background: {pane}; }}
QToolTip {{ background: {c['surface']}; border: 1px solid {edge}; }}
"""


def apply(app: QApplication, mode):
    """Aplica un tema por nombre («light», «dark», «tahoe»); un bool se acepta por compatibilidad."""
    _current["name"] = mode if mode in THEMES else ("dark" if mode is True else "light")
    c = colors()
    app.setStyle("Fusion")
    pal = QPalette()
    for role, key in [(QPalette.Window, "bg"), (QPalette.WindowText, "text"), (QPalette.Base, "surface"),
                      (QPalette.AlternateBase, "surface2"), (QPalette.Text, "text"), (QPalette.Button, "surface"),
                      (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"),
                      (QPalette.HighlightedText, "accent_text"), (QPalette.ToolTipBase, "surface"),
                      (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "muted"), (QPalette.Mid, "line"),
                      (QPalette.Light, "surface"), (QPalette.Dark, "line")]:
        pal.setColor(role, QColor(c[key]))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(c["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(c["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(c["muted"]))
    app.setPalette(pal)
    app.setFont(ui_font())
    app.setStyleSheet(stylesheet(c))


def system_is_dark() -> bool:
    """Esquema de color del escritorio (KDE/Plasma lo expone a Qt ≥ 6.5); si no se conoce,
    se deduce de la luminosidad de la paleta del sistema."""
    app = QApplication.instance()
    try:
        from PySide6.QtCore import Qt
        cs = app.styleHints().colorScheme()
        if cs == Qt.ColorScheme.Dark:
            return True
        if cs == Qt.ColorScheme.Light:
            return False
    except Exception:
        pass
    try:
        return app.style().standardPalette().window().color().lightness() < 128
    except Exception:
        return False
