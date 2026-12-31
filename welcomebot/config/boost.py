"""Boost notification settings, independent from welcome and goodbye."""
from __future__ import annotations

import copy
from typing import Any

from .settings import _merge

IMAGE_MODES = {
    "avatar": "Member avatar as thumbnail",
    "avatar_and_custom": "Avatar thumbnail + your image below",
    "custom": "Your image as thumbnail",
    "none": "No image",
}

_DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "channel_id": None,
    "content": "",
    "title": "🚀 New Server Boost! | شكراً على Boost السيرفر!",
    "description": (
        'Huge thank you to **{user}** for boosting **"{server}"**!\n\n'
        'Chokran bzzaf l **{user}** 3la **Boost** dyalk l **"{server}"**!\n\n'
        "━━━━━━━━━━━━━━━━━━━━"
    ),
    "embed_color": "#FF6BAA",
    "image_mode": "avatar",
}


def load_boost_settings(stored: Any) -> dict[str, Any]:
    result = _merge(copy.deepcopy(_DEFAULTS), stored)
    if result["image_mode"] not in IMAGE_MODES:
        result["image_mode"] = "avatar"
    return result
