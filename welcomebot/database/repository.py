"""SQLite persistence.  Tables are prefixed ``welcome_`` so the database can be
shared with other modules when bots are merged later."""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any, Callable

import aiosqlite

from ..config.boost import load_boost_settings
from ..config.settings import load_settings

log = logging.getLogger(__name__)

# Append new SQL scripts; never edit an existing one after release.
MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE welcome_guild_settings (
        guild_id   INTEGER PRIMARY KEY,
        data       TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE welcome_assets (
        guild_id   INTEGER NOT NULL,
        name       TEXT NOT NULL,
        data       BLOB NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (guild_id, name)
    );
    """,
    """
    CREATE TABLE welcome_boost_settings (
        guild_id   INTEGER PRIMARY KEY,
        data       TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE welcome_boost_state (
        guild_id      INTEGER NOT NULL,
        user_id       INTEGER NOT NULL,
        premium_since TEXT NOT NULL,
        PRIMARY KEY (guild_id, user_id)
    );
    """,
)


class Repository:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._db: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    @property
    def db(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("Repository is not connected")
        return self._db

    async def connect(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.path)
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.execute("PRAGMA busy_timeout=5000")
        await self._migrate()

    async def _migrate(self) -> None:
        await self.db.execute("CREATE TABLE IF NOT EXISTS welcome_schema (version INTEGER NOT NULL)")
        async with self.db.execute("SELECT MAX(version) FROM welcome_schema") as cur:
            current = (await cur.fetchone())[0] or 0
        for version, script in enumerate(MIGRATIONS[current:], start=current + 1):
            await self.db.executescript(
                f"BEGIN; {script} INSERT INTO welcome_schema VALUES ({version}); COMMIT;")
            log.info("Database migrated to schema version %s", version)
        await self.db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    async def get_settings(self, guild_id: int) -> dict[str, Any]:
        async with self.db.execute(
                "SELECT data FROM welcome_guild_settings WHERE guild_id=?", (guild_id,)) as cur:
            row = await cur.fetchone()
        if row is None:
            return load_settings({})
        try:
            return load_settings(json.loads(row[0]))
        except (json.JSONDecodeError, RecursionError):
            log.error("Corrupted settings for guild %s; using defaults", guild_id)
            return load_settings({})

    async def update_settings(self, guild_id: int,
                              mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        """Atomic read-modify-write.  If ``mutate`` raises, nothing is saved."""
        async with self._lock:
            settings = await self.get_settings(guild_id)
            mutate(settings)
            await self.db.execute(
                "INSERT INTO welcome_guild_settings (guild_id, data) VALUES (?, ?) "
                "ON CONFLICT(guild_id) DO UPDATE SET data=excluded.data, updated_at=CURRENT_TIMESTAMP",
                (guild_id, json.dumps(settings, ensure_ascii=False)))
            await self.db.commit()
            return settings

    async def set_asset(self, guild_id: int, name: str, data: bytes | None) -> None:
        async with self._lock:
            if data is None:
                await self.db.execute(
                    "DELETE FROM welcome_assets WHERE guild_id=? AND name=?", (guild_id, name))
            else:
                await self.db.execute(
                    "INSERT OR REPLACE INTO welcome_assets (guild_id, name, data) VALUES (?, ?, ?)",
                    (guild_id, name, data))
            await self.db.commit()

    async def get_asset(self, guild_id: int, name: str) -> bytes | None:
        async with self.db.execute(
                "SELECT data FROM welcome_assets WHERE guild_id=? AND name=?", (guild_id, name)) as cur:
            row = await cur.fetchone()
        return row[0] if row else None

    # -- boosts ------------------------------------------------------------
    async def get_boost_settings(self, guild_id: int) -> dict[str, Any]:
        async with self.db.execute(
                "SELECT data FROM welcome_boost_settings WHERE guild_id=?", (guild_id,)) as cur:
            row = await cur.fetchone()
        try:
            return load_boost_settings(json.loads(row[0]) if row else {})
        except (json.JSONDecodeError, RecursionError):
            log.error("Corrupted boost settings for guild %s; using defaults", guild_id)
            return load_boost_settings({})

    async def update_boost_settings(self, guild_id: int,
                                    mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        async with self._lock:
            settings = await self.get_boost_settings(guild_id)
            mutate(settings)
            await self.db.execute(
                "INSERT INTO welcome_boost_settings (guild_id, data) VALUES (?, ?) "
                "ON CONFLICT(guild_id) DO UPDATE SET data=excluded.data, updated_at=CURRENT_TIMESTAMP",
                (guild_id, json.dumps(settings, ensure_ascii=False)))
            await self.db.commit()
            return settings

    async def claim_boost(self, guild_id: int, user_id: int, premium_since: str) -> bool:
        """Record a boost.  False if this exact boost was already recorded."""
        async with self._lock:
            cursor = await self.db.execute(
                "INSERT INTO welcome_boost_state VALUES (?, ?, ?) "
                "ON CONFLICT(guild_id, user_id) DO UPDATE SET premium_since=excluded.premium_since "
                "WHERE premium_since != excluded.premium_since",
                (guild_id, user_id, premium_since))
            await self.db.commit()
            return cursor.rowcount == 1

    async def clear_boost(self, guild_id: int, user_id: int) -> None:
        async with self._lock:
            await self.db.execute(
                "DELETE FROM welcome_boost_state WHERE guild_id=? AND user_id=?", (guild_id, user_id))
            await self.db.commit()
