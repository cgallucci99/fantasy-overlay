import json
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fantasy import get_matchup_data

EMBED_FALLBACK = '<iframe src="https://embedse.com/m/RxSyJYBU" title="NFL Redzone" allow="autoplay; fullscreen; encrypted-media; picture-in-picture" allowfullscreen referrerpolicy="origin" scrolling="no" style="position:fixed;inset:0;width:100vw;height:100vh;border:0;"></iframe>'


def _load_embed_html() -> str:
    embed_path = Path(__file__).resolve().parents[2] / "embed.html"
    if embed_path.exists():
        content = embed_path.read_text(encoding="utf-8").strip()
        if content:
            return content
    return EMBED_FALLBACK


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fantasy Overlay</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { width: 100%; height: 100%; background: #000; overflow: hidden; font-family: system-ui, -apple-system, sans-serif; color: #fff; }
  .video-wrap { position: fixed; inset: 0; width: 100vw; height: 100vh; z-index: 1; }
  .video-wrap > div { width: 100% !important; height: 100% !important; padding-top: 0 !important; }
  .ticker {
    position: fixed; left: 0; right: 0; bottom: 0; z-index: 9999;
    background: rgba(12, 15, 22, 0.88); backdrop-filter: blur(8px);
    border-top: 1px solid rgba(255,255,255,0.18);
    padding: 8px 16px; font-size: 13px;
    display: flex; align-items: center; gap: 16px;
  }
  .scoreboard { display: flex; align-items: center; gap: 10px; white-space: nowrap; flex-shrink: 0; }
  .week-badge { font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: #9ca3af; background: rgba(255,255,255,0.08); padding: 3px 7px; border-radius: 4px; }
  .team-name { font-weight: 700; }
  .score { font-size: 16px; font-weight: 800; font-variant-numeric: tabular-nums; }
  .vs { color: #6b7280; font-size: 12px; }
  .status { font-size: 12px; font-weight: 700; }
  .lead { color: #4ade80; }
  .trail { color: #f87171; }
  .tied { color: #facc15; }
  .divider { width: 1px; height: 22px; background: rgba(255,255,255,0.16); flex-shrink: 0; }
  .players {
    display: flex; align-items: center; gap: 14px; overflow-x: auto; flex: 1;
    scrollbar-width: none; white-space: nowrap;
  }
  .players::-webkit-scrollbar { display: none; }
  .player-chip { display: inline-flex; align-items: baseline; gap: 5px; font-size: 12px; }
  .slot { color: #9ca3af; font-size: 11px; font-weight: 600; }
  .pts { font-weight: 700; font-variant-numeric: tabular-nums; }
  .over { color: #4ade80; }
  .btn {
    background: rgba(255,255,255,0.12); color: #fff; border: 0; border-radius: 5px;
    padding: 4px 10px; font-size: 11px; cursor: pointer; flex-shrink: 0;
  }
  .btn:hover { background: rgba(255,255,255,0.22); }
  .drawer {
    position: fixed; left: 16px; right: 16px; bottom: 52px; z-index: 9998;
    background: rgba(12, 15, 22, 0.92); backdrop-filter: blur(8px);
    border: 1px solid rgba(255,255,255,0.16); border-radius: 10px;
    padding: 12px 16px; display: none; gap: 24px; max-height: 55vh; overflow-y: auto;
  }
  .drawer.open { display: flex; }
  .drawer-col { flex: 1; min-width: 240px; }
  .section-title { font-size: 12px; font-weight: 700; color: #93c5fd; margin-bottom: 6px; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  td { padding: 2px 0; }
  td.slot { width: 54px; }
  td.pts { text-align: right; }
  td.proj { text-align: right; color: #9ca3af; width: 50px; font-variant-numeric: tabular-nums; }
</style>
</head>
<body>
  <div class="video-wrap">__EMBED_HTML__</div>
  <div class="drawer" id="drawer"></div>
  <div class="ticker">
    <div class="scoreboard" id="scoreboard">Loading matchup...</div>
    <div class="divider"></div>
    <div class="players" id="players"></div>
    <button class="btn" id="toggle-btn" onclick="toggleDrawer()">Lineups</button>
  </div>
<script>
  function toggleDrawer() {
    const el = document.getElementById('drawer');
    const btn = document.getElementById('toggle-btn');
    el.classList.toggle('open');
    btn.textContent = el.classList.contains('open') ? 'Close' : 'Lineups';
  }

  function renderTeamTable(team, label) {
    const starters = team.lineup.filter(p => p.starter);
    const rows = starters.map(p => {
      const cls = p.points >= p.projected && p.points > 0 ? 'pts over' : 'pts';
      return `<tr><td class="slot">${p.slot}</td><td>${p.name}</td><td class="${cls}">${p.points.toFixed(2)}</td><td class="proj">${p.projected.toFixed(2)}</td></tr>`;
    }).join('');
    return `<div class="drawer-col"><div class="section-title">${label} — ${team.score.toFixed(2)} (Proj ${team.projected.toFixed(2)})</div><table>${rows}</table></div>`;
  }

  async function refresh() {
    try {
      const res = await fetch('/api/matchup');
      if (!res.ok) return;
      const d = await res.json();
      const diff = d.my_team.score - d.opp_team.score;
      const statusHtml = diff > 0
        ? `<span class="status lead">+${diff.toFixed(2)}</span>`
        : diff < 0
          ? `<span class="status trail">-${Math.abs(diff).toFixed(2)}</span>`
          : `<span class="status tied">TIED</span>`;

      document.getElementById('scoreboard').innerHTML = `
        <span class="week-badge">WK ${d.week}</span>
        <span class="team-name">${d.my_team.name}</span>
        <span class="score">${d.my_team.score.toFixed(2)}</span>
        <span class="vs">vs</span>
        <span class="score">${d.opp_team.score.toFixed(2)}</span>
        <span class="team-name">${d.opp_team.name}</span>
        ${statusHtml}
      `;

      const starters = d.my_team.lineup.filter(p => p.starter);
      document.getElementById('players').innerHTML = starters.map(p => {
        const cls = p.points >= p.projected && p.points > 0 ? 'pts over' : 'pts';
        return `<span class="player-chip"><span class="slot">${p.slot}</span><span>${p.name}</span><span class="${cls}">${p.points.toFixed(2)}</span></span>`;
      }).join('');

      document.getElementById('drawer').innerHTML =
        renderTeamTable(d.my_team, d.my_team.name) +
        renderTeamTable(d.opp_team, d.opp_team.name);
    } catch (e) {
      console.error(e);
    }
  }

  refresh();
  setInterval(refresh, 30000);
</script>
</body>
</html>
"""


class OverlayHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/api/matchup":
            data = get_matchup_data()
            body = json.dumps(data).encode("utf-8")
            self.send_response(200 if data else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/" or self.path.startswith("/?"):
            html = HTML_TEMPLATE.replace("__EMBED_HTML__", _load_embed_html()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        self.send_error(404)

    def log_message(self, format: str, *args) -> None:
        pass


def _get_local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "localhost"


def run_server(port: int = 8000) -> None:
    server = ThreadingHTTPServer(("0.0.0.0", port), OverlayHandler)
    ip = _get_local_ip()
    print(f"Fantasy overlay running!")
    print(f"  Local:  http://localhost:{port}")
    print(f"  Xbox:   http://{ip}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        server.server_close()
