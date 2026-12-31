"""Gateway events."""
from __future__ import annotations

import discord
from discord.ext import commands

from ..handlers.service import MessageService


class MemberEvents(commands.Cog):
    def __init__(self, bot: commands.Bot, service: MessageService):
        self.bot, self.service = bot, service

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        await self.service.member_joined(member)

    @commands.Cog.listener()
    async def on_raw_member_remove(self, payload: discord.RawMemberRemoveEvent) -> None:
        # Raw event: also fires for members that were not cached.
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None or payload.user.id == self.bot.user.id:
            return
        await self.service.member_left(payload.user, guild)
