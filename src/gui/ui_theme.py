"""Centralized font-size constants for GUI chrome (dialogs, panels, labels).

This is unrelated to exported-figure typography, which is handled
separately by ``utils.figure_theme``.

Two deliberate families, matching Qt's own semantics:

- ``*_PT`` constants are for ordinary text (QLabel captions, section
  titles, rich HTML body, button labels). Qt resolves ``pt`` through the
  screen's logical DPI, so text sized this way scales consistently with
  the OS's text-size/DPI settings.
- ``*_PX`` constants are for icon-glyph buttons sized to fit a fixed
  pixel layout (e.g. a 40x40px toolbar button whose "icon" is a single
  Unicode glyph used as button text). These intentionally stay in ``px``
  because the glyph must fill a fixed-pixel button box rather than scale
  with OS text settings.

Reference these constants in widget stylesheets instead of hardcoding
``font-size: Npt`` / ``font-size: Npx``, so the same semantic text role
renders at the same size in every dialog.
"""

CAPTION_PT = 9          # secondary/muted info, hint, and status QLabels
PANEL_TITLE_PT = 9      # bold small panel/dock section headers
BODY_HTML_PT = 10       # rich HTML body text (QTextEdit/QLabel richtext help content)
ACTION_BUTTON_PT = 11   # emphasized, colored action button labels (bold)

TOOLBAR_ICON_BTN_PX = 13    # icon-only compact toolbar buttons (fixed-size QPushButton)
ACTIVITY_BAR_ICON_PX = 18   # glyph-as-icon QToolButton in the vertical activity bar
