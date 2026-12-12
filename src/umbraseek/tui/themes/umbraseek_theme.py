"""Umbraseek terminal theme.

Three palettes: the default dark theme, a light theme for light terminals, and
a monochrome theme for accessibility and for terminals where colour is noise.
NO_COLOR in the environment forces monochrome, per no-color.org.
"""

from __future__ import annotations

import os

from textual.theme import Theme

UMBRASEEK_DARK = Theme(
    name="umbraseek-dark",
    primary="#5aa9e6",       # navigation and selection
    secondary="#4ec9b0",     # secondary accents
    accent="#f2c14e",        # attention
    foreground="#e6e6e6",    # primary information
    background="#0d1117",    # terminal background
    success="#3fb950",       # successful
    warning="#d29922",       # warning
    error="#f85149",         # failure
    surface="#161b22",
    panel="#1c2128",
    boost="#21262d",
    dark=True,
)

UMBRASEEK_LIGHT = Theme(
    name="umbraseek-light",
    primary="#0b62a4",
    secondary="#0f766e",
    accent="#9a6700",
    foreground="#1f2328",
    background="#f6f8fa",
    success="#1a7f37",
    warning="#9a6700",
    error="#cf222e",
    surface="#ffffff",
    panel="#eaeef2",
    boost="#dde3e9",
    dark=False,
)

UMBRASEEK_MONO = Theme(
    name="umbraseek-mono",
    primary="#ffffff",
    secondary="#d0d0d0",
    accent="#ffffff",
    foreground="#ffffff",
    background="#000000",
    success="#ffffff",
    warning="#d0d0d0",
    error="#ffffff",
    surface="#111111",
    panel="#1a1a1a",
    boost="#222222",
    dark=True,
)

THEMES = [UMBRASEEK_DARK, UMBRASEEK_LIGHT, UMBRASEEK_MONO]


def resolve_theme(configured: str) -> Theme:
    if os.environ.get("NO_COLOR") is not None:
        return UMBRASEEK_MONO
    for theme in THEMES:
        if theme.name == configured:
            return theme
    return UMBRASEEK_DARK


# Status glyphs. Text labels are always shown next to these, so a terminal
# without the glyph still reads correctly.
GLYPHS = {
    "success": "●",
    "warning": "▲",
    "error": "■",
    "info": "◆",
    "pending": "○",
    "active": "◐",
    "done": "✓",
    "failed": "✗",
    "cancelled": "⊘",
    "arrow": "›",
    "bullet": "•",
    "selected": "▸",
}

ASCII_GLYPHS = {
    "success": "*",
    "warning": "!",
    "error": "x",
    "info": "i",
    "pending": "o",
    "active": ">",
    "done": "+",
    "failed": "x",
    "cancelled": "-",
    "arrow": ">",
    "bullet": "-",
    "selected": ">",
}


def glyphs() -> dict[str, str]:
    if os.environ.get("UMBRASEEK_ASCII") == "1":
        return ASCII_GLYPHS
    return GLYPHS


LOGO = """\
 _   _ __  __ ____  ____      _    ____  _____ _____ _  __
| | | |  \\/  | __ )|  _ \\    / \\  / ___|| ____| ____| |/ /
| | | | |\\/| |  _ \\| |_) |  / _ \\ \\___ \\|  _| |  _| | ' /
| |_| | |  | | |_) |  _ <  / ___ \\ ___) | |___| |___| . \\
 \\___/|_|  |_|____/|_| \\_\\/_/   \\_\\____/|_____|_____|_|\\_\\
"""

COMPACT_LOGO = "UMBRASEEK"
