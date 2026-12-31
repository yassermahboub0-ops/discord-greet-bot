"""Shared permission checks and error handling for commands, views and modals."""
from __future__ import annotations

import logging
from typing import Awaitable, Callable

import discord

log = logging.getLogger(__name__)


def is_admin(interaction: discord.Interaction) -> bool:
    return interaction.guild is not None and interaction.permissions.manage_guild


async def reply(interaction: discord.Interaction, text: str | None = None, **kwargs) -> None:
    """Ephemeral answer that works before or after the first response."""
    if text is not None:
        kwargs["content"] = text
    kwargs.setdefault("allowed_mentions", discord.AllowedMentions.none())
    send = (interaction.followup.send if interaction.response.is_done()
            else interaction.response.send_message)
    await send(ephemeral=True, **kwargs)


async def deny(interaction: discord.Interaction) -> None:
    await reply(interaction, "You need the **Manage Server** permission to do that.")


async def report_error(interaction: discord.Interaction, error: BaseException) -> None:
    original = getattr(error, "original", error)
    if isinstance(original, ValueError):       # validation messages are user-facing
        message = f"❌ {original}"
    else:
        log.error("Interaction failed (guild %s)", interaction.guild_id, exc_info=original)
        message = "❌ Something went wrong. The error has been logged."
    try:
        await reply(interaction, message)
    except discord.HTTPException:
        log.warning("Could not report an error to the user")


class AdminView(discord.ui.View):
    def __init__(self, owner_id: int):
        super().__init__(timeout=600)
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id and is_admin(interaction):
            return True
        await deny(interaction)
        return False

    async def on_error(self, interaction, error, item) -> None:
        await report_error(interaction, error)


Submit = Callable[[discord.Interaction, dict[str, str]], Awaitable[None]]


class FormModal(discord.ui.Modal):
    """A modal built from ``(key, label, current_value, options)`` tuples."""

    def __init__(self, title: str, fields: list[tuple[str, str, str, dict]], submit: Submit):
        super().__init__(title=title[:45], timeout=900)
        self._submit = submit
        self.inputs: dict[str, discord.ui.TextInput] = {}
        for key, label, current, options in fields:
            limit = options.get("max_length", 200)
            item = discord.ui.TextInput(
                label=label[:45], default=current[:limit] or None, max_length=limit,
                required=options.get("required", False),
                placeholder=options.get("placeholder"),
                style=discord.TextStyle.paragraph if options.get("long") else discord.TextStyle.short)
            self.inputs[key] = item
            self.add_item(item)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if is_admin(interaction):
            return True
        await deny(interaction)
        return False

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self._submit(interaction, {k: str(v.value) for k, v in self.inputs.items()})

    async def on_error(self, interaction, error) -> None:
        await report_error(interaction, error)
