"""Co-ownership logic: fetch each participant's library, intersect, aggregate.

Steam has no "games shared by this group" endpoint — the intersection is our own
code. We fetch each library individually (cached where fresh) and keep only the
appids that *every* readable participant owns (strict unanimity, the v1 rule).

Group-level metrics (most-recent play, total playtime) are aggregated across the
group so the draft can later surface the "you've been on this lately" highlight
and break vote ties deterministically.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from .client import PrivateProfileError, SteamClient


@dataclass
class Game:
    appid: int
    name: str
    # Group-aggregated metrics (filled by compute_shared_pool):
    group_playtime_forever: int = 0  # summed across participants, minutes
    group_playtime_2weeks: int = 0   # summed across participants, minutes
    group_last_played: int = 0       # max rtime_last_played across participants, unix ts
    img_icon_url: str = ""


@dataclass
class SharedPoolResult:
    # (discord_id, steam_id64) tuples
    readable: list[tuple[int, str]] = field(default_factory=list)
    private: list[tuple[int, str]] = field(default_factory=list)
    pool: dict[int, Game] = field(default_factory=dict)  # appid -> aggregated Game
    per_user_counts: dict[str, int] = field(default_factory=dict)  # steam_id64 -> library size

    @property
    def most_recently_played(self) -> Game | None:
        """The pool game most recently played by anyone in the group (step 4 highlight)."""
        played = [g for g in self.pool.values() if g.group_last_played > 0]
        if not played:
            return None
        return max(played, key=lambda g: g.group_last_played)


async def compute_shared_pool(
    db,
    steam_client: SteamClient,
    members: list[tuple[int, str]],
    ttl: int,
) -> SharedPoolResult:
    """Fetch libraries concurrently and intersect the readable ones.

    ``members`` is a list of (discord_id, steam_id64). Unreadable (private)
    libraries are collected into ``result.private`` and excluded from the
    intersection rather than silently emptying the pool.
    """
    result = SharedPoolResult()

    async def fetch(discord_id: int, steam_id: str):
        games = await db.get_cached_owned(steam_id, ttl)
        if games is None:
            try:
                games = await steam_client.get_owned_games(steam_id)
            except PrivateProfileError:
                return discord_id, steam_id, None
            await db.set_cached_owned(steam_id, games)
        return discord_id, steam_id, games

    fetched = await asyncio.gather(*(fetch(d, s) for d, s in members))

    readable_libs: list[list[dict]] = []
    for discord_id, steam_id, games in fetched:
        if games is None:
            result.private.append((discord_id, steam_id))
            continue
        result.readable.append((discord_id, steam_id))
        result.per_user_counts[steam_id] = len(games)
        readable_libs.append(games)

    if not readable_libs:
        return result

    # Strict unanimity: appids present in *every* readable library.
    appid_sets = [{g["appid"] for g in lib} for lib in readable_libs]
    shared_appids = set.intersection(*appid_sets)

    # Aggregate group metrics across all readable libraries for the shared appids.
    for lib in readable_libs:
        for g in lib:
            appid = g["appid"]
            if appid not in shared_appids:
                continue
            game = result.pool.get(appid)
            if game is None:
                game = Game(
                    appid=appid,
                    name=g.get("name", f"App {appid}"),
                    img_icon_url=g.get("img_icon_url", ""),
                )
                result.pool[appid] = game
            game.group_playtime_forever += g.get("playtime_forever", 0)
            game.group_playtime_2weeks += g.get("playtime_2weeks", 0)
            game.group_last_played = max(game.group_last_played, g.get("rtime_last_played", 0))

    return result
