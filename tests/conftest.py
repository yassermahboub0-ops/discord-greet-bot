"""Offline harness: a real discord.py bot with only the network layer replaced."""
import asyncio
import io
import itertools
import json
import sys
from pathlib import Path

import discord
import pytest
from discord.ext import commands
from discord.webhook.async_ import AsyncWebhookAdapter
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ids = itertools.count(10_000)
ADMIN_PERMS = str(discord.Permissions.all().value)
BOT_ID = 999


def png(color=(200, 80, 40), size=(128, 128)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


def user_payload(uid, name="nouredine", bot=False):
    return {"id": str(uid), "username": name, "discriminator": "0", "avatar": None,
            "global_name": name.title(), "bot": bot}


def member_payload(uid, name="nouredine", bot=False, perms=None):
    data = {"user": user_payload(uid, name, bot), "roles": [], "joined_at": "2026-01-01T00:00:00+00:00",
            "flags": 0, "deaf": False, "mute": False}
    if perms is not None:
        data["permissions"] = perms
    return data


class Harness:
    def __init__(self, path, monkeypatch):
        self.path, self.monkeypatch = path, monkeypatch
        self.responses, self.sent, self.dms = [], [], []
        self.dm_closed = False

    async def start(self):
        intents = discord.Intents.default()
        intents.members = True
        self.bot = commands.Bot(command_prefix="!", intents=intents)
        await self.bot._async_setup_hook()
        self.bot.welcome_database_path = self.path
        state = self.bot._connection
        state.user = discord.ClientUser(state=state, data=user_payload(BOT_ID, "welcomer", True))
        await self.bot.load_extension("welcomebot.extension")
        self.service = self.bot.welcome_service
        self.repo = self.service.repo
        harness = self

        async def webhook_request(adapter, route, session=None, *, payload=None, multipart=None,
                                  files=None, **kw):
            body = payload
            if multipart:
                body = json.loads(multipart[0]["value"])
            body = body or {}
            body = body.get("data", body)
            harness.responses.append({"body": body, "files": files or []})
            if "callback" in route.path:
                return {"interaction": {"id": "1", "type": 2}}
            return {"id": str(next(ids)), "channel_id": "1", "author": user_payload(BOT_ID, "w", True),
                    "content": "", "attachments": [], "embeds": [], "mentions": [], "mention_roles": [],
                    "mention_everyone": False, "pinned": False, "type": 0, "timestamp": "2026-01-01T00:00:00+00:00",
                    "edited_timestamp": None, "tts": False, "components": []}

        self.monkeypatch.setattr(AsyncWebhookAdapter, "request", webhook_request)

        async def send_message(channel_id, *, params):
            body = params.payload or json.loads(params.multipart[0]["value"])
            record = {"channel": int(channel_id), "body": body, "files": params.files or []}
            if int(channel_id) == 7:                       # the fake DM channel
                if harness.dm_closed:
                    class R:
                        status, reason = 403, "Forbidden"
                    raise discord.Forbidden(R(), "Cannot send messages to this user")
                harness.dms.append(record)
            else:
                harness.sent.append(record)
            return (await webhook_request(None, type("R", (), {"path": ""})()))

        async def start_private_message(user_id):
            return {"id": "7", "type": 1, "recipients": [user_payload(user_id)]}

        async def get_from_cdn(url):
            return png()

        self.bot.http.send_message = send_message
        self.bot.http.start_private_message = start_private_message
        self.bot.http.get_from_cdn = get_from_cdn
        return self

    async def stop(self):
        await self.bot.unload_extension("welcomebot.extension")

    def guild(self, gid, name, members=142, bot_perms=None, boosts=0, tier=0):
        channel_id = next(ids)
        perms = str(discord.Permissions.all().value) if bot_perms is None else str(bot_perms)
        state = self.bot._connection
        guild = discord.Guild(state=state, data={
            "id": str(gid), "name": name, "member_count": members, "owner_id": "1",
            "premium_subscription_count": boosts, "premium_tier": tier,
            "roles": [{"id": str(gid), "name": "@everyone", "permissions": perms, "position": 0,
                       "color": 0, "hoist": False, "managed": False, "mentionable": False, "flags": 0}],
            "channels": [{"id": str(channel_id), "type": 0, "name": "welcome", "position": 0,
                          "permission_overwrites": []}],
            "members": [member_payload(BOT_ID, "welcomer", True)],
        })
        state._add_guild(guild)
        return guild, channel_id

    def member(self, guild, name="nouredine", bot=False):
        return discord.Member(data=member_payload(next(ids), name, bot), guild=guild,
                              state=self.bot._connection)

    async def command(self, guild, group, name, options=None, perms=ADMIN_PERMS, attachments=None):
        opts = [{"name": k, "type": t, "value": v} for k, (t, v) in (options or {}).items()]
        data = {"id": "5", "name": group, "type": 1,
                "options": [{"type": 1, "name": name, "options": opts}]}
        channels = {str(c.id): {"id": str(c.id), "name": c.name, "type": 0, "permissions": perms}
                    for c in guild.channels}
        data["resolved"] = {"channels": channels, "attachments": attachments or {}}
        interaction = self.interaction(guild, 2, data, perms)
        start = len(self.responses)
        await self.bot.tree._call(interaction)
        return self.responses[start:]

    def interaction(self, guild, kind, data, perms=ADMIN_PERMS, uid=42):
        return discord.Interaction(state=self.bot._connection, data={
            "id": str(next(ids)), "application_id": str(BOT_ID), "type": kind, "token": "t",
            "version": 1, "guild_id": str(guild.id), "data": data,
            "channel": {"id": str(guild.channels[0].id), "type": 0},
            "member": member_payload(uid, "admin", False, perms),
            "app_permissions": ADMIN_PERMS, "attachment_size_limit": 10_000_000,
            "entitlements": [], "authorizing_integration_owners": {},
        })


def text_of(responses) -> str:
    return " ".join(r["body"].get("content") or "" for r in responses)


@pytest.fixture
def run(tmp_path, monkeypatch):
    """run(scenario) -> executes ``async scenario(harness)`` against a fresh bot."""
    def runner(scenario):
        async def go():
            harness = await Harness(tmp_path / "test.db", monkeypatch).start()
            try:
                await scenario(harness)
            finally:
                await harness.stop()
        asyncio.run(go())
    return runner
