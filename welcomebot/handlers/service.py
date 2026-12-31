"""Welcome, goodbye and DM delivery."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

import discord

from ..database import Repository
from ..imaging import render_banner
from ..utils.placeholders import render
from .messages import OutgoingMessage, build_message, clip, context_for

log = logging.getLogger(__name__)


class MessageService:
    def __init__(self, repo: Repository, *, max_parallel_renders: int = 2):
        self.repo = repo
        self._render_slots = asyncio.Semaphore(max_parallel_renders)

    async def _read(self, asset: discord.Asset | None) -> bytes | None:
        if asset is None:
            return None
        try:
            return await asyncio.wait_for(
                asset.replace(size=512, static_format="png").read(), timeout=10)
        except (discord.DiscordException, asyncio.TimeoutError, OSError, ValueError) as exc:
            log.warning("Could not download an avatar/icon: %s", exc)
            return None

    async def banner(self, kind: str, member: discord.abc.User, guild: discord.Guild,
                     settings: dict[str, Any], moment: datetime | None = None) -> bytes | None:
        """Render the banner, or None if rendering fails (the message still goes out)."""
        try:
            design = settings[kind]["banner"]
            layers = design["layers"]
            avatar = await self._read(member.display_avatar) if layers["avatar"]["enabled"] else None
            logo = None
            if layers["logo"]["enabled"]:
                logo = (await self.repo.get_asset(guild.id, f"{kind}_logo")
                        or await self._read(guild.icon))
            background = await self.repo.get_asset(guild.id, f"{kind}_background")
            ctx = context_for(member, guild, settings, moment, markdown=False)
            async with self._render_slots:
                return await asyncio.to_thread(
                    render_banner, design, ctx, avatar=avatar, logo=logo, background=background)
        except Exception:
            log.exception("Banner rendering failed (guild %s)", guild.id)
            return None

    async def compose(self, kind: str, member: discord.abc.User, guild: discord.Guild,
                      settings: dict[str, Any], moment: datetime | None = None) -> OutgoingMessage:
        section = settings[kind]
        banner = None
        if section["elements"]["banner"]:
            banner = await self.banner(kind, member, guild, settings, moment)
        return build_message(section, context_for(member, guild, settings, moment),
                             member.display_avatar.url, banner)

    async def send(self, kind: str, member: discord.abc.User, guild: discord.Guild,
                   settings: dict[str, Any]) -> str | None:
        """Post in the configured channel.  Returns a problem description or None."""
        section = settings[kind]
        channel = guild.get_channel(section["channel_id"] or 0)
        if channel is None or not hasattr(channel, "send"):
            return f"No {kind} channel is set, or it was deleted."
        perms = channel.permissions_for(guild.me)
        if not (perms.view_channel and perms.send_messages):
            return f"I need View Channel and Send Messages in {channel.mention}."

        message = await self.compose(kind, member, guild, settings)
        problem = None
        if message.image and not perms.attach_files:
            message.image = None
            if message.embed:
                message.embed.set_image(url=None)
            problem = f"Banner skipped: I lack Attach Files in {channel.mention}."
        if message.embed and not perms.embed_links:
            return f"I need Embed Links in {channel.mention}."
        if message.empty:
            return "Every message element is disabled, so there is nothing to send."
        try:
            # Only the member concerned can be pinged: never @everyone or roles.
            await channel.send(**message.kwargs(), allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, replied_user=False,
                users=[discord.Object(member.id)]))
        except discord.HTTPException as exc:
            log.warning("Could not send %s message in guild %s: %s", kind, guild.id, exc)
            return f"Discord rejected the message: {exc.text or exc.status}"
        return problem

    async def send_dm(self, member: discord.abc.User, guild: discord.Guild,
                      settings: dict[str, Any]) -> bool:
        dm = settings["dm"]
        text = clip(render(dm["content"], context_for(member, guild, settings)), 2000).strip()
        view = None
        if dm["links"]:
            view = discord.ui.View(timeout=None)
            for link in dm["links"]:
                try:
                    view.add_item(discord.ui.Button(label=link["label"][:80], url=link["url"]))
                except (ValueError, TypeError):
                    continue
        if not text and view is None:
            return False
        kwargs: dict[str, Any] = {"allowed_mentions": discord.AllowedMentions.none()}
        if view:
            kwargs["view"] = view
        try:
            await member.send(text or f"Links for {guild.name}:", **kwargs)
            return True
        except discord.Forbidden:
            log.info("DM not delivered to %s: their DMs are closed", member.id)
        except discord.HTTPException as exc:
            log.warning("DM to %s failed: %s", member.id, exc)
        return False

    # -- events ----------------------------------------------------------
    async def member_joined(self, member: discord.Member) -> None:
        settings = await self.repo.get_settings(member.guild.id)
        if member.bot and settings["ignore_bots"]:
            return
        tasks = []
        if settings["welcome"]["enabled"]:
            tasks.append(self._deliver("welcome", member, member.guild, settings))
        if settings["dm"]["enabled"] and not member.bot:
            tasks.append(self.send_dm(member, member.guild, settings))
        for result in await asyncio.gather(*tasks, return_exceptions=True):
            if isinstance(result, Exception):
                log.error("Join handling failed (guild %s)", member.guild.id, exc_info=result)

    async def member_left(self, user: discord.abc.User, guild: discord.Guild) -> None:
        settings = await self.repo.get_settings(guild.id)
        if (user.bot and settings["ignore_bots"]) or not settings["goodbye"]["enabled"]:
            return
        await self._deliver("goodbye", user, guild, settings)

    async def _deliver(self, kind, member, guild, settings) -> None:
        problem = await self.send(kind, member, guild, settings)
        if problem:
            log.warning("Guild %s %s: %s", guild.id, kind, problem)
