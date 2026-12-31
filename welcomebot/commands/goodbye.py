"""/goodbye command group."""
from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands

from ..ui import panels
from ..ui.base import reply
from ..ui.forms import text_modal
from .common import ADMIN, AdminGroupCog


class GoodbyeCog(AdminGroupCog):
    group = app_commands.Group(name="goodbye", description="Configure goodbye messages",
                               default_permissions=ADMIN, guild_only=True)

    @group.command(name="setup", description="Open the guided setup panel")
    async def setup_panel(self, interaction: discord.Interaction):
        await self.open_setup(interaction, "goodbye")

    @group.command(description="Choose the goodbye channel")
    async def channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.save_channel(interaction, "goodbye", channel)

    @group.command(description="Edit the goodbye text and embed")
    async def message(self, interaction: discord.Interaction):
        await interaction.response.send_modal(await text_modal(
            self.service, interaction.guild_id, "goodbye", ("content", "title", "description")))

    @group.command(description="Design the goodbye banner")
    @app_commands.describe(background="Upload a background image",
                           design="Import a design JSON exported from the studio")
    async def banner(self, interaction: discord.Interaction,
                     background: Optional[discord.Attachment] = None,
                     design: Optional[discord.Attachment] = None):
        await self.run_banner(interaction, "goodbye", background, design)

    @group.command(description="Preview the goodbye message")
    @app_commands.describe(post="Post it in the goodbye channel instead of a private preview")
    async def test(self, interaction: discord.Interaction, post: bool = False):
        await self.run_test(interaction, "goodbye", post)

    @group.command(description="Enable or disable goodbye messages")
    async def toggle(self, interaction: discord.Interaction, enabled: Optional[bool] = None):
        await reply(interaction, await panels.toggle(
            self.service, interaction.guild_id, "goodbye", enabled))
