"""Text-editing modals shared by slash commands and panels."""
from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from ..utils import validation
from .base import FormModal, reply

if TYPE_CHECKING:
    from ..handlers.service import MessageService

LABELS = {"content": "Message above the embed", "title": "Embed title",
          "description": "Embed description", "footer_text": "Custom footer text",
          "embed_color": "Embed color (hex)"}
LIMITS = {"content": 2000, "title": 256, "description": 4000, "footer_text": 1000, "embed_color": 7}


async def text_modal(service: "MessageService", guild_id: int, kind: str,
                     keys: tuple[str, ...]) -> FormModal:
    section = (await service.repo.get_settings(guild_id))[kind]

    async def submit(interaction: discord.Interaction, values: dict[str, str]) -> None:
        if "embed_color" in values:
            values["embed_color"] = validation.color(values["embed_color"])
        await service.repo.update_settings(guild_id, lambda s: s[kind].update(values))
        await reply(interaction, f"✅ Saved. Use `/{kind} test` to preview it.")

    fields = [(k, LABELS[k], section[k],
               {"max_length": LIMITS[k], "long": k in ("content", "description"),
                "placeholder": "Placeholders: {user} {server} {member_count}…"
                if k != "embed_color" else "#F2A65A"})
              for k in keys]
    return FormModal(f"{kind.title()} text", fields, submit)


async def dm_modal(service: "MessageService", guild_id: int) -> FormModal:
    dm = (await service.repo.get_settings(guild_id))["dm"]

    async def submit(interaction: discord.Interaction, values: dict[str, str]) -> None:
        links = validation.links(values["links"])
        await service.repo.update_settings(
            guild_id, lambda s: s["dm"].update(content=values["content"], links=links))
        await reply(interaction, "✅ DM saved. Use the **Send me a test** button to preview it.")

    current = "\n".join(f"{l['label']} | {l['url']}" for l in dm["links"])
    return FormModal("Welcome DM", [
        ("content", "DM message", dm["content"], {"max_length": 2000, "long": True}),
        ("links", "Links, one per line: Label | https://…", current,
         {"max_length": 3000, "long": True, "placeholder": "Rules | https://discord.com/channels/…"}),
    ], submit)
