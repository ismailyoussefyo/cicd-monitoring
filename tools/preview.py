"""Build a portable, synthetic dashboard that needs no service or token."""
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "exporter"))
from collector import DEFAULT, fixture, repositories, summarize

data = {}
for scenario in ("healthy", "failure", "recovery"):
    repos = {}
    for repo in repositories(DEFAULT):
        rows = fixture(repo, scenario)
        repos[repo] = dict(rows=rows, stats=summarize(rows), up=1)
    data[scenario] = dict(mode="demo", remaining=-1, repos=repos, alerts=[])
html = (root / "exporter/index.html").read_text()
html = html.replace('<a href="/metrics">Prometheus metrics ↗</a>', '''<div id="controls">
<button data-state="healthy">1 · Healthy</button>
<button data-state="failure">2 · Three failures</button>
<button data-state="recovery">3 · Recovery</button></div>''')
html = html.replace('</style>', '''button{border-radius:8px;background:#1c2d43;color:#dfebfc;font:600 14px system-ui;padding:11px 14px;margin:3px;border:1px solid #435972;cursor:pointer}
button.selected{color:#09272c;background:#64e6bf;border-color:#64e6bf}</style>''')
html = html.replace("async function refresh()", """const fixtures = """+json.dumps(data)+""";
let scenario = 'healthy';
for(let b of document.querySelectorAll('button'))b.onclick=()=>{scenario=b.dataset.state;refresh()};
async function refresh()""")
html = html.replace("const data=await (await fetch('/api')).json();", """const data=fixtures[scenario];
for(let b of document.querySelectorAll('button'))b.classList.toggle('selected',b.dataset.state===scenario);""")
html = html.replace("'Collected '+new Date(obj.last*1000).toLocaleTimeString()", "'Sample · '+scenario")
html = html.replace('Alertmanager inbox','Alert simulation · RepeatedWorkflowFailures')
html = html.replace("'No notifications received. Alert delivery requires the Compose stack.'",
    """({healthy:'Healthy · No repeated failures.',failure:'Firing after 30 seconds · Three consecutive module failures. Inspect the formatting, validation and unit test jobs.',recovery:'Resolved · The newest run passed. The previous failures remain in the rolling sample.'})[scenario]""")
html = html.replace('refresh();setInterval(refresh,5000)','refresh()')
(root / 'preview.html').write_text(html)
