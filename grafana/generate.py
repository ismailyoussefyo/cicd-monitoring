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
panel("Queue time · P95","cicd_queue_seconds{statistic=\"p95\"}",(0,12,12,6),"timeseries",unit="s")
panel("Check time · P95","cicd_check_duration_seconds",(12,12,12,6),"timeseries","{{repo}} · {{check}}","s")
panel("Check failures · current sample","sum by (check) (cicd_check_failures)",(0,18,12,8),"bargauge","{{check}}")
panel("Consecutive failures","cicd_failure_streak",(12,18,6,4),color="orange")
panel("Reruns in sample","cicd_reruns",(18,18,6,4),color="orange")
panel("Runs by trigger","sum by (event) (cicd_runs_by_event)",(0,26,12,6),"bargauge","{{event}}")
panel("Active workflows",'cicd_runs{status="active"}',(12,26,12,6))
panel("Time to merge · P50","cicd_merge_seconds",(0,32,6,4),unit="s")
panel("Time to first approval · P50","cicd_review_seconds",(6,32,6,4),unit="s")
panel("Merge to successful plan · P50","cicd_apply_seconds",(12,32,6,4),unit="s")
panel("Merged, not applied","cicd_pending_applies",(18,32,6,4),color="orange")
save("pipelines.json","CI · Pipeline health","ismail-ci","ismail-exporter","Collector health")
panel("Source","cicd_demo_mode",(0,0,6,4),mappings=["GitHub","Demo"])
panel("Exporter",'up{job="actions"}',(6,0,6,4),mappings=["Down","Up"])
panel("GitHub quota · live only","cicd_github_rate_remaining",(12,0,6,4))
panel("Repositories monitored","cicd_repositories",(0,17,12,4))
panel("Firing alerts",'count(ALERTS{alertstate="firing"}) or vector(0)',(18,0,6,4),color="orange")
panel("Collection status","cicd_collection_up",(0,4,12,5),mappings=["Failed","OK"])
panel("Snapshot age","time() - (cicd_last_success_timestamp_seconds > 0)",(12,4,12,5),unit="s")
panel("Collection errors since startup","cicd_collection_errors_total",(0,9,12,8),"timeseries")
panel("Scrape time",'scrape_duration_seconds{job="actions"}',(12,9,12,8),"timeseries","Seconds","s")
save("collector.json","CI · Collector health","ismail-exporter","ismail-ci","Pipeline health")
