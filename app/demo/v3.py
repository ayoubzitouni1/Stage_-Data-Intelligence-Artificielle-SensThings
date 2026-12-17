"""V3 standalone demo — the whole intelligence layer without Mongo/Redis.

    uvicorn app.demo.v3:app --port 8101

One page, three buttons:
  - Localisation : simulated walk → fusion+Kalman estimates vs ground truth
    (RMSE/CEP), rendered on the room canvas.
  - Scénario fraude : intruder + collaborative trio → V1 rules → correlation
    incidents → digital-twin journal, replayed on canvas (play/pause/speed/
    scrub) + movement heatmap overlay.
  - Charge : run_load(100 devices) live, throughput report.

The V1/V2 demo (port 8100) is untouched — this is a separate app.
"""

from datetime import timedelta

from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse

from app.services.analytics.correlation import CorrelationEngine
from app.services.analytics.digital_twin import DigitalTwin
from app.services.analytics.heatmap.builder import HeatmapBuilder, HeatmapKey
from app.services.analytics.heatmap.export import to_json as heatmap_to_json
from app.services.analytics.pipeline import AnalyticsPipeline
from app.services.anomaly.events import Position, TelemetryEvent, ZoneDef
from app.services.localization import (
    DefaultLocalizationEngine,
    LocalizationConfig,
    RoomSimulator,
)
from app.services.localization.evaluation import evaluate_estimates
from app.services.localization.simulator import default_anchors
from app.simulator_v3.loadgen import START, run_load

app = FastAPI(title="T3-Shield — Démo V3", docs_url=None, redoc_url=None)

CFG = LocalizationConfig()
ZONES = [
    ZoneDef(name="salle", kind="authorized",
            polygon=[(0, 0), (CFG.room_width_m, 0), (CFG.room_width_m, CFG.room_height_m), (0, CFG.room_height_m)]),
    ZoneDef(name="réserve interdite", kind="forbidden",
            polygon=[(16, 8), (20, 8), (20, 12), (16, 12)]),
]


@app.get("/demo/localization")
def demo_localization(seed: int = Query(default=7), duration: int = Query(default=120, le=600)):
    sim = RoomSimulator(config=CFG, seed=seed)
    frames, truth = sim.generate("demo-device", duration_s=float(duration),
                                 profile="invigilator", blackouts=[(50.0, 58.0)])
    engine = DefaultLocalizationEngine(sim.anchors, CFG)
    estimates = [e for f in frames if (e := engine.process(f)) is not None]
    report = evaluate_estimates(estimates, truth)
    return {
        "room": {"w": CFG.room_width_m, "h": CFG.room_height_m},
        "anchors": [a.model_dump() for a in default_anchors(CFG.room_width_m, CFG.room_height_m)],
        "truth": [{"t": t.isoformat(), "x": round(x, 2), "y": round(y, 2)} for t, x, y in truth],
        "estimates": [e.model_dump(mode="json") for e in estimates],
        "accuracy": report.as_dict(),
    }


@app.get("/demo/fraud")
def demo_fraud():
    pipeline = AnalyticsPipeline(zones=ZONES, dataset_enabled=False)
    correlation = CorrelationEngine()
    twin = DigitalTwin()
    twin.configure_room("salle-1", name="Salle 1", width_m=CFG.room_width_m,
                        height_m=CFG.room_height_m, zones=ZONES)
    heatmap = HeatmapBuilder()

    def feed(dev: str, x: float, y: float, sec: int):
        e = TelemetryEvent(device_id=dev, client_id="demo", org_unit_id="salle-1",
                           timestamp=START + timedelta(seconds=sec),
                           position=Position(x=x, y=y), mobile=True)
        res = pipeline.process_event(e)
        twin.apply_telemetry(e)
        heatmap.add_position("salle-1", e.position, e.timestamp)
        # Positions enter the twin journal so the replay shows movement.
        from app.services.localization.models import PositionEstimate
        twin.apply_position("salle-1", PositionEstimate(
            device_id=dev, timestamp=e.timestamp, position=e.position,
            confidence=0.9, error_m=0.3, accuracy_m=0.6, speed_mps=0.8,
        ))
        for a in res.anomalies:
            twin.apply_anomaly(a)
        return res.anomalies

    anomalies = []
    # The intruder drifts from the center into the forbidden corner.
    for i in range(12):
        anomalies += feed("intrus", min(10 + i * 0.8, 19.5), min(6 + i * 0.5, 11.5), i * 5)
    # The trio strikes twice, synchronously.
    for t_base in (120, 300):
        for k, dev in enumerate(("complice-1", "complice-2", "complice-3")):
            anomalies += feed(dev, 2.0 + k, 2.0, t_base - 30 + k)
            anomalies += feed(dev, 18.0, 10.0, t_base + k)
            anomalies += feed(dev, 2.0 + k, 2.0, t_base + 60 + k)

    incidents = correlation.feed(anomalies, START + timedelta(seconds=600))
    grid = heatmap.query("movement", "salle-1")
    return {
        "room": {"w": CFG.room_width_m, "h": CFG.room_height_m},
        "zones": [z.model_dump() for z in ZONES],
        "anomalies": [a.model_dump(mode="json") for a in anomalies],
        "incidents": [i.model_dump(mode="json") for i in incidents],
        "graph": correlation.graph().to_dict(),
        "journal": twin.export_journal(),
        "final_state": twin.state("salle-1"),
        "heatmap": heatmap_to_json(grid, HeatmapKey(kind="movement", scope_id="salle-1", day=None, hour=None)),
    }


@app.get("/demo/load")
def demo_load(devices: int = Query(default=100, le=2000)):
    return run_load(devices=devices, duration_s=30.0, hz=0.5, seed=7).as_dict()


PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<title>T3-Shield — Démo V3</title>
<style>
 :root{color-scheme:light dark}
 body{font-family:system-ui,sans-serif;margin:1.2rem;max-width:1100px}
 button{margin:.2rem .4rem .2rem 0;padding:.45rem .9rem;cursor:pointer}
 canvas{border:1px solid #8886;border-radius:6px;max-width:100%}
 #log{white-space:pre-wrap;font-family:ui-monospace,monospace;font-size:.85rem;
      background:#8881;padding:.6rem;border-radius:6px;max-height:14rem;overflow:auto}
 .row{display:flex;gap:1rem;flex-wrap:wrap;align-items:flex-start}
 input[type=range]{width:260px;vertical-align:middle}
</style></head><body>
<h2>T3-Shield — Couche d'intelligence V3 (démo autonome)</h2>
<p>Sans Mongo ni Redis : fusion de capteurs + Kalman, règles V1, corrélation,
jumeau numérique avec relecture, heatmap, charge.</p>
<div>
 <button onclick="runLoc()">📍 Localisation (fusion + Kalman)</button>
 <button onclick="runFraud()">🚨 Scénario fraude + relecture</button>
 <button onclick="runLoad()">⚡ Charge 100 devices</button>
</div>
<div class="row">
 <div>
  <canvas id="room" width="700" height="420"></canvas>
  <div id="controls" style="display:none">
   <button onclick="player.toggle()">⏯</button>
   <button onclick="player.setSpeed(1)">×1</button>
   <button onclick="player.setSpeed(4)">×4</button>
   <button onclick="player.setSpeed(16)">×16</button>
   <button onclick="player.back()">⏪ -30s</button>
   <input type="range" id="scrub" min="0" max="1000" value="0"
          oninput="player.scrub(this.value/1000)">
   <span id="clock"></span>
  </div>
 </div>
 <div style="flex:1;min-width:280px"><div id="log">Prêt.</div></div>
</div>
<script>
const cv = document.getElementById('room'), cx = cv.getContext('2d');
const log = m => { const el = document.getElementById('log');
  el.textContent = (typeof m==='string'?m:JSON.stringify(m,null,2)) + "\\n\\n" + el.textContent; };
let scale = 34, H = 12;
const px = (x,y) => [x*scale+10, cv.height-10-(y*scale)];

function drawRoom(w,h,zones,heat){
  scale = Math.min((cv.width-20)/w,(cv.height-20)/h); H=h;
  cx.clearRect(0,0,cv.width,cv.height);
  if(heat){const m=heat.matrix,mx=heat.max||1,c=heat.cell_m;
    for(let r=0;r<m.length;r++)for(let k=0;k<m[r].length;k++){const v=m[r][k];
      if(v>0){cx.fillStyle=`rgba(255,90,0,${0.08+0.5*v/mx})`;
        const [ax,ay]=px(k*c,(r+1)*c); cx.fillRect(ax,ay,c*scale,c*scale);}}}
  cx.strokeStyle='#888'; cx.lineWidth=2;
  cx.strokeRect(10,cv.height-10-h*scale,w*scale,h*scale);
  (zones||[]).forEach(z=>{ if(z.kind!=='forbidden')return;
    cx.beginPath(); z.polygon.forEach(([x,y],i)=>{const [a,b]=px(x,y); i?cx.lineTo(a,b):cx.moveTo(a,b);});
    cx.closePath(); cx.fillStyle='rgba(220,40,40,.18)'; cx.fill();
    cx.strokeStyle='rgba(220,40,40,.7)'; cx.stroke(); });
}
function drawDevices(devs){
  Object.values(devs||{}).forEach(d=>{ if(!d.position)return;
    (d.path||[]).slice(-60).forEach((p,i,arr)=>{ if(!i)return;
      const [a,b]=px(arr[i-1].x,arr[i-1].y),[c2,e]=px(p.x,p.y);
      cx.strokeStyle='rgba(70,130,255,.45)'; cx.lineWidth=1.5;
      cx.beginPath();cx.moveTo(a,b);cx.lineTo(c2,e);cx.stroke(); });
    const [a,b]=px(d.position.x,d.position.y);
    cx.fillStyle = d.risk_level==='critical'?'#d32':'#2a6df4';
    cx.beginPath();cx.arc(a,b,6,0,7);cx.fill();
    cx.fillStyle='currentColor';cx.font='11px sans-serif';
    cx.fillText(d.device_id,a+8,b-6); });
}

async function runLoc(){
  document.getElementById('controls').style.display='none';
  log('Simulation + fusion + Kalman…');
  const d = await (await fetch('/demo/localization')).json();
  drawRoom(d.room.w,d.room.h,[]);
  d.anchors.forEach(a=>{const [x,y]=px(a.x,a.y);cx.fillStyle=a.kind==='uwb'?'#0a5':'#a50';
    cx.fillRect(x-4,y-4,8,8);});
  cx.strokeStyle='rgba(120,120,120,.9)';cx.lineWidth=1.2;cx.beginPath();
  d.truth.forEach((p,i)=>{const [a,b]=px(p.x,p.y); i?cx.lineTo(a,b):cx.moveTo(a,b);});cx.stroke();
  cx.strokeStyle='rgba(40,110,255,.95)';cx.lineWidth=2;cx.beginPath();
  d.estimates.forEach((e,i)=>{const [a,b]=px(e.position.x,e.position.y);
    i?cx.lineTo(a,b):cx.moveTo(a,b);});cx.stroke();
  const dr = d.estimates.filter(e=>e.method==='dead_reckoning').length;
  log({precision:d.accuracy, estimations:d.estimates.length,
       dead_reckoning:dr, note:'gris=vérité terrain, bleu=estimée Kalman, carrés=ancres'});
}

let player=null, fraud=null;
class Player{
  constructor(journal,room,zones,heat){ this.j=journal.map(e=>({...e,ts:Date.parse(e.t)}));
    this.t0=this.j[0].ts; this.t1=this.j[this.j.length-1].ts;
    this.clock=this.t0; this.speed=4; this.playing=true;
    this.room=room; this.zones=zones; this.heat=heat;
    this.timer=setInterval(()=>this.tick(),100); }
  state(){ const devs={};
    for(const e of this.j){ if(e.ts>this.clock)break;
      if(e.kind==='position'){const p=e.payload;
        const d=devs[p.device_id]??={device_id:p.device_id,path:[]};
        d.position=p.position; d.path.push({x:p.position.x,y:p.position.y}); }
      if(e.kind==='anomaly'){(e.payload.device_ids||[]).forEach(id=>{
        if(devs[id])devs[id].risk_level='critical';});} }
    return devs; }
  render(){ drawRoom(this.room.w,this.room.h,this.zones,this.heat);
    drawDevices(this.state());
    const f=(this.clock-this.t0)/(this.t1-this.t0||1);
    document.getElementById('scrub').value=Math.round(f*1000);
    document.getElementById('clock').textContent=
      new Date(this.clock).toLocaleTimeString()+' ×'+this.speed; }
  tick(){ if(this.playing){ this.clock=Math.min(this.clock+100*this.speed,this.t1);} this.render(); }
  toggle(){this.playing=!this.playing} setSpeed(s){this.speed=s}
  back(){this.clock=Math.max(this.t0,this.clock-30000);this.render()}
  scrub(f){this.clock=this.t0+f*(this.t1-this.t0);this.playing=false;this.render()}
}
async function runFraud(){
  log('Scénario fraude : intrus + trio synchronisé…');
  fraud = await (await fetch('/demo/fraud')).json();
  if(player)clearInterval(player.timer);
  player = new Player(fraud.journal, fraud.room, fraud.zones, fraud.heatmap);
  document.getElementById('controls').style.display='block';
  log({anomalies:fraud.anomalies.length,
       regles:[...new Set(fraud.anomalies.map(a=>a.rule_id))],
       incidents:fraud.incidents.map(i=>({kind:i.kind,titre:i.title,score:i.score,devices:i.device_ids}))});
}
async function runLoad(){
  log('Charge 100 devices en cours…');
  log(await (await fetch('/demo/load?devices=100')).json());
}
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return PAGE
