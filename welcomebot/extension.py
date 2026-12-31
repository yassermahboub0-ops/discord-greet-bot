"""discord.py extension entry point: the only thing a bigger bot needs to load.

    bot.welcome_database_path = "data/bot.db"   # optional
    await bot.load_extension("welcomebot.extension")

Requires ``intents.members``.
"""
from __future__ import annotations

from discord.ext import commands

from .commands.boost import BoostCog
from .commands.events import MemberEvents
from .commands.goodbye import GoodbyeCog
from .commands.welcome import WelcomeCog
from .database import Repository
from .handlers.boost import BoostService
from .handlers.service import MessageService


async def setup(bot: commands.Bot) -> None:
    repo = Repository(getattr(bot, "welcome_database_path", "data/welcome.db"))
    await repo.connect()
    service = MessageService(repo)
    bot.welcome_service = service
    await bot.add_cog(WelcomeCog(service))
    await bot.add_cog(GoodbyeCog(service))
    await bot.add_cog(MemberEvents(bot, service))
    await bot.add_cog(BoostCog(service, BoostService(repo)))


async def teardown(bot: commands.Bot) -> None:
    service = getattr(bot, "welcome_service", None)
    if service is not None:
        await service.repo.close()
