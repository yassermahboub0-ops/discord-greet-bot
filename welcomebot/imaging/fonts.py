"""Font discovery, glyph fallback and text cleanup.

Drop extra .ttf / .otf files into ``welcomebot/assets/fonts`` and restart: they
appear in the font menu automatically (named after the file).
"""
from __future__ import annotations

import unicodedata
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont, features

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
FALLBACK = "DejaVuSans-Bold"


def _label(stem: str) -> str:
    return stem.replace("-Regular", "").replace("-", " ")


@lru_cache(maxsize=1)
def available_fonts() -> dict[str, Path]:
    files = sorted(p for p in FONT_DIR.iterdir() if p.suffix.lower() in (".ttf", ".otf"))
    return {_label(p.stem): p for p in files}


@lru_cache(maxsize=256)
def load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = available_fonts().get(name) or FONT_DIR / f"{FALLBACK}.ttf"
    return ImageFont.truetype(str(path), size)


@lru_cache(maxsize=64)
def _missing_glyph(path: str) -> tuple:
    font = ImageFont.truetype(path, 20)
    return font.getbbox("\U0010FFFD"), bytes(font.getmask("\U0010FFFD"))


@lru_cache(maxsize=8192)
def has_glyph(path: str, char: str) -> bool:
    if char.isspace():
        return True
    font = ImageFont.truetype(path, 20)
    return (font.getbbox(char), bytes(font.getmask(char))) != _missing_glyph(path)


def _is_rtl(text: str) -> bool:
    return any(unicodedata.bidirectional(c) in ("R", "AL") for c in text)


def shape(text: str, name: str, size: int) -> list[tuple[str, ImageFont.FreeTypeFont]]:
    """Split text into (run, font) pairs.  Characters no font can draw (for
    example most emoji) are removed so banners never show empty boxes."""
    primary = str(available_fonts().get(name) or FONT_DIR / f"{FALLBACK}.ttf")
    fallback = str(FONT_DIR / f"{FALLBACK}.ttf")
    # NFKC turns "fancy" Unicode letters in nicknames into normal ones.
    text = unicodedata.normalize("NFKC", text).replace("\n", " ")
    text = "".join(c for c in text if unicodedata.category(c)[0] != "C")

    if _is_rtl(text):
        # Right-to-left text must stay in one run so it is ordered correctly.
        text = "".join(c for c in text if has_glyph(fallback, c))
        if not features.check("raqm"):
            import arabic_reshaper
            from bidi.algorithm import get_display
            text = get_display(arabic_reshaper.reshape(text))
        return [(text.strip(), load_font(FALLBACK, size))] if text.strip() else []

    runs: list[list[str]] = []
    for char in text.strip():
        if has_glyph(primary, char):
            path = primary
        elif has_glyph(fallback, char):
            path = fallback
        else:
            continue
        if runs and (runs[-1][1] == path or char.isspace()):
            runs[-1][0] += char
        else:
            runs.append([char, path])
    return [(run, load_font(name if path == primary else FALLBACK, size)) for run, path in runs]
