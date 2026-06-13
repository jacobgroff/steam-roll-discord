# SteamRoll — Discord Game Draft Bot

Looks at who's in a voice channel, finds the games they **jointly own**, and
(eventually) runs a veto-then-vote draft to land on one game for the session.

> **Status: foundation.** Linking + SQLite + the Steam co-ownership pipeline are
> in. The multiplayer filter and the veto→vote draft state machine are next.

## How it works

Discord and Steam are two separate data sources joined only by a **SteamID64**:

```
Discord (who's in voice)  →  SteamID64 (the bridge)  →  Steam Web API (what they own)  →  our logic (intersect)
```

Discord never exposes anyone's library; the Steam Web API does. There's no
"games shared by this group" endpoint — we fetch each library and intersect them
ourselves (strict unanimity for v1: a game survives only if **everyone** owns it).

## Commands

| Command | What it does |
|---|---|
| `/linksteam <profile>` | Link your Steam account (profile URL, vanity name, or 17-digit SteamID64). |
| `/unlinksteam` | Remove your link. |
| `/mysteam` | Show which account you've linked. |
| `/sharedgames [channel]` | Show the games everyone in your (or a named) voice channel jointly owns. |

## Setup

1. **Create the bot** at the [Discord Developer Portal](https://discord.com/developers/applications):
   - Under **Bot**, enable the **Server Members Intent** (privileged).
   - Copy the bot token.
   - Under **OAuth2 → URL Generator**, scopes `bot` + `applications.commands`,
     and invite it to your server.
2. **Get a Steam Web API key** at <https://steamcommunity.com/dev/apikey>.
3. **Configure:**
   ```bash
   cp .env.example .env       # then fill in DISCORD_TOKEN + STEAM_API_KEY
   ```
   Set `DEV_GUILD_ID` to your server's ID for instant slash-command sync while
   developing (global sync can take up to ~1h).
4. **Install + run:**
   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   python bot.py
   ```

## Important: public game details

Each player's Steam **game details** must be set to **Public** (Steam → Profile →
Edit Profile → Privacy Settings → *Game details: Public*). A private library
reads back empty with no error; the bot detects this and excludes that player
with a clear message rather than silently emptying the pool.

## Layout

```
bot.py            entrypoint: intents, cog loading, command sync
config.py         env-backed configuration
db.py             SQLite: links + owned-games cache + (future) category cache
steam/client.py   Steam Web API wrapper (resolve, summaries, owned games)
steam/library.py  co-ownership intersection + group metric aggregation
cogs/linking.py   /linksteam, /unlinksteam, /mysteam
cogs/voice.py     /sharedgames (end-to-end pipeline test)
```

## Roadmap

- [ ] Multiplayer filter via store `appdetails` (cached in `app_categories`).
- [ ] Nomination picker (≤3 per player, paginated past Discord's 25-option cap).
- [ ] Blind, simultaneous, attributed veto phase (1 per player).
- [ ] Vote on survivors with deterministic tiebreakers.
