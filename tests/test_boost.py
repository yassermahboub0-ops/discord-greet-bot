import asyncio
from datetime import datetime, timezone

import discord

from conftest import member_payload, png, text_of
from welcomebot.database import Repository
from welcomebot.ui import boost as boost_ui

BOOST = {"setup", "channel", "message", "color", "image", "test", "toggle", "settings"}
T1, T2 = "2026-12-31T10:00:00+00:00", "2027-01-05T10:00:00+00:00"


def make(h, guild, uid=500, since=None, nick=None):
    data = member_payload(uid, "yasser")
    data.update(premium_since=since, nick=nick)
    return discord.Member(data=data, guild=guild, state=h.bot._connection)


def service(h):
    boosts = h.bot.get_cog("BoostCog").boosts
    boosts.announce_delay = 0
    return boosts


async def enable(h, guild, channel):
    await h.repo.update_boost_settings(guild.id, lambda s: s.update(enabled=True, channel_id=channel))


def test_commands_and_permissions(run):
    async def scenario(h):
        guild, channel = h.guild(1, "Nova")
        group = h.bot.tree.get_command("boost")
        assert {c.name for c in group.commands} == BOOST
        assert group.to_dict(h.bot.tree)["default_member_permissions"] == discord.Permissions(manage_guild=True).value
        options = {"channel": {"channel": (7, str(channel))}, "color": {"hex_color": (3, "#112233")}}
        for name in sorted(BOOST):
            out = await h.command(guild, "boost", name, options.get(name))
            assert out and "Something went wrong" not in text_of(out), name
            denied = await h.command(guild, "boost", name, options.get(name), perms="0")
            assert "Manage Server" in text_of(denied), name
        s = await h.repo.get_boost_settings(1)
        assert s["channel_id"] == channel and s["embed_color"] == "#112233" and s["enabled"]
        # boost settings never touch welcome / goodbye
        general = await h.repo.get_settings(1)
        assert general["welcome"]["channel_id"] is None and not general["goodbye"]["enabled"]
    run(scenario)


def test_default_notification_format(run):
    async def scenario(h):
        guild, channel = h.guild(1, "Nova", boosts=9, tier=2)
        await enable(h, guild, channel)
        await service(h).member_updated(make(h, guild), make(h, guild, since=T1))
        (sent,) = h.sent
        assert sent["channel"] == channel
        embed = sent["body"]["embeds"][0]
        assert embed["title"] == "🚀 New Server Boost! | شكراً على Boost السيرفر!"
        assert 'Huge thank you to **<@500>** for boosting **"Nova"**!' in embed["description"]
        assert 'Chokran bzzaf l **<@500>** 3la **Boost** dyalk l **"Nova"**!' in embed["description"]
        assert [(f["name"], f["value"]) for f in embed["fields"]] == [
            ("💎 Booster | الداعم", "<@500>"),
            ("🚀 Server Boosts | مجموع البوست", "**9** Boost(s) • Level **2**")]
        assert embed["thumbnail"]["url"] and embed["footer"]["text"] == "@yasser"
        assert sent["body"]["allowed_mentions"]["parse"] == []
    run(scenario)


def test_detection_and_duplicates(run):
    async def scenario(h):
        guild, channel = h.guild(1, "Nova")
        await enable(h, guild, channel)
        boosts = service(h)
        plain, boosting = make(h, guild), make(h, guild, since=T1)
        await boosts.member_updated(plain, make(h, guild, nick="new"))            # nickname only
        await boosts.member_updated(boosting, make(h, guild, since=T1, nick="x"))  # already boosting
        assert not h.sent
        await asyncio.gather(*[boosts.member_updated(plain, boosting) for _ in range(5)])
        assert len(h.sent) == 1
        await boosts.member_updated(boosting, plain)                              # stop: silent
        assert len(h.sent) == 1
        await boosts.member_updated(plain, make(h, guild, since=T2))              # boosts again
        assert len(h.sent) == 2
    run(scenario)


def test_listener_is_wired_to_member_update(run):
    async def scenario(h):
        guild, channel = h.guild(1, "Nova")
        await enable(h, guild, channel)
        service(h)
        guild._add_member(make(h, guild))
        data = member_payload(500, "yasser")
        data.update(guild_id="1", premium_since=T1)
        h.bot._connection.parse_guild_member_update(data)   # the real gateway parser
        for _ in range(100):
            if h.sent:
                break
            await asyncio.sleep(0.01)
        assert len(h.sent) == 1
    run(scenario)


def test_disabled_missing_channel_permissions_and_servers(run):
    async def scenario(h):
        boosts = service(h)
        a, channel_a = h.guild(1, "A")
        b, channel_b = h.guild(2, "B")
        limited = discord.Permissions(view_channel=True, send_messages=True)
        c, channel_c = h.guild(3, "C", bot_perms=limited.value)
        await enable(h, b, channel_b)
        await enable(h, c, channel_c)
        for guild in (a, b, c):            # a is disabled, c cannot embed
            await boosts.member_updated(make(h, guild), make(h, guild, since=T1))
        assert [m["channel"] for m in h.sent] == [channel_b]
        settings = await h.repo.update_boost_settings(2, lambda s: s.update(channel_id=1234))
        assert "deleted" in await boosts.send(make(h, b), settings)
    run(scenario)


def test_images_and_panels(run):
    async def scenario(h):
        boosts = service(h)
        guild, channel = h.guild(1, "Nova")

        async def read(self, **kw):
            return png()
        h.monkeypatch.setattr(discord.Attachment, "read", read)
        attachment = {"9": {"id": "9", "filename": "a.png", "size": 10, "url": "u", "proxy_url": "u"}}
        out = await h.command(guild, "boost", "image", {"upload": (11, "9")}, attachments=attachment)
        assert "Image saved" in text_of(out)
        await enable(h, guild, channel)
        await boosts.send(make(h, guild), await h.repo.get_boost_settings(1))
        embed = h.sent[-1]["body"]["embeds"][0]
        assert embed["image"]["url"] == "attachment://boost.png" and h.sent[-1]["files"]

        def click():
            return h.interaction(guild, 3, {"custom_id": "x", "component_type": 2})
        opened = []

        async def send_modal(self, modal):
            opened.append(modal)
        h.monkeypatch.setattr(discord.InteractionResponse, "send_modal", send_modal)
        view = boost_ui.BoostSetupView(boosts, 42, 1, await h.repo.get_boost_settings(1))
        for button in (view.edit, view.color, view.show, view.switch):
            await button.callback(click())
        modal = opened[0]
        modal.inputs["content"]._value = "{user}"
        modal.inputs["title"]._value = "Boost {boost_count}"
        modal.inputs["description"]._value = "L{boost_level}"
        await modal.on_submit(h.interaction(guild, 5, {"custom_id": "x", "components": []}))
        assert (await h.repo.get_boost_settings(1))["title"] == "Boost {boost_count}"
        images = boost_ui.ImageView(boosts, 42, 1, "avatar")
        await images.remove.callback(click())
        assert await h.repo.get_asset(1, "boost_image") is None
        assert view.to_components() and images.to_components()
    run(scenario)


def test_boost_persistence_and_upgrade_from_version_1(tmp_path, monkeypatch):
    from welcomebot.database import repository

    async def go():
        with monkeypatch.context() as m:                     # database made before boosts
            m.setattr(repository, "MIGRATIONS", repository.MIGRATIONS[:1])
            old = Repository(tmp_path / "x.db")
            await old.connect()
            await old.update_settings(1, lambda s: s["welcome"].update(title="keep me"))
            await old.close()
        repo = Repository(tmp_path / "x.db")
        await repo.connect()
        assert (await repo.get_settings(1))["welcome"]["title"] == "keep me"
        await repo.update_boost_settings(1, lambda s: s.update(channel_id=5, embed_color="#000000"))
        assert await repo.claim_boost(1, 2, datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat())
        await repo.close()
        repo = Repository(tmp_path / "x.db")
        await repo.connect()
        assert (await repo.get_boost_settings(1))["channel_id"] == 5
        assert (await repo.get_boost_settings(2))["channel_id"] is None
        assert not await repo.claim_boost(1, 2, "2026-01-01T00:00:00+00:00")
        await repo.close()
    asyncio.run(go())
