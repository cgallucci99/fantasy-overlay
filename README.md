# Fantasy Football Matchup & Stream Overlay

A Python CLI and local web overlay for tracking your ESPN Fantasy Football matchup using `espn_api`.

## Setup

1. Install dependencies with `uv`:
   ```bash
   uv sync
   ```
2. Create a `.env` file in the project root:
   ```env
   LEAGUE_ID=your_league_id
   TEAM_ID=your_team_id
   SEASON_ID=2026
   SWID={your-swid-cookie}
   ESPN_S2=your_espn_s2_cookie
   ```
   *(For public leagues, `SWID` and `ESPN_S2` are optional.)*

## Usage

### Terminal View
Print your current week's matchup and both lineups to the terminal:
```bash
uv run fantasy
```

### Web Stream Overlay
Start the local web server (binds to `0.0.0.0:8000` so you can open it from other devices on your network):
```bash
uv run fantasy --web
```

- **Stream source:** Looks up live NFL streams from the EmbedSE API, preferring Redzone and otherwise choosing the game with the most online streams. Use **Streams** to switch among available live games and feeds. If the API has no suitable result or is unavailable, it uses the `<iframe>` in `embed.html`. You can also pass a stream URL directly via `?url=https://...`.
- **Bottom ticker:** Shows both teams' scores, lead/trail status, scrolling starter strips, and injury badges (`Q`, `D`, `O`, `IR`).
  - **Light blue:** Game in progress
  - **Light green:** Finished, at or above pre-game projection
  - **Light red:** Finished, below pre-game projection
  - **`-`:** Game hasn't started yet
- **Controls:** **Lineups** (expand full starter tables), **⛶** (fullscreen), **▼ / ▲ Ticker** (minimize/restore).
- **Stream picker preview:** Add `?testStreams=1` to display the picker with demo choices.
- **Live updates:** Polls `/api/matchup` every 30 seconds and shows toast notifications when your starters gain or lose points.
