"""Per-server settings: defaults, safe loading and serialisation.

Settings are stored as one JSON document per server.  Loading always starts from
the defaults and copies over only values with the right type, so old, partial or
damaged data can never crash the bot, and adding a new option needs no migration.
"""
from __future__ import annotations

import copy
from typing import Any

KINDS = ("welcome", "goodbye")

# Message parts that administrators can switch on and off.
ELEMENTS: dict[str, str] = {
    "content": "Text above the embed",
    "embed": "The whole embed",
    "title": "Embed title",
    "description": "Embed description",
    "account_created": "Account Created field",
    "member_count": "Member Count field",
    "banner": "Banner image",
    "thumbnail": "Avatar thumbnail",
    "footer_text": "Custom footer text",
    "footer_user_id": "User ID in footer",
    "footer_join_time": "Date and time in footer",
}

# Layers of the generated banner.  Positions are percentages of the image size,
# sizes are pixels on a 1024x450 canvas and scale with the configured size.
TEXT_LAYERS = ("heading", "subheading", "username", "server_name", "member_number")
IMAGE_LAYERS = ("avatar", "logo")
LAYERS = (*IMAGE_LAYERS, *TEXT_LAYERS)


def _text(text: str, x: float, y: float, size: int, color: str, font: str,
          max_width: float = 90.0, align: str = "center", enabled: bool = True,
          badge: str = "") -> dict[str, Any]:
    return {"enabled": enabled, "text": text, "x": x, "y": y, "size": size, "color": color,
            "font": font, "align": align, "max_width": max_width,
            "badge": badge}  # "", "rounded" or "pill"


def default_banner(kind: str) -> dict[str, Any]:
    """The GREET design: bundled art plus live layers (1344x756)."""
    welcome = kind == "welcome"
    return {
        "width": 1344,
        "height": 756,
        "art": True,            # bundled GREET background; False uses the gradient
        "background_color": "#0F172A",
        "background_color_2": "#1E2D45",
        "overlay_color": "#000000",
        "overlay_opacity": 0,
        "accent_color": "#E6C590",
        "frame": False,
        "layers": {
            "avatar": {"enabled": True, "x": 50.0, "y": 61.77, "size": 163, "shape": "circle",
                       "border_width": 0, "border_color": "#4A90E2"},
            # in_badge: draw the logo inside the server name badge instead of at x/y
            "logo": {"enabled": True, "x": 91.0, "y": 15.0, "size": 26, "shape": "rounded",
                     "border_width": 0, "border_color": "#FFFFFF", "in_badge": True},
            "heading": _text("WELCOME" if welcome else "GOODBYE", 50, 31.2, 70, "#FFFFFF",
                             "Montserrat Bold"),
            "subheading": _text("We\u2019re glad you\u2019re here!" if welcome else "We\u2019ll miss you!",
                                50, 39.7, 24, "#B4C0D4", "Montserrat"),
            "username": _text("{display_name}", 50, 83.9, 29, "#FFFFFF", "Montserrat Bold", 70),
            "server_name": _text("{server}", 50, 20, 18, "#FFFFFF", "Montserrat Bold", 50,
                                 badge="rounded"),
            "member_number": _text("MEMBER #{member_number}" if welcome else "MEMBERS: {member_count}",
                                   50, 92.5, 18, "#FFFFFF", "DejaVuSansMono Bold", 30, badge="pill"),
        },
    }


_WELCOME = {
    "enabled": False,
    "channel_id": None,
    "content": "{user} Welcome to our server!",
    "title": "👋 Welcome to {server}!",
    "description": "Welcome {user}! You are member **#{member_number}**. "
                   "Please take a moment to read the rules.",
    "footer_text": "",
    "embed_color": "#4A90E2",
    "elements": {**{k: True for k in ELEMENTS}, "thumbnail": False},
}
_GOODBYE = {
    "enabled": False,
    "channel_id": None,
    "content": "",
    "title": "Goodbye from {server}",
    "description": "**{username}** has left the server. We are now {member_count} members.",
    "footer_text": "",
    "embed_color": "#7A8A99",
    "elements": {**{k: True for k in ELEMENTS}, "thumbnail": False, "content": False},
}


def default_settings() -> dict[str, Any]:
    return copy.deepcopy({
        "timezone": "UTC",
        "date_format": "%d/%m/%Y",
        "ignore_bots": True,
        "welcome": {**_WELCOME, "banner": default_banner("welcome")},
        "goodbye": {**_GOODBYE, "banner": default_banner("goodbye")},
        "dm": {
            "enabled": False,
            "content": "Hi {display_name}, welcome to **{server}**! Glad to have you here.",
            "links": [],  # [{"label": str, "url": str}]
        },
    })


def _merge(default: Any, stored: Any, key: str = "") -> Any:
    if isinstance(default, dict):
        if not isinstance(stored, dict):
            return default
        return {k: (_merge(v, stored[k], k) if k in stored else v) for k, v in default.items()}
    if key == "channel_id":
        return stored if isinstance(stored, int) and not isinstance(stored, bool) else None
    if key == "links":
        if not isinstance(stored, list):
            return default
        return [{"label": str(i["label"]), "url": str(i["url"])} for i in stored
                if isinstance(i, dict) and "label" in i and "url" in i][:5]
    if isinstance(default, bool):
        return stored if isinstance(stored, bool) else default
    if isinstance(default, (int, float)):
        ok = isinstance(stored, (int, float)) and not isinstance(stored, bool)
        return type(default)(stored) if ok and -1e6 < stored < 1e6 else default
    return stored if isinstance(stored, str) else default


def load_settings(stored: Any) -> dict[str, Any]:
    return _merge(default_settings(), stored)
