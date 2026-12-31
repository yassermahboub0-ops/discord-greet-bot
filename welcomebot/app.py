"""Standalone bot runner."""
from __future__ import annotations

import logging
import sys

import discord
from discord.ext import commands

from .config.env import AppConfig, ConfigError
from .utils.logging import setup_logging

log = logging.getLogger("welcomebot")


class WelcomeBot(commands.Bot):
    def __init__(self, config: AppConfig):
        intents = discord.Intents.default()
        intents.members = True  # privileged: enable it in the Developer Portal
        super().__init__(command_prefix=commands.when_mentioned, intents=intents,
                         help_command=None, allowed_mentions=discord.AllowedMentions.none())
        self.config = config
        self.welcome_database_path = config.database_path

    async def setup_hook(self) -> None:
        await self.load_extension("welcomebot.extension")
        if self.config.dev_guild_id:
            guild = discord.Object(self.config.dev_guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
        else:
            synced = await self.tree.sync()
        log.info("Synced %d command groups", len(synced))

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%d servers)", self.user, len(self.guilds))

    async def close(self) -> None:
        service = getattr(self, "welcome_service", None)
        await super().close()
        if service is not None:
            await service.repo.close()


def main() -> None:
    try:
        config = AppConfig.from_env()
    except ConfigError as exc:
        sys.exit(f"Configuration error: {exc}")
    setup_logging(config.log_level)
    try:
        WelcomeBot(config).run(config.token, log_handler=None)
    except discord.LoginFailure:
        sys.exit("Discord rejected the token. Check DISCORD_TOKEN.")
    except discord.PrivilegedIntentsRequired:
        sys.exit("Enable 'Server Members Intent' for this bot in the Discord Developer Portal.")
