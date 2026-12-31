"""Validation of administrator input.  Every function raises ValueError with a
message that is safe to show to the user."""
from __future__ import annotations

import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

_HEX = re.compile(r"#?([0-9a-fA-F]{6})")


def color(value: str) -> str:
    match = _HEX.fullmatch(value.strip())
    if not match:
        raise ValueError(f"`{value[:20]}` is not a hex color. Use a value like `#F2A65A`.")
    return "#" + match.group(1).upper()


def number(value: str, low: float, high: float, name: str) -> float:
    try:
        result = float(value.strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"{name} must be a number.") from None
    if not low <= result <= high:
        raise ValueError(f"{name} must be between {low:g} and {high:g}.")
    return result


def pair(value: str, low: float, high: float, name: str) -> tuple[float, float]:
    parts = [p for p in re.split(r"[,;x×\s]+", value.strip()) if p]
    if len(parts) != 2:
        raise ValueError(f"{name} needs two numbers, like `50, 40`.")
    return number(parts[0], low, high, name), number(parts[1], low, high, name)


def timezone_name(value: str) -> str:
    value = value.strip()
    try:
        ZoneInfo(value)
    except (KeyError, ValueError, OSError):
        raise ValueError("Unknown time zone. Examples: `UTC`, `Africa/Casablanca`, `Europe/Paris`.") from None
    return value


def links(value: str) -> list[dict[str, str]]:
    """One link per line: ``Label | https://address``."""
    result = []
    for line in filter(None, (l.strip() for l in value.splitlines())):
        label, sep, url = line.partition("|")
        label, url = label.strip(), url.strip()
        parsed = urlsplit(url)
        if not sep or not label or parsed.scheme not in ("http", "https") or not parsed.netloc or " " in url:
            raise ValueError(f"Invalid link line `{line[:60]}`. Use `Label | https://example.com`.")
        if len(label) > 80 or len(url) > 512:
            raise ValueError("Link labels are limited to 80 characters and addresses to 512.")
        result.append({"label": label, "url": url})
    if len(result) > 5:
        raise ValueError("At most 5 links.")
    return result
