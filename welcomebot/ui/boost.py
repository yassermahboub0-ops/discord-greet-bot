"""Panels, modal and actions for the boost system."""
from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from ..config.boost import IMAGE_MODES
from ..utils import validation
from .base import AdminView, FormModal, reply

if TYPE_CHECKING:
    from ..handlers.boost import BoostService


async def save(service: "BoostService", guild_id: int, **changes) -> dict:
    return await service.repo.update_boost_settings(guild_id, lambda s: s.update(changes))


async def set_channel(service, guild: discord.Guild, channel_id: int) -> str:
    await save(service, guild.id, channel_id=channel_id)
    text = f"✅ Boost channel set to <#{channel_id}>."
    channel = guild.get_channel(channel_id)
    if channel is not None:
        perms = channel.permissions_for(guild.me)
        missing = [label for flag, label in (
            ("view_channel", "View Channel"), ("send_messages", "Send Messages"),
            ("embed_links", "Embed Links"), ("attach_files", "Attach Files"))
            if not getattr(perms, flag)]
        if missing:
            text += f"\n⚠️ I am missing: {', '.join(missing)}."
    return text


async def toggle(service, guild_id: int, value: bool | None = None) -> str:
    settings = await service.repo.update_boost_settings(
        guild_id, lambda s: s.__setitem__("enabled", not s["enabled"] if value is None else value))
    text = f"Boost notifications are now **{'enabled' if settings['enabled'] else 'disabled'}**."
    if settings["enabled"] and not settings["channel_id"]:
        text += " Set a channel with `/boost channel`, or nothing will be sent."
    return text


async def message_modal(service, guild_id: int) -> FormModal:
    current = await service.repo.get_boost_settings(guild_id)

    async def submit(interaction, values):
        await save(service, guild_id, **values)
        await reply(interaction, "✅ Saved. Use `/boost test` to preview it.")

    hint = "{user} {username} {server} {boost_count} {boost_level}"
    return FormModal("Boost message", [
        ("content", "Text above the embed (pings)", current["content"],
         {"max_length": 2000, "long": True, "placeholder": "Optional, e.g. {user}"}),
        ("title", "Embed title", current["title"], {"max_length": 256}),
        ("description", "Embed description", current["description"],
         {"max_length": 4000, "long": True, "placeholder": hint}),
    ], submit)


def color_modal(service, guild_id: int, current: str) -> FormModal:
    async def submit(interaction, values):
        await save(service, guild_id, embed_color=validation.color(values["embed_color"]))
        await reply(interaction, "✅ Color saved.")

    return FormModal("Boost color", [("embed_color", "Embed color (hex)", current,
                                      {"max_length": 7, "required": True})], submit)


async def preview(service, interaction: discord.Interaction, post: bool = False) -> None:
    await interaction.response.defer(ephemeral=True, thinking=True)
    settings = await service.repo.get_boost_settings(interaction.guild_id)
    if post:
        problem = await service.send(interaction.user, settings)
        await reply(interaction, f"⚠️ {problem}" if problem else "✅ Test posted in the boost channel.")
    else:
        await reply(interaction, **await service.compose(interaction.user, settings))


async def summary(service, guild_id: int) -> discord.Embed:
    s = await service.repo.get_boost_settings(guild_id)
    uploaded = await service.repo.get_asset(guild_id, "boost_image") is not None
    embed = discord.Embed(title="Boost settings", color=discord.Color.from_str(s["embed_color"]))
    embed.add_field(name="Status", value="enabled" if s["enabled"] else "disabled")
    embed.add_field(name="Channel", value=f"<#{s['channel_id']}>" if s["channel_id"] else "not set")
    embed.add_field(name="Color", value=f"`{s['embed_color']}`")
    embed.add_field(name="Image", inline=False, value=(
        f"{IMAGE_MODES[s['image_mode']]} · custom image {'uploaded' if uploaded else 'not uploaded'}"))
    embed.add_field(name="Title", value=s["title"][:1024] or "(none)", inline=False)
    embed.add_field(name="Description", value=s["description"][:1024] or "(none)", inline=False)
    embed.add_field(name="Text above embed", value=s["content"][:1024] or "(none)", inline=False)
    return embed


class ImageSelect(discord.ui.Select):
    def __init__(self, service, guild_id: int, current: str, row: int = 0):
        self.service, self.guild_id = service, guild_id
        super().__init__(placeholder="Choose the image layout", row=row, options=[
            discord.SelectOption(label=label, value=key, default=key == current)
            for key, label in IMAGE_MODES.items()])

    async def callback(self, interaction):
        mode = self.values[0]
        await save(self.service, self.guild_id, image_mode=mode)
        for option in self.options:
            option.default = option.value == mode
        text = f"✅ {IMAGE_MODES[mode]}."
        if "custom" in mode and not await self.service.repo.get_asset(self.guild_id, "boost_image"):
            text += " Upload one with `/boost image upload:`; until then the avatar is used."
        await reply(interaction, text)


class ImageView(AdminView):
    def __init__(self, service, owner_id: int, guild_id: int, current: str):
        super().__init__(owner_id)
        self.service, self.guild_id = service, guild_id
        self.add_item(ImageSelect(service, guild_id, current))

    @discord.ui.button(label="Delete uploaded image", style=discord.ButtonStyle.danger, row=1)
    async def remove(self, interaction, button):
        await self.service.repo.set_asset(self.guild_id, "boost_image", None)
        await save(self.service, self.guild_id, image_mode="avatar")
        await reply(interaction, "✅ Image deleted. The member avatar is used.")


async def open_image_panel(service, interaction, note: str = "") -> None:
    current = (await service.repo.get_boost_settings(interaction.guild_id))["image_mode"]
    await reply(interaction, f"{note}**Boost image**",
                view=ImageView(service, interaction.user.id, interaction.guild_id, current))


class BoostSetupView(AdminView):
    def __init__(self, service: "BoostService", owner_id: int, guild_id: int, settings: dict):
        super().__init__(owner_id)
        self.service, self.guild_id = service, guild_id
        self.add_item(ImageSelect(service, guild_id, settings["image_mode"], row=1))

    @discord.ui.select(cls=discord.ui.ChannelSelect, row=0, placeholder="Choose the boost channel",
                       channel_types=[discord.ChannelType.text, discord.ChannelType.news])
    async def channel(self, interaction, select):
        await reply(interaction, await set_channel(
            self.service, interaction.guild, select.values[0].id))

    @discord.ui.button(label="Edit message", style=discord.ButtonStyle.primary, row=2)
    async def edit(self, interaction, button):
        await interaction.response.send_modal(await message_modal(self.service, self.guild_id))

    @discord.ui.button(label="Color", row=2)
    async def color(self, interaction, button):
        current = (await self.service.repo.get_boost_settings(self.guild_id))["embed_color"]
        await interaction.response.send_modal(color_modal(self.service, self.guild_id, current))

    @discord.ui.button(label="Preview", row=2)
    async def show(self, interaction, button):
        await preview(self.service, interaction)

    @discord.ui.button(label="Enable / disable", style=discord.ButtonStyle.success, row=2)
    async def switch(self, interaction, button):
        await reply(interaction, await toggle(self.service, self.guild_id))


async def open_setup(service, interaction) -> None:
    s = await service.repo.get_boost_settings(interaction.guild_id)
    channel = f"<#{s['channel_id']}>" if s["channel_id"] else "not set"
    await reply(interaction,
                f"**Boost setup**\nStatus: {'✅ enabled' if s['enabled'] else '⛔ disabled'} · "
                f"Channel: {channel}\n1. Pick a channel  2. Adjust the design  3. Preview  4. Enable",
                view=BoostSetupView(service, interaction.user.id, interaction.guild_id, s))
