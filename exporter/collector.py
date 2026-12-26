"""Bounded GitHub Actions snapshots. No cloud or GitHub write operations."""
import json
import math
import re
from datetime import datetime
from urllib.request import Request, urlopen

CHECKS = ("terraform-fmt", "terraform-validate", "terraform-test", "tflint", "checkov", "gitleaks")
DEFAULT = "ismailyoussefyo/ismail-terraform-module,ismailyoussefyo/ismail-terraform-workspace"
WINDOW = 20


def repositories(value):
    names = list(dict.fromkeys(item.strip() for item in value.split(",")))
    if len(names) > 5 or any(not re.fullmatch(r"[\w-]+/[\w.-]+", x, re.ASCII)
                             or x.split("/")[1] in (".", "..") for x in names):
        raise ValueError("Expected one to five owner/repository names")
    return names


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def result(value):
    if value in ("success", "cancelled", "skipped", "neutral"):
        return value
    return "failure" if value else "active"


def check_name(name):
    leaf = name.split(" / ")[-1].lower().strip()
    for key in CHECKS:
        if leaf in (key, "("+key+")") or leaf.endswith(" ("+key+")"):
            return key
    return None


class Github:
    def __init__(self, token):
        self.token = token
        self.remaining = -1
        self.cache = {}

    def get(self, path):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "ismail-cicd-monitoring"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        req = Request("https://api.github.com/repos/" + path, headers=headers)
        with urlopen(req, timeout=12) as response:
            self.remaining = int(response.headers.get("X-RateLimit-Remaining", -1))
            return json.load(response)

    def read(self, repo):
        runs = self.get(f"{repo}/actions/runs?per_page={WINDOW}")["workflow_runs"]
        data, used = [], set()
        for run in runs:
            status = result(run["conclusion"])
            start = run.get("run_started_at") or run["created_at"]
            duration = max(0, timestamp(run["updated_at"]) - timestamp(start)) if status != "active" else None
            checks = {}
            if status == "failure":
                key = (repo, int(run["id"]), int(run["run_attempt"]))
                used.add(key)
                if key not in self.cache:
                    path = f"{repo}/actions/runs/{key[1]}/attempts/{key[2]}/jobs?per_page=100"
                    jobs = self.get(path)
                    if jobs["total_count"] > len(jobs["jobs"]):
                        raise ValueError("Too many jobs for this lab")
                    self.cache[key] = {check_name(j["name"]): result(j["conclusion"])
                                       for j in jobs["jobs"] if check_name(j["name"])}
                checks = self.cache[key]
            data.append(dict(number=run["run_number"], workflow=run["name"], status=status,
                             duration=duration, checks=checks, id=run["id"]))
        self.cache = {k: v for k, v in self.cache.items() if k[0] != repo or k in used}
        return data


def fixture(repo, scenario):
    if scenario not in ("healthy", "failure", "recovery"):
        raise ValueError("Unknown demo scenario")
    module = repo.endswith("module")
    count = {"healthy": 0, "failure": 3, "recovery": 4}[scenario] if module else 0
    rows = []
    for index in range(WINDOW):
        number = 120 + count - index
        failed = module and number in (121, 122, 123)
        checks = {CHECKS[(number-121) % 3]: "failure"} if failed else {}
        rows.append(dict(number=number, workflow="Module CI" if module else "Workspace CI",
                         status="failure" if failed else "success",
                         duration=32 + number * 17 % 67 + (0 if module else 55),
                         checks=checks, id=None))
    return rows


def summarize(rows):
    passed = sum(r["status"] == "success" for r in rows)
    failed = sum(r["status"] == "failure" for r in rows)
    durations = sorted(r["duration"] for r in rows if r["status"] in ("success", "failure"))
    streak = 0
    for row in rows:
        if row["status"] == "active":
            continue
        if row["status"] != "failure":
            break
        streak += 1
    return dict(passed=passed, failed=failed, streak=streak,
                success_pct=round(100*passed/(passed+failed), 2) if passed+failed else None,
                avg=round(sum(durations)/len(durations), 1) if durations else None,
                p95=durations[math.ceil(.95*len(durations))-1] if durations else None,
                failures={k: sum(r["checks"].get(k) == "failure" for r in rows) for k in CHECKS})


def metrics(snapshot):
    samples = {}
    def emit(key, value, **labels):
        if value is not None:
            suffix = ",".join(f'{k}="{v}"' for k, v in labels.items())
            samples.setdefault("cicd_"+key, []).append(("{" + suffix + "}" if labels else "") + " " + str(value))
    emit("demo_mode", int(snapshot["mode"] == "demo"))
    if snapshot["remaining"] >= 0:
        emit("github_rate_remaining", snapshot["remaining"])
    for repo, item in snapshot["repos"].items():
        emit("collection_up", item["up"], repo=repo)
        emit("collection_errors_total", item["errors"], repo=repo)
        emit("last_success_timestamp_seconds", item["last"], repo=repo)
        if not item["up"]:
            continue
        rows, stats = item["rows"], item["stats"]
        for status in ("success", "failure", "active", "cancelled", "skipped", "neutral"):
            emit("runs", sum(r["status"] == status for r in rows), repo=repo, status=status)
        emit("success_percent", stats["success_pct"], repo=repo)
        emit("failure_streak", stats["streak"], repo=repo)
        for field in ("avg", "p95"):
            emit("duration_seconds", stats[field], repo=repo, statistic=field)
        for check, count in stats["failures"].items():
            emit("check_failures", count, repo=repo, check=check)
    for name, values in samples.items():
        yield "# TYPE " + name + (" counter" if name.endswith("_total") else " gauge")
        for value in values:
            yield name + value
