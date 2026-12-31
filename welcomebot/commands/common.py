"""Commands shared by /welcome and /goodbye."""
from __future__ import annotations

import asyncio

import discord
from discord import app_commands
from discord.ext import commands

from ..handlers.service import MessageService
from ..imaging import prepare_upload
from ..imaging.assets import MAX_UPLOAD_BYTES
from ..ui import panels
from ..ui.base import deny, is_admin, reply, report_error

ADMIN = discord.Permissions(manage_guild=True)


class AdminGroupCog(commands.Cog):
    """Base class: permission checks and error reporting for a command group."""

    def __init__(self, service: MessageService):
        self.service = service

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if is_admin(interaction):
            return True
        await deny(interaction)
        return False

    async def cog_app_command_error(self, interaction, error) -> None:
        if isinstance(error, app_commands.CheckFailure):
            return  # already answered by interaction_check
        await report_error(interaction, error)

    async def save_channel(self, interaction, kind: str, channel: discord.TextChannel) -> None:
        perms = channel.permissions_for(interaction.guild.me)
        missing = [label for flag, label in (
            ("view_channel", "View Channel"), ("send_messages", "Send Messages"),
            ("embed_links", "Embed Links"), ("attach_files", "Attach Files"))
            if not getattr(perms, flag)]
        await panels.set_value(self.service, interaction.guild_id, kind, "channel_id", channel.id)
        warning = f"\n⚠️ I am missing: {', '.join(missing)}." if missing else ""
        await reply(interaction, f"✅ {kind.title()} channel set to {channel.mention}.{warning}")

    async def upload(self, interaction, kind: str, slot: str, attachment: discord.Attachment) -> None:
        if attachment.size > MAX_UPLOAD_BYTES:
            raise ValueError("Images must be 8 MB or smaller.")
        raw = await attachment.read()
        data = await asyncio.to_thread(prepare_upload, raw, 1920 if slot == "background" else 512)
        await self.service.repo.set_asset(interaction.guild_id, f"{kind}_{slot}", data)

    async def open_setup(self, interaction, kind: str) -> None:
        settings = await self.service.repo.get_settings(interaction.guild_id)
        section = settings[kind]
        channel = f"<#{section['channel_id']}>" if section["channel_id"] else "not set"
        await reply(interaction,
                    f"**{kind.title()} setup**\nStatus: {'✅ enabled' if section['enabled'] else '⛔ disabled'}"
                    f" · Channel: {channel}\n1. Pick a channel  2. Edit the text  3. Preview  4. Enable",
                    view=panels.SetupView(self.service, interaction.user.id, interaction.guild_id,
                                          kind, settings))

    async def run_banner(self, interaction, kind, background, design) -> None:
        note = ""
        if background or design:
            await interaction.response.defer(ephemeral=True, thinking=True)
        if design:
            if design.size > 32_000:
                raise ValueError("Design files must be under 32 KB.")
            parsed = panels.parse_design(await design.read(), kind)
            await panels.set_value(self.service, interaction.guild_id, kind, "banner", parsed)
            note += "✅ Design imported.\n"
        if background:
            await self.upload(interaction, kind, "background", background)
            note += "✅ Background saved.\n"
        await panels.open_studio(self.service, interaction, kind, note)

    async def run_test(self, interaction, kind: str, post: bool) -> None:
        if not post:
            await panels.send_preview(self.service, interaction, kind)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        settings = await self.service.repo.get_settings(interaction.guild_id)
        problem = await self.service.send(kind, interaction.user, interaction.guild, settings)
        await reply(interaction, f"⚠️ {problem}" if problem else "✅ Test posted in the channel.")
