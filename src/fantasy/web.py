import html
import json
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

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
    background: rgba(12, 15, 22, 0.90); backdrop-filter: blur(8px);
    border-top: 1px solid rgba(255,255,255,0.18);
    padding: 5px 16px; font-size: 13px;
    display: flex; align-items: center; gap: 16px;
    min-height: 68px;
  }
  .ticker-rows { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
  .ticker-row { display: flex; align-items: center; gap: 14px; min-width: 0; }
  .team-badge {
    display: flex; align-items: baseline; gap: 8px; white-space: nowrap; flex-shrink: 0;
    min-width: 240px;
  }
  .week-badge { font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: #9ca3af; background: rgba(255,255,255,0.08); padding: 3px 7px; border-radius: 4px; }
  .team-name { font-weight: 700; font-size: 14px; }
  .score { font-size: 18px; font-weight: 800; font-variant-numeric: tabular-nums; }
  .player-counts { font-size: 11px; font-weight: 600; color: #9ca3af; font-variant-numeric: tabular-nums; display: inline-flex; gap: 5px; }
  .status { font-size: 13px; font-weight: 700; white-space: nowrap; }
  .lead { color: #4ade80; }
  .trail { color: #f87171; }
  .tied { color: #facc15; }
  .divider { width: 1px; height: 22px; background: rgba(255,255,255,0.16); flex-shrink: 0; }
  .marquee-wrap { flex: 1; min-width: 0; overflow: hidden; position: relative; }
  .marquee-track {
    display: inline-flex; align-items: center; gap: 18px; white-space: nowrap;
  }
  .marquee-track.scrolling {
    animation: ticker-scroll 45s linear infinite;
  }
  .marquee-wrap:hover .marquee-track.scrolling { animation-play-state: paused; }
  @keyframes ticker-scroll {
    0% { transform: translateX(0); }
    100% { transform: translateX(-50%); }
  }
  .player-chip { display: inline-flex; align-items: baseline; gap: 6px; font-size: 13px; }
  .slot { color: #9ca3af; font-size: 11px; font-weight: 600; }
  .pts { font-weight: 700; font-variant-numeric: tabular-nums; }
  .over { color: #4ade80; }
  .under { color: #f87171; }
  .live { color: #60a5fa; }
  .inj { font-size: 10px; font-weight: 700; padding: 1px 4px; border-radius: 3px; margin-left: 3px; }
  .inj-q { background: rgba(250, 204, 21, 0.2); color: #facc15; }
  .inj-o { background: rgba(248, 113, 113, 0.22); color: #f87171; }
  .controls { display: flex; flex-direction: column; align-items: flex-end; gap: 6px; flex-shrink: 0; }
  .btn {
    background: rgba(255,255,255,0.12); color: #fff; border: 0; border-radius: 5px;
    padding: 5px 12px; font-size: 12px; cursor: pointer; flex-shrink: 0;
  }
  .btn:hover { background: rgba(255,255,255,0.22); }
  .ticker.minimized { display: none; }
  .restore-btn {
    position: fixed; right: 16px; bottom: 12px; z-index: 9999;
    background: rgba(12, 15, 22, 0.88); color: #fff;
    border: 1px solid rgba(255,255,255,0.2); border-radius: 6px;
    padding: 6px 12px; font-size: 12px; cursor: pointer; display: none;
  }
  .restore-btn.visible { display: block; }
  .btn-row { display: flex; gap: 6px; }
  .toasts {
    position: fixed; top: 16px; left: 50%; transform: translateX(-50%);
    z-index: 10000; display: flex; flex-direction: column; gap: 8px; pointer-events: none;
  }
  .toast {
    background: rgba(12, 15, 22, 0.92); backdrop-filter: blur(8px);
    border: 1px solid rgba(255,255,255,0.2); border-radius: 8px;
    padding: 10px 16px; font-size: 14px; font-weight: 600;
    box-shadow: 0 6px 20px rgba(0,0,0,0.6);
    display: flex; align-items: center; gap: 10px;
    animation: toast-in 0.25s ease-out;
  }
  .toast-pos { border-left: 4px solid #4ade80; }
  .toast-neg { border-left: 4px solid #f87171; }
  .toast-detail { font-size: 12px; color: #9ca3af; font-weight: 400; }
  @keyframes toast-in { from { opacity: 0; transform: translateY(-8px); } to { opacity: 1; transform: translateY(0); } }
  .drawer {
    position: fixed; left: 16px; right: 16px; bottom: 76px; z-index: 9998;
    background: rgba(12, 15, 22, 0.94); backdrop-filter: blur(8px);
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
  <div class="toasts" id="toasts"></div>
  <div class="drawer" id="drawer"></div>
  <button class="restore-btn" id="restore-btn" onclick="toggleMinimize()">▲ Ticker</button>
  <div class="ticker" id="ticker">
    <div class="ticker-rows">
      <div class="ticker-row">
        <div class="team-badge" id="my-badge">Loading...</div>
        <div class="divider"></div>
        <div class="marquee-wrap" id="my-wrap"><div class="marquee-track" id="my-players"></div></div>
      </div>
      <div class="ticker-row">
        <div class="team-badge" id="opp-badge"></div>
        <div class="divider"></div>
        <div class="marquee-wrap" id="opp-wrap"><div class="marquee-track" id="opp-players"></div></div>
      </div>
    </div>
    <div class="controls">
      <div id="match-meta"></div>
      <div class="btn-row">
        <button class="btn" id="toggle-btn" onclick="toggleDrawer()">Lineups</button>
        <button class="btn" id="fs-btn" onclick="toggleFullscreen()">⛶</button>
        <button class="btn" onclick="toggleMinimize()">▼</button>
      </div>
    </div>
  </div>
<script>
  function toggleFullscreen() {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen().catch(() => {});
    } else {
      document.exitFullscreen().catch(() => {});
    }
  }

  function toggleMinimize() {
    const ticker = document.getElementById('ticker');
    const restore = document.getElementById('restore-btn');
    const drawer = document.getElementById('drawer');
    const isMin = ticker.classList.toggle('minimized');
    restore.classList.toggle('visible', isMin);
    if (isMin && drawer.classList.contains('open')) {
      toggleDrawer();
    }
  }
  function toggleDrawer() {
    const el = document.getElementById('drawer');
    const btn = document.getElementById('toggle-btn');
    el.classList.toggle('open');
    btn.textContent = el.classList.contains('open') ? 'Close' : 'Lineups';
  }

  function injuryBadge(status) {
    if (!status || status === 'ACTIVE' || status === 'NORMAL') return '';
    const map = { QUESTIONABLE: 'Q', DOUBTFUL: 'D', OUT: 'O', INJURY_RESERVE: 'IR', IR: 'IR', SUSPENSION: 'SUSP' };
    const label = map[status] || status;
    const cls = status === 'QUESTIONABLE' ? 'inj inj-q' : 'inj inj-o';
    return `<span class="${cls}">${label}</span>`;
  }

  function scoreClass(p) {
    if (!p.started) return 'pts';
    if (!p.finished) return 'pts live';
    return p.points >= p.projected ? 'pts over' : 'pts under';
  }

  function shortName(p) {
    if (p.slot === 'D/ST' || p.name.includes('D/ST')) return p.name;
    const parts = p.name.trim().split(/\\s+/);
    if (parts.length < 2) return p.name;
    return `${parts[0][0]}. ${parts.slice(1).join(' ')}`;
  }

  function renderTeamTable(team, label) {
    const starters = team.lineup.filter(p => p.starter);
    const rows = starters.map(p => {
      const cls = scoreClass(p);
      const pts = p.started ? p.points.toFixed(2) : '-';
      return `<tr><td class="slot">${p.slot}</td><td>${shortName(p)}${injuryBadge(p.injury)}</td><td class="${cls}">${pts}</td><td class="proj">${p.projected.toFixed(2)}</td></tr>`;
    }).join('');
    return `<div class="drawer-col"><div class="section-title">${label} — ${team.score.toFixed(2)} (Proj ${team.projected.toFixed(2)})</div><table>${rows}</table></div>`;
  }

  function renderPlayerStrip(wrapId, trackId, team) {
    const wrap = document.getElementById(wrapId);
    const track = document.getElementById(trackId);
    const starters = team.lineup.filter(p => p.starter);
    const chips = starters.map(p => {
      const cls = scoreClass(p);
      const pts = p.started ? p.points.toFixed(2) : '-';
      return `<span class="player-chip"><span class="slot">${p.slot}</span><span>${shortName(p)}${injuryBadge(p.injury)}</span><span class="${cls}">${pts}</span></span>`;
    }).join('');

    track.classList.remove('scrolling');
    track.innerHTML = chips;
    if (track.scrollWidth > wrap.clientWidth) {
      track.innerHTML = chips + '<span class="slot">·</span>' + chips;
      track.classList.add('scrolling');
    }
  }

  let prevPlayers = {};

  function formatStatName(key) {
    return key.replace(/([A-Z])/g, ' $1').replace(/^./, s => s.toUpperCase()).trim();
  }

  let audioCtx = null;

  function ensureAudioCtx() {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    if (!audioCtx) audioCtx = new Ctx();
    if (audioCtx.state === 'suspended') audioCtx.resume().catch(() => {});
    return audioCtx;
  }

  ['pointerdown', 'keydown'].forEach(evt => {
    window.addEventListener(evt, () => ensureAudioCtx(), { passive: true });
  });

  function playPopupSound(isGood) {
    try {
      const ctx = ensureAudioCtx();
      if (!ctx || ctx.state !== 'running') return;

      const notes = isGood ? [523.25, 659.25, 783.99] : [329.63, 261.63];
      const step = isGood ? 0.08 : 0.14;
      const now = ctx.currentTime;

      notes.forEach((freq, i) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = isGood ? 'sine' : 'triangle';
        osc.frequency.setValueAtTime(freq, now + i * step);
        gain.gain.setValueAtTime(0.001, now + i * step);
        gain.gain.exponentialRampToValueAtTime(0.14, now + i * step + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.001, now + i * step + step + 0.12);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + i * step);
        osc.stop(now + i * step + step + 0.14);
      });
    } catch (_) {}
  }

  function showToast(name, delta, reason, isOpponent = false) {
    const container = document.getElementById('toasts');
    const el = document.createElement('div');
    const isGood = isOpponent ? delta < 0 : delta > 0;
    playPopupSound(isGood);
    el.className = `toast ${isGood ? 'toast-pos' : 'toast-neg'}`;
    const sign = delta > 0 ? '+' : '';
    const cls = isGood ? 'lead' : 'trail';
    el.innerHTML = `<span>${name}</span><span class="${cls}">${sign}${delta.toFixed(2)}</span>${reason ? `<span class="toast-detail">${reason}</span>` : ''}`;
    container.appendChild(el);
    setTimeout(() => el.remove(), 8000);
  }

  function checkScoreChanges(teamKey, lineup, isOpponent = false) {
    const current = {};
    for (const p of lineup) {
      current[p.name] = { points: p.points, breakdown: p.breakdown || {} };
    }
    const prevTeam = prevPlayers[teamKey];
    if (prevTeam) {
      for (const p of lineup) {
        if (!p.starter) continue;
        const prev = prevTeam[p.name];
        if (!prev) continue;
        const delta = +(p.points - prev.points).toFixed(2);
        if (delta === 0) continue;
        const diffs = [];
        for (const [k, v] of Object.entries(p.breakdown || {})) {
          const d = +(v - (prev.breakdown[k] || 0)).toFixed(2);
          if (d !== 0) diffs.push(`${formatStatName(k)} ${d > 0 ? '+' : ''}${d}`);
        }
        const name = shortName(p);
        const reason = diffs.join(', ');
        setTimeout(() => showToast(name, delta, reason, isOpponent), 30000);
      }
    }
    prevPlayers[teamKey] = current;
  }

  function playerCounts(team) {
    const starters = team.lineup.filter(p => p.starter);
    let live = 0, done = 0, ytp = 0;
    for (const p of starters) {
      if (!p.started) ytp++;
      else if (!p.finished) live++;
      else done++;
    }
    return `<span class="player-counts" title="In play / Done / Yet to play"><span class="live">${live}▶</span><span>${done}✓</span><span>${ytp}◷</span></span>`;
  }

  function renderTeamBadge(team) {
    return `
      <span class="team-name">${team.name}</span>
      <span class="score">${team.score.toFixed(2)}</span>
      ${playerCounts(team)}
    `;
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

      document.getElementById('my-badge').innerHTML = renderTeamBadge(d.my_team);
      document.getElementById('opp-badge').innerHTML = renderTeamBadge(d.opp_team);
      document.getElementById('match-meta').innerHTML = `
        <span class="week-badge">WK ${d.week}</span> ${statusHtml}
      `;

      renderPlayerStrip('my-wrap', 'my-players', d.my_team);
      renderPlayerStrip('opp-wrap', 'opp-players', d.opp_team);
      checkScoreChanges('my', d.my_team.lineup, false);
      checkScoreChanges('opp', d.opp_team.lineup, true);

      document.getElementById('drawer').innerHTML =
        renderTeamTable(d.my_team, d.my_team.name) +
        renderTeamTable(d.opp_team, d.opp_team.name);
    } catch (e) {
      console.error(e);
    }
  }

  refresh();
  setInterval(refresh, 30000);

  (function maybeRunPopupTest() {
    const param = new URLSearchParams(window.location.search).get('testPopups');
    if (param === null || param === '0' || param === 'false') return;
    const samples = [
      ['J. Gibbs', 6.40, 'Rushing Yards +4, Rushing Touchdowns +6', false],
      ['J. Allen', -2.00, 'Interceptions -2', false],
      ['T. Hill', 7.20, 'Receiving Yards +12, Receiving Touchdowns +6', true],
      ['B. Purdy', -2.00, 'Fumbles Lost -2', true],
    ];
    const run = () => {
      samples.forEach(([name, delta, reason, isOpponent], i) => {
        setTimeout(() => showToast(name, delta, reason, isOpponent), i * 1200);
      });
    };
    const ctx = ensureAudioCtx();
    if (ctx && ctx.state === 'running') {
      run();
    } else {
      const btn = document.createElement('button');
      btn.textContent = '🔊 Click to run test popups with sound';
      btn.style.cssText = 'position:fixed;bottom:16px;right:16px;z-index:9999;padding:8px 12px;border-radius:8px;border:1px solid #444;background:#1e293b;color:#fff;cursor:pointer;font:13px/1.2 system-ui,sans-serif;';
      btn.onclick = async () => {
        const c = ensureAudioCtx();
        if (c && c.state === 'suspended') await c.resume().catch(() => {});
        btn.remove();
        run();
      };
      document.body.appendChild(btn);
    }
  })();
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
            parsed = urlparse(self.path)
            url_param = parse_qs(parsed.query).get("url", [None])[0]
            if url_param and url_param.startswith(("http://", "https://")):
                safe_url = html.escape(url_param, quote=True)
                embed = (
                    f'<iframe src="{safe_url}" title="Stream" '
                    'allow="autoplay; fullscreen; encrypted-media; picture-in-picture" '
                    'allowfullscreen referrerpolicy="origin" scrolling="no" '
                    'style="position:fixed;inset:0;width:100vw;height:100vh;border:0;"></iframe>'
                )
            else:
                embed = _load_embed_html()
            page = HTML_TEMPLATE.replace("__EMBED_HTML__", embed).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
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
