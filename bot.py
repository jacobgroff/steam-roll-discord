"""Entrypoint: wires up intents, storage, the Steam client, and slash commands."""
from __future__ import annotations

import asyncio
import logging

import discord
from discord.ext import commands

from config import Config, load_config
from db import Database
from steam import SteamClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("steamroll")

COGS = ["cogs.linking", "cogs.voice"]


class SteamRollBot(commands.Bot):
    def __init__(self, config: Config):
        intents = discord.Intents.default()
        intents.members = True        # to enumerate voice-channel members (privileged)
        intents.voice_states = True    # to read who's in a voice channel
        # Presence is intentionally NOT requested — being in voice is the signal.
        super().__init__(command_prefix="!", intents=intents)

        self.config = config
        self.db = Database(config.db_path)
        self.steam = SteamClient(
            config.steam_api_key,
            rate_max_calls=config.steam_rate_max_calls,
            rate_period=config.steam_rate_period,
        )

    async def setup_hook(self) -> None:
        await self.db.connect()
        for ext in COGS:
            await self.load_extension(ext)

        if self.config.guild_id:
            guild = discord.Object(id=self.config.guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            log.info("Synced %d command(s) to dev guild %s", len(synced), self.config.guild_id)
        else:
            synced = await self.tree.sync()
            log.info("Synced %d command(s) globally (may take up to ~1h to appear)", len(synced))

    async def on_ready(self):
        log.info("Logged in as %s (id=%s)", self.user, self.user.id)

    async def close(self):
        await self.steam.close()
        await self.db.close()
        await super().close()


async def main():
    config = load_config()
    bot = SteamRollBot(config)
    async with bot:
        await bot.start(config.discord_token)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
