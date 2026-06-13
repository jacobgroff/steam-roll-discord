"""Environment-backed configuration for the bot."""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Config:
    discord_token: str
    steam_api_key: str
    db_path: str
    guild_id: int | None  # optional dev guild for instant slash-command sync
    owned_games_ttl: int  # seconds to trust a cached library
    steam_rate_max_calls: int  # Steam Web API calls allowed per window
    steam_rate_period: float  # length of the rate-limit window, seconds


def load_config() -> Config:
    token = os.environ.get("DISCORD_TOKEN")
    key = os.environ.get("STEAM_API_KEY")

    missing = [name for name, val in (("DISCORD_TOKEN", token), ("STEAM_API_KEY", key)) if not val]
    if missing:
        raise RuntimeError(
            f"Missing required environment variables: {', '.join(missing)}. "
            "Copy .env.example to .env and fill them in."
        )

    guild = os.environ.get("DEV_GUILD_ID", "").strip()
    return Config(
        discord_token=token,
        steam_api_key=key,
        db_path=os.environ.get("DB_PATH", "steamroll.db"),
        guild_id=int(guild) if guild else None,
        owned_games_ttl=int(os.environ.get("OWNED_GAMES_TTL", "3600")),
        steam_rate_max_calls=int(os.environ.get("STEAM_RATE_MAX_CALLS", "100")),
        steam_rate_period=float(os.environ.get("STEAM_RATE_PERIOD", "600")),
    )
