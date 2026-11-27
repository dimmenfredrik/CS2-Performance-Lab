"""Theme (v1.07): palette, fonts and the application stylesheet. Tokens match interface/ds.py.

Charcoal canvas, warm off-white text, and four status colours with one meaning each:
  GOOD  Mint Leaf  #03CEA4  on target / ready / within range
  WARN  Saffron    #EAC435  early / gap / slight drift
  BAD   Tomato     #FB4D3D  late / overlap / outside range
  ACCENT Dusk Blue #345995  primary action / active / neutral info

The old constant names are kept so every page keeps working.
"""
from __future__ import annotations

from pathlib import Path

# ── palette ───────────────────────────────────────────────────────────────────
BG = "#111312"          # canvas
SURFACE = "#181B1A"     # cards
SURFACE_2 = "#252A28"   # raised: hover, active, selected (one tone step up)
TILE = "#1F2321"        # tiles inside cards, inputs
BORDER = "#242826"
HAIRLINE = "#202422"    # dividers inside cards
TEXT = "#F7F8E8"        # warm off-white: primary text and hero numbers
TEXT_2 = "#C4CAC6"      # values and body text
TEXT_DIM = "#7E8782"    # micro labels
FAINT = "#5C6460"       # captions, axis ticks

GOOD = "#03CEA4"
WARN = "#EAC435"
BAD = "#FB4D3D"
ACCENT = "#345995"
ACCENT_HOVER = "#4269A8"
NEUTRAL = "#6C7570"

# Status key → (colour, text colour on that colour). Used by folder-tab headers and chips.
STATUS = {"good": GOOD, "warn": WARN, "bad": BAD, "info": ACCENT, "neutral": NEUTRAL}
ON_STATUS = {"good": BG, "warn": BG, "bad": BG, "info": TEXT, "neutral": TEXT}

# Evidence level → colour
EVIDENCE_COLORS = {"untested": NEUTRAL, "insufficient": WARN, "eligible": GOOD}

# ── fonts ─────────────────────────────────────────────────────────────────────
# Satoshi is used when installed on Windows (or dropped into assets/fonts); Inter ships with the app.
SANS_FAMILIES = ["Satoshi", "Inter", "Segoe UI", "Helvetica Neue", "Arial"]
MONO_FAMILIES = ["JetBrains Mono", "Cascadia Mono", "Consolas"]
SANS = ", ".join(f'"{f}"' for f in SANS_FAMILIES)
MONO = ", ".join(f'"{f}"' for f in MONO_FAMILIES)
FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"

_fonts_loaded = False


def load_fonts() -> None:
    """Register the bundled fonts (and any Satoshi files placed next to them). Safe to call repeatedly."""
    global _fonts_loaded
    if _fonts_loaded:
        return
    from PySide6.QtGui import QFontDatabase
    if FONT_DIR.is_dir():
        for p in sorted(FONT_DIR.iterdir()):
            if p.suffix.lower() in (".ttf", ".otf"):
                QFontDatabase.addApplicationFont(str(p))
    _fonts_loaded = True


def font(size: float, weight: int = 400, mono: bool = False, spacing: float = 0.0):
    """A QFont from the theme's family list (first installed family wins)."""
    from PySide6.QtGui import QFont
    load_fonts()
    f = QFont()
    f.setFamilies(MONO_FAMILIES if mono else SANS_FAMILIES)
    f.setPointSizeF(size)
    f.setWeight(QFont.Weight(weight))
    if spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return f


def rgba(color: str, alpha: float) -> str:
    c = color.lstrip("#")
    return f"rgba({int(c[0:2], 16)}, {int(c[2:4], 16)}, {int(c[4:6], 16)}, {alpha})"


def _chevron_path() -> str:
    """Small chevron for combo boxes, written once next to the fonts (QSS needs a file URL)."""
    p = FONT_DIR.parent / "chevron.svg"
    try:
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M1.5 3.5 L5 7 '
                         'L8.5 3.5" fill="none" stroke="#8C9490" stroke-width="1.6" stroke-linecap="round" '
                         'stroke-linejoin="round"/></svg>', encoding="utf-8")
    except OSError:
        return ""
    return p.as_posix()


_CHEVRON = _chevron_path()
_ARROW_RULE = f"image: url({_CHEVRON}); width: 10px; height: 10px;" if _CHEVRON else ""

STYLESHEET = f"""
* {{ color: {TEXT}; }}
/* Fonts: the application font is set in main.py (theme.font). No font-size on '*', so sizes set in code
   (theme.font / styled labels) are not overridden; object-name rules below set the sizes they need. */
QWidget {{ font-family: {SANS}; }}
QMainWindow, QWidget#Page, QStackedWidget, QWidget#Root, QWidget#Main {{ background: {BG}; }}

/* sidebar */
QWidget#Sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
QLabel#AppTitle {{ font-size: 10.5pt; font-weight: 700; color: {TEXT}; }}
QLabel#AppSubtitle {{ color: {TEXT_DIM}; font-family: {MONO}; font-size: 7.8pt; }}
QLabel#NavSection {{ color: {FAINT}; font-size: 7pt; font-weight: 700; letter-spacing: 1.2px; padding: 0 0 2px 6px; }}
QPushButton#NavButton {{
    text-align: left; padding: 7px 12px; margin: 0; border: none; border-left: 2px solid transparent;
    border-radius: 6px; background: transparent; color: {TEXT_DIM}; font-size: 9.6pt; font-weight: 500;
}}
QPushButton#NavButton:hover {{ background: {TILE}; color: {TEXT}; }}
QPushButton#NavButton:checked {{ background: {SURFACE_2}; color: {TEXT}; font-weight: 600; border-left: 2px solid {GOOD}; }}
QLabel#Version {{ color: {FAINT}; font-family: {MONO}; font-size: 7.6pt; }}

/* top bar */
QWidget#SessionBar {{ background: {BG}; border-bottom: 1px solid {BORDER}; }}
QLabel#Crumb {{ color: {TEXT_DIM}; font-size: 9pt; font-weight: 500; }}
QLabel#CrumbSep {{ color: {FAINT}; font-size: 9pt; }}
QLabel#CrumbHere {{ color: {TEXT}; font-size: 9pt; font-weight: 600; }}
QFrame#Pill {{ background: {TILE}; border: 1px solid {BORDER}; border-radius: 13px; }}
QFrame#HwChip {{ background: transparent; border: 1px solid {BORDER}; border-radius: 8px; }}
QLabel#HwKey {{ color: {TEXT_DIM}; font-size: 7.4pt; font-weight: 700; letter-spacing: 0.6px; }}
QLabel#HwVal {{ color: {TEXT_2}; font-family: {MONO}; font-size: 8.2pt; font-weight: 500; }}
QToolButton#Override {{
    background: {SURFACE}; color: {TEXT_2}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 5px 12px; font-size: 8.8pt; font-weight: 600;
}}
QToolButton#Override:hover {{ border-color: #3A413E; color: {TEXT}; }}
QToolButton#Override::menu-indicator {{ image: none; width: 0; }}
QMenu {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 6px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: {SURFACE_2}; }}
QFrame#OverridePanel {{ background: {SURFACE}; }}

/* page text */
QLabel#PageTitle {{ font-size: 14px; font-weight: 600; color: {TEXT}; }}
QLabel#PageSubtitle {{ color: {TEXT_DIM}; font-size: 9.4pt; }}
QLabel#SectionTitle {{ font-size: 7.6pt; font-weight: 700; color: {TEXT_DIM}; letter-spacing: 1.1px; }}
QLabel#Dim {{ color: {TEXT_DIM}; }}
QLabel#Caption {{ color: {FAINT}; font-size: 8.2pt; }}
QLabel#Headline {{ color: {TEXT}; font-size: 15pt; font-weight: 700; }}
QLabel#Mono {{ color: {TEXT_2}; font-family: {MONO}; font-size: 9pt; }}

/* cards and tiles */
QFrame#Card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px; }}
QFrame#Tile {{ background: {TILE}; border: 1px solid #262B29; border-radius: 6px; }}
QFrame#Divider {{ background: {HAIRLINE}; border: none; }}
QLabel#CardLabel {{ color: {TEXT_DIM}; font-size: 7.4pt; font-weight: 700; letter-spacing: 1.1px; }}
QLabel#CardValue {{ font-family: {MONO}; font-size: 17pt; font-weight: 700; color: {TEXT}; }}
QLabel#HeroValue {{ font-family: {MONO}; font-size: 30pt; font-weight: 800; color: {TEXT}; }}
QLabel#CardDetail {{ color: {FAINT}; font-family: {MONO}; font-size: 8pt; }}
QLabel#Badge {{ border-radius: 5px; padding: 2px 8px; font-size: 7.8pt; font-weight: 600; }}
QLabel#Insight {{ color: {TEXT_2}; font-size: 10pt; padding: 10px 14px; background: {TILE};
                  border: 1px solid {HAIRLINE}; border-radius: 8px; }}

/* buttons */
QPushButton {{
    background: {TILE}; border: 1px solid {BORDER}; border-radius: 8px; padding: 7px 14px; color: {TEXT_2};
    font-weight: 500;
}}
QPushButton:hover {{ border-color: #3A413E; color: {TEXT}; }}
QPushButton:pressed {{ background: {BG}; padding-top: 8px; padding-bottom: 6px; }}
QPushButton:disabled {{ color: {FAINT}; border-color: {HAIRLINE}; }}
QPushButton#Primary {{ background: {ACCENT}; color: {TEXT}; border: 1px solid {ACCENT}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: #3D66A8; border-color: #5A84C6; }}
QPushButton#Primary:pressed {{ background: #2C4C80; border-color: #3D66A8; }}
QPushButton#Primary:disabled {{ background: {TILE}; color: {FAINT}; border: 1px solid {HAIRLINE}; }}
QPushButton#Danger {{ border-color: {rgba(BAD, 0.6)}; color: {BAD}; }}
QPushButton#Danger:hover {{ background: {rgba(BAD, 0.12)}; }}
QPushButton#IconButton {{ padding: 0; font-size: 11pt; }}

/* inputs */
QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox, QPlainTextEdit {{
    background: {TILE}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px 10px; color: {TEXT};
    selection-background-color: {ACCENT}; selection-color: {TEXT};
}}
QLineEdit:hover, QDoubleSpinBox:hover, QSpinBox:hover, QComboBox:hover {{ border-color: #3A413E; }}
QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {ACCENT}; }}
QComboBox {{ padding-right: 30px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 28px; border: none; }}
QComboBox::down-arrow {{ {_ARROW_RULE} }}
QComboBox QAbstractItemView {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px; outline: none;
    selection-background-color: {SURFACE_2}; selection-color: {TEXT};
}}
QComboBox QAbstractItemView::item {{ min-height: 26px; padding: 0 8px; }}
QComboBox#SessionPicker {{ background: {SURFACE}; font-weight: 500; min-height: 18px; combobox-popup: 0;
                           border-radius: 16px; padding: 6px 14px; }}
QComboBox#SessionPicker::drop-down {{ width: 26px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 16px; border: none; background: transparent;
}}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {BORDER}; border-radius: 4px; background: {TILE}; }}
QCheckBox::indicator:hover {{ border-color: #3A413E; }}
QCheckBox::indicator:checked {{ background: {GOOD}; border-color: {GOOD}; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {BORDER}; border-radius: 7px; background: {TILE}; }}
QRadioButton::indicator:checked {{ background: {GOOD}; border-color: {GOOD}; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; margin: -5px 0; border-radius: 7px; background: {TEXT}; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}

/* tables */
QTableWidget {{
    background: transparent; alternate-background-color: transparent; border: none; color: {TEXT_2};
    gridline-color: transparent; selection-background-color: {SURFACE_2}; selection-color: {TEXT};
}}
QTableWidget::item {{ border-bottom: 1px solid {HAIRLINE}; padding: 0 8px; }}
QTableWidget::item:selected {{ background: {SURFACE_2}; color: {TEXT}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background: transparent; color: {FAINT}; border: none; border-bottom: 1px solid {BORDER};
    padding: 6px 8px; font-size: 7.2pt; font-weight: 700; letter-spacing: 1px; text-transform: uppercase;
}}
QTableCornerButton::section {{ background: transparent; border: none; }}

/* tabs */
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 10px; top: -1px; background: {SURFACE}; }}
QTabBar::tab {{ background: transparent; color: {TEXT_DIM}; padding: 8px 16px; border: none; font-weight: 500; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {GOOD}; font-weight: 600; }}

/* scrolling */
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #3A413E; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* right-hand tool rail (v1.06) */
QWidget#Rail {{ background: {BG}; }}
QLabel#RailBrand {{ color: {TEXT}; font-size: 10pt; font-weight: 700; letter-spacing: 2.4px; }}
QFrame#NavGrid {{ background: {TILE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QPushButton#NavTab {{
    background: transparent; border: none; border-radius: 0; border-bottom: 2px solid transparent;
    color: {TEXT_DIM}; font-size: 9.4pt; font-weight: 500; padding: 0 10px; text-align: center;
}}
QPushButton#NavTab:hover {{ background: {SURFACE}; color: {TEXT}; }}
QPushButton#NavTab:checked {{ background: {SURFACE_2}; color: {TEXT}; font-weight: 600; border-bottom: 2px solid {GOOD}; }}
QFrame#Tools {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QLabel#RailTitle {{ color: {TEXT_DIM}; font-size: 7.6pt; font-weight: 700; letter-spacing: 1.6px; }}
QLabel#ToolTitle {{ color: {TEXT}; font-size: 10.4pt; font-weight: 600; }}
QLabel#ToolDesc {{ color: {TEXT_DIM}; font-size: 8.8pt; }}
QLabel#ToolNote {{ color: {FAINT}; font-family: {MONO}; font-size: 8pt; }}
QPushButton#ToolButton {{
    background: {TILE}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 8px; min-height: 36px;
    font-size: 9.4pt; font-weight: 600;
}}
QPushButton#ToolButton:hover {{ border-color: {ACCENT}; }}
QPushButton#ToolButton:disabled {{ color: {FAINT}; }}

/* primary action bar (v1.06) */
QFrame#PrimaryBar {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2C4D83, stop:0.5 {ACCENT}, stop:1 #2C4D83);
    border: 1px solid #4269A8; border-radius: 10px;
}}
QFrame#PrimaryBar[recording="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1B2C27, stop:0.5 #20352F, stop:1 #1B2C27);
    border: 1px solid {rgba(GOOD, 0.55)};
}}
QPushButton#PrimaryAction {{
    background: transparent; border: none; color: {TEXT}; font-size: 17pt; font-weight: 800;
    letter-spacing: 2px; padding: 0 6px;
}}
QPushButton#PrimaryAction:disabled {{ color: rgba(247,248,232,0.45); }}
QLabel#PrimaryState {{ color: rgba(247,248,232,0.80); font-size: 8.6pt; font-weight: 700; letter-spacing: 1.6px; }}
QLabel#PrimaryDetail {{ color: rgba(247,248,232,0.62); font-size: 8.6pt; }}
QFrame#BarSep {{ background: rgba(247,248,232,0.18); border: none; }}
QToolButton#BarButton {{ background: transparent; border: none; border-radius: 0; }}
QToolButton#BarButton:hover {{ background: rgba(247,248,232,0.08); }}
QToolButton#BarButton::menu-indicator {{ image: none; width: 0; }}
QLabel#BarCaption {{ color: rgba(247,248,232,0.75); font-size: 6.8pt; font-weight: 700; letter-spacing: 1.2px; }}

/* sections, hero numbers, spec cards (v1.06) */
QLabel#Section {{ color: {TEXT_DIM}; font-size: 10pt; font-weight: 500; }}
QLabel#BannerHeadline {{ color: {TEXT}; font-size: 18pt; font-weight: 700; }}
QLabel#BannerText {{ color: {TEXT_DIM}; font-size: 9.6pt; }}
QLabel#HeroTitle {{ font-size: 8pt; font-weight: 700; letter-spacing: 1.4px; }}
QLabel#HeroNumber {{ color: {TEXT}; font-size: 34pt; font-weight: 800; }}
QLabel#SubKey {{ color: {FAINT}; font-size: 7pt; font-weight: 700; letter-spacing: 1px; }}
QLabel#SubValue {{ font-family: {MONO}; font-size: 9.6pt; font-weight: 600; }}
QFrame#Spec {{ background: {TILE}; border: 1px solid {HAIRLINE}; border-radius: 8px; }}
QLabel#SpecValue {{ color: {TEXT}; font-size: 14.5pt; font-weight: 700; }}
QLabel#SpecValueBig {{ color: {TEXT}; font-size: 21pt; font-weight: 700; }}
QLabel#SpecSub {{ color: {TEXT_DIM}; font-family: {MONO}; font-size: 8.8pt; }}
QLabel#SpecBrand {{ color: {TEXT_2}; font-size: 19pt; font-weight: 800; }}

/* misc */
QStatusBar {{ background: {SURFACE}; color: {TEXT_DIM}; border-top: 1px solid {BORDER}; }}
QLabel#Help {{ color: {FAINT}; border: 1px solid {BORDER}; border-radius: 8px; font-size: 7.6pt; font-weight: 700; }}
QLabel#Help:hover {{ color: {TEXT}; border-color: {TEXT_DIM}; }}
QToolButton#Disclosure {{ background: transparent; border: none; color: {TEXT_DIM}; padding: 4px 0; font-weight: 600; }}
QToolButton#Disclosure:hover {{ color: {TEXT}; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px 8px; }}
QMessageBox, QDialog {{ background: {SURFACE}; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 10px; margin-top: 14px; padding: 14px 12px 12px 12px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {TEXT_DIM}; font-weight: 600; }}

/* ── v1.07 design system (interface/ds.py) ─────────────────────────────────── */
QWidget#Page, QWidget#Root, QWidget#Main {{ background: {BG}; }}
QFrame#DsCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1C1F1E, stop:0.3 {SURFACE}, stop:1 {SURFACE});
    border: 1px solid {BORDER}; border-radius: 14px;
}}
QFrame#DsTile {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #222725, stop:0.3 {TILE}, stop:1 {TILE});
    border: 1px solid #262B29; border-radius: 6px;
}}

QFrame#Chip {{ background: transparent; border: 1px solid {BORDER}; border-radius: 16px; }}   /* capsule */
QPushButton#Quiet {{
    background: transparent; border: 1px solid {BORDER}; border-radius: 8px; padding: 0 12px 0 10px;
    color: {TEXT_2}; font-size: 13px; font-weight: 500; text-align: left;
}}
QPushButton#Quiet:hover {{ border-color: #3A413E; color: {TEXT}; }}
QPushButton#Quiet:pressed {{ background: {TILE}; border-color: #3A413E; padding-top: 2px; }}
QPushButton#Quiet[capsule="true"] {{ border-radius: 16px; padding: 0 16px 0 12px; }}
QPushButton#Quiet:checked {{ background: {TILE}; border-color: #3A413E; color: {TEXT}; }}
QPushButton#Quiet:disabled {{ color: {FAINT}; }}
QPushButton#Link {{ background: transparent; border: none; color: #8FB0E6; font-size: 14px; font-weight: 600;
                    padding: 0; text-align: left; }}
QPushButton#Link:hover {{ color: {TEXT}; }}
QPushButton#Link:pressed {{ padding-top: 1px; }}

/* top bar */
QFrame#TopBar {{ background: {BG}; border: none; border-bottom: 1px solid {BORDER}; }}
QPushButton#TopTab {{
    background: transparent; border: none; border-radius: 0; border-bottom: 2px solid transparent;
    color: {TEXT_DIM}; font-size: 14px; font-weight: 500; padding: 2px 12px 0 12px; text-align: center;
}}
QPushButton#TopTab:hover {{ color: {TEXT}; }}
QPushButton#TopTab:checked {{ color: {TEXT}; font-weight: 600; border-bottom: 2px solid {TEXT}; }}
QPushButton#TopTab[domain="movement"]:checked {{ border-bottom-color: #8FB0E6; }}
QPushButton#TopTab[domain="aim"]:checked {{ border-bottom-color: #E8833A; }}
QFrame#LivePill {{ border: 1px solid {BORDER}; border-radius: 14px; }}
QFrame#LivePill[live="true"] {{ border-color: {rgba(GOOD, 0.45)}; background: {rgba(GOOD, 0.06)}; }}
QPushButton#Monitor {{
    background: {ACCENT}; border: 1px solid #4A75BA; border-radius: 8px; color: {TEXT};
    font-size: 13px; font-weight: 600; padding: 0 14px 0 12px;
}}
QPushButton#Monitor:hover {{ background: #3D66A8; border-color: #5A84C6; }}
QPushButton#Monitor:pressed {{ background: #2C4C80; border-color: #3D66A8; padding-top: 2px; }}
QPushButton#Monitor:disabled {{ background: {TILE}; border-color: {BORDER}; color: {FAINT}; }}
QPushButton#Monitor[recording="true"] {{ background: {rgba(GOOD, 0.10)}; border-color: {rgba(GOOD, 0.45)}; }}
QPushButton#Monitor[recording="true"]:pressed {{ background: {rgba(GOOD, 0.04)}; }}
QPushButton#IconSquare {{ background: transparent; border: 1px solid {BORDER}; border-radius: 8px; padding: 0; }}
QPushButton#IconSquare:hover {{ border-color: #3A413E; }}
QPushButton#IconSquare:pressed, QPushButton#IconSquare:checked {{ background: {TILE}; }}
QFrame#Footer {{ background: {BG}; border: none; border-top: 1px solid {BORDER}; }}

/* anchored menus: radius 12 = item 6 + padding 6 */
QFrame#Menu {{ background: #1B1F1D; border: 1px solid #2C3230; border-radius: 12px; }}
QComboBox#SessionPicker QAbstractItemView {{
    background: #1B1F1D; border: 1px solid #2C3230; border-radius: 0; padding: 6px;
}}
QComboBox#SessionPicker QAbstractItemView::item {{ min-height: 30px; padding: 0 10px; border-radius: 6px; }}
QComboBox#SessionPicker QAbstractItemView::item:selected {{ background: {SURFACE_2}; }}

/* v1.07.2 grouped sections */
QFrame#Group {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1A1D1C, stop:0.25 {SURFACE}, stop:1 {SURFACE});
    border: 1px solid {BORDER}; border-radius: 14px;
}}
/* the last row's pressed fill follows the card: 13 = 14 − 1 px border */
QPushButton#LinkRow {{
    background: transparent; border: none; border-radius: 0; border-bottom-left-radius: 13px;
    border-bottom-right-radius: 13px; color: #8FB0E6; font-size: 14px; font-weight: 500;
    text-align: left; padding: 0 16px;
}}
QPushButton#LinkRow:hover {{ color: {TEXT}; }}
QPushButton#LinkRow:pressed {{ background: {TILE}; padding-top: 1px; }}
QPushButton#Small {{
    background: transparent; border: 1px solid {BORDER}; border-radius: 6px; color: {TEXT_2};
    font-size: 12px; font-weight: 500; padding: 0 10px; min-height: 24px; max-height: 24px;
}}
QPushButton#Small:hover {{ border-color: #3A413E; color: {TEXT}; }}
QPushButton#Small:pressed {{ background: {TILE}; padding-top: 1px; }}

/* v1.07.5 disclosures: a capsule-ended row that opens its section downward */
QPushButton#DisclosureHead {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1D2120, stop:0.45 {SURFACE}, stop:1 {SURFACE});
    border: 1px solid #262B29; border-radius: 18px; padding: 0; text-align: left;
}}
/* v1.07.6 soft grouped card (Movement Lab): 18 px corners, 10 px tiles 8 px inside them */
QFrame#SoftCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1D2120, stop:0.22 {SURFACE}, stop:1 #171A19);
    border: 1px solid #262B29; border-radius: 18px;
}}
QFrame#SoftTile {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #232826, stop:0.35 {TILE}, stop:1 {TILE});
    border: 1px solid #2A302D; border-radius: 10px;
}}
QPushButton#DisclosureHead:hover {{ border-color: #343B38; }}
QPushButton#DisclosureHead:checked {{ border-color: #343B38; }}
QPushButton#DisclosureHead:pressed {{ background: {TILE}; }}

/* ── v1.07.11 soft grouped style everywhere (approved per tab, now the app default) ───────────────────────
   cards 18 px with a faint top highlight · tiles 10 px (8 px inside a card) · controls 10 px · quiet buttons
   and chips as capsules · menus 12 px. Later rules win over the older ones above. */
QFrame#Card, QFrame#DsCard, QFrame#Group {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1D2120, stop:0.22 {SURFACE}, stop:1 #171A19);
    border: 1px solid #262B29; border-radius: 18px;
}}
QFrame#Tile, QFrame#DsTile {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #232826, stop:0.35 {TILE}, stop:1 {TILE});
    border: 1px solid #2A302D; border-radius: 10px;
}}
QPushButton#LinkRow {{ border-bottom-left-radius: 17px; border-bottom-right-radius: 17px; }}
QPushButton {{ border-radius: 10px; }}
QPushButton#Quiet {{ border-radius: 16px; padding: 0 16px 0 12px; }}
QPushButton#Small {{ border-radius: 12px; }}
QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox, QPlainTextEdit {{ border-radius: 10px; }}
QComboBox QAbstractItemView {{ border-radius: 10px; }}
QMenu {{ background: #1B1F1D; border: 1px solid #2C3230; border-radius: 12px; padding: 6px; }}
QMenu::item {{ border-radius: 6px; padding: 7px 14px; }}
QToolTip {{ background: #1B1F1D; color: {TEXT_2}; border: 1px solid #2C3230; border-radius: 8px; padding: 6px 10px; }}
QDialog, QMessageBox {{ background: {BG}; }}
QLabel#Insight {{ border-radius: 10px; }}
QFrame#Spec {{ border-radius: 10px; }}
QTabWidget::pane {{ border-radius: 14px; }}
"""
