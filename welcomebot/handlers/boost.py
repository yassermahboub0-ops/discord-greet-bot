"""Boost detection, message building and delivery."""
from __future__ import annotations

import asyncio
import io
import logging
from dataclasses import replace
from typing import Any

import discord

from ..database import Repository
from ..utils.placeholders import render
from .messages import clip, context_for

log = logging.getLogger(__name__)

IMAGE_ASSET = "boost_image"
IMAGE_FILENAME = "boost.png"


class BoostService:
    # Discord may deliver the new server boost total just after the member
    # update, so wait briefly before reading it.
    announce_delay: float = 3.0

    def __init__(self, repo: Repository):
        self.repo = repo

    async def compose(self, member: discord.Member, settings: dict[str, Any]) -> dict[str, Any]:
        """Keyword arguments for ``send``."""
        guild = member.guild
        general = await self.repo.get_settings(guild.id)      # time zone and date format
        ctx = context_for(member, guild, general)
        plain = replace(ctx, markdown=False)

        embed = discord.Embed(
            title=clip(render(settings["title"], plain), 256) or None,
            description=clip(render(settings["description"], ctx), 4000) or None,
            color=discord.Color.from_str(settings["embed_color"]) if settings["embed_color"] else None,
        )
        embed.add_field(name="💎 Booster | الداعم", value=member.mention, inline=False)
        embed.add_field(name="🚀 Server Boosts | مجموع البوست",
                        value=f"**{ctx.boost_count}** Boost(s) • Level **{ctx.boost_level}**",
                        inline=False)
        embed.set_footer(text=clip(f"@{member.name}", 2048))

        mode = settings["image_mode"]
        image = None
        if mode in ("custom", "avatar_and_custom"):
            image = await self.repo.get_asset(guild.id, IMAGE_ASSET)
        if mode in ("avatar", "avatar_and_custom") or (mode == "custom" and image is None):
            embed.set_thumbnail(url=member.display_avatar.url)

        result: dict[str, Any] = {"embed": embed}
        content = clip(render(settings["content"], ctx), 2000).strip()
        if content:
            result["content"] = content
        if image:
            url = f"attachment://{IMAGE_FILENAME}"
            if mode == "custom":
                embed.set_thumbnail(url=url)
            else:
                embed.set_image(url=url)
            result["file"] = discord.File(io.BytesIO(image), IMAGE_FILENAME)
        return result

    async def send(self, member: discord.Member, settings: dict[str, Any]) -> str | None:
        """Post in the boost channel.  Returns a problem description or None."""
        guild = member.guild
        channel = guild.get_channel(settings["channel_id"] or 0)
        if channel is None or not hasattr(channel, "send"):
            return "No boost channel is set, or it was deleted."
        perms = channel.permissions_for(guild.me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links):
            return f"I need View Channel, Send Messages and Embed Links in {channel.mention}."

        message = await self.compose(member, settings)
        problem = None
        if "file" in message and not perms.attach_files:
            del message["file"]
            embed = message["embed"]
            if settings["image_mode"] == "custom":
                embed.set_thumbnail(url=member.display_avatar.url)
            else:
                embed.set_image(url=None)
            problem = f"Custom image skipped: I lack Attach Files in {channel.mention}."
        try:
            await channel.send(**message, allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, replied_user=False,
                users=[discord.Object(member.id)]))
        except discord.HTTPException as exc:
            log.warning("Could not send boost message in guild %s: %s", guild.id, exc)
            return f"Discord rejected the message: {exc.text or exc.status}"
        return problem

    async def member_updated(self, before: discord.Member, after: discord.Member) -> None:
        """Announce only the change from "not boosting" to "boosting"."""
        if before.premium_since == after.premium_since:
            return                                   # roles, nickname, avatar, ...
        guild_id = after.guild.id
        if after.premium_since is None:
            await self.repo.clear_boost(guild_id, after.id)
            return
        is_new = await self.repo.claim_boost(guild_id, after.id, after.premium_since.isoformat())
        if before.premium_since is not None or not is_new:
            return
        if not (await self.repo.get_boost_settings(guild_id))["enabled"]:
            return
        if self.announce_delay:
            await asyncio.sleep(self.announce_delay)
        settings = await self.repo.get_boost_settings(guild_id)
        if not settings["enabled"]:
            return
        problem = await self.send(after, settings)
        if problem:
            log.warning("Guild %s boost: %s", guild_id, problem)
