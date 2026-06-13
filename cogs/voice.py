"""/sharedgames — the end-to-end test of the Steam pipeline (no draft yet).

Reads who's in a voice channel, looks up their links, computes the strict
co-owned pool, and reports the result: how many games everyone owns, the
most-recently-played highlight, plus who still needs to link and whose profile
came back private. This is the seam the draft state machine will plug into next.
"""
from __future__ import annotations

from typing import Optional

import discord
from discord import Interaction, app_commands
from discord.ext import commands

from steam import SteamClient, compute_shared_pool


class Voice(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db
        self.steam: SteamClient = bot.steam

    @app_commands.command(
        name="sharedgames",
        description="Show the games everyone in the voice channel jointly owns.",
    )
    @app_commands.describe(channel="Voice channel to inspect (defaults to the one you're in).")
    async def sharedgames(
        self, interaction: Interaction, channel: Optional[discord.VoiceChannel] = None
    ):
        target = channel or _invoker_voice_channel(interaction)
        if target is None:
            await interaction.response.send_message(
                "Join a voice channel first, or pass one with the `channel` option.",
                ephemeral=True,
            )
            return

        humans = [m for m in target.members if not m.bot]
        if not humans:
            await interaction.response.send_message(
                f"Nobody's in **{target.name}** right now.", ephemeral=True
            )
            return

        await interaction.response.defer()

        linked: list[tuple[int, str]] = []
        unlinked: list[discord.Member] = []
        for member in humans:
            steam_id = await self.db.get_link(member.id)
            if steam_id is None:
                unlinked.append(member)
            else:
                linked.append((member.id, steam_id))

        if not linked:
            await interaction.followup.send(
                "Nobody in the channel has linked Steam yet. Run `/linksteam` to join in."
            )
            return

        result = await compute_shared_pool(
            self.db, self.steam, linked, self.bot.config.owned_games_ttl
        )

        embed = self._build_embed(target, result, unlinked)
        await interaction.followup.send(embed=embed)

    def _build_embed(self, channel, result, unlinked) -> discord.Embed:
        embed = discord.Embed(
            title=f"🎮 Shared games — {channel.name}",
            color=discord.Color.blurple(),
        )

        readable_ids = {d for d, _ in result.readable}
        included = ", ".join(f"<@{d}>" for d in readable_ids) or "—"
        embed.add_field(name=f"Included ({len(readable_ids)})", value=included, inline=False)

        embed.description = (
            f"**{len(result.pool)}** game(s) owned by *everyone* included."
            if result.pool
            else "No games are owned by everyone included. 😕"
        )

        highlight = result.most_recently_played
        if highlight is not None:
            embed.add_field(
                name="🕹️ Played most recently by the group",
                value=highlight.name,
                inline=False,
            )

        if result.pool:
            top = sorted(
                result.pool.values(),
                key=lambda g: (g.group_playtime_2weeks, g.group_playtime_forever),
                reverse=True,
            )[:10]
            lines = "\n".join(f"• {g.name}" for g in top)
            more = "" if len(result.pool) <= 10 else f"\n…and {len(result.pool) - 10} more"
            embed.add_field(name="Co-owned pool (top by playtime)", value=lines + more, inline=False)

        if result.private:
            names = ", ".join(f"<@{d}>" for d, _ in result.private)
            embed.add_field(
                name="⚠️ Private library — excluded",
                value=f"{names}\nSet **game details** to Public in Steam privacy settings.",
                inline=False,
            )

        if unlinked:
            names = ", ".join(m.mention for m in unlinked)
            embed.add_field(
                name="🔗 Not linked — skipped",
                value=f"{names}\nRun `/linksteam` to be included.",
                inline=False,
            )

        embed.set_footer(text="Multiplayer filter + veto/vote draft coming next.")
        return embed


def _invoker_voice_channel(interaction: Interaction) -> discord.VoiceChannel | None:
    voice = getattr(interaction.user, "voice", None)
    channel = voice.channel if voice else None
    return channel if isinstance(channel, discord.VoiceChannel) else None


async def setup(bot: commands.Bot):
    await bot.add_cog(Voice(bot))
