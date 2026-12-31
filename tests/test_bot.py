"""End-to-end through the real command tree, views, modals and events."""
import discord

from conftest import png, text_of, user_payload
from welcomebot.ui import forms, panels

WELCOME = {"setup", "channel", "message", "title", "description", "banner", "logo", "color",
           "footer", "elements", "test", "settings", "toggle", "dm"}
GOODBYE = {"setup", "channel", "message", "banner", "test", "toggle"}


def test_command_registration(run):
    async def scenario(h):
        tree = {c.name: c for c in h.bot.tree.get_commands()}
        assert {c.name for c in tree["welcome"].commands} == WELCOME
        assert {c.name for c in tree["goodbye"].commands} == GOODBYE
        for group in tree.values():
            payload = group.to_dict(h.bot.tree)
            assert payload["default_member_permissions"] == discord.Permissions(manage_guild=True).value
            assert group.guild_only
    run(scenario)


def test_every_command_runs_and_non_admins_are_refused(run):
    async def scenario(h):
        guild, channel = h.guild(1, "Nova")
        options = {"channel": {"channel": (7, str(channel))}, "color": {"hex_color": (3, "#123456")}}
        for group, names in (("welcome", WELCOME), ("goodbye", GOODBYE)):
            for name in sorted(names):
                out = await h.command(guild, group, name, options.get(name))
                assert out, f"/{group} {name} did not respond"
                assert "Something went wrong" not in text_of(out), f"/{group} {name}"
                denied = await h.command(guild, group, name, options.get(name), perms="0")
                assert "Manage Server" in text_of(denied), f"/{group} {name} allowed a non-admin"
        settings = await h.repo.get_settings(1)
        assert settings["welcome"]["embed_color"] == "#123456"
        assert settings["welcome"]["channel_id"] == channel
    run(scenario)


def test_bad_input_is_reported(run):
    async def scenario(h):
        guild, _ = h.guild(1, "V")
        assert "not a hex color" in text_of(await h.command(guild, "welcome", "color", {"hex_color": (3, "zzzzzz")}))
        assert "Unknown time zone" in text_of(await h.command(guild, "welcome", "settings", {"timezone": (3, "Mars")}))
    run(scenario)


def test_join_leave_dm_and_multi_server(run):
    async def scenario(h):
        a, channel_a = h.guild(1, "Alpha", 142)
        b, channel_b = h.guild(2, "Beta", 7)
        for guild, channel, title in ((a, channel_a, "A {server}"), (b, channel_b, "B {member_count}")):
            await h.repo.update_settings(guild.id, lambda s: (
                s["welcome"].update(enabled=True, channel_id=channel, title=title,
                                    content="{user} hi @everyone"),
                s["goodbye"].update(enabled=True, channel_id=channel),
                s["dm"].update(enabled=True, links=[{"label": "Rules", "url": "https://example.com"}])))
        member = h.member(a)
        await h.service.member_joined(member)
        await h.service.member_joined(h.member(b))
        first, second = h.sent
        assert first["channel"] == channel_a and second["channel"] == channel_b
        assert first["body"]["embeds"][0]["title"] == "A Alpha"
        assert second["body"]["embeds"][0]["title"] == "B 7"
        assert first["body"]["content"].startswith(f"<@{member.id}>")
        mentions = first["body"]["allowed_mentions"]
        assert mentions["parse"] == [] and mentions["users"] == [member.id]
        embed = first["body"]["embeds"][0]
        assert embed["image"]["url"] == "attachment://banner.png" and first["files"]
        assert f"User ID: {member.id}" in embed["footer"]["text"]
        assert [f["name"] for f in embed["fields"]] == ["Account Created", "Member Count"]
        assert len(h.dms) == 2 and h.dms[0]["body"]["components"]

        h.sent.clear()
        await h.service.member_left(member, a)
        assert h.sent[0]["channel"] == channel_a and "has left" in h.sent[0]["body"]["embeds"][0]["description"]

        h.dm_closed = True                       # closed DMs must not break anything
        h.sent.clear()
        await h.service.member_joined(h.member(a, "closed"))
        assert len(h.sent) == 1

        h.sent.clear()                           # bots are ignored by default
        await h.service.member_joined(h.member(a, "robot", bot=True))
        assert not h.sent
    run(scenario)


def test_events_dispatch(run):
    async def scenario(h):
        guild, channel = h.guild(1, "V")
        await h.repo.update_settings(1, lambda s: s["goodbye"].update(enabled=True, channel_id=channel))
        cog = h.bot.get_cog("MemberEvents")
        payload = discord.RawMemberRemoveEvent.__new__(discord.RawMemberRemoveEvent)
        payload.guild_id, payload.user = 1, discord.User(state=h.bot._connection, data=user_payload(55))
        await cog.on_raw_member_remove(payload)
        assert len(h.sent) == 1
    run(scenario)


def test_missing_channel_permissions_and_elements(run):
    async def scenario(h):
        perms = discord.Permissions(view_channel=True, send_messages=True, embed_links=True)
        guild, channel = h.guild(1, "V", bot_perms=perms.value)
        settings = await h.repo.update_settings(1, lambda s: s["welcome"].update(channel_id=channel))
        problem = await h.service.send("welcome", h.member(guild), guild, settings)
        assert "Attach Files" in problem and not h.sent[0]["files"]
        assert "image" not in h.sent[0]["body"]["embeds"][0]

        settings = await h.repo.update_settings(1, lambda s: s["welcome"]["elements"].update(
            {k: False for k in s["welcome"]["elements"]}))
        assert "disabled" in await h.service.send("welcome", h.member(guild), guild, settings)
        settings = await h.repo.update_settings(1, lambda s: s["welcome"].update(channel_id=12345))
        assert "deleted" in await h.service.send("welcome", h.member(guild), guild, settings)
    run(scenario)


def test_uploads(run):
    async def scenario(h):
        guild, _ = h.guild(1, "V")

        async def read(self, **kw):
            return png(size=(2500, 900))
        h.monkeypatch.setattr(discord.Attachment, "read", read)
        attachment = {"9": {"id": "9", "filename": "a.png", "size": 1000, "url": "u", "proxy_url": "u"}}
        out = await h.command(guild, "welcome", "logo", {"image": (11, "9")}, attachments=attachment)
        assert "Logo saved" in text_of(out)
        out = await h.command(guild, "goodbye", "banner", {"background": (11, "9")}, attachments=attachment)
        assert "Background saved" in text_of(out)
        assert await h.repo.get_asset(1, "welcome_logo") and await h.repo.get_asset(1, "goodbye_background")
        assert await h.repo.get_asset(1, "welcome_background") is None
    run(scenario)


def test_panels_and_modals(run):
    async def scenario(h):
        guild, _ = h.guild(1, "V")

        def click():
            return h.interaction(guild, 3, {"custom_id": "x", "component_type": 2})

        async def submit(modal, **values):
            for key, value in values.items():
                modal.inputs[key]._value = value
            interaction = h.interaction(guild, 5, {"custom_id": "x", "components": []})
            try:
                await modal.on_submit(interaction)
            except Exception as error:
                await modal.on_error(interaction, error)
            return text_of(h.responses[-1:])

        await submit(await forms.text_modal(h.service, 1, "welcome", ("title",)), title="Hey {user}")
        await submit(await forms.dm_modal(h.service, 1), links="Site | https://example.com")
        s = await h.repo.get_settings(1)
        assert s["welcome"]["title"] == "Hey {user}" and s["dm"]["links"][0]["label"] == "Site"
        assert "Invalid link" in await submit(await forms.dm_modal(h.service, 1), links="bad")

        studio = panels.StudioView(h.service, 42, 1, "welcome")
        sent = []

        async def send_modal(self, modal):
            sent.append(modal)
        h.monkeypatch.setattr(discord.InteractionResponse, "send_modal", send_modal)
        await studio.edit_layer.callback(click())
        await submit(sent[-1], pos="10, 20", size="40", layout="left, 50", color="#00ff00")
        layer = (await h.repo.get_settings(1))["welcome"]["banner"]["layers"]["heading"]
        assert (layer["x"], layer["y"], layer["size"], layer["align"], layer["color"]) == (10, 20, 40, "left", "#00FF00")
        assert "between" in await submit(sent[-1], pos="500, 1")
        studio.layer = "avatar"
        await studio.edit_layer.callback(click())
        await submit(sent[-1], shape="square", border="3, #000000")
        await studio.canvas.callback(click())
        await submit(sent[-1], size="800, 300")
        banner = (await h.repo.get_settings(1))["welcome"]["banner"]
        assert banner["width"] == 800 and banner["layers"]["avatar"]["shape"] == "square"
        for button in (studio.art, studio.toggle_layer, studio.preview, studio.export, studio.remove_background, studio.reset):
            before = len(h.responses)
            await button.callback(click())
            assert len(h.responses) > before

        settings = await h.repo.get_settings(1)
        setup = panels.SetupView(h.service, 42, 1, "welcome", settings)
        goodbye = panels.SetupView(h.service, 42, 1, "goodbye", settings)
        assert len(goodbye.children) == len(setup.children) - 1
        for button in (setup.texts, setup.style, setup.studio, setup.dm, setup.preview, setup.toggle):
            await button.callback(click())
        dm = panels.DMView(h.service, 42, 1)
        await dm.toggle_dm.callback(click())
        await dm.test.callback(click())
        assert h.dms
        assert not await setup.interaction_check(h.interaction(guild, 3, {"custom_id": "x", "component_type": 2}, perms="0"))
        for view in (studio, setup, goodbye, dm):
            assert view.to_components()
    run(scenario)
