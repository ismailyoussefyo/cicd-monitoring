import json
import os
import sys
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
from io import BytesIO

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "exporter"))
os.environ["MODE"] = "demo"
import collector as c
import server


class Monitor(unittest.TestCase):
    def test_scenarios(self):
        for name, pct, streak in [("healthy",100,0),("failure",85,3),("recovery",85,0)]:
            stats = c.summarize(c.fixture("demo/module",name))
            self.assertEqual((stats["success_pct"],stats["streak"]),(pct,streak))
            self.assertEqual(sum(stats["failures"].values()),0 if pct == 100 else 3)
        waiting = c.summarize(c.fixture("demo/workspace","failure"))["delivery"]["pending"]
        self.assertEqual(waiting[0]["state"],"pending")

    def test_empty_and_cancelled(self):
        for rows in ([], [dict(status="cancelled",checks={},duration=8)]):
            self.assertIsNone(c.summarize(rows)["success_pct"])
            self.assertIsNone(c.summarize(rows)["p95"])

    def test_percentiles(self):
        rows = [dict(status="success",duration=x,checks={}) for x in range(1,21)]
        self.assertEqual(c.summarize(rows)["p95"],19)
        self.assertEqual(c.summarize(rows)["p50"],10)
        self.assertEqual(c.summarize(rows)["avg"],10.5)

    def test_label_safety(self):
        for value in ('org/repo"','../repo','org/..','https://github.com/a/b','*/repo'):
            with self.assertRaises(ValueError):
                c.repositories(value)
        self.assertEqual(c.repositories("ismailyoussefyo/*"),["ismailyoussefyo/*"])

    def test_job_matching(self):
        for name in c.CHECKS:
            self.assertEqual(c.check_name("module / "+name),name)
        self.assertIsNone(c.check_name("module / Module quality gate"))

    def test_attempt_cache(self):
        client = c.Github("unused")
        item = dict(id=42,run_number=5,name="CI",run_attempt=1,conclusion="failure",
                    created_at="2025-01-01T10:00:00Z",updated_at="2025-01-01T10:00:20Z")
        runs = dict(workflow_runs=[item])
        jobs = dict(total_count=1,jobs=[dict(name="module / terraform-fmt",conclusion="failure")])
        def fake(path):
            if "/jobs?" in path:
                return jobs
            if "/actions/runs?" in path:
                return runs
            return []
        client.get = Mock(side_effect=fake)
        row = client.read("org/test")["runs"][0]
        self.assertEqual(row["duration"],20)
        self.assertEqual(row["checks"]["terraform-fmt"],"failure")
        client.read("org/test")
        self.assertEqual(sum("/jobs?" in call.args[0] for call in client.get.call_args_list),1)
        item["run_attempt"]=2
        client.read("org/test")
        self.assertTrue(any("/attempts/2/" in call.args[0] for call in client.get.call_args_list))

    def test_collection_and_metrics(self):
        with patch.object(server.time,"sleep",side_effect=StopIteration):
            with self.assertRaises(StopIteration):
                server.poll()
        metrics = list(c.metrics(server.snapshot))
        self.assertIn("cicd_demo_mode 1",metrics)
        self.assertEqual(sum(x.startswith("cicd_check_failures{") for x in metrics),12)
        self.assertFalse(any("unused" in x for x in metrics))

    def test_failed_poll_does_not_claim_success(self):
        with patch.object(server,"mode","live"),patch.object(server.client,"read",side_effect=TimeoutError),patch.object(server.time,"sleep",side_effect=StopIteration):
            with self.assertRaises(StopIteration):
                server.poll()
        output = "\n".join(c.metrics(server.snapshot))
        self.assertNotIn("cicd_success_percent", output)
        self.assertIn('cicd_collection_up{repo="ismailyoussefyo/ismail-terraform-module"} 0',output)

    def test_webhook_and_http(self):
        body = json.dumps({"alerts":[{"labels":{"alertname":"RepeatedWorkflowFailures"},"status":"resolved"}]}).encode()
        req = Mock()
        req.makefile.return_value=BytesIO(b"POST /alerts HTTP/1.0\r\nContent-Length: "+str(len(body)).encode()+b"\r\n\r\n"+body)
        server.Handler(req,("127.0.0.1",9108),Mock())
        self.assertEqual(server.alerts[0]["status"],"resolved")
        for path, marker in [(b"/metrics",b"cicd_demo_mode"),(b"/api",b"RepeatedWorkflowFailures"),(b"/",b"Pipeline health")]:
            req.reset_mock()
            req.makefile.return_value=BytesIO(b"GET "+path+b" HTTP/1.0\r\n\r\n")
            server.Handler(req,("127.0.0.1",9108),Mock())
            self.assertIn(marker,b"".join(call.args[0] for call in req.sendall.call_args_list))

    def test_discovery_and_delivery_metrics(self):
        client = c.Github("unused")
        client.get = Mock(return_value=[
            dict(full_name="org/new", archived=False),
            dict(full_name="org/old", archived=True)])
        names, total = client.expand(["org/*", "org/extra"])
        self.assertEqual(names, ["org/new", "org/extra"])
        self.assertEqual(total, 2)
        stats = c.summarize(c.fixture("demo/workspace", "failure"))
        text = "\n".join(c.metrics(dict(mode="demo", remaining=-1, limit=-1, discovered=2,
                                        repos={"demo/workspace": dict(rows=c.fixture("demo/workspace","failure")["runs"],
                                                                      stats=stats, up=1, last=1, errors=0)})))
        self.assertIn("cicd_queue_seconds", text)
        self.assertIn("cicd_pending_applies", text)
        self.assertIn('cicd_repositories 2', text)

    def test_dashboards(self):
        for name in ("collector","pipelines"):
            doc=json.loads((ROOT/"grafana/dashboards"/(name+".json")).read_text())
            self.assertGreater(len(doc["panels"]),5)
            self.assertTrue(all(p["datasource"]["uid"]=="ci-prom" for p in doc["panels"]))

if __name__=="__main__":
    unittest.main()
