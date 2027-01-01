"""Google Fonts loader and WhatsApp-inspired White & Green-Teal Qt stylesheet."""

from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from pulse_tracker.config import PALETTE, get_assets_dir

UI_FONT_FAMILY = "Plus Jakarta Sans"
MONO_FONT_FAMILY = "JetBrains Mono"


def load_google_fonts(app: QApplication) -> tuple[str, str]:
    """Load bundled Google Fonts (Plus Jakarta Sans & JetBrains Mono) into Qt."""
    fonts_dir = get_assets_dir() / "fonts"
    loaded_ui = UI_FONT_FAMILY
    loaded_mono = MONO_FONT_FAMILY

    if fonts_dir.exists():
        for ttf in sorted(fonts_dir.glob("*.ttf")):
            fid = QFontDatabase.addApplicationFont(str(ttf))
            if fid != -1:
                families = QFontDatabase.applicationFontFamilies(fid)
                for fam in families:
                    if "Jakarta" in fam:
                        loaded_ui = fam
                    elif "JetBrains" in fam:
                        loaded_mono = fam

    base_font = QFont(loaded_ui, 10)
    base_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(base_font)
    return loaded_ui, loaded_mono


def mono_font(size: int = 11, bold: bool = False) -> QFont:
    """Return tabular monospace font for timers and metrics."""
    f = QFont(MONO_FONT_FAMILY, size)
    if bold:
        f.setWeight(QFont.Weight.DemiBold)
    return f


def build_stylesheet(ui_family: str = UI_FONT_FAMILY, mono_family: str = MONO_FONT_FAMILY) -> str:
    """Return the complete White & WhatsApp Green-Teal QSS theme."""
    p = PALETTE
    return f"""
    QWidget {{
        font-family: "{ui_family}", "Segoe UI", "Helvetica Neue", Arial, sans-serif;
        color: {p['text_primary']};
        font-size: 13px;
        outline: none;
    }}

    QLabel {{
        background-color: transparent;
    }}

    QMainWindow, QDialog {{
        background-color: {p['bg_canvas']};
    }}

    QScrollArea {{
        border: none;
        background-color: transparent;
    }}

    /* Cards & Containers */
    QFrame#Card {{
        background-color: {p['bg_surface']};
        border: 1px solid {p['border']};
        border-radius: 14px;
    }}

    QFrame#HeroBanner {{
        background-color: {p['bg_surface']};
        border: 1px solid {p['border']};
        border-left: 5px solid {p['teal_primary']};
        border-radius: 14px;
    }}

    QFrame#Sidebar {{
        background-color: {p['bg_sidebar']};
        border-right: 1px solid {p['border']};
    }}

    QFrame#TopBar {{
        background-color: {p['bg_surface']};
        border-bottom: 1px solid {p['border']};
    }}

    QFrame#AuthCard {{
        background-color: {p['bg_surface']};
        border: 1px solid {p['border']};
        border-radius: 18px;
    }}

    QFrame#AuthBrandPanel {{
        background: qlineargradient(
            x1: 0, y1: 0, x2: 1, y2: 1,
            stop: 0 {p['teal_dark']},
            stop: 0.6 {p['teal_primary']},
            stop: 1 #16B877
        );
        border-top-left-radius: 17px;
        border-bottom-left-radius: 17px;
    }}

    /* Typography helpers */
    QLabel#PageTitle {{
        font-size: 20px;
        font-weight: 700;
        color: {p['text_primary']};
    }}

    QLabel#SectionTitle {{
        font-size: 15px;
        font-weight: 700;
        color: {p['text_primary']};
    }}

    QLabel#MutedLabel {{
        color: {p['text_secondary']};
        font-size: 12px;
    }}

    QLabel#MonoTimer {{
        font-family: "{mono_family}", "Consolas", monospace;
        font-size: 24px;
        font-weight: 700;
        color: {p['teal_dark']};
    }}

    QLabel#KpiValue {{
        font-family: "{mono_family}", "Consolas", monospace;
        font-size: 22px;
        font-weight: 700;
        color: {p['text_primary']};
    }}

    QLabel#MintPill {{
        background-color: {p['mint_soft']};
        color: {p['teal_dark']};
        border-radius: 10px;
        padding: 4px 10px;
        font-weight: 600;
        font-size: 12px;
    }}

    /* Primary & Secondary Buttons */
    QPushButton {{
        background-color: {p['bg_surface']};
        border: 1px solid {p['border_strong']};
        border-radius: 9px;
        padding: 8px 15px;
        font-weight: 600;
        color: {p['text_primary']};
        outline: none;
    }}
    QPushButton:focus, QPushButton#NavBtn:focus, QPushButton#SegmentBtn:focus,
    QTabBar::tab:focus, QCheckBox:focus, QTableWidget:focus, QAbstractItemView:focus {{
        outline: none;
    }}
    QPushButton:hover {{
        background-color: {p['bg_subtle']};
        border-color: {p['teal_primary']};
    }}
    QPushButton:pressed {{
        background-color: {p['mint_soft']};
    }}
    QPushButton:disabled {{
        color: {p['text_muted']};
        background-color: {p['bg_subtle']};
        border-color: {p['border']};
    }}

    QPushButton#PrimaryBtn {{
        background-color: {p['teal_primary']};
        border: 1px solid {p['teal_primary']};
        color: #FFFFFF;
        font-weight: 700;
        padding: 9px 18px;
    }}
    QPushButton#PrimaryBtn:hover {{
        background-color: {p['teal_hover']};
        border-color: {p['teal_hover']};
    }}
    QPushButton#PrimaryBtn:pressed {{
        background-color: {p['teal_pressed']};
    }}

    QPushButton#BreakBtn {{
        background-color: {p['status_break_bg']};
        border: 1px solid #F59E0B;
        color: #92400E;
        font-weight: 700;
        padding: 9px 16px;
    }}
    QPushButton#BreakBtn:hover {{
        background-color: #FDE68A;
    }}

    QPushButton#DangerBtn {{
        background-color: {p['status_danger_bg']};
        border: 1px solid #FCA5A5;
        color: {p['status_danger']};
        font-weight: 700;
        padding: 9px 16px;
    }}
    QPushButton#DangerBtn:hover {{
        background-color: #FECACA;
    }}

    /* Sidebar Navigation Buttons */
    QPushButton#NavBtn {{
        background-color: transparent;
        border: none;
        border-radius: 10px;
        text-align: left;
        padding: 10px 14px;
        font-size: 13.5px;
        font-weight: 600;
        color: {p['text_secondary']};
    }}
    QPushButton#NavBtn:hover {{
        background-color: {p['bg_subtle']};
        color: {p['text_primary']};
    }}
    QPushButton#NavBtn[active="true"] {{
        background-color: {p['mint_soft']};
        color: {p['teal_dark']};
        font-weight: 700;
    }}

    /* Segmented Timeframe Pills */
    QPushButton#SegmentBtn {{
        background-color: {p['bg_subtle']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        padding: 6px 14px;
        font-weight: 600;
        color: {p['text_secondary']};
    }}
    QPushButton#SegmentBtn:hover {{
        color: {p['teal_dark']};
        border-color: {p['teal_primary']};
    }}
    QPushButton#SegmentBtn[active="true"] {{
        background-color: {p['teal_dark']};
        border-color: {p['teal_dark']};
        color: #FFFFFF;
    }}

    /* Inputs */
    QLineEdit, QComboBox, QSpinBox {{
        background-color: {p['bg_surface']};
        border: 1.5px solid {p['border_strong']};
        border-radius: 9px;
        padding: 8px 12px;
        color: {p['text_primary']};
        selection-background-color: {p['teal_primary']};
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
        border-color: {p['teal_primary']};
    }}

    /* Tables */
    QTableWidget {{
        background-color: {p['bg_surface']};
        border: 1px solid {p['border']};
        border-radius: 10px;
        gridline-color: {p['chart_grid']};
        selection-background-color: {p['mint_soft']};
        selection-color: {p['text_primary']};
        alternate-background-color: {p['bg_subtle']};
    }}
    QHeaderView::section {{
        background-color: {p['teal_dark']};
        color: #FFFFFF;
        font-weight: 700;
        font-size: 12px;
        padding: 8px 10px;
        border: none;
        border-right: 1px solid rgba(255, 255, 255, 0.15);
    }}
    QTableWidget::item {{
        padding: 6px 10px;
    }}

    /* Tabs */
    QTabWidget::pane {{
        border: 1px solid {p['border']};
        border-radius: 10px;
        background-color: {p['bg_surface']};
        top: -1px;
    }}
    QTabBar::tab {{
        background-color: {p['bg_subtle']};
        border: 1px solid {p['border']};
        border-bottom: none;
        border-top-left-radius: 8px;
        border-top-right-radius: 8px;
        padding: 8px 16px;
        margin-right: 4px;
        font-weight: 600;
        color: {p['text_secondary']};
    }}
    QTabBar::tab:selected {{
        background-color: {p['bg_surface']};
        color: {p['teal_dark']};
        border-bottom: 2px solid {p['teal_primary']};
    }}

    /* Progress bars */
    QProgressBar {{
        background-color: {p['bg_canvas']};
        border: none;
        border-radius: 4px;
        height: 7px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background-color: {p['teal_primary']};
        border-radius: 4px;
    }}

    /* Scrollbars */
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: #CBD5E1;
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: #94A3B8;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
