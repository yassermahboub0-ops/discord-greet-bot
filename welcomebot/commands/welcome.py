"""/welcome command group."""
from __future__ import annotations

from typing import Optional

import discord
from discord import app_commands

from ..config.settings import ELEMENTS
from ..ui import panels
from ..ui.base import reply
from ..ui.forms import text_modal
from ..utils import placeholders, validation
from .common import ADMIN, AdminGroupCog


class WelcomeCog(AdminGroupCog):
    group = app_commands.Group(name="welcome", description="Configure welcome messages",
                               default_permissions=ADMIN, guild_only=True)

    async def _modal(self, interaction, *keys: str) -> None:
        await interaction.response.send_modal(
            await text_modal(self.service, interaction.guild_id, "welcome", keys))

    @group.command(name="setup", description="Open the guided setup panel")
    async def setup_panel(self, interaction: discord.Interaction):
        await self.open_setup(interaction, "welcome")

    @group.command(description="Choose the welcome channel")
    async def channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.save_channel(interaction, "welcome", channel)

    @group.command(description="Edit the message above the embed")
    async def message(self, interaction: discord.Interaction):
        await self._modal(interaction, "content")

    @group.command(description="Edit the embed title")
    async def title(self, interaction: discord.Interaction):
        await self._modal(interaction, "title")

    @group.command(description="Edit the embed description")
    async def description(self, interaction: discord.Interaction):
        await self._modal(interaction, "description")

    @group.command(description="Edit the footer text")
    async def footer(self, interaction: discord.Interaction):
        await self._modal(interaction, "footer_text")

    @group.command(description="Set the embed color")
    @app_commands.describe(hex_color="For example #F2A65A")
    async def color(self, interaction: discord.Interaction, hex_color: app_commands.Range[str, 6, 7]):
        value = validation.color(hex_color)
        await panels.set_value(self.service, interaction.guild_id, "welcome", "embed_color", value)
        await reply(interaction, f"✅ Embed color set to `{value}`.")

    @group.command(description="Design the banner image")
    @app_commands.describe(background="Upload a background image",
                           design="Import a design JSON exported from the studio")
    async def banner(self, interaction: discord.Interaction,
                     background: Optional[discord.Attachment] = None,
                     design: Optional[discord.Attachment] = None):
        await self.run_banner(interaction, "welcome", background, design)

    @group.command(description="Set the banner logo (default: server icon)")
    @app_commands.describe(image="Upload a logo", remove="Go back to the server icon")
    async def logo(self, interaction: discord.Interaction,
                   image: Optional[discord.Attachment] = None, remove: bool = False):
        if remove:
            await self.service.repo.set_asset(interaction.guild_id, "welcome_logo", None)
            await reply(interaction, "✅ Custom logo removed; the server icon will be used.")
        elif image:
            await interaction.response.defer(ephemeral=True, thinking=True)
            await self.upload(interaction, "welcome", "logo", image)
            await reply(interaction, "✅ Logo saved.")
        else:
            await reply(interaction, "Attach an `image`, or set `remove` to True.")

    @group.command(description="Show or hide parts of the message")
    async def elements(self, interaction: discord.Interaction):
        current = (await self.service.repo.get_settings(interaction.guild_id))["welcome"]["elements"]
        await reply(interaction, "Selected items are shown:",
                    view=panels.ElementsView(self.service, interaction.user.id,
                                             interaction.guild_id, "welcome", current))

    @group.command(description="Configure the private welcome message (DM)")
    async def dm(self, interaction: discord.Interaction):
        await panels.open_dm_panel(self.service, interaction)

    @group.command(description="Preview the welcome message")
    @app_commands.describe(post="Post it in the welcome channel instead of a private preview")
    async def test(self, interaction: discord.Interaction, post: bool = False):
        await self.run_test(interaction, "welcome", post)

    @group.command(description="View settings, or change time zone, date format and bot handling")
    @app_commands.describe(timezone="IANA name, e.g. Africa/Casablanca", ignore_bots="Skip bot accounts",
                           date_format="How dates are written")
    @app_commands.choices(date_format=[
        app_commands.Choice(name="31/12/2026", value="%d/%m/%Y"),
        app_commands.Choice(name="12/31/2026", value="%m/%d/%Y"),
        app_commands.Choice(name="2026-12-31", value="%Y-%m-%d")])
    async def settings(self, interaction: discord.Interaction, timezone: Optional[str] = None,
                       ignore_bots: Optional[bool] = None,
                       date_format: Optional[app_commands.Choice[str]] = None):
        changes = {}
        if timezone is not None:
            changes["timezone"] = validation.timezone_name(timezone)
        if ignore_bots is not None:
            changes["ignore_bots"] = ignore_bots
        if date_format is not None:
            changes["date_format"] = date_format.value
        repo = self.service.repo
        data = (await repo.update_settings(interaction.guild_id, lambda s: s.update(changes))
                if changes else await repo.get_settings(interaction.guild_id))

        embed = discord.Embed(title="Settings", color=discord.Color.blurple())
        for kind in ("welcome", "goodbye"):
            section = data[kind]
            hidden = [ELEMENTS[k] for k, v in section["elements"].items() if not v]
            images = [n for n in ("background", "logo")
                      if await repo.get_asset(interaction.guild_id, f"{kind}_{n}")]
            embed.add_field(name=kind.title(), inline=False, value=(
                f"Status: {'enabled' if section['enabled'] else 'disabled'}\n"
                f"Channel: {'<#%s>' % section['channel_id'] if section['channel_id'] else 'not set'}\n"
                f"Color: `{section['embed_color']}` · Banner: "
                f"{section['banner']['width']}×{section['banner']['height']}\n"
                f"Uploaded images: {', '.join(images) or 'none'}\n"
                f"Hidden: {', '.join(hidden) or 'nothing'}")[:1024])
        embed.add_field(name="Welcome DM", inline=False, value=(
            f"{'enabled' if data['dm']['enabled'] else 'disabled'}, {len(data['dm']['links'])} link(s)"))
        embed.add_field(name="General", inline=False, value=(
            f"Time zone: {data['timezone']} · Date format: {data['date_format']} · "
            f"Bots ignored: {data['ignore_bots']}"))
        embed.add_field(name="Placeholders", value=placeholders.help_lines()[:1024], inline=False)
        await reply(interaction, embed=embed)

    @group.command(description="Enable or disable welcome messages")
    async def toggle(self, interaction: discord.Interaction, enabled: Optional[bool] = None):
        await reply(interaction, await panels.toggle(
            self.service, interaction.guild_id, "welcome", enabled))
