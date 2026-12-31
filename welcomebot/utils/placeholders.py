"""Extensible placeholder system.

Add a new placeholder anywhere in your code:

    @placeholder("boosts", "Number of server boosts")
    def _boosts(ctx):
        return str(ctx.boost_count)   # add the field to PlaceholderContext
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable
from zoneinfo import ZoneInfo

import discord


@dataclass(frozen=True)
class PlaceholderContext:
    user_id: int
    username: str
    display_name: str
    server: str
    member_count: int
    member_number: int
    created_at: datetime
    joined_at: datetime          # moment of the event (join, or leave for goodbye)
    tz: str = "UTC"
    date_format: str = "%d/%m/%Y"
    markdown: bool = True        # False for images and footers (no mentions/markup)
    boost_count: int = 0
    boost_level: int = 0

    def safe(self, value: str) -> str:
        return discord.utils.escape_markdown(value) if self.markdown else value

    def local(self, moment: datetime) -> datetime:
        try:
            return moment.astimezone(ZoneInfo(self.tz))
        except (KeyError, ValueError, OSError):
            return moment.astimezone(timezone.utc)


def human_age(since: datetime, now: datetime) -> str:
    days = max((now - since).days, 0)
    for unit, length in (("year", 365.2425), ("month", 30.44), ("day", 1)):
        count = int(days / length)
        if count:
            return f"{count} {unit}{'s' if count != 1 else ''}"
    return "less than a day"


Resolver = Callable[[PlaceholderContext], str]
REGISTRY: dict[str, tuple[Resolver, str]] = {}
_PATTERN = re.compile(r"\{([a-z_]+)\}")


def placeholder(name: str, help_text: str) -> Callable[[Resolver], Resolver]:
    def register(func: Resolver) -> Resolver:
        REGISTRY[name] = (func, help_text)
        return func
    return register


def render(template: str, ctx: PlaceholderContext) -> str:
    """Single pass: values are never expanded again, unknown names are left as typed."""
    def substitute(match: re.Match[str]) -> str:
        entry = REGISTRY.get(match.group(1))
        return str(entry[0](ctx)) if entry else match.group(0)
    return _PATTERN.sub(substitute, template)


def help_lines() -> str:
    return "\n".join(f"`{{{name}}}` {text}" for name, (_, text) in REGISTRY.items())


placeholder("user", "Mention of the member")(
    lambda c: f"<@{c.user_id}>" if c.markdown else c.display_name)
placeholder("username", "Account username")(lambda c: c.safe(c.username))
placeholder("display_name", "Name shown in the server")(lambda c: c.safe(c.display_name))
placeholder("server", "Server name")(lambda c: c.safe(c.server))
placeholder("member_count", "Current member count")(lambda c: str(c.member_count))
placeholder("member_number", "Member number")(lambda c: str(c.member_number))
placeholder("account_age", "Account age, e.g. 7 years")(lambda c: human_age(c.created_at, c.joined_at))
placeholder("account_created", "Account creation date")(
    lambda c: c.local(c.created_at).strftime(c.date_format))
placeholder("user_id", "Discord user ID")(lambda c: str(c.user_id))
placeholder("join_date", "Join date (leave date in goodbye)")(
    lambda c: c.local(c.joined_at).strftime(c.date_format))
placeholder("join_time", "Join time, 24h (leave time in goodbye)")(
    lambda c: c.local(c.joined_at).strftime("%H:%M"))
placeholder("boost_count", "Total server boosts")(lambda c: str(c.boost_count))
placeholder("boost_level", "Server boost level")(lambda c: str(c.boost_level))
