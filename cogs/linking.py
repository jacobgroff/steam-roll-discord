"""Per-user Steam linking: /linksteam, /unlinksteam, /mysteam.

v1 is manual linking only — no OAuth callback host. We resolve a vanity name or
profile URL to a SteamID64, confirm the account exists, and persist the link so
it survives restarts.
"""
from __future__ import annotations

import httpx
from discord import Interaction, app_commands
from discord.ext import commands

from steam import SteamClient, VanityResolveError


class Linking(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db
        self.steam: SteamClient = bot.steam

    @app_commands.command(
        name="linksteam",
        description="Link your Steam account (profile URL, vanity name, or SteamID64).",
    )
    @app_commands.describe(
        profile="Your Steam profile URL, vanity name, or 17-digit SteamID64."
    )
    async def linksteam(self, interaction: Interaction, profile: str):
        await interaction.response.defer(ephemeral=True)
        try:
            steam_id = await self.steam.resolve(profile)
        except VanityResolveError as e:
            await interaction.followup.send(f"❌ {e}", ephemeral=True)
            return
        except httpx.HTTPError:
            await interaction.followup.send(
                "❌ Steam didn't respond — try again in a moment.", ephemeral=True
            )
            return

        # Confirm the account actually exists and grab a display name.
        try:
            persona = await self.steam.get_persona(steam_id)
        except httpx.HTTPError:
            persona = None
        if persona is None:
            await interaction.followup.send(
                f"❌ No Steam account found for `{steam_id}`. Double-check the link.",
                ephemeral=True,
            )
            return

        await self.db.set_link(interaction.user.id, steam_id, persona)
        await interaction.followup.send(
            f"✅ Linked to **{persona}** (`{steam_id}`).\n"
            "Make sure your **game details** are set to **Public** in your Steam "
            "privacy settings, or your library reads back empty.",
            ephemeral=True,
        )

    @app_commands.command(name="unlinksteam", description="Remove your linked Steam account.")
    async def unlinksteam(self, interaction: Interaction):
        removed = await self.db.delete_link(interaction.user.id)
        msg = "✅ Your Steam link was removed." if removed else "You don't have a Steam link to remove."
        await interaction.response.send_message(msg, ephemeral=True)

    @app_commands.command(name="mysteam", description="Show which Steam account you've linked.")
    async def mysteam(self, interaction: Interaction):
        steam_id = await self.db.get_link(interaction.user.id)
        if steam_id is None:
            await interaction.response.send_message(
                "You haven't linked a Steam account yet — use `/linksteam`.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            f"You're linked to `{steam_id}`\nhttps://steamcommunity.com/profiles/{steam_id}",
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(Linking(bot))
