"""Dark theme: palette constants and the application stylesheet."""

BG = "#0d1016"
SURFACE = "#151a23"
SURFACE_2 = "#1c2230"
BORDER = "#262e3d"
TEXT = "#e6e9ef"
TEXT_DIM = "#8b93a5"
ACCENT = "#4cc2ff"
GOOD = "#3ecf8e"
WARN = "#f5b84a"
BAD = "#ff6b6b"
NEUTRAL = "#6c7a93"

# Evidence level → colour
EVIDENCE_COLORS = {"untested": NEUTRAL, "insufficient": WARN, "eligible": GOOD}

STYLESHEET = f"""
* {{ font-family: "Segoe UI", "Inter", "Helvetica Neue", Arial; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QWidget#Page, QStackedWidget {{ background: {BG}; }}
QWidget#Sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
QLabel#AppTitle {{ font-size: 13pt; font-weight: 700; color: {TEXT}; padding: 18px 16px 2px 16px; }}
QLabel#AppSubtitle {{ color: {TEXT_DIM}; font-size: 8.5pt; padding: 0 16px 14px 16px; }}
QPushButton#NavButton {{
    text-align: left; padding: 10px 16px; margin: 1px 8px; border: none; border-radius: 6px;
    background: transparent; color: {TEXT_DIM}; font-size: 10.5pt;
}}
QPushButton#NavButton:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
QPushButton#NavButton:checked {{ background: {SURFACE_2}; color: {ACCENT}; font-weight: 600; }}
QLabel#PageTitle {{ font-size: 18pt; font-weight: 700; }}
QLabel#PageSubtitle {{ color: {TEXT_DIM}; }}
QLabel#SectionTitle {{ font-size: 11pt; font-weight: 600; color: {TEXT}; }}
QLabel#Dim {{ color: {TEXT_DIM}; }}
QFrame#Card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QLabel#CardLabel {{ color: {TEXT_DIM}; font-size: 8.5pt; text-transform: uppercase; letter-spacing: 1px; }}
QLabel#CardValue {{ font-size: 17pt; font-weight: 700; }}
QLabel#CardDetail {{ color: {TEXT_DIM}; font-size: 9pt; }}
QLabel#Badge {{ border-radius: 9px; padding: 2px 9px; font-size: 8.5pt; font-weight: 600; }}
QPushButton {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 6px; padding: 7px 14px;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {TEXT_DIM}; border-color: {BORDER}; }}
QPushButton#Primary {{ background: {ACCENT}; color: #04121c; border: none; font-weight: 600; }}
QPushButton#Primary:hover {{ background: #74d1ff; }}
QPushButton#Primary:disabled {{ background: {SURFACE_2}; color: {TEXT_DIM}; border: 1px solid {BORDER}; }}
QPushButton#Danger {{ border-color: {BAD}; color: {BAD}; }}
QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox, QPlainTextEdit {{
    background: {BG}; border: 1px solid {BORDER}; border-radius: 6px; padding: 5px 8px;
    selection-background-color: {ACCENT}; selection-color: #04121c;
}}
QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {SURFACE}; border: 1px solid {BORDER}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {BORDER}; border-radius: 4px; background: {BG}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QTableWidget {{
    background: {SURFACE}; alternate-background-color: {SURFACE_2}; border: 1px solid {BORDER};
    border-radius: 8px; gridline-color: {BORDER};
}}
QHeaderView::section {{ background: {SURFACE_2}; color: {TEXT_DIM}; border: none; padding: 6px; font-weight: 600; }}
QTableWidget::item:selected {{ background: #23405a; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 8px; top: -1px; background: {SURFACE}; }}
QTabBar::tab {{ background: transparent; color: {TEXT_DIM}; padding: 8px 16px; border: none; }}
QTabBar::tab:selected {{ color: {ACCENT}; border-bottom: 2px solid {ACCENT}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QWidget#SessionBar {{ background: {SURFACE}; border-bottom: 1px solid {BORDER}; }}
QStatusBar {{ background: {SURFACE}; color: {TEXT_DIM}; border-top: 1px solid {BORDER}; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; }}
QMessageBox, QDialog {{ background: {SURFACE}; }}
"""
