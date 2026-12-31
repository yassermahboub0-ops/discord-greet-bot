"""Turns settings + member into a Discord message (no sending here)."""
from __future__ import annotations

import io
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

import discord

from ..utils.placeholders import PlaceholderContext, render

BANNER_FILENAME = "banner.png"


@dataclass
class OutgoingMessage:
    content: str | None
    embed: discord.Embed | None
    image: bytes | None       # banner PNG, if it should be attached

    @property
    def empty(self) -> bool:
        return not (self.content or self.embed or self.image)

    def kwargs(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if self.content:
            result["content"] = self.content
        if self.embed:
            result["embed"] = self.embed
        if self.image:
            result["file"] = discord.File(io.BytesIO(self.image), BANNER_FILENAME)
        return result


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def context_for(member: discord.abc.User, guild: discord.Guild, settings: dict[str, Any],
                moment: datetime | None = None, markdown: bool = True) -> PlaceholderContext:
    count = guild.member_count or len(guild.members) or 1
    return PlaceholderContext(
        user_id=member.id, username=member.name, display_name=member.display_name,
        server=guild.name, member_count=count, member_number=count,
        created_at=member.created_at, joined_at=moment or discord.utils.utcnow(),
        boost_count=guild.premium_subscription_count or 0, boost_level=guild.premium_tier,
        tz=settings["timezone"], date_format=settings["date_format"], markdown=markdown,
    )


def build_message(section: dict[str, Any], ctx: PlaceholderContext, avatar_url: str | None,
                  banner: bytes | None) -> OutgoingMessage:
    """``ctx`` must be a markdown context."""
    plain = replace(ctx, markdown=False)
    on = section["elements"]
    content = clip(render(section["content"], ctx), 2000).strip() if on["content"] else ""
    image = banner if on["banner"] else None

    if not on["embed"]:
        return OutgoingMessage(content or None, None, image)

    try:
        color = discord.Color.from_str(section["embed_color"])
    except ValueError:
        color = discord.Color.light_grey()
    embed = discord.Embed(color=color)
    if on["title"]:
        embed.title = clip(render(section["title"], plain), 256) or None
    if on["description"]:
        embed.description = clip(render(section["description"], ctx), 4000) or None
    if on["account_created"]:
        embed.add_field(name="Account Created",
                        value=discord.utils.format_dt(ctx.created_at, "R"), inline=True)
    if on["member_count"]:
        embed.add_field(name="Member Count", value=str(ctx.member_count), inline=True)
    if on["thumbnail"] and avatar_url:
        embed.set_thumbnail(url=avatar_url)

    footer = []
    if on["footer_text"] and section["footer_text"]:
        footer.append(render(section["footer_text"], plain))
    if on["footer_user_id"]:
        footer.append(f"User ID: {ctx.user_id}")
    if on["footer_join_time"]:
        footer.append(render("{join_date} {join_time}", plain))
    if footer:
        embed.set_footer(text=clip(" • ".join(footer), 2048))

    if image:
        embed.set_image(url=f"attachment://{BANNER_FILENAME}")
    if not (embed.title or embed.description or embed.fields or embed.footer.text
            or embed.image.url or embed.thumbnail.url):
        embed = None
    return OutgoingMessage(content or None, embed, image)
