"""Pillow banner renderer.  Pure and synchronous: run it in a worker thread."""
from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from PIL import Image, ImageColor, ImageDraw, ImageOps

from ..utils import validation
from ..utils.placeholders import PlaceholderContext, render
from . import fonts
from .assets import ImageError, open_image

BASE_WIDTH, BASE_HEIGHT = 1024, 450
ART = Path(__file__).resolve().parent.parent / "assets" / "backgrounds" / "greet.png"
MIN_SIZE, MAX_SIZE = (400, 200), (1920, 1080)


def _rgb(value: Any, fallback: str = "#FFFFFF") -> tuple[int, int, int]:
    try:
        return ImageColor.getrgb(validation.color(value))
    except (ValueError, AttributeError):
        return ImageColor.getrgb(fallback)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@lru_cache(maxsize=1)
def _art() -> Image.Image:
    with Image.open(ART) as image:
        return image.convert("RGBA")


def _background(design: Mapping[str, Any], size: tuple[int, int], data: bytes | None) -> Image.Image:
    if data:
        try:
            canvas = ImageOps.fit(open_image(data), size, Image.Resampling.LANCZOS)
        except ImageError:
            data = None
    if not data and design["art"]:
        canvas = ImageOps.fit(_art(), size, Image.Resampling.LANCZOS)
    elif not data:
        start = _rgb(design["background_color"], "#101820")
        end = _rgb(design["background_color_2"], "#1F3A44")
        mask = Image.linear_gradient("L").rotate(90).resize(size)
        canvas = Image.composite(Image.new("RGBA", size, end), Image.new("RGBA", size, start), mask)
    opacity = int(_clamp(design["overlay_opacity"], 0, 100) * 2.55)
    if opacity:
        overlay = Image.new("RGBA", size, (*_rgb(design["overlay_color"], "#000000"), opacity))
        canvas = Image.alpha_composite(canvas, overlay)
    return canvas


def _shape_mask(shape: str, side: int) -> Image.Image:
    big = side * 4  # supersample for smooth edges
    mask = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(mask)
    if shape == "circle":
        draw.ellipse((0, 0, big - 1, big - 1), fill=255)
    elif shape == "rounded":
        draw.rounded_rectangle((0, 0, big - 1, big - 1), radius=big // 6, fill=255)
    else:
        draw.rectangle((0, 0, big - 1, big - 1), fill=255)
    return mask.resize((side, side), Image.Resampling.LANCZOS)


def _initial_avatar(name: str, side: int) -> Image.Image:
    image = Image.new("RGBA", (side, side), (88, 101, 116, 255))
    runs = fonts.shape((name.strip()[:1] or "?").upper(), "Poppins Bold", max(side // 2, 8))
    if runs:
        ImageDraw.Draw(image).text((side / 2, side / 2), runs[0][0], font=runs[0][1],
                                   fill="white", anchor="mm")
    return image


def _picture(canvas: Image.Image, layer: Mapping[str, Any], data: bytes | None,
             scale: float, placeholder_name: str | None) -> None:
    side = int(_clamp(layer["size"] * scale, 16, min(canvas.size)))
    picture = None
    if data:
        try:
            picture = ImageOps.fit(open_image(data), (side, side), Image.Resampling.LANCZOS)
        except ImageError:
            picture = None
    if picture is None:
        if placeholder_name is None:
            return
        picture = _initial_avatar(placeholder_name, side)

    cx = canvas.width * layer["x"] / 100
    cy = canvas.height * layer["y"] / 100
    border = int(_clamp(layer["border_width"] * scale, 0, side / 4))
    if border:
        outer = side + border * 2
        ring = Image.new("RGBA", (outer, outer), (*_rgb(layer["border_color"]), 255))
        canvas.paste(ring, (int(cx - outer / 2), int(cy - outer / 2)), _shape_mask(layer["shape"], outer))
    mask = _shape_mask(layer["shape"], side)
    position = (int(cx - side / 2), int(cy - side / 2))
    backing = canvas.crop((*position, position[0] + side, position[1] + side))
    canvas.paste(Image.alpha_composite(backing, picture), position, mask)


def _width(runs) -> float:
    return sum(font.getlength(text) for text, font in runs)


def _text(canvas: Image.Image, layer: Mapping[str, Any], value: str, scale: float,
          icon: tuple[Mapping[str, Any], bytes] | None = None) -> None:
    if not value.strip():
        return
    size = int(_clamp(layer["size"] * scale, 8, 300))
    limit = canvas.width * _clamp(layer["max_width"], 5, 100) / 100
    badge = layer["badge"] if layer["badge"] in ("rounded", "pill") else ""
    icon_side = max(16, int(icon[0]["size"] * scale)) if icon and badge else 0
    gap = int(size * 0.5) if icon_side else 0
    runs = fonts.shape(value, layer["font"], size)
    while runs and _width(runs) > limit and size > 10:          # shrink to fit
        size = max(10, int(size * 0.9))
        runs = fonts.shape(value, layer["font"], size)
    while runs and _width(runs) > limit and len(value) > 1:     # then truncate
        value = value[:-1]
        runs = fonts.shape(value.rstrip() + "…", layer["font"], size)
    if not runs:
        return
    total = _width(runs)
    x = canvas.width * layer["x"] / 100
    y = canvas.height * layer["y"] / 100
    content = total + icon_side + gap
    x -= {"left": 0, "right": content}.get(layer["align"], content / 2)
    if badge:
        pad = size * 0.8
        height = max(size * (2.1 if badge == "rounded" else 1.85), icon_side + size * 0.5)
        ImageDraw.Draw(canvas).rounded_rectangle(
            (x - pad, y - height / 2, x + content + pad, y + height / 2),
            radius=height / 2 if badge == "pill" else height * 0.18,
            fill=(38, 51, 79, 255), outline=(78, 98, 134, 255), width=max(1, int(2 * scale)))
    if icon_side:
        placed = {**icon[0], "x": (x + icon_side / 2) * 100 / canvas.width,
                  "y": y * 100 / canvas.height}
        _picture(canvas, placed, icon[1], scale, None)
        x += icon_side + gap
    draw = ImageDraw.Draw(canvas)
    shadow = max(1, size // 18)
    ascent, descent = runs[0][1].getmetrics()
    baseline = y + (ascent - descent) / 2
    for text, font in runs:
        draw.text((x + shadow, baseline + shadow), text, font=font, fill=(0, 0, 0, 150), anchor="ls")
        draw.text((x, baseline), text, font=font, fill=(*_rgb(layer["color"]), 255), anchor="ls")
        x += font.getlength(text)


def render_banner(design: Mapping[str, Any], ctx: PlaceholderContext, *,
                  avatar: bytes | None = None, logo: bytes | None = None,
                  background: bytes | None = None) -> bytes:
    """Return the banner as PNG bytes.  ``ctx.markdown`` should be False."""
    size = (int(_clamp(design["width"], MIN_SIZE[0], MAX_SIZE[0])),
            int(_clamp(design["height"], MIN_SIZE[1], MAX_SIZE[1])))
    scale = min(size[0] / BASE_WIDTH, size[1] / BASE_HEIGHT)
    canvas = _background(design, size, background)

    if design["frame"]:
        inset, width = int(14 * scale), max(2, int(3 * scale))
        ImageDraw.Draw(canvas).rounded_rectangle(
            (inset, inset, size[0] - inset, size[1] - inset), radius=int(18 * scale),
            outline=(*_rgb(design["accent_color"]), 255), width=width)

    layers = design["layers"]
    if layers["avatar"]["enabled"]:
        _picture(canvas, layers["avatar"], avatar, scale, ctx.display_name)
    badge = layers["server_name"]
    in_badge = bool(layers["logo"]["enabled"] and layers["logo"]["in_badge"] and logo
                    and badge["enabled"] and badge["badge"])
    if layers["logo"]["enabled"] and not in_badge:
        _picture(canvas, layers["logo"], logo, scale, None)
    for name, layer in layers.items():
        if name not in ("avatar", "logo") and layer["enabled"]:
            icon = (layers["logo"], logo) if in_badge and name == "server_name" else None
            _text(canvas, layer, render(layer["text"], ctx), scale, icon)

    out = io.BytesIO()
    canvas.convert("RGB").save(out, "PNG")
    return out.getvalue()
