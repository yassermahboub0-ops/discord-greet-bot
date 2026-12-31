"""Button / select panels for setup, element toggles, DMs and the banner studio."""
from __future__ import annotations

import io
import json
from typing import TYPE_CHECKING

import discord

from ..config.settings import ELEMENTS, LAYERS, TEXT_LAYERS, default_banner, load_settings
from ..imaging import fonts, renderer
from ..utils import validation
from .base import AdminView, FormModal, reply
from .forms import dm_modal, text_modal

if TYPE_CHECKING:
    from ..handlers.service import MessageService


async def set_value(service, guild_id: int, kind: str, key: str, value) -> None:
    await service.repo.update_settings(guild_id, lambda s: s[kind].__setitem__(key, value))


async def send_preview(service: "MessageService", interaction: discord.Interaction, kind: str) -> None:
    """Ephemeral preview of the real message, using the caller as the member."""
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=True, thinking=True)
    settings = await service.repo.get_settings(interaction.guild_id)
    message = await service.compose(kind, interaction.user, interaction.guild, settings)
    if message.empty:
        await reply(interaction, "Every message element is disabled, so there is nothing to show.")
    else:
        await reply(interaction, **message.kwargs())


class ElementsSelect(discord.ui.Select):
    def __init__(self, service, guild_id: int, kind: str, current: dict[str, bool], row: int = 0):
        self.service, self.guild_id, self.kind = service, guild_id, kind
        super().__init__(
            placeholder="Choose which elements are shown", min_values=0, max_values=len(ELEMENTS),
            row=row, options=[discord.SelectOption(label=label, value=key, default=current[key])
                              for key, label in ELEMENTS.items()])

    async def callback(self, interaction: discord.Interaction) -> None:
        chosen = set(self.values)
        await set_value(self.service, self.guild_id, self.kind, "elements",
                        {key: key in chosen for key in ELEMENTS})
        for option in self.options:
            option.default = option.value in chosen
        await reply(interaction, f"✅ {len(chosen)} of {len(ELEMENTS)} elements enabled.")


class ElementsView(AdminView):
    def __init__(self, service, owner_id, guild_id, kind, current):
        super().__init__(owner_id)
        self.add_item(ElementsSelect(service, guild_id, kind, current))


class SetupView(AdminView):
    """Main control panel for /welcome setup and /goodbye setup."""

    def __init__(self, service: "MessageService", owner_id: int, guild_id: int, kind: str,
                 settings: dict):
        super().__init__(owner_id)
        self.service, self.guild_id, self.kind = service, guild_id, kind
        self.add_item(ElementsSelect(service, guild_id, kind, settings[kind]["elements"], row=1))
        if kind != "welcome":
            self.remove_item(self.dm)

    @discord.ui.select(cls=discord.ui.ChannelSelect, row=0, placeholder="Choose the channel",
                       channel_types=[discord.ChannelType.text, discord.ChannelType.news])
    async def channel(self, interaction, select):
        await set_value(self.service, self.guild_id, self.kind, "channel_id", select.values[0].id)
        await reply(interaction, f"✅ Channel set to <#{select.values[0].id}>.")

    @discord.ui.button(label="Message & embed", style=discord.ButtonStyle.primary, row=2)
    async def texts(self, interaction, button):
        await interaction.response.send_modal(await text_modal(
            self.service, self.guild_id, self.kind, ("content", "title", "description")))

    @discord.ui.button(label="Footer & color", row=2)
    async def style(self, interaction, button):
        await interaction.response.send_modal(await text_modal(
            self.service, self.guild_id, self.kind, ("footer_text", "embed_color")))

    @discord.ui.button(label="Banner studio", row=2)
    async def studio(self, interaction, button):
        await open_studio(self.service, interaction, self.kind)

    @discord.ui.button(label="Welcome DM", row=2)
    async def dm(self, interaction, button):
        await open_dm_panel(self.service, interaction)

    @discord.ui.button(label="Preview", style=discord.ButtonStyle.secondary, row=3)
    async def preview(self, interaction, button):
        await send_preview(self.service, interaction, self.kind)

    @discord.ui.button(label="Enable / disable", style=discord.ButtonStyle.success, row=3)
    async def toggle(self, interaction, button):
        await reply(interaction, await toggle(self.service, self.guild_id, self.kind))


async def toggle(service, guild_id: int, kind: str, value: bool | None = None) -> str:
    def mutate(s):
        s[kind]["enabled"] = (not s[kind]["enabled"]) if value is None else value
    settings = await service.repo.update_settings(guild_id, mutate)
    section = settings[kind]
    text = f"{kind.title()} messages are now **{'enabled' if section['enabled'] else 'disabled'}**."
    if section["enabled"] and not section["channel_id"]:
        text += f" Set a channel with `/{kind} channel`, or nothing will be sent."
    return text


class DMView(AdminView):
    def __init__(self, service, owner_id, guild_id):
        super().__init__(owner_id)
        self.service, self.guild_id = service, guild_id

    @discord.ui.button(label="Enable / disable", style=discord.ButtonStyle.success)
    async def toggle_dm(self, interaction, button):
        settings = await self.service.repo.update_settings(
            self.guild_id, lambda s: s["dm"].__setitem__("enabled", not s["dm"]["enabled"]))
        state = "enabled" if settings["dm"]["enabled"] else "disabled"
        await reply(interaction, f"✅ Welcome DMs are now **{state}**.")

    @discord.ui.button(label="Edit message & links", style=discord.ButtonStyle.primary)
    async def edit(self, interaction, button):
        await interaction.response.send_modal(await dm_modal(self.service, self.guild_id))

    @discord.ui.button(label="Send me a test")
    async def test(self, interaction, button):
        await interaction.response.defer(ephemeral=True, thinking=True)
        settings = await self.service.repo.get_settings(self.guild_id)
        ok = await self.service.send_dm(interaction.user, interaction.guild, settings)
        await reply(interaction, "✅ Sent. Check your DMs." if ok else
                    "❌ I could not DM you. Allow direct messages from server members and retry.")


async def open_dm_panel(service, interaction: discord.Interaction) -> None:
    dm = (await service.repo.get_settings(interaction.guild_id))["dm"]
    await reply(interaction, f"**Welcome DM** is {'enabled' if dm['enabled'] else 'disabled'}, "
                             f"with {len(dm['links'])} link(s).",
                view=DMView(service, interaction.user.id, interaction.guild_id))


# --------------------------------------------------------------------------
# Banner studio

_IMPORT_RANGES = {"width": (renderer.MIN_SIZE[0], renderer.MAX_SIZE[0]),
                  "height": (renderer.MIN_SIZE[1], renderer.MAX_SIZE[1])}


class StudioView(AdminView):
    def __init__(self, service: "MessageService", owner_id: int, guild_id: int, kind: str):
        super().__init__(owner_id)
        self.service, self.guild_id, self.kind = service, guild_id, kind
        self.layer = "heading"
        self.font_select.options = [discord.SelectOption(label=n, value=n)
                                    for n in list(fonts.available_fonts())[:25]]

    async def _design(self) -> dict:
        return (await self.service.repo.get_settings(self.guild_id))[self.kind]["banner"]

    async def _edit(self, mutate) -> None:
        await self.service.repo.update_settings(self.guild_id, lambda s: mutate(s[self.kind]["banner"]))

    @discord.ui.select(row=0, placeholder="1. Pick a layer to edit (current: heading)",
                       options=[discord.SelectOption(label=n.replace("_", " ").title(), value=n)
                                for n in LAYERS])
    async def layer_select(self, interaction, select):
        self.layer = select.values[0]
        await reply(interaction, f"Editing the **{self.layer.replace('_', ' ')}** layer.")

    @discord.ui.select(row=1, placeholder="Font for the selected text layer",
                       options=[discord.SelectOption(label="…")])
    async def font_select(self, interaction, select):
        if self.layer not in TEXT_LAYERS:
            raise ValueError("Pick a text layer first.")
        layer, font = self.layer, select.values[0]
        await self._edit(lambda d: d["layers"][layer].__setitem__("font", font))
        await reply(interaction, f"✅ Font of **{layer}** set to {font}.")

    @discord.ui.button(label="Edit layer", style=discord.ButtonStyle.primary, row=2)
    async def edit_layer(self, interaction, button):
        name = self.layer
        layer = (await self._design())["layers"][name]
        is_text = name in TEXT_LAYERS
        fields = [("pos", "Position x, y (percent 0-100)", f"{layer['x']:g}, {layer['y']:g}", {}),
                  ("size", "Size in px", f"{layer['size']:g}", {})]
        if is_text:
            fields = [("text", "Text (placeholders allowed)", layer["text"], {"max_length": 200}),
                      *fields,
                      ("color", "Color (hex)", layer["color"], {}),
                      ("layout", "Alignment, max width %", f"{layer['align']}, {layer['max_width']:g}",
                       {"placeholder": "left / center / right, 90"})]
        else:
            fields += [("shape", "Shape: circle, rounded or square", layer["shape"], {}),
                       ("border", "Border width, color",
                        f"{layer['border_width']:g}, {layer['border_color']}", {})]

        async def submit(inter, values):
            changes = {}
            changes["x"], changes["y"] = validation.pair(values["pos"], 0, 100, "Position")
            changes["size"] = int(validation.number(values["size"], 8, 600, "Size"))
            if is_text:
                align, _, width = values["layout"].partition(",")
                align = align.strip().lower()
                if align not in ("left", "center", "right"):
                    raise ValueError("Alignment must be left, center or right.")
                changes.update(text=values["text"], align=align,
                               color=validation.color(values["color"]),
                               max_width=validation.number(width or "90", 5, 100, "Max width"))
            else:
                shape = values["shape"].strip().lower()
                if shape not in ("circle", "rounded", "square"):
                    raise ValueError("Shape must be circle, rounded or square.")
                width, _, color = values["border"].partition(",")
                changes.update(shape=shape, border_color=validation.color(color),
                               border_width=int(validation.number(width, 0, 60, "Border width")))
            if name == "logo" and (changes["x"], changes["y"]) != (layer["x"], layer["y"]):
                changes["in_badge"] = False      # moved by hand: leave the badge
            await self._edit(lambda d: d["layers"][name].update(changes))
            await reply(inter, f"✅ **{name}** updated.")

        await interaction.response.send_modal(FormModal(f"Layer: {name}", fields, submit))

    @discord.ui.button(label="Show / hide layer", row=2)
    async def toggle_layer(self, interaction, button):
        name = self.layer
        await self._edit(lambda d: d["layers"][name].__setitem__(
            "enabled", not d["layers"][name]["enabled"]))
        state = (await self._design())["layers"][name]["enabled"]
        await reply(interaction, f"✅ **{name}** is now {'visible' if state else 'hidden'}.")

    @discord.ui.button(label="Canvas & colors", row=2)
    async def canvas(self, interaction, button):
        d = await self._design()

        async def submit(inter, values):
            width, height = validation.pair(values["size"], 200, 1920, "Size")
            if not (400 <= width <= 1920 and 200 <= height <= 1080):
                raise ValueError("Width must be 400-1920 and height 200-1080.")
            first, _, second = values["bg"].partition(",")
            overlay_color, _, opacity = values["overlay"].partition(",")
            accent, _, frame = values["accent"].partition(",")
            changes = dict(
                width=int(width), height=int(height),
                background_color=validation.color(first),
                background_color_2=validation.color(second or first),
                overlay_color=validation.color(overlay_color),
                overlay_opacity=int(validation.number(opacity or "0", 0, 100, "Overlay opacity")),
                accent_color=validation.color(accent),
                frame=frame.strip().lower() not in ("off", "no", "false"))
            await self._edit(lambda design: design.update(changes))
            await reply(inter, "✅ Canvas updated.")

        await interaction.response.send_modal(FormModal("Canvas & colors", [
            ("size", "Width, height (px)", f"{d['width']}, {d['height']}", {}),
            ("bg", "Background gradient: color, color", f"{d['background_color']}, {d['background_color_2']}", {}),
            ("overlay", "Overlay color, opacity %", f"{d['overlay_color']}, {d['overlay_opacity']}", {}),
            ("accent", "Frame color, on/off", f"{d['accent_color']}, {'on' if d['frame'] else 'off'}", {}),
        ], submit))

    @discord.ui.button(label="Preview", style=discord.ButtonStyle.success, row=3)
    async def preview(self, interaction, button):
        await interaction.response.defer(ephemeral=True, thinking=True)
        settings = await self.service.repo.get_settings(self.guild_id)
        image = await self.service.banner(self.kind, interaction.user, interaction.guild, settings)
        if image is None:
            raise ValueError("The banner could not be rendered. Check the logs.")
        await reply(interaction, file=discord.File(io.BytesIO(image), "preview.png"))

    @discord.ui.button(label="Export design", row=3)
    async def export(self, interaction, button):
        data = json.dumps(await self._design(), indent=2, ensure_ascii=False).encode()
        await reply(interaction, "Import it with the `design` option of the banner command.",
                    file=discord.File(io.BytesIO(data), f"{self.kind}-banner.json"))

    @discord.ui.button(label="Remove background", row=4)
    async def remove_background(self, interaction, button):
        await self.service.repo.set_asset(self.guild_id, f"{self.kind}_background", None)
        await reply(interaction, "✅ Uploaded background removed.")

    @discord.ui.button(label="GREET art / gradient", row=4)
    async def art(self, interaction, button):
        await self._edit(lambda d: d.__setitem__("art", not d["art"]))
        art = (await self._design())["art"]
        await reply(interaction, f"✅ Background: **{'GREET art' if art else 'color gradient'}** "
                                 "(an uploaded image takes priority).")

    @discord.ui.button(label="Reset design", style=discord.ButtonStyle.danger, row=4)
    async def reset(self, interaction, button):
        await set_value(self.service, self.guild_id, self.kind, "banner", default_banner(self.kind))
        await reply(interaction, "✅ Default design restored (uploaded images are kept).")


def parse_design(data: bytes, kind: str) -> dict:
    """Load an exported design.  Unknown keys and wrong types are ignored."""
    if len(data) > 32_000:
        raise ValueError("Design files must be under 32 KB.")
    try:
        raw = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("That is not a valid design JSON file.") from None
    if not isinstance(raw, dict) or "layers" not in raw:
        raise ValueError("That JSON file is not a banner design.")
    design = load_settings({kind: {"banner": raw}})[kind]["banner"]
    for key, (low, high) in _IMPORT_RANGES.items():
        design[key] = int(max(low, min(high, design[key])))
    for name, layer in design["layers"].items():
        layer["x"] = max(0.0, min(100.0, layer["x"]))
        layer["y"] = max(0.0, min(100.0, layer["y"]))
        layer["size"] = int(max(8, min(600, layer["size"])))
        if "text" in layer:
            layer["text"] = layer["text"][:200]
    return design


async def open_studio(service, interaction: discord.Interaction, kind: str, note: str = "") -> None:
    await reply(interaction,
                f"{note}**{kind.title()} banner studio**\nPick a layer, then edit it. Positions are "
                "percentages, so a design survives a change of image size.",
                view=StudioView(service, interaction.user.id, interaction.guild_id, kind))
