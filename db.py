"""SQLite persistence: Steam-ID links, owned-games cache, app-category cache.

Links survive restarts (they're the whole point of /linksteam). The owned-games
cache and app-category cache are TTL'd conveniences to keep us under Steam's
rate limits. Active draft state is deliberately *not* stored here — it lives in
memory and is fine to lose on restart.
"""
from __future__ import annotations

import json
import time

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS steam_links (
    discord_id  INTEGER PRIMARY KEY,
    steam_id64  TEXT    NOT NULL,
    persona     TEXT,
    linked_at   INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS owned_games_cache (
    steam_id64  TEXT    PRIMARY KEY,
    games_json  TEXT    NOT NULL,
    fetched_at  INTEGER NOT NULL
);

-- Populated once we add the multiplayer filter (step 3). The schema lives here
-- now so the cache survives across the foundation/draft boundary.
CREATE TABLE IF NOT EXISTS app_categories (
    appid          INTEGER PRIMARY KEY,
    categories     TEXT    NOT NULL,
    is_multiplayer INTEGER NOT NULL,
    fetched_at     INTEGER NOT NULL
);
"""


class Database:
    def __init__(self, path: str):
        self.path = path
        self._db: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._db = await aiosqlite.connect(self.path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(SCHEMA)
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    # ------------------------------------------------------------------ links
    async def set_link(self, discord_id: int, steam_id64: str, persona: str | None) -> None:
        await self._db.execute(
            "INSERT INTO steam_links (discord_id, steam_id64, persona, linked_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(discord_id) DO UPDATE SET "
            "  steam_id64 = excluded.steam_id64, "
            "  persona    = excluded.persona, "
            "  linked_at  = excluded.linked_at",
            (discord_id, steam_id64, persona, int(time.time())),
        )
        await self._db.commit()

    async def get_link(self, discord_id: int) -> str | None:
        async with self._db.execute(
            "SELECT steam_id64 FROM steam_links WHERE discord_id = ?", (discord_id,)
        ) as cur:
            row = await cur.fetchone()
            return row["steam_id64"] if row else None

    async def delete_link(self, discord_id: int) -> bool:
        cur = await self._db.execute("DELETE FROM steam_links WHERE discord_id = ?", (discord_id,))
        await self._db.commit()
        return cur.rowcount > 0

    # ----------------------------------------------------------- owned games
    async def get_cached_owned(self, steam_id64: str, max_age: int) -> list[dict] | None:
        """Return cached games if present and fresher than ``max_age`` seconds, else None."""
        async with self._db.execute(
            "SELECT games_json, fetched_at FROM owned_games_cache WHERE steam_id64 = ?",
            (steam_id64,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        if int(time.time()) - row["fetched_at"] > max_age:
            return None
        return json.loads(row["games_json"])

    async def set_cached_owned(self, steam_id64: str, games: list[dict]) -> None:
        await self._db.execute(
            "INSERT INTO owned_games_cache (steam_id64, games_json, fetched_at) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT(steam_id64) DO UPDATE SET "
            "  games_json = excluded.games_json, "
            "  fetched_at = excluded.fetched_at",
            (steam_id64, json.dumps(games), int(time.time())),
        )
        await self._db.commit()
