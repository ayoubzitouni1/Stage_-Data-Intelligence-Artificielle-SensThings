"""Embedded single-page UI for the analytics platform demo (no build step,
no external assets — works fully offline)."""

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>T3-Shield — Plateforme d'analyse comportementale</title>
<style>
  :root {
    --bg: #0b1220; --panel: #111a2c; --panel2: #16213a; --border: #22304d;
    --text: #dbe4f3; --muted: #8296b8;
    --low: #64748b; --medium: #eab308; --high: #f97316; --critical: #ef4444;
    --ok: #22c55e; --accent: #3b82f6; --ml: #a78bfa;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { background: var(--bg); color: var(--text); font: 14px/1.45 system-ui, "Segoe UI", sans-serif; }
  header {
    display: flex; align-items: center; gap: 14px; padding: 12px 20px;
    background: var(--panel); border-bottom: 1px solid var(--border);
    position: sticky; top: 0; z-index: 5; flex-wrap: wrap;
  }
  header h1 { font-size: 16px; font-weight: 600; }
  header .sub { color: var(--muted); font-size: 12px; }
  .dot { width: 9px; height: 9px; border-radius: 50%; background: var(--critical); display: inline-block; }
  .dot.on { background: var(--ok); }
  .spacer { flex: 1; }
  button {
    background: var(--panel2); color: var(--text); border: 1px solid var(--border);
    padding: 7px 14px; border-radius: 8px; cursor: pointer; font-size: 13px;
  }
  button:hover { border-color: var(--accent); }
  button.primary { background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 600; }
  button.primary:disabled { opacity: .5; cursor: wait; }
  a.btn { background: var(--panel2); color: var(--text); border: 1px solid var(--border);
    padding: 7px 14px; border-radius: 8px; font-size: 13px; text-decoration: none; }
  a.btn:hover { border-color: var(--accent); }
  main { display: grid; grid-template-columns: minmax(560px, 1fr) minmax(400px, 560px); gap: 16px; padding: 16px 20px; }
  .panel { background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 14px; }
  .panel h2 { font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); margin-bottom: 10px; }
  canvas { width: 100%; background: #0d1526; border: 1px solid var(--border); border-radius: 8px; }
  .legend { display: flex; gap: 16px; margin-top: 8px; font-size: 12px; color: var(--muted); flex-wrap: wrap; }
  .legend span::before { content: "■ "; }
  .legend .auth::before { color: rgba(34,197,94,.8); }
  .legend .forb::before { color: rgba(239,68,68,.8); }
  .scen-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 8px; }
  .scen-grid button { text-align: left; font-size: 12.5px; }
  .scen-grid button small { display: block; color: var(--muted); font-size: 11px; margin-top: 2px; }
  .tiles { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 14px; }
  .tile { background: var(--panel2); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }
  .tile b { font-size: 22px; display: block; }
  .tile span { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .05em; }
  .tile.t-low b { color: var(--low); } .tile.t-medium b { color: var(--medium); }
  .tile.t-high b { color: var(--high); } .tile.t-critical b { color: var(--critical); }
  #feed { max-height: 320px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; }
  .card { background: var(--panel2); border: 1px solid var(--border); border-left: 4px solid var(--low); border-radius: 8px; padding: 9px 12px; cursor: pointer; }
  .card.medium { border-left-color: var(--medium); } .card.high { border-left-color: var(--high); }
  .card.critical { border-left-color: var(--critical); }
  .card .top { display: flex; align-items: center; gap: 8px; }
  .chip { font-size: 10px; font-weight: 700; text-transform: uppercase; padding: 2px 7px; border-radius: 20px; color: #0b1220; }
  .chip.low { background: var(--low); } .chip.medium { background: var(--medium); }
  .chip.high { background: var(--high); } .chip.critical { background: var(--critical); }
  .chip.ml { background: var(--ml); }
  .card .title { font-weight: 600; font-size: 13px; }
  .card .msg { color: var(--muted); font-size: 12.5px; margin-top: 3px; }
  .card .meta { color: var(--muted); font-size: 11px; margin-top: 4px; font-family: ui-monospace, monospace; }
  .card .explain { display: none; margin-top: 8px; border-top: 1px dashed var(--border); padding-top: 8px; }
  .card.open .explain { display: block; }
  .explain .factor { font-size: 12px; margin: 3px 0; padding-left: 10px; border-left: 2px solid var(--accent); color: var(--text); }
  .explain .factor small { color: var(--muted); display: block; }
  /* Risk panel */
  .riskrow { display: flex; align-items: center; gap: 10px; padding: 5px 0; }
  .riskrow .dev { width: 110px; font: 11px ui-monospace, monospace; color: var(--muted); }
  .riskbar { flex: 1; height: 14px; background: var(--panel2); border-radius: 7px; overflow: hidden; }
  .riskbar > div { height: 100%; border-radius: 7px; transition: width .3s; }
  .riskrow .val { width: 82px; font-size: 12px; text-align: right; }
  /* Timeline */
  #timeline { max-height: 260px; overflow-y: auto; font-size: 12px; }
  .tl-entry { display: flex; gap: 8px; padding: 4px 0; border-bottom: 1px solid var(--border); }
  .tl-entry .tl-t { color: var(--muted); font: 10.5px ui-monospace, monospace; width: 66px; flex-shrink: 0; }
  .tl-entry .tl-k { width: 78px; flex-shrink: 0; font-size: 10px; text-transform: uppercase; }
  .tl-k.anomaly { color: var(--high); } .tl-k.telemetry { color: var(--muted); }
  .tl-k.risk { color: var(--ml); } .tl-k.status { color: var(--medium); }
  select { background: var(--panel2); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 5px 8px; font-size: 12px; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--border); vertical-align: top; }
  th { color: var(--muted); font-weight: 600; }
  td code { font-family: ui-monospace, monospace; font-size: 11px; color: var(--muted); }
  .badge { font-size: 10px; font-weight: 700; padding: 2px 8px; border-radius: 20px; }
  .badge.pass { background: rgba(34,197,94,.15); color: var(--ok); }
  .badge.fail { background: rgba(239,68,68,.15); color: var(--critical); }
  #log { max-height: 120px; overflow-y: auto; font: 11px ui-monospace, monospace; color: var(--muted); }
  details { margin-top: 12px; }
  summary { cursor: pointer; color: var(--muted); font-size: 12px; }
  .mt { margin-top: 16px; }
  .mlbadge { font-size: 11px; color: var(--ml); border: 1px solid var(--ml); padding: 2px 8px; border-radius: 20px; }
</style>
</head>
<body>
<header>
  <h1>🛰️ T3-Shield — Plateforme d'analyse comportementale</h1>
  <span class="sub">DÉMO · sans MongoDB · règles + ML + risk scoring + XAI</span>
  <span class="mlbadge" id="mlbadge">ML: —</span>
  <span class="dot" id="wsdot" title="WebSocket"></span>
  <span class="spacer"></span>
  <button class="primary" id="runDemo">▶ Run Demo</button>
  <button id="metricsBtn">📊 Métriques</button>
  <a class="btn" href="/api/dataset.csv" download>⬇ Dataset CSV</a>
  <button id="resetBtn">Réinitialiser</button>
</header>

<main>
  <section>
    <div class="panel">
      <h2>Plan de la salle — trajectoires simulées</h2>
      <canvas id="map" width="780" height="390"></canvas>
      <div class="legend">
        <span class="auth">Zone autorisée</span>
        <span class="forb">Zone interdite</span>
        <span style="color:var(--muted)">● appareils + trace</span>
      </div>
    </div>
    <div class="panel mt">
      <h2>Risk Scores (0-100) — par appareil</h2>
      <div id="risks"><div style="color:var(--muted);font-size:12px">Lance un scénario pour voir les scores.</div></div>
    </div>
    <div class="panel mt">
      <h2>Scénarios individuels</h2>
      <div class="scen-grid" id="scenarios"></div>
      <details>
        <summary>Catalogue des règles et détecteurs chargés</summary>
        <table id="rulesTable" class="mt">
          <thead><tr><th>Règle</th><th>Catégorie</th><th>Sévérité</th><th>Description</th></tr></thead>
          <tbody></tbody>
        </table>
      </details>
    </div>
    <div class="panel mt">
      <h2>Journal</h2>
      <div id="log"></div>
    </div>
  </section>

  <section>
    <div class="panel">
      <h2>Anomalies — cliquer pour l'explication (XAI)</h2>
      <div class="tiles">
        <div class="tile t-low"><b id="c-low">0</b><span>Low</span></div>
        <div class="tile t-medium"><b id="c-medium">0</b><span>Medium</span></div>
        <div class="tile t-high"><b id="c-high">0</b><span>High</span></div>
        <div class="tile t-critical"><b id="c-critical">0</b><span>Critical</span></div>
      </div>
      <div id="feed"></div>
    </div>
    <div class="panel mt">
      <h2>Timeline appareil
        <select id="tlDevice" style="margin-left:8px"><option value="">— appareil —</option></select>
      </h2>
      <div id="timeline"><div style="color:var(--muted);font-size:12px">Sélectionne un appareil.</div></div>
    </div>
    <div class="panel mt" id="metricsPanel" style="display:none">
      <h2>Métriques d'évaluation (scénarios étiquetés)</h2>
      <div id="metricsOverall" style="margin-bottom:8px"></div>
      <table><thead><tr><th>Règle</th><th>P</th><th>R</th><th>F1</th><th>FPR</th><th>TP/FP/FN</th></tr></thead>
      <tbody id="metricsBody"></tbody></table>
    </div>
    <div class="panel mt">
      <h2>Résultats des scénarios <span id="demoSummary" style="text-transform:none"></span></h2>
      <table>
        <thead><tr><th>Scénario</th><th>Attendu</th><th>Détecté</th><th></th></tr></thead>
        <tbody id="results"></tbody>
      </table>
    </div>
  </section>
</main>

<script>
const S = 26;
const canvas = document.getElementById('map');
const ctx = canvas.getContext('2d');
let zones = [];
const trails = new Map();
const risks = new Map();   // device_id -> {risk, level, components}
const colors = ['#60a5fa','#f472b6','#34d399','#fbbf24','#a78bfa','#22d3ee','#fb923c','#e879f9'];
const counts = {low: 0, medium: 0, high: 0, critical: 0};
const levelColor = {normal: 'var(--ok)', elevated: 'var(--medium)', high: 'var(--high)', critical: 'var(--critical)'};

function color(id) {
  let h = 0; for (const c of id) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return colors[h % colors.length];
}

function draw() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  for (const z of zones) {
    ctx.beginPath();
    z.polygon.forEach(([x, y], i) => i ? ctx.lineTo(x*S, y*S) : ctx.moveTo(x*S, y*S));
    ctx.closePath();
    const forb = z.kind === 'forbidden';
    ctx.fillStyle = forb ? 'rgba(239,68,68,.10)' : 'rgba(34,197,94,.07)';
    ctx.strokeStyle = forb ? 'rgba(239,68,68,.65)' : 'rgba(34,197,94,.55)';
    ctx.fill(); ctx.setLineDash(forb ? [6,4] : []); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = forb ? 'rgba(239,68,68,.8)' : 'rgba(34,197,94,.8)';
    ctx.font = '11px system-ui';
    ctx.fillText(z.name, z.polygon[0][0]*S + 6, z.polygon[0][1]*S + 14);
  }
  for (const [id, pts] of trails) {
    if (!pts.length) continue;
    const c = color(id);
    ctx.strokeStyle = c; ctx.lineWidth = 1.6; ctx.globalAlpha = .65;
    ctx.beginPath();
    pts.forEach((p, i) => i ? ctx.lineTo(p.x*S, p.y*S) : ctx.moveTo(p.x*S, p.y*S));
    ctx.stroke(); ctx.globalAlpha = 1;
    const last = pts[pts.length-1];
    ctx.fillStyle = c;
    ctx.beginPath(); ctx.arc(last.x*S, last.y*S, 5, 0, 7); ctx.fill();
    ctx.font = '10px ui-monospace, monospace';
    ctx.fillText(id.replace('SIM-',''), last.x*S + 8, last.y*S - 6);
  }
}

function log(msg) {
  const el = document.getElementById('log');
  const d = document.createElement('div');
  d.textContent = new Date().toLocaleTimeString() + '  ' + msg;
  el.prepend(d);
  while (el.children.length > 80) el.lastChild.remove();
}

function renderRisks() {
  const el = document.getElementById('risks');
  const rows = [...risks.entries()].sort((a, b) => b[1].risk - a[1].risk);
  if (!rows.length) return;
  el.innerHTML = '';
  for (const [dev, r] of rows) {
    const row = document.createElement('div');
    row.className = 'riskrow';
    const c = levelColor[r.level] || 'var(--ok)';
    row.innerHTML =
      '<span class="dev">' + dev.replace('SIM-','') + '</span>' +
      '<div class="riskbar"><div style="width:' + r.risk + '%;background:' + c + '"></div></div>' +
      '<span class="val" style="color:' + c + '">' + r.risk.toFixed(0) + ' · ' + r.level + '</span>';
    row.title = 'règles=' + r.components.rules + ' · ml=' + r.components.ml + ' · profil=' + r.components.profile;
    el.appendChild(row);
  }
}

function ensureDeviceOption(dev) {
  const sel = document.getElementById('tlDevice');
  if (![...sel.options].some(o => o.value === dev)) {
    const o = document.createElement('option');
    o.value = dev; o.textContent = dev;
    sel.appendChild(o);
  }
}

async function loadTimeline() {
  const dev = document.getElementById('tlDevice').value;
  const el = document.getElementById('timeline');
  if (!dev) { el.innerHTML = '<div style="color:var(--muted);font-size:12px">Sélectionne un appareil.</div>'; return; }
  const data = await (await fetch('/api/timeline/' + dev)).json();
  el.innerHTML = '';
  for (const e of data.entries.slice().reverse()) {
    const d = document.createElement('div');
    d.className = 'tl-entry';
    const t = new Date(e.t).toLocaleTimeString();
    d.innerHTML = '<span class="tl-t">' + t + '</span>' +
      '<span class="tl-k ' + e.kind + '">' + e.kind + '</span>' +
      '<span><b style="font-weight:600">' + e.title + '</b>' +
      (e.detail ? ' <span style="color:var(--muted)">— ' + e.detail + '</span>' : '') + '</span>';
    el.appendChild(d);
  }
  if (!data.entries.length) el.innerHTML = '<div style="color:var(--muted);font-size:12px">Aucune entrée.</div>';
}

function addAnomaly(a, explanation) {
  counts[a.severity] = (counts[a.severity] || 0) + 1;
  document.getElementById('c-' + a.severity).textContent = counts[a.severity];
  const isMl = a.rule_id.startsWith('ML_');
  const card = document.createElement('div');
  card.className = 'card ' + a.severity;
  let explainHtml = '';
  if (explanation) {
    explainHtml = '<div class="explain">' +
      '<div style="font-size:12px;color:var(--muted);margin-bottom:5px">Pourquoi cette anomalie ?</div>' +
      explanation.factors.map(f =>
        '<div class="factor">' + f.factor +
        ' <span style="color:var(--muted)">(source: ' + f.source + ', poids ' + f.weight.toFixed(2) + ')</span>' +
        '<small>' + f.detail + '</small></div>'
      ).join('') + '</div>';
  }
  card.innerHTML =
    '<div class="top"><span class="chip ' + a.severity + '">' + a.severity + '</span>' +
    (isMl ? '<span class="chip ml">ML</span>' : '') +
    '<span class="title">' + a.title + '</span></div>' +
    '<div class="msg">' + a.message + '</div>' +
    '<div class="meta">' + a.rule_id + ' · ' + a.device_id + ' · ' + a.detected_at + '</div>' +
    explainHtml;
  if (explanation) card.onclick = () => card.classList.toggle('open');
  document.getElementById('feed').prepend(card);
}

function addResult(r) {
  const tr = document.createElement('tr');
  tr.innerHTML =
    '<td>' + r.label + '</td>' +
    '<td><code>' + (r.expected.length ? r.expected.join('<br>') : '—') + '</code></td>' +
    '<td><code>' + (r.detected.length ? r.detected.join('<br>') : '—') + '</code></td>' +
    '<td><span class="badge ' + (r.pass ? 'pass">PASS' : 'fail">FAIL') + '</span></td>';
  document.getElementById('results').appendChild(tr);
}

function resetUI() {
  trails.clear(); risks.clear();
  for (const k of Object.keys(counts)) { counts[k] = 0; document.getElementById('c-' + k).textContent = '0'; }
  document.getElementById('feed').innerHTML = '';
  document.getElementById('results').innerHTML = '';
  document.getElementById('demoSummary').textContent = '';
  document.getElementById('risks').innerHTML = '<div style="color:var(--muted);font-size:12px">Lance un scénario pour voir les scores.</div>';
  document.getElementById('tlDevice').innerHTML = '<option value="">— appareil —</option>';
  document.getElementById('timeline').innerHTML = '<div style="color:var(--muted);font-size:12px">Sélectionne un appareil.</div>';
  draw();
  log('— réinitialisé —');
}

async function showMetrics() {
  const m = await (await fetch('/api/metrics')).json();
  const panel = document.getElementById('metricsPanel');
  panel.style.display = 'block';
  document.getElementById('metricsOverall').innerHTML =
    '<b>Global</b> (' + m.n_scenarios + ' scénarios) — précision <b>' + m.overall.precision +
    '</b> · rappel <b>' + m.overall.recall + '</b> · F1 <b>' + m.overall.f1 +
    '</b> · FPR <b>' + m.overall.fpr + '</b>';
  const tb = document.getElementById('metricsBody');
  tb.innerHTML = '';
  for (const r of m.per_rule) {
    if (r.tp + r.fp + r.fn === 0) continue;
    const tr = document.createElement('tr');
    tr.innerHTML = '<td><code>' + r.rule_id + '</code></td><td>' + r.precision + '</td><td>' + r.recall +
      '</td><td>' + r.f1 + '</td><td>' + r.fpr + '</td><td>' + r.tp + '/' + r.fp + '/' + r.fn + '</td>';
    tb.appendChild(tr);
  }
  log('Métriques calculées: F1=' + m.overall.f1 + ' FPR=' + m.overall.fpr);
}

async function init() {
  const st = await (await fetch('/api/state')).json();
  zones = st.zones;
  draw();
  document.getElementById('mlbadge').textContent =
    st.ml_models.length ? 'ML: ' + st.ml_models.join(', ') : 'ML: aucun modèle (règles seules)';
  const grid = document.getElementById('scenarios');
  for (const sc of st.scenarios) {
    const b = document.createElement('button');
    b.innerHTML = sc.label + '<small>' + sc.description + '</small>';
    b.onclick = () => fetch('/api/scenario/' + sc.name, {method: 'POST'});
    grid.appendChild(b);
  }
  const tb = document.querySelector('#rulesTable tbody');
  for (const r of st.rules) {
    const tr = document.createElement('tr');
    tr.innerHTML = '<td><code>' + r.rule_id + '</code></td><td>' + r.category +
      '</td><td><span class="chip ' + r.severity + '">' + r.severity + '</span></td><td>' + r.description + '</td>';
    tb.appendChild(tr);
  }
  for (const a of st.anomalies.reverse()) addAnomaly(a, null);
  for (const r of st.risks) {
    risks.set(r.device_id, {risk: r.risk, level: r.level,
      components: {rules: r.rule_component, ml: r.ml_component, profile: r.profile_component}});
    ensureDeviceOption(r.device_id);
  }
  renderRisks();
}

function connect() {
  const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws');
  ws.onopen = () => document.getElementById('wsdot').classList.add('on');
  ws.onclose = () => { document.getElementById('wsdot').classList.remove('on'); setTimeout(connect, 1500); };
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.type === 'telemetry') {
      if (m.x !== null && m.y !== null) {
        if (!trails.has(m.device_id)) trails.set(m.device_id, []);
        const t = trails.get(m.device_id);
        t.push({x: m.x, y: m.y});
        if (t.length > 60) t.shift();
        draw();
      }
      ensureDeviceOption(m.device_id);
    } else if (m.type === 'risk') {
      risks.set(m.device_id, {risk: m.risk, level: m.level, components: m.components});
      renderRisks();
      ensureDeviceOption(m.device_id);
    } else if (m.type === 'anomaly') {
      addAnomaly(m.data, m.explanation);
      log('⚠ ' + m.data.rule_id + ' [' + m.data.severity + '] ' + m.data.device_id);
      const sel = document.getElementById('tlDevice');
      if (sel.value === m.data.device_id) loadTimeline();
    } else if (m.type === 'scenario_start') {
      log('▶ Scénario: ' + m.label);
    } else if (m.type === 'scenario_end') {
      addResult(m);
      log((m.pass ? '✔' : '✘') + ' Fin: ' + m.label + ' — détecté: ' + (m.detected.join(', ') || 'aucune'));
    } else if (m.type === 'sweep') {
      log('… sweep périodique (' + m.device_id + ')');
    } else if (m.type === 'demo_end') {
      document.getElementById('demoSummary').textContent = '— ' + m.passed + '/' + m.total + ' scénarios PASS';
      document.getElementById('runDemo').disabled = false;
      log('■ Démo terminée: ' + m.passed + '/' + m.total + ' PASS');
    } else if (m.type === 'reset') {
      resetUI();
    }
  };
}

document.getElementById('runDemo').onclick = async () => {
  document.getElementById('results').innerHTML = '';
  document.getElementById('demoSummary').textContent = '';
  document.getElementById('runDemo').disabled = true;
  const r = await fetch('/api/run-demo', {method: 'POST'});
  if (!r.ok) document.getElementById('runDemo').disabled = false;
};
document.getElementById('resetBtn').onclick = () => fetch('/api/reset', {method: 'POST'});
document.getElementById('metricsBtn').onclick = showMetrics;
document.getElementById('tlDevice').onchange = loadTimeline;

init(); connect();
</script>
</body>
</html>
"""
