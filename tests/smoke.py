"""End-to-end local demo test. Only changes the synthetic scenario."""
import json
import time
from pathlib import Path
from urllib.request import urlopen
from urllib.error import URLError

scenario = Path("demo/scenario")


def read(port, path):
    with urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as response:
        return json.load(response)


def wait(label, condition, seconds=120):
    end = time.monotonic()+seconds
    while time.monotonic() < end:
        try:
            if condition():
                print("PASS", label, flush=True)
                return
        except (URLError, OSError, ValueError, KeyError):
            pass
        time.sleep(3)
    raise SystemExit("Timeout checking "+label)


def delivered(status):
    return any(a["name"] == "RepeatedWorkflowFailures" and a["status"] == status
               and a["at"] >= started for a in read(9108,"/api")["alerts"])


wait("demo exporter", lambda: read(9108,"/api")["mode"] == "demo")
wait("Prometheus scrape", lambda: len(read(9090,"/api/v1/query?query=cicd_success_percent")["data"]["result"])==2)
for uid in ("ismail-ci","ismail-exporter"):
    wait(uid, lambda: read(3000,"/api/dashboards/uid/"+uid)["dashboard"]["uid"] == uid)
started = int(time.time())
try:
    scenario.write_text("failure\n")
    wait("firing notification", lambda: delivered("firing"))
    scenario.write_text("recovery\n")
    wait("resolved notification", lambda: delivered("resolved"))
finally:
    scenario.write_text("healthy\n")
