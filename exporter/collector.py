"""Bounded GitHub Actions snapshots. No cloud or GitHub write operations."""
import json
import math
import re
from datetime import datetime
from urllib.error import HTTPError
from urllib.request import Request, urlopen

CHECKS = ("terraform-fmt", "terraform-validate", "terraform-test", "tflint", "checkov", "gitleaks")
# How each listed run started, as grouped for the dashboard.
EVENTS = {"pull_request": "pull_request", "push": "push", "schedule": "schedule", "workflow_dispatch": "manual"}
EVENT_GROUPS = ("pull_request", "push", "schedule", "manual", "other")
DEFAULT = "ismailyoussefyo/ismail-terraform-module,ismailyoussefyo/ismail-terraform-workspace"
# "*" after an owner discovers every repository that owner has.
DISCOVER = re.compile(r"[\w-]+/\*", re.ASCII)
# Repositories per poll. Beyond this, GitHub's hourly API limit runs out.
MAX_REPOS = 20
# Recent runs kept per repository. Older open pull requests stay off the list.
WINDOW = 20
# Merged pull requests read per repository for merge and apply timing.
MERGED = 10
# Merges that reach main, used for deployment counts.
MAIN = 20


def repositories(value):
    names = list(dict.fromkeys(item.strip() for item in value.split(",") if item.strip()))
    if not names or any(not DISCOVER.fullmatch(x) and (
            not re.fullmatch(r"[\w-]+/[\w.-]+", x, re.ASCII) or x.split("/")[1] in (".", ".."))
            for x in names):
        raise ValueError("Expected owner/repository names or owner/*")
    return names


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def span(start, end):
    return max(0, timestamp(end) - timestamp(start)) if start and end else None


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


def quantile(values, q):
    """Nearest-rank percentile of a list that may be empty."""
    values = sorted(v for v in values if v is not None)
    return values[math.ceil(q*len(values))-1] if values else None


def mean(values):
    values = [v for v in values if v is not None]
    return round(sum(values)/len(values), 1) if values else None


class Github:
    def __init__(self, token):
        self.token = token
        self.remaining = -1
        self.limit = -1
        self.cache = {}
        self.pulls = {}
        self.etags = {}

    def get(self, path):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "ismail-cicd-monitoring"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        # A repeated request with a matching ETag is free against the rate limit.
        if path in self.etags:
            headers["If-None-Match"] = self.etags[path][0]
        req = Request("https://api.github.com/" + path, headers=headers)
        try:
            with urlopen(req, timeout=12) as response:
                self.remaining = int(response.headers.get("X-RateLimit-Remaining", -1))
                self.limit = int(response.headers.get("X-RateLimit-Limit", -1))
                data = json.load(response)
                etag = response.headers.get("ETag")
                if etag:
                    self.etags[path] = (etag, data)
                return data
        except HTTPError as error:
            if error.code == 304 and path in self.etags:
                self.remaining = int(error.headers.get("X-RateLimit-Remaining", self.remaining))
                return self.etags[path][1]
            raise

    def expand(self, names):
        """Replace owner/* with that owner's repositories, newest first."""
        found = []
        for name in names:
            if not DISCOVER.fullmatch(name):
                found.append(name)
                continue
            owner = name.split("/")[0]
            try:
                repos = self.get(f"orgs/{owner}/repos?per_page=100&type=all&sort=pushed")
            except HTTPError as error:
                if error.code != 404:
                    raise
                # A personal account, or a token that cannot list the organization.
                repos = self.get(f"users/{owner}/repos?per_page=100&type=owner&sort=pushed")
            found += [repo["full_name"] for repo in repos if not repo.get("archived")]
        unique = list(dict.fromkeys(found))
        if not unique:
            raise ValueError("No repositories to monitor")
        return unique[:MAX_REPOS], len(unique)

    def jobs(self, repo, run):
        key = (repo, int(run["id"]), int(run["run_attempt"]))
        if key not in self.cache:
            payload = self.get(f"repos/{repo}/actions/runs/{key[1]}/attempts/{key[2]}/jobs?per_page=100")
            if payload["total_count"] > len(payload["jobs"]):
                raise ValueError("Too many jobs for this lab")
            rows = []
            for job in payload["jobs"]:
                start = job.get("started_at") or job.get("created_at")
                end = job.get("completed_at")
                active = job.get("status") not in (None, "completed")
                rows.append(dict(name=job["name"], check=check_name(job["name"]),
                                 status=result(job.get("conclusion")) if not active else "active",
                                 queue=span(job.get("created_at"), job.get("started_at")),
                                 duration=None if active else span(start, end)))
            self.cache[key] = rows
        return self.cache[key]

    def pull(self, repo, number):
        key = (repo, number)
        if key not in self.pulls:
            self.pulls[key] = self.get(f"repos/{repo}/pulls/{number}")
        return self.pulls[key]

    def read(self, repo):
        runs = self.get(f"repos/{repo}/actions/runs?per_page={WINDOW}")["workflow_runs"]
        data, used = [], set()
        for run in runs:
            status = result(run["conclusion"])
            start = run.get("run_started_at") or run["created_at"]
            checks, queue_jobs, check_seconds = {}, {}, {}
            if status != "active":
                jobs = self.jobs(repo, run)
                used.add((repo, int(run["id"]), int(run["run_attempt"])))
                for job in jobs:
                    if not job["check"]:
                        continue
                    if job["status"] == "failure":
                        checks[job["check"]] = "failure"
                    if job["queue"] is not None:
                        queue_jobs[job["check"]] = job["queue"]
                    if job["duration"] is not None:
                        check_seconds[job["check"]] = job["duration"]
            event = run.get("event") or "other"
            data.append(dict(
                number=run["run_number"], workflow=run["name"], status=status,
                duration=span(start, run["updated_at"]) if status != "active" else None,
                queue=span(run["created_at"], run.get("run_started_at")),
                attempt=int(run.get("run_attempt") or 1),
                event=EVENTS.get(event, "other"),
                checks=checks, queue_jobs=queue_jobs, check_seconds=check_seconds,
                id=run["id"], branch=run.get("head_branch") or "",
                created=run["created_at"]))
        self.cache = {k: v for k, v in self.cache.items() if k[0] != repo or k in used}
        return dict(runs=data, delivery=self.delivery(repo))

    def delivery(self, repo):
        """Merge and apply timing for a repository that delivers from main."""
        pulls = self.get(f"repos/{repo}/pulls?state=closed&per_page={MERGED}&sort=updated&direction=desc")
        merged = [p for p in pulls if p.get("merged_at") and p.get("base", {}).get("ref") == "main"]
        reviews, merges, applies, pending = [], [], [], []
        for pull in merged:
            detail = self.pull(repo, pull["number"])
            created, merged_at = detail["created_at"], detail["merged_at"]
            merges.append(span(created, merged_at))
            reviews_payload = self.get(f"repos/{repo}/pulls/{pull['number']}/reviews?per_page=100")
            approved = [r["submitted_at"] for r in reviews_payload
                        if r.get("state") == "APPROVED" and r.get("submitted_at")]
            if approved:
                reviews.append(span(created, min(approved)))
            sha = detail.get("merge_commit_sha")
            if not sha:
                continue
            statuses = self.get(f"repos/{repo}/commits/{sha}/statuses?per_page=30")
            plans = [s for s in statuses if str(s.get("context", "")).startswith("Terraform Cloud")]
            applied = [s for s in plans if s.get("state") == "success"]
            if applied:
                # The first successful plan after the merge is the apply signal this lab has.
                applies.append(span(merged_at, min(s["created_at"] for s in applied)))
            elif plans:
                pending.append(dict(number=pull["number"], state=plans[0]["state"],
                                    age=span(merged_at, datetime.now().astimezone().isoformat())))
        commits = self.get(f"repos/{repo}/commits?sha=main&per_page={MAIN}")
        merges_main = [dict(sha=c["sha"], at=c["commit"]["committer"]["date"],
                            message=c["commit"]["message"].split("\n")[0][:80]) for c in commits]
        return dict(merge_seconds=quantile(merges, .5), review_seconds=quantile(reviews, .5),
                    apply_seconds=quantile(applies, .5),
                    merges=len(merges_main), pending=pending, recent=merges_main[:5])


def fixture(repo, scenario):
    if scenario not in ("healthy", "failure", "recovery"):
        raise ValueError("Unknown demo scenario")
    module = repo.endswith("module")
    count = {"healthy": 0, "failure": 3, "recovery": 4}[scenario] if module else 0
    rows = []
    for index in range(20):
        number = 120 + count - index
        failed = module and number in (121, 122, 123)
        checks = {CHECKS[(number-121) % 3]: "failure"} if failed else {}
        # Demo durations stay fixed so the failure story is reproducible.
        duration = 32 + number * 17 % 67 + (0 if module else 55)
        rows.append(dict(number=number, workflow="Module CI" if module else "Workspace CI",
                         status="failure" if failed else "success", duration=duration,
                         queue=4 + number % 5, attempt=1, event="pull_request",
                         checks=checks, queue_jobs={}, check_seconds={},
                         id=None, branch="main", created="2026-01-01T00:00:00Z"))
    pending = [dict(number=40, state="pending", age=900)] if scenario == "failure" and not module else []
    delivery = dict(merge_seconds=420 if scenario != "failure" else 960,
                    review_seconds=180, apply_seconds=240 if scenario != "failure" else None,
                    merges=8, pending=pending, recent=[])
    return dict(runs=rows, delivery=delivery)


def summarize(payload):
    rows = payload["runs"] if isinstance(payload, dict) else payload
    delivery = payload.get("delivery", {}) if isinstance(payload, dict) else {}
    passed = sum(r["status"] == "success" for r in rows)
    failed = sum(r["status"] == "failure" for r in rows)
    durations = [r["duration"] for r in rows if r["status"] in ("success", "failure")]
    queues = [r.get("queue") for r in rows if r.get("queue") is not None]
    streak = 0
    for row in rows:
        if row["status"] == "active":
            continue
        if row["status"] != "failure":
            break
        streak += 1
    check_seconds = {k: quantile([r.get("check_seconds", {}).get(k) for r in rows], .95) for k in CHECKS}
    job_queue = {k: quantile([r.get("queue_jobs", {}).get(k) for r in rows], .95) for k in CHECKS}
    events = {k: sum(r.get("event") == k for r in rows) for k in EVENT_GROUPS}
    reruns = sum(r.get("attempt", 1) > 1 for r in rows)
    done = passed + failed
    return dict(passed=passed, failed=failed, streak=streak,
                success_pct=round(100*passed/done, 2) if done else None,
                avg=mean(durations), p50=quantile(durations, .5), p95=quantile(durations, .95),
                queue_avg=mean(queues), queue_p95=quantile(queues, .95),
                reruns=reruns, rerun_pct=round(100*reruns/len(rows), 2) if rows else None,
                events=events, check_seconds=check_seconds, job_queue=job_queue,
                failures={k: sum(r["checks"].get(k) == "failure" for r in rows) for k in CHECKS},
                delivery=delivery)


def metrics(snapshot):
    samples = {}
    def emit(key, value, **labels):
        if value is not None:
            suffix = ",".join(f'{k}="{v}"' for k, v in labels.items())
            samples.setdefault("cicd_"+key, []).append(("{" + suffix + "}" if labels else "") + " " + str(value))
    emit("demo_mode", int(snapshot["mode"] == "demo"))
    emit("repositories", snapshot.get("discovered", len(snapshot["repos"])))
    if snapshot["remaining"] >= 0:
        emit("github_rate_remaining", snapshot["remaining"])
    if snapshot.get("limit", -1) >= 0:
        emit("github_rate_limit", snapshot["limit"])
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
        emit("reruns", stats["reruns"], repo=repo)
        emit("rerun_percent", stats["rerun_pct"], repo=repo)
        for event, count in stats["events"].items():
            emit("runs_by_event", count, repo=repo, event=event)
        for field in ("avg", "p50", "p95"):
            emit("duration_seconds", stats[field], repo=repo, statistic=field)
        for field, key in (("queue_avg", "avg"), ("queue_p95", "p95")):
            emit("queue_seconds", stats[field], repo=repo, statistic=key)
        for check, count in stats["failures"].items():
            emit("check_failures", count, repo=repo, check=check)
        for check, seconds in stats["check_seconds"].items():
            emit("check_duration_seconds", seconds, repo=repo, check=check)
        for check, seconds in stats["job_queue"].items():
            emit("job_queue_seconds", seconds, repo=repo, check=check)
        delivery = stats.get("delivery") or {}
        emit("merges", delivery.get("merges"), repo=repo)
        emit("merge_seconds", delivery.get("merge_seconds"), repo=repo, statistic="p50")
        emit("review_seconds", delivery.get("review_seconds"), repo=repo, statistic="p50")
        emit("apply_seconds", delivery.get("apply_seconds"), repo=repo, statistic="p50")
        emit("pending_applies", len(delivery.get("pending") or []), repo=repo)
        for item_pending in delivery.get("pending") or []:
            emit("pending_apply_age_seconds", item_pending.get("age"), repo=repo,
                 pull=str(item_pending.get("number")))
    for name, values in samples.items():
        yield "# TYPE " + name + (" counter" if name.endswith("_total") else " gauge")
        for value in values:
            yield name + value
