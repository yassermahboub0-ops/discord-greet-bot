"""Process-level configuration, read from environment variables / .env."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class AppConfig:
    token: str
    database_path: Path
    log_level: str
    dev_guild_id: int | None

    @classmethod
    def from_env(cls) -> "AppConfig":
        # Look for .env in the directory the bot is started from.
        load_dotenv(Path.cwd() / ".env")
        token = os.getenv("DISCORD_TOKEN", "").strip()
        if not token:
            raise ConfigError("DISCORD_TOKEN is not set. Copy .env.example to .env and fill it in.")
        dev = os.getenv("DEV_GUILD_ID", "").strip()
        if dev and not dev.isdigit():
            raise ConfigError("DEV_GUILD_ID must be a numeric server ID or empty.")
        return cls(
            token=token,
            database_path=Path(os.getenv("DATABASE_PATH") or "data/welcome.db"),
            log_level=(os.getenv("LOG_LEVEL") or "INFO").upper(),
            dev_guild_id=int(dev) if dev else None,
        )
