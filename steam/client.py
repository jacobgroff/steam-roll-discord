"""Thin async wrapper over the Steam Web API.

Two data sources matter here, and they're joined only by a SteamID64:
  - ISteamUser/ResolveVanityURL  -> turn a vanity name into a SteamID64
  - ISteamUser/GetPlayerSummaries -> confirm a profile exists + grab persona name
  - IPlayerService/GetOwnedGames  -> the actual library (the workhorse)

The private-profile trap (see get_owned_games) is the one subtlety: a profile
whose *game details* aren't public reads back as an empty response with no
``games`` key and *no error*. We turn that into an explicit PrivateProfileError
so one private profile can't silently nuke the whole shared pool.
"""
from __future__ import annotations

import re

import httpx

from .ratelimit import AsyncRateLimiter

# SteamID64s for individual accounts live in 7656119... and are 17 digits.
STEAMID64_RE = re.compile(r"^7656\d{13}$")
_PROFILE_URL_RE = re.compile(r"steamcommunity\.com/profiles/(\d{17})")
_VANITY_URL_RE = re.compile(r"steamcommunity\.com/id/([^/?#]+)")


class SteamError(Exception):
    """Base class for Steam-side failures."""


class VanityResolveError(SteamError):
    """Could not turn the given vanity name into a SteamID64."""


class PrivateProfileError(SteamError):
    """The owned-games list could not be read (profile/game details are private)."""

    def __init__(self, steam_id64: str):
        self.steam_id64 = steam_id64
        super().__init__(f"Library for {steam_id64} is private or unreadable")


class SteamClient:
    BASE = "https://api.steampowered.com"

    def __init__(
        self,
        api_key: str,
        client: httpx.AsyncClient | None = None,
        rate_max_calls: int = 100,
        rate_period: float = 600.0,
    ):
        self.api_key = api_key
        self._client = client or httpx.AsyncClient(timeout=15.0)
        self._owns_client = client is None
        # Every Web API request goes through this limiter (default: 100 / 10 min).
        self._limiter = AsyncRateLimiter(rate_max_calls, rate_period)

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _get(self, path: str, params: dict) -> dict:
        """Rate-limited GET against the Web API. Returns parsed JSON."""
        await self._limiter.acquire()
        r = await self._client.get(f"{self.BASE}{path}", params=params)
        r.raise_for_status()
        return r.json()

    # --------------------------------------------------------------- resolve
    async def resolve(self, raw: str) -> str:
        """Accept a SteamID64, a /profiles/ URL, a /id/ vanity URL, or a bare
        vanity name, and return a SteamID64. Raises VanityResolveError if a
        vanity can't be resolved."""
        s = raw.strip()

        m = _PROFILE_URL_RE.search(s)
        if m:
            return m.group(1)

        m = _VANITY_URL_RE.search(s)
        if m:
            s = m.group(1)

        if STEAMID64_RE.match(s):
            return s

        return await self._resolve_vanity(s)

    async def _resolve_vanity(self, vanity: str) -> str:
        payload = await self._get(
            "/ISteamUser/ResolveVanityURL/v1/",
            {"key": self.api_key, "vanityurl": vanity},
        )
        data = payload.get("response", {})
        if data.get("success") == 1 and data.get("steamid"):
            return data["steamid"]
        raise VanityResolveError(
            f"Couldn't resolve `{vanity}` to a Steam account. "
            "Pass your full profile URL or your 17-digit SteamID64 instead."
        )

    # --------------------------------------------------------------- summary
    async def get_persona(self, steam_id64: str) -> str | None:
        """Return the display (persona) name for a SteamID64, or None if the
        account doesn't exist."""
        payload = await self._get(
            "/ISteamUser/GetPlayerSummaries/v2/",
            {"key": self.api_key, "steamids": steam_id64},
        )
        players = payload.get("response", {}).get("players", [])
        return players[0].get("personaname") if players else None

    # ------------------------------------------------------------ owned games
    async def get_owned_games(self, steam_id64: str) -> list[dict]:
        """Return the raw owned-games list for a SteamID64.

        Raises PrivateProfileError when the library can't be read. Steam returns
        ``{"response": {}}`` (no ``games`` key) for private game details rather
        than an error, so we treat a missing ``games`` key as private.
        """
        payload = await self._get(
            "/IPlayerService/GetOwnedGames/v1/",
            {
                "key": self.api_key,
                "steamid": steam_id64,
                "include_appinfo": "true",
                "include_played_free_games": "true",
                "format": "json",
            },
        )
        resp = payload.get("response", {})
        if "games" not in resp:
            raise PrivateProfileError(steam_id64)
        return resp["games"]
