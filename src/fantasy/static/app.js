function toggleFullscreen() {
  if (!document.fullscreenElement) {
    document.documentElement.requestFullscreen().catch(() => {});
  } else {
    document.exitFullscreen().catch(() => {});
  }
}

function setTickerPosition(position) {
  const atTop = position === 'top';
  document.getElementById('ticker').classList.toggle('at-top', atTop);
  document.getElementById('restore-btn').classList.toggle('at-top', atTop);
  document.getElementById('drawer').classList.toggle('at-top', atTop);
  const button = document.getElementById('position-btn');
  button.textContent = atTop ? '↓ Bottom' : '↑ Top';
  button.title = atTop ? 'Move ticker to bottom' : 'Move ticker to top';
  try { localStorage.setItem('ticker-position', atTop ? 'top' : 'bottom'); } catch (_) {}
}

function toggleTickerPosition() {
  setTickerPosition(document.getElementById('ticker').classList.contains('at-top') ? 'bottom' : 'top');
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

try { setTickerPosition(localStorage.getItem('ticker-position') || 'bottom'); }
catch (_) { setTickerPosition('bottom'); }

function toggleStreamPicker() {
  const picker = document.getElementById('stream-picker');
  picker.hidden = !picker.hidden;
}

let streamChoices = [];

function applyStreamChoice(choice) {
  if (!choice || !choice.url || !choice.url.startsWith('https://')) return;
  const iframe = document.querySelector('.video-wrap iframe');
  if (!iframe) return;
  iframe.src = choice.url;
  iframe.title = choice.title || 'NFL Stream';
}

function renderStreamPicker(data) {
  const select = document.getElementById('stream-select');
  const button = document.getElementById('stream-picker-btn');
  streamChoices = [];
  select.replaceChildren();

  for (const match of data.matches || []) {
    const group = document.createElement('optgroup');
    group.label = match.title || 'NFL Game';
    for (const stream of match.available_streams || []) {
      if (!stream.url || !stream.url.startsWith('https://')) continue;
      const index = streamChoices.push({
        url: stream.url,
        title: match.title || 'NFL Stream',
      }) - 1;
      const option = document.createElement('option');
      option.value = String(index);
      option.textContent = stream.name || 'Stream';
      group.appendChild(option);
    }
    if (group.children.length) select.appendChild(group);
  }

  button.hidden = streamChoices.length < 2;
  if (streamChoices.length < 2) return;

  const selectedUrl = data.selected && data.selected.url;
  const selectedIndex = streamChoices.findIndex(choice => choice.url === selectedUrl);
  select.value = String(selectedIndex >= 0 ? selectedIndex : 0);
  select.onchange = () => {
    applyStreamChoice(streamChoices[Number(select.value)]);
    document.getElementById('stream-picker').hidden = true;
  };
}

async function selectLiveStream() {
  const params = new URLSearchParams(window.location.search);
  const testStreams = params.get('testStreams');
  if (testStreams !== null && testStreams !== '0' && testStreams !== 'false') {
    const iframe = document.querySelector('.video-wrap iframe');
    const demoUrl = iframe ? iframe.src : 'https://embedse.com/m/RxSyJYBU';
    renderStreamPicker({
      selected: { url: demoUrl, title: 'Demo: NFL Redzone' },
      matches: [
        { title: 'Demo: NFL Redzone', available_streams: [{ name: 'Demo feed', url: demoUrl }] },
        { title: 'Demo: Bills at Chiefs', available_streams: [{ name: 'Demo feed', url: demoUrl }] },
        { title: 'Demo: 49ers at Rams', available_streams: [{ name: 'Demo feed', url: demoUrl }] },
      ],
    });
    return;
  }
  if (params.has('url')) return;
  try {
    const response = await fetch('/api/streams');
    if (!response.ok) return;
    const data = await response.json();
    applyStreamChoice(data.selected);
    renderStreamPicker(data);
  } catch (error) {
    console.warn('Could not load a live stream; keeping the default embed.', error);
  }
}

function teamIcon(proTeam) {
  if (!proTeam || proTeam === 'None') return '';
  const slug = encodeURIComponent(proTeam.toLowerCase());
  return `<img class="team-icon" src="https://a.espncdn.com/i/teamlogos/nfl/500/${slug}.png" alt="${proTeam}" onerror="this.style.display='none'">`;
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
  const parts = p.name.trim().split(/\s+/);
  if (parts.length < 2) return p.name;
  return `${parts[0][0]}. ${parts.slice(1).join(' ')}`;
}

function renderTeamTable(team, label) {
  const starters = team.lineup.filter(p => p.starter);
  const rows = starters.map(p => {
    const cls = scoreClass(p);
    const pts = p.started ? p.points.toFixed(2) : '-';
    return `<tr><td class="slot">${p.slot}</td><td>${teamIcon(p.pro_team)}${shortName(p)}${injuryBadge(p.injury)}</td><td class="${cls}">${pts}</td><td class="proj">${p.projected.toFixed(2)}</td></tr>`;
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
    return `<span class="player-chip"><span class="slot">${p.slot}</span><span>${teamIcon(p.pro_team)}${shortName(p)}${injuryBadge(p.injury)}</span><span class="${cls}">${pts}</span></span>`;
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

function buildMatchupUrl() {
  const pageParams = new URLSearchParams(window.location.search);
  const apiParams = new URLSearchParams();
  for (const key of ['teamId', 'leagueId', 'year', 'seasonId']) {
    const val = pageParams.get(key);
    if (val !== null) apiParams.set(key, val);
  }
  const qs = apiParams.toString();
  return qs ? `/api/matchup?${qs}` : '/api/matchup';
}

async function refresh() {
  try {
    const res = await fetch(buildMatchupUrl());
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

selectLiveStream();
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
