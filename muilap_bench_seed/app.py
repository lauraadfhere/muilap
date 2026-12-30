from fastapi import FastAPI
from fastapi.responses import HTMLResponse
import bench

app = FastAPI(title="MUILAP Guard Bench")
MODELS = ["nvidia/nemotron-3-ultra-550b-a55b", "nvidia/nemotron-3.5-lightning-30b-a3b"]

PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>MUILAP Guard Bench</title>
<style>:root{color-scheme:light dark}body{font:16px system-ui;max-width:760px;margin:2rem auto;padding:0 1rem}
button{margin:4px;padding:8px 12px}pre{overflow:auto;border:1px solid #8886;padding:1rem}</style>
<h1>MUILAP Guard Bench</h1><p>Synthetic data only. Not for clinical use.</p>
<button onclick="run('scenarios')">Gate scenarios</button>
<button onclick="run('oracle')">Random cases</button>
<button onclick="run('counterfactual')">Dependency test</button>
<button onclick="run('llm?m=0')">Nemotron Ultra</button>
<button onclick="run('llm?m=1')">Nemotron Lightning</button>
<pre id=o>Choose a test.</pre>
<script>async function run(p){o.textContent='Running...';try{const r=await fetch('/api/'+p,{method:'POST'});
o.textContent=r.ok?JSON.stringify(await r.json(),null,2):'Error '+r.status+' (check the terminal)'}
catch(e){o.textContent=e}}</script>"""

@app.get("/", response_class=HTMLResponse)
def home(): return PAGE
@app.post("/api/scenarios")
def s(): return bench.scenarios()
@app.post("/api/oracle")
def o(): return bench.random_oracle()
@app.post("/api/counterfactual")
def c(): return bench.counterfactual()
@app.post("/api/llm")
def m(m: int = 0): return bench.llm(MODELS[m])
