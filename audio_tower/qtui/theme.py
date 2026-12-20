"""The macOS dark look: palette, Pretendard, and one stylesheet for every Qt widget.

Apple's system colours carry fixed roles everywhere in the app (rings, connectors, switches,
tags): voice = green, Chrome and other apps = blue, virtual mic = orange, final listen =
purple, red = recording, clipping and errors. Warnings are Apple's yellow, kept apart from
the virtual mic's orange. Everything else is the grey ladder of a Mac window: window, sidebar,
card, control, separator, and three label tones.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Surfaces, darkest to lightest (macOS dark appearance)
BG = "#1c1c1e"       # window and content ground; the unified toolbar shares it
SIDEBAR = "#252527"  # the source list down the left
CARD = "#2c2c2e"     # cards and grouped lists (radius CARD_RADIUS, EDGE around them)
PANEL = CARD         # older name: raised panels (side column, dock, dialogs) read as cards
EDGE = "#3a3a3c"     # a card's 1px edge
RAISED = "#3a3a3c"   # controls at rest (push and popup buttons)
HOVER = "#444446"
PRESSED = "#4e4e50"
SELECTED = "#39393c"  # the sidebar's rounded grey selection
LINE = "#38383a"     # separators and hairlines
TRACK = "#48484a"    # off paths, switch and slider tracks (systemGray4)
IDLE_RING = "#6e6e73"  # a mark with no service: still readable on the ground (3:1)

# Labels
WHITE = "#ffffff"    # titles
TEXT = "#f5f5f7"     # label
QUIET = "#98989d"    # secondary label (5.9:1 on BG, 4.8:1 on CARD)
FAINT = "#636366"    # tertiary: disabled text and placeholders only

# Apple system colours (dark), fixed roles
VOICE = "#30d158"    # my voice: systemGreen
CHROME = "#0a84ff"   # Chrome and other apps: systemBlue
VIRTUAL = "#ff9f0a"  # virtual mic: systemOrange
LISTEN = "#bf5af2"   # final listen: systemPurple
RED = "#ff453a"      # recording, clipping, errors: systemRed
AMBER = "#ffd60a"    # needs attention (not an error): systemYellow, apart from the orange

# Dark ink on a coloured or paper fill: white on these hues falls under 4.5:1.
INK = "#111113"
# A disabled push, popup or preset button: white at a low alpha, so it dims relative to the
# surface it sits on and its box never vanishes into a card. On CARD the fill is one step
# under RAISED (#323234 against #3a3a3c) and the 1px edge stays visible (#3c3c3e); on the
# window ground the same alphas read as #232325 and #2c2c2e.
DISABLED_FILL = .03
DISABLED_EDGE = .075

# Apple's keyboard focus ring: the accent at half strength around the focused control.
FOCUS = "#0a84ff"
FOCUS_RING = "rgba(10, 132, 255, 0.55)"

ROLE_COLORS = {"voice": VOICE, "chrome": CHROME, "virtual": VIRTUAL, "listen": LISTEN,
               "record": RED}

# Radii: controls, grouped lists, cards
CONTROL_RADIUS, GROUP_RADIUS, CARD_RADIUS = 6, 10, 14
SIDEBAR_WIDTH = 220
TOOLBAR_HEIGHT = 52

FAMILY = "Pretendard"
FALLBACK = "Malgun Gothic"


def asset(*parts: str) -> Path:
    base = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
    return base.joinpath("assets", *parts)


def mix(a: str, b: str, amount: float) -> str:
    """Blend two #rrggbb colours: 0 = a, 1 = b."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(ca, cb, strict=True))


def rgba(color: str, alpha: float) -> str:
    """A #rrggbb colour at an alpha, as a stylesheet rgba()."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r}, {g}, {b}, {alpha:g})"


def load_fonts() -> str:
    """Register the bundled Pretendard weights; the family to use (Malgun Gothic if absent)."""
    from PySide6.QtGui import QFontDatabase

    loaded = False
    for weight in ("Regular", "Medium", "SemiBold", "Bold"):
        path = asset("fonts", f"Pretendard-{weight}.otf")
        if path.exists() and QFontDatabase.addApplicationFont(str(path)) >= 0:
            loaded = True
    return FAMILY if loaded else FALLBACK


def font(size: float, weight: str = "regular", tabular: bool = False):
    """A Pretendard QFont in pixels. Tabular figures keep changing numbers in place."""
    from PySide6.QtGui import QFont

    f = QFont(FAMILY)
    f.setFamilies([FAMILY, FALLBACK])
    f.setPixelSize(round(size))
    f.setWeight({"regular": QFont.Weight.Normal, "medium": QFont.Weight.Medium,
                 "semibold": QFont.Weight.DemiBold, "bold": QFont.Weight.Bold}[weight])
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if tabular:
        try:
            f.setFeature(QFont.Tag("tnum"), 1)
        except (AttributeError, TypeError):
            pass
    return f


def motion() -> bool:
    """The system lets apps animate (Windows: Settings > Accessibility > Visual effects >
    Animation effects, as Qt reads it). When it is off, a state change shows at once: lines
    do not draw in or drain, and the recording dot holds steady instead of blinking."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    return QApplication.isEffectEnabled(Qt.UIEffect.UI_General)


# A popup button's up-down chevron, drawn once as SVG (the sidebar glyphs' stroke weight).
CHEVRON = asset("icons", "chevron.svg")
# A disabled popup's chevron, in FAINT like its text (same geometry, colour written in the SVG).
CHEVRON_DISABLED = asset("icons", "chevron-disabled.svg")


def idle_knob(on: bool) -> str:
    """A switch that cannot be pressed: its knob is dimmed to IDLE_RING instead of white, so it
    never reads as enabled-off. The knob's colour is written in knob-idle-*.svg: keep it equal
    to IDLE_RING."""
    return asset("icons", f"knob-idle-{'on' if on else 'off'}.svg").as_posix()


def apply(app, scale: float = 1.0) -> None:
    """Fonts, the base font (13 px Pretendard) and the stylesheet for the whole app. The base
    font is set here, not in the stylesheet, so a widget's own setFont() still wins."""
    load_fonts()
    app.setFont(font(13 * scale))
    app.setStyleSheet(stylesheet(scale))


def stylesheet(scale: float = 1.0) -> str:
    def px(n):
        return f"{round(n * scale)}px"

    chevron = CHEVRON.as_posix()
    chevron_off = CHEVRON_DISABLED.as_posix()
    knob_on = asset("icons", "knob-on.svg").as_posix()
    knob_off = asset("icons", "knob-off.svg").as_posix()
    r = px(CONTROL_RADIUS)
    # A push or popup button is 28 px tall: a 1 px edge at rest, the 3 px focus ring in its
    # place under the keyboard, the padding giving back the 2 px so the label never moves.
    roles = "".join(
        f'QPushButton[on="true"][role="{role}"] {{ background: {rgba(color, .2)}; '
        f'border-color: {rgba(color, .55)}; color: {color}; }}\n'
        f'QPushButton[on="true"][role="{role}"]:hover {{ background: {rgba(color, .28)}; }}\n'
        f'QPushButton[picked="true"][role="{role}"] {{ border-color: {rgba(color, .75)}; color: {color}; }}\n'
        f'QSlider[role="{role}"]::sub-page:horizontal {{ background: {color}; }}\n'
        for role, color in (("voice", VOICE), ("chrome", CHROME), ("virtual", VIRTUAL),
                            ("listen", LISTEN), ("record", RED)))
    return f"""
* {{ color: {TEXT}; outline: 0; selection-background-color: {rgba(FOCUS, .45)}; selection-color: {WHITE}; }}
QMainWindow, QWidget#Root, QStackedWidget, QWidget#Page, QWidget#Main {{ background: {BG}; }}
QWidget#Panel, QFrame#Panel {{ background: {PANEL}; }}
QWidget#Dock {{ background: {SIDEBAR}; border-top: 1px solid {LINE}; }}
QWidget#Sidebar {{ background: {SIDEBAR}; border-right: 1px solid {LINE}; }}
QWidget#Toolbar {{ background: {BG}; border-bottom: 1px solid {LINE}; }}
QFrame#Card {{ background: {CARD}; border: 1px solid {EDGE}; border-radius: {px(CARD_RADIUS)}; }}
QFrame#Group {{ background: {CARD}; border: 1px solid {EDGE}; border-radius: {px(GROUP_RADIUS)}; }}
QFrame#Separator {{ background: {LINE}; border: 0; }}
QLabel {{ background: transparent; }}
QLabel[tone="quiet"] {{ color: {QUIET}; }}
QLabel[tone="faint"] {{ color: {FAINT}; }}
QLabel[tone="voice"] {{ color: {VOICE}; }}
QLabel[tone="chrome"] {{ color: {CHROME}; }}
QLabel[tone="virtual"] {{ color: {VIRTUAL}; }}
QLabel[tone="listen"] {{ color: {LISTEN}; }}
QLabel[tone="red"] {{ color: {RED}; }}
QLabel[tone="amber"] {{ color: {AMBER}; }}
QLabel[kind="title"] {{ font-size: {px(15)}; font-weight: 600; color: {WHITE}; }}
QLabel[kind="heading"] {{ font-size: {px(20)}; font-weight: 600; color: {WHITE}; }}
QLabel[kind="small"] {{ font-size: {px(12)}; }}
QLabel[kind="section"] {{ font-size: {px(11)}; font-weight: 600; color: {QUIET}; }}
QLabel[kind="number"] {{ font-size: {px(22)}; font-weight: 600; }}
QLabel[kind="title"][tone="quiet"], QLabel[kind="heading"][tone="quiet"] {{ color: {QUIET}; }}

QPushButton {{
  background: {RAISED}; color: {TEXT}; border: 1px solid {HOVER};
  border-radius: {r}; min-height: {px(26)}; max-height: {px(26)};
  padding: 0 {px(12)}; font-weight: 500;
}}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: {PRESSED}; }}
QPushButton[keyfocus="true"] {{
  border: 3px solid {FOCUS_RING}; padding: 0 {px(10)}; min-height: {px(22)}; max-height: {px(22)};
}}
QPushButton:disabled {{ color: {FAINT}; background: {rgba(WHITE, DISABLED_FILL)}; border-color: {rgba(WHITE, DISABLED_EDGE)}; }}
{roles}
QPushButton[on="true"][role="paper"] {{ background: {TEXT}; border-color: {TEXT}; color: {INK}; font-weight: 600; }}
QPushButton[on="true"][role="paper"]:hover {{ background: {WHITE}; }}
QPushButton[on="true"]:disabled {{ color: {FAINT}; background: {rgba(WHITE, DISABLED_FILL)}; border-color: {rgba(WHITE, DISABLED_EDGE)}; }}
QPushButton[quiet="true"] {{ color: {QUIET}; }}
QPushButton[quiet="true"]:hover {{ color: {TEXT}; }}
QPushButton[danger="true"] {{ color: {RED}; }}
QPushButton[danger="true"][on="true"] {{ background: {rgba(RED, .18)}; border-color: {rgba(RED, .55)}; color: {RED}; }}
QPushButton[danger="true"][on="true"]:hover {{ background: {rgba(RED, .26)}; }}
QPushButton[flat="true"] {{ background: transparent; border-color: transparent; color: {QUIET}; padding: 0 {px(8)}; }}
QPushButton[flat="true"]:hover {{ color: {TEXT}; background: {rgba(WHITE, .08)}; }}
QPushButton[flat="true"][keyfocus="true"] {{ border: 3px solid {FOCUS_RING}; padding: 0 {px(6)}; }}
/* A segmented control (kit.Segmented): the segments joined on one sunken track; the chosen
   one raised in grey, never a role colour. */
QWidget#Segmented {{ background: {rgba(INK, .45)}; border: 1px solid {EDGE}; border-radius: {px(7)}; }}
QPushButton[segment="true"] {{
  background: transparent; border: 0; border-radius: {px(5)}; color: {TEXT};
  min-height: {px(24)}; max-height: {px(24)}; padding: 0 {px(10)}; font-weight: 500;
}}
QPushButton[segment="true"]:hover {{ background: {rgba(WHITE, .06)}; }}
QPushButton[segment="true"][on="true"] {{ background: {IDLE_RING}; color: {WHITE}; font-weight: 600; }}
QPushButton[segment="true"]:disabled {{ background: transparent; color: {FAINT}; }}
/* Disabled (a take recording), the chosen segment stays raised at reduced strength. */
QPushButton[segment="true"][on="true"]:disabled {{ background: {mix(IDLE_RING, CARD, .3)}; color: {mix(TEXT, CARD, .3)}; }}
QPushButton[segment="true"][keyfocus="true"] {{
  border: 2px solid {FOCUS_RING}; padding: 0 {px(8)}; min-height: {px(20)}; max-height: {px(20)};
}}
/* Drawn in code (shell.SideItem, shell.HelpButton): the stylesheet only keeps their size. */
QPushButton#SideItem {{ background: transparent; border: 0; padding: 0; min-height: 30px; max-height: 30px; }}
QPushButton#SideItem[compact="true"] {{ min-height: 56px; max-height: 56px; }}
QPushButton#Help {{ background: transparent; border: 0; padding: 0; min-height: 28px; max-height: 28px; }}

QComboBox {{
  background: {RAISED}; border: 1px solid {HOVER}; border-radius: {r};
  min-height: {px(26)}; max-height: {px(26)}; padding: 0 {px(28)} 0 {px(10)};
}}
QComboBox:hover {{ background: {HOVER}; }}
QComboBox[keyfocus="true"] {{ border: 3px solid {FOCUS_RING}; padding: 0 {px(26)} 0 {px(8)}; }}
QComboBox:disabled {{ color: {FAINT}; background: {rgba(WHITE, DISABLED_FILL)}; border-color: {rgba(WHITE, DISABLED_EDGE)}; }}
QComboBox::drop-down {{ border: 0; width: {px(24)}; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: {px(12)}; height: {px(12)}; }}
QComboBox::down-arrow:disabled {{ image: url("{chevron_off}"); }}
QComboBox QAbstractItemView {{
  background: {CARD}; border: 1px solid {HOVER}; border-radius: {px(8)}; padding: {px(5)};
  selection-background-color: {rgba(WHITE, .12)}; selection-color: {WHITE}; outline: 0;
}}
QComboBox QAbstractItemView::item {{ min-height: {px(26)}; padding: 0 {px(10)}; border-radius: {px(5)}; }}

/* A slider is a thin track with a white round knob; the part before the knob fills in the
   slider's role colour, or quietly when it names no role. */
QSlider {{ border: 0; background: transparent; min-height: {px(22)}; }}
QSlider::groove:horizontal {{ height: {px(4)}; background: {TRACK}; border-radius: {px(2)}; }}
QSlider::sub-page:horizontal {{ background: {QUIET}; border-radius: {px(2)}; }}
QSlider::groove:horizontal:disabled {{ background: {mix(TRACK, BG, .45)}; }}
QSlider::sub-page:horizontal:disabled {{ background: {TRACK}; }}
QSlider::handle:horizontal {{
  background: {TEXT}; border: 1px solid {rgba(INK, .35)};
  width: {px(18)}; height: {px(18)}; margin: -{px(8)} 0; border-radius: {px(10)};
}}
QSlider::handle:horizontal:hover {{ background: {WHITE}; }}
QSlider::handle:horizontal:disabled {{ background: {IDLE_RING}; }}
QSlider[keyfocus="true"]::handle:horizontal {{ border: 3px solid {FOCUS_RING}; }}

/* A switch: Apple's green track with a white knob; off, a grey track. */
QCheckBox {{ spacing: {px(10)}; color: {TEXT}; }}
QCheckBox:disabled {{ color: {FAINT}; }}
QCheckBox::indicator {{
  width: {px(38)}; height: {px(22)}; border-radius: {px(11)}; background: {TRACK};
  border: 0; image: url("{knob_off}");
}}
QCheckBox::indicator:checked {{ background: {VOICE}; image: url("{knob_on}"); }}
QCheckBox::indicator:disabled {{ background: {mix(TRACK, BG, .5)}; image: url("{idle_knob(False)}"); }}
QCheckBox::indicator:checked:disabled {{ background: {mix(VOICE, BG, .6)}; image: url("{idle_knob(True)}"); }}
QCheckBox[keyfocus="true"]::indicator {{
  border: 3px solid {FOCUS_RING}; width: {px(32)}; height: {px(16)}; border-radius: {px(11)};
}}
/* kit.Switch paints its own track and knob (so the knob can slide) and its focus ring around
   the track: here the indicator only keeps its size. */
QCheckBox#Switch {{ padding: 3px; }}
QCheckBox#Switch::indicator, QCheckBox#Switch::indicator:checked,
QCheckBox#Switch::indicator:disabled, QCheckBox#Switch::indicator:checked:disabled {{
  background: transparent; image: none;
}}
QCheckBox#Switch[keyfocus="true"]::indicator {{ border: 0; width: {px(38)}; height: {px(22)}; }}

QScrollArea {{ background: transparent; border: 0; }}
QScrollBar:vertical {{ background: transparent; width: {px(10)}; margin: {px(2)} {px(1)}; }}
QScrollBar::handle:vertical {{ background: {rgba(WHITE, .22)}; border-radius: {px(3)}; min-height: {px(28)}; margin: 0 {px(2)}; }}
QScrollBar::handle:vertical:hover {{ background: {rgba(WHITE, .38)}; margin: 0 {px(1)}; border-radius: {px(4)}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ height: 0; }}

QToolTip {{
  background: {RAISED}; color: {TEXT}; border: 1px solid {PRESSED};
  padding: {px(4)} {px(8)}; border-radius: {px(6)}; font-size: {px(12)};
}}
QDialog, QMessageBox {{ background: {CARD}; }}
QMessageBox QLabel {{ min-width: {px(320)}; }}
QMenu {{ background: {CARD}; border: 1px solid {HOVER}; border-radius: {px(8)}; padding: {px(5)}; }}
QMenu::item {{ padding: {px(5)} {px(14)}; border-radius: {px(5)}; }}
QMenu::item:selected {{ background: {rgba(WHITE, .12)}; color: {WHITE}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: {px(5)} {px(8)}; }}
/* The 장면 menu's two-line rows (shell.SceneRow) keep a check column; its one-line rows
   start their words on the same edge. */
QMenu#SceneMenu::item {{ padding: {px(5)} {px(14)} {px(5)} {px(27)}; }}
/* A line that is not a choice (비어 있음, why the scenes are off): secondary, as a Mac menu greys it. */
QMenu#SceneMenu::item:disabled {{ color: {QUIET}; }}
QLineEdit {{
  background: {rgba(WHITE, .06)}; border: 1px solid {HOVER}; border-radius: {r};
  padding: {px(4)} {px(8)};
}}
QLineEdit:focus {{ border: 3px solid {FOCUS_RING}; padding: {px(2)} {px(6)}; }}
"""


def polish(widget, **props) -> None:
    """Set dynamic properties (on, role, tone, kind) and re-apply the stylesheet."""
    for key, value in props.items():
        widget.setProperty(key, "true" if value is True else "false" if value is False else value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
