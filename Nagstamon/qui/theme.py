# encoding: utf-8

# Nagstamon - Nagios status monitor for your desktop
# Copyright (C) 2008-2026 Henri Wahl <henri@nagstamon.de> et al.
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA

"""
Dark high-performance 'NOC' theme, following ISA-101 ideas:

- neutral dark surfaces, color is reserved for abnormal states
- critical states (DOWN, UNREACHABLE, CRITICAL, DISASTER) get a tinted row, a thick red
  band, a red status pill and medium weight - everything else stays muted
- every severity has its own icon shape, so color is never the only cue (WCAG 1.4.1)
- new critical events blink until they are seen (ISA-18.2 unacknowledged alarm)

All text/background pairs reach at least WCAG AA (4.5:1), bands at least 3:1.
Colors customized in Settings win over the theme defaults.

Set ui_theme = classic in nagstamon.conf to get the upstream look back.
"""

import sys

from Nagstamon.config import conf, RESOURCES

# surfaces and text
WINDOW = '#16171A'
SURFACE = '#1D1F23'
ROW = ('#17181C', '#1B1C21')
BORDER = '#2A2C31'
# outline of form controls, group boxes, tabs and panels - medium gray, >= 3:1 against WINDOW
# (WCAG 1.4.11 non-text contrast); Fusion would derive a near black outline from WINDOW
CONTROL_BORDER = '#6B7078'
CONTROL_BORDER_HOVER = '#8A9099'
FOCUS = '#8AB4F8'
HIGHLIGHT = '#3D5A80'
TEXT = '#E6E6E6'
TEXT_MUTED = '#9AA0A6'

# critical rows
CRITICAL_ROW = ('#3A1517', '#341316')
CRITICAL_ROW_BLINK = '#5C1416'
CRITICAL_BAND = '#FF4D4F'
CRITICAL_PILL = '#D32F2F'
CRITICAL_PILL_TEXT = '#FFFFFF'
CRITICAL_ICON = '#FF6B6D'
# a host which is down must not look like one more critical service
DOWN_BLACK = '#000000'
DOWN_WHITE = '#FFFFFF'

# accent per state for the muted rows and the status bar
ACCENT = {'DISASTER': CRITICAL_BAND,
          'DOWN': CRITICAL_BAND,
          'UNREACHABLE': CRITICAL_BAND,
          'CRITICAL': CRITICAL_BAND,
          'HIGH': '#FF9A6B',
          'AVERAGE': '#FFB26B',
          'WARNING': '#FFD75E',
          'UNKNOWN': '#FFB26B',
          'INFORMATION': '#8AB4F8',
          'OK': '#6CCB8B',
          'UP': '#6CCB8B'}

CRITICAL_STATES = frozenset(('DISASTER', 'DOWN', 'UNREACHABLE', 'CRITICAL'))

# icon shape per state, drawn by the table delegate
SHAPES = {'DOWN': 'square_x',
          'UNREACHABLE': 'square_x',
          'DISASTER': 'diamond',
          'CRITICAL': 'diamond',
          'HIGH': 'triangle',
          'AVERAGE': 'triangle',
          'WARNING': 'triangle',
          'UNKNOWN': 'ring',
          'INFORMATION': 'circle'}

# horizontal space the delegate reserves in the first column for band and icon
BAND_WIDTH = 6
ICON_SIZE = 10
FIRST_COLUMN_INDENT = BAND_WIDTH + 4 + ICON_SIZE + 6

BLINK_INTERVAL_MS = 500


def stylesheet():
    """
    one application wide stylesheet for the NOC theme, so every dialog - settings, server,
    action, acknowledge, downtime... - gets the same outlines without per widget styling.
    Only borders are set; backgrounds stay the palette ones and the paddings mimic Fusion.
    """
    # Qt stylesheets want forward slashes in url()
    icon = {name: f'{RESOURCES}/noc_{name}.svg'.replace('\\', '/') for name in ('arrow_down', 'arrow_up', 'check')}
    return f'''
QToolTip {{ margin: 3px; color: {TEXT}; background-color: {SURFACE}; border: 1px solid {CONTROL_BORDER}; }}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateTimeEdit,
QListWidget {{
    border: 1px solid {CONTROL_BORDER}; border-radius: 2px; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateTimeEdit {{ padding: 2px 4px; }}
QLineEdit:hover, QPlainTextEdit:hover, QTextEdit:hover, QComboBox:hover, QSpinBox:hover,
QDoubleSpinBox:hover, QDateTimeEdit:hover {{ border-color: {CONTROL_BORDER_HOVER}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QDateTimeEdit:focus, QListWidget:focus {{ border-color: {FOCUS}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{ color: {TEXT_MUTED}; }}

QComboBox::drop-down {{ border: none; border-left: 1px solid {CONTROL_BORDER}; width: 18px; }}
QComboBox::down-arrow {{ image: url({icon['arrow_down']}); width: 10px; height: 6px; }}
QComboBox QAbstractItemView {{ border: 1px solid {CONTROL_BORDER}; selection-background-color: {HIGHLIGHT}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    border-left: 1px solid {CONTROL_BORDER}; width: 16px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({icon['arrow_up']}); width: 8px; height: 5px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({icon['arrow_down']}); width: 8px; height: 5px; }}

QPushButton {{ background-color: {SURFACE}; border: 1px solid {CONTROL_BORDER}; border-radius: 3px;
              padding: 4px 12px; }}
QPushButton:hover {{ border-color: {CONTROL_BORDER_HOVER}; }}
QPushButton:focus, QPushButton:default {{ border-color: {FOCUS}; }}
QPushButton:pressed, QPushButton:checked {{ background-color: {HIGHLIGHT}; }}
QPushButton:disabled {{ color: {TEXT_MUTED}; }}

QCheckBox::indicator, QRadioButton::indicator, QGroupBox::indicator, QListWidget::indicator, QTableWidget::indicator {{
    width: 13px; height: 13px; border: 1px solid {CONTROL_BORDER}; background-color: {WINDOW}; }}
QCheckBox::indicator, QGroupBox::indicator, QListWidget::indicator, QTableWidget::indicator {{ border-radius: 2px; }}
QRadioButton::indicator {{ border-radius: 7px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {CONTROL_BORDER_HOVER}; }}
QCheckBox::indicator:checked, QGroupBox::indicator:checked, QListWidget::indicator:checked, QTableWidget::indicator:checked {{ background-color: {FOCUS}; border-color: {FOCUS};
    image: url({icon['check']}); }}
QRadioButton::indicator:checked {{ background-color: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5,
    stop:0 {FOCUS}, stop:0.45 {FOCUS}, stop:0.55 {WINDOW}, stop:1 {WINDOW}); border-color: {FOCUS}; }}
QCheckBox::indicator:indeterminate {{ background-color: {CONTROL_BORDER}; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border-color: {BORDER}; }}

QGroupBox {{ border: 1px solid {CONTROL_BORDER}; border-radius: 3px; margin-top: 1.1em; padding-top: 4px; }}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 8px; padding: 0 3px; }}

QTabWidget::pane {{ border: 1px solid {CONTROL_BORDER}; top: -1px; }}
QTabBar::tab {{ background-color: {WINDOW}; border: 1px solid {CONTROL_BORDER}; border-bottom: none;
               padding: 5px 12px; margin-right: 2px; border-top-left-radius: 3px; border-top-right-radius: 3px; }}
QTabBar::tab:selected {{ background-color: {SURFACE}; border-top: 2px solid {FOCUS}; }}
QTabBar::tab:!selected {{ color: {TEXT_MUTED}; margin-top: 2px; }}
QTabBar::tab:hover {{ color: {TEXT}; }}

/* panels drawn as Box/Panel in the .ui files; StyledPanel is left out because the alert
   table of the status window is one */
QFrame[frameShape="Box"], QFrame[frameShape="Panel"] {{
    border: 1px solid {CONTROL_BORDER}; }}
'''


def enabled():
    return str(getattr(conf, 'ui_theme', 'noc')).lower() == 'noc'


def is_critical(state):
    return state in CRITICAL_STATES


def customized(state):
    """
    color the user picked in Settings for this state, or None if it is still the default
    """
    key = f'color_{state.lower()}_background'
    value = getattr(conf, key, None)
    default = getattr(conf, f'default_{key}', None)
    if value and default and value.upper() != default.upper():
        return value
    return None


def accent(state):
    return customized(state) or ACCENT.get(state, TEXT_MUTED)


def critical_pill(state):
    return customized(state) or CRITICAL_PILL


def table_pill(state):
    """
    color of the pill in the table, the status bar keeps the red one
    """
    return customized(state) or (DOWN_BLACK if state == 'DOWN' else CRITICAL_PILL)


def statusbar_style(state, inverted=False):
    """
    stylesheet for one state label of the status bar - critical states as solid red pill,
    the others as muted pill with colored text, height unchanged
    """
    if is_critical(state):
        background, color = critical_pill(state), CRITICAL_PILL_TEXT
    elif state == 'OK':
        background, color = '#1F3A2A', accent(state)
    else:
        background, color = BORDER, accent(state)
    if inverted:
        background, color = color, background
    return f'''padding-left: 6px;
               padding-right: 6px;
               border-radius: 3px;
               color: {color};
               background-color: {background};'''


def animations_allowed():
    """
    honour the Windows setting 'Animation effects' (reduced motion)
    """
    if sys.platform != 'win32':
        return True
    try:
        import ctypes
        value = ctypes.c_bool(True)
        # SPI_GETCLIENTAREAANIMATION
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0):
            return bool(value.value)
    except Exception:
        pass
    return True
