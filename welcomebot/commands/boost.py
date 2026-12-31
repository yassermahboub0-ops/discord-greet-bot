"""/boost command group and the member update listener."""
from __future__ import annotations

import asyncio
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from ..handlers.boost import IMAGE_ASSET, BoostService
from ..imaging import prepare_upload
from ..imaging.assets import MAX_UPLOAD_BYTES
from ..ui import boost as boost_ui
from ..ui.base import reply
from ..utils import validation
from .common import ADMIN, AdminGroupCog


class BoostCog(AdminGroupCog):
    group = app_commands.Group(name="boost", description="Configure server boost notifications",
                               default_permissions=ADMIN, guild_only=True)

    def __init__(self, service, boosts: BoostService):
        super().__init__(service)
        self.boosts = boosts

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        await self.boosts.member_updated(before, after)

    @group.command(name="setup", description="Open the guided boost setup panel")
    async def setup_panel(self, interaction: discord.Interaction):
        await boost_ui.open_setup(self.boosts, interaction)

    @group.command(description="Choose the boost notification channel")
    async def channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await reply(interaction, await boost_ui.set_channel(
            self.boosts, interaction.guild, channel.id))

    @group.command(description="Edit the boost notification text")
    async def message(self, interaction: discord.Interaction):
        await interaction.response.send_modal(
            await boost_ui.message_modal(self.boosts, interaction.guild_id))

    @group.command(description="Set the boost embed color")
    @app_commands.describe(hex_color="For example #FF6BAA")
    async def color(self, interaction: discord.Interaction, hex_color: app_commands.Range[str, 6, 7]):
        value = validation.color(hex_color)
        await boost_ui.save(self.boosts, interaction.guild_id, embed_color=value)
        await reply(interaction, f"✅ Boost embed color set to `{value}`.")

    @group.command(description="Choose the image shown in boost notifications")
    @app_commands.describe(upload="Upload your own image")
    async def image(self, interaction: discord.Interaction,
                    upload: Optional[discord.Attachment] = None):
        note = ""
        if upload:
            if upload.size > MAX_UPLOAD_BYTES:
                raise ValueError("Images must be 8 MB or smaller.")
            await interaction.response.defer(ephemeral=True, thinking=True)
            data = await asyncio.to_thread(prepare_upload, await upload.read(), 1024)
            await self.boosts.repo.set_asset(interaction.guild_id, IMAGE_ASSET, data)
            settings = await self.boosts.repo.get_boost_settings(interaction.guild_id)
            if settings["image_mode"] in ("avatar", "none"):
                await boost_ui.save(self.boosts, interaction.guild_id, image_mode="avatar_and_custom")
            note = "✅ Image saved. "
        await boost_ui.open_image_panel(self.boosts, interaction, note)

    @group.command(description="Preview the boost notification")
    @app_commands.describe(post="Post it in the boost channel instead of a private preview")
    async def test(self, interaction: discord.Interaction, post: bool = False):
        await boost_ui.preview(self.boosts, interaction, post)

    @group.command(description="Enable or disable boost notifications")
    async def toggle(self, interaction: discord.Interaction, enabled: Optional[bool] = None):
        await reply(interaction, await boost_ui.toggle(self.boosts, interaction.guild_id, enabled))

    @group.command(description="Show the current boost configuration")
    async def settings(self, interaction: discord.Interaction):
        await reply(interaction, embed=await boost_ui.summary(self.boosts, interaction.guild_id))
