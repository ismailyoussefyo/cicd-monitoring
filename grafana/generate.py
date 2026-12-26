"""Regenerate both provisioned Grafana dashboards using the standard library."""
from pathlib import Path
import json

ds = dict(type="prometheus", uid="ci-prom")
panels = []


def panel(name, expr, pos, kind="stat", legend="{{repo}}", unit="short", color="blue", mappings=None):
    x, y, w, h = pos
    opts = {"legend": {"displayMode":"list","placement":"bottom"}, "tooltip":{"mode":"multi"}}
    defaults = dict(unit=unit, color={"mode":"palette-classic"})
    if kind == "stat":
        opts = dict(colorMode="value", graphMode="none", textMode="auto",
                    reduceOptions=dict(calcs=["lastNotNull"],fields="",values=False))
        defaults["color"] = {"mode":"fixed","fixedColor":color}
    if mappings:
        defaults["mappings"] = [dict(type="value", options={str(i):dict(text=v) for i,v in enumerate(mappings)})]
    if kind == "bargauge":
        opts = dict(displayMode="gradient", orientation="horizontal",
                    reduceOptions=dict(calcs=["lastNotNull"],fields="",values=False))
        defaults["min"] = 0
    panels.append(dict(id=len(panels)+1, title=name, type=kind, datasource=ds,
                       gridPos=dict(x=x,y=y,w=w,h=h), options=opts,
                       fieldConfig=dict(defaults=defaults,overrides=[]),
                       targets=[dict(expr=expr, refId="A", datasource=ds, legendFormat=legend,
                                     instant=kind!="timeseries",range=kind=="timeseries")]))


def save(file, title, uid, other, other_name):
    doc = dict(title=title,uid=uid,schemaVersion=41,version=1,refresh="10s",editable=False,
               time={"from":"now-30m","to":"now"},timezone="browser",panels=panels,
               links=[dict(type="link",title=other_name,url="/d/"+other,includeVars=False,keepTime=True)])
    (Path(__file__).parent/"dashboards"/file).write_text(json.dumps(doc,indent=2)+"\n")
    panels.clear()


panel("Source","cicd_demo_mode",(0,0,5,4),mappings=["GitHub","Demo"])
panel("Runs in sample","sum(cicd_runs)",(5,0,5,4))
panel("Passed",'sum(cicd_runs{status="success"})',(10,0,5,4),color="green")
panel("Failed",'sum(cicd_runs{status="failure"})',(15,0,5,4),color="red")
panel("Cancelled",'sum(cicd_runs{status="cancelled"})',(20,0,4,4),color="orange")
panel("Success rate · latest 20 runs per repo","cicd_success_percent",(0,4,12,8),"timeseries",unit="percent")
panel("Run time · mean and P95","cicd_duration_seconds",(12,4,12,8),"timeseries","{{repo}} · {{statistic}}","s")
panel("Module check failures · current sample","sum by (check) (cicd_check_failures)",(0,12,12,9),"bargauge","{{check}}")
panel("Consecutive failures","cicd_failure_streak",(12,12,12,5),color="orange")
panel("Active workflows",'cicd_runs{status="active"}',(12,17,12,4))
save("pipelines.json","CI · Pipeline health","ismail-ci","ismail-exporter","Collector health")
panel("Source","cicd_demo_mode",(0,0,6,4),mappings=["GitHub","Demo"])
panel("Exporter",'up{job="actions"}',(6,0,6,4),mappings=["Down","Up"])
panel("GitHub quota · live only","cicd_github_rate_remaining",(12,0,6,4))
panel("Firing alerts",'count(ALERTS{alertstate="firing"}) or vector(0)',(18,0,6,4),color="orange")
panel("Collection status","cicd_collection_up",(0,4,12,5),mappings=["Failed","OK"])
panel("Snapshot age","time() - (cicd_last_success_timestamp_seconds > 0)",(12,4,12,5),unit="s")
panel("Collection errors since startup","cicd_collection_errors_total",(0,9,12,8),"timeseries")
panel("Scrape time",'scrape_duration_seconds{job="actions"}',(12,9,12,8),"timeseries","Seconds","s")
save("collector.json","CI · Collector health","ismail-exporter","ismail-ci","Pipeline health")
