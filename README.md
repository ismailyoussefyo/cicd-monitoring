# Ismail CI/CD monitoring

A local GitHub Actions monitor for the Terraform repositories. It can watch a fixed list, or every repository on an account. No AWS resources, credentials or changes to the monitored pipelines are needed for the demo.

## Architecture and data flow

Four containers run on the same Docker Compose network. Only the exporter contacts GitHub. No changes to the monitored workflows are required.

```mermaid
sequenceDiagram
    participant E as Exporter
    participant G as GitHub API
    participant P as Prometheus
    participant D as Grafana
    E->>G: Request recent runs
    G-->>E: Status and timing
    E->>G: Request jobs for failed attempts
    G-->>E: Job results
    P->>E: GET /metrics every 10 seconds
    E-->>P: Latest snapshot by repository
    D->>P: Query stored metrics
    P-->>D: Dashboard values
```

### How metrics reach the dashboard

1. **Poll GitHub.** In live mode the [collector](exporter/collector.py) requests the latest 20 workflow runs every 120 seconds by default. It then reads the jobs of each completed run, so check time and runner queue are visible, not only failures. For a repository it also reads recent merged pull requests, their reviews, and the Terraform Cloud status on the merge commit. Unchanged responses are reused with an ETag and do not spend the rate limit. Demo mode reads simulated results every five seconds.
2. **Expose metrics.** The [exporter](exporter/server.py) holds the latest snapshot in memory. Open [the JSON snapshot](http://localhost:9108/api) for individual runs or [the metrics endpoint](http://localhost:9108/metrics) for aggregated numbers. Refreshing these pages reads the snapshot without starting another GitHub poll.
3. **Scrape and store.** The [Prometheus configuration](prometheus/prometheus.yml) defines the job `actions`. Every 10 seconds Prometheus requests `http://exporter:9108/metrics` over the Compose network and stores a timestamped sample. Inside the Prometheus container, `localhost` refers to Prometheus itself.
4. **Display.** Grafana queries Prometheus. The [pipeline dashboard](grafana/dashboards/pipelines.json) refreshes every 10 seconds. Allow roughly two minutes plus scrape and refresh time for a completed run to appear.
5. **Alert.** Prometheus evaluates [rules](prometheus/rules.yml) every 10 seconds. One failed run increases the Failed panel. Three consecutive failures sustained for 30 seconds trigger `RepeatedWorkflowFailures`. [Alertmanager](alertmanager/alertmanager.yml) groups notifications by alert and repository, then sends firing and resolved events to `http://exporter:9108/alerts`.

### Trace a missing failure

Check [Prometheus targets](http://localhost:9090/targets), then run these queries in [Prometheus](http://localhost:9090/query).

| PromQL | What to look for |
|---|---|
| `up{job="actions"}` | 1 means Prometheus can reach the exporter. |
| `cicd_demo_mode` | 0 means live GitHub data. 1 means simulated data. |
| `cicd_collection_up` | Check for 1 on each repository. A failed GitHub request can produce 0 even when the exporter is reachable. |
| `cicd_runs{status="failure"}` | Failed runs per repository in the latest sample. |
| `sum(cicd_runs{status="failure"})` | The total shown in Grafana's Failed panel. |
| `cicd_failure_streak` | Current consecutive failures per repository. |

## Start the monitor

### First look

Open [preview.html](preview.html) in a browser. Select Healthy, Three failures, and Recovery. This standalone simulation works offline. The three failures affect formatting, validation and Terraform tests. After recovery the streak resets while the recent failure count stays at three.

### Start on Windows

Docker Desktop needs WSL 2. In an elevated PowerShell run `wsl --install`, reboot if asked, then start Docker Desktop and wait until it says the engine is running.

```powershell
cd cicd-monitoring
.\start.ps1 demo
```

Open http://localhost:3000/d/ismail-ci and http://localhost:9108. Use `.\start.ps1 failure`, `.\start.ps1 recovery` and `.\start.ps1 healthy` to change the demo. Stop with `.\start.ps1 stop`.

### Start Docker on macOS

For a new checkout, run the following once. If you already have the project, open its existing directory instead.

```sh
git clone https://github.com/ismailyoussefyo/cicd-monitoring.git
cd cicd-monitoring
```

Use Docker with Compose v2 or newer. With Docker Desktop, start the app and verify `docker info`. With Colima, the following commands create or start a dedicated profile and select it for this terminal session.

```sh
colima start monitoring --cpu 2 --memory 3 --disk 20 --vm-type vz --mount-type virtiofs
export DOCKER_CONTEXT=colima-monitoring
docker info
docker compose version
```

After a reboot, run `colima start monitoring` and set `DOCKER_CONTEXT` again. If Docker is unreachable, check `colima list` and `docker context show`. Run the remaining commands from the project directory.

### Run the complete demo

Choose demo for simulated data or skip to [live mode](#read-real-github-actions-runs) for real runs. Starting one mode stops the other.

```sh
./run.sh demo
open http://localhost:3000/d/ismail-ci
open http://localhost:9108
```

| Local page | What to inspect |
|---|---|
| [Grafana pipeline health](http://localhost:3000/d/ismail-ci) | Status totals, success percentage, duration, failure streak and check failures |
| [Grafana collector health](http://localhost:3000/d/ismail-exporter) | Availability, quota, last collection, errors and scrape time |
| [Exporter](http://localhost:9108) | Recent runs and the last 30 Alertmanager webhook events held in memory |
| [Metrics](http://localhost:9108/metrics) | Prometheus text exposition |
| [Prometheus](http://localhost:9090/alerts) | Pending and firing rules |
| [Alertmanager](http://localhost:9093) | Active incidents |

Run `./run.sh failure`. Allow about a minute for polling, scraping, the 30-second alert condition and notification grouping. Confirm RepeatedWorkflowFailures appears in the inbox. Run `./run.sh recovery` and allow up to a minute for resolution. Use `./run.sh healthy` to reset the fixture. Alternatively run `python3 tests/smoke.py` on a fresh demo to automate this sequence. Stop with `./run.sh stop`. Prometheus retains seven days of samples in separate Docker volumes for demo and live modes.

Without Docker, `./run.sh preview` serves the Python demo at http://localhost:9108 until Ctrl+C. It exposes real metrics from synthetic input. Grafana, Prometheus and alert delivery require Compose.

## Read real GitHub Actions runs

Create a [fine-grained GitHub token](https://github.com/settings/personal-access-tokens/new) with **Actions → Read-only** for the repositories you plan to monitor. Start with one published repository that the token can read.

```sh
test -f .env || cp .env.example .env
```

Edit the existing entries in `.env` using your own GitHub owner and repository name. The launcher selects the mode from its argument.

```dotenv
REPOSITORIES=ismailyoussefyo/ismail-terraform-module
POLL_SECONDS=120
```

Create the token file from a private terminal in the project directory. Input is hidden. Keep the file local and out of Git.

```sh
python3 -c 'import os,getpass,pathlib; os.umask(0o077); p=pathlib.Path(".secrets/github_token"); p.parent.mkdir(exist_ok=True); p.write_text(getpass.getpass("GitHub token: ")); p.chmod(0o600)'
./run.sh live
```

Check for the GitHub source label and a successful collection for each repo. Trigger an existing workflow to generate data. The first live poll can take longer while job details load. A 403 or 404 in exporter logs usually warrants checking repository names, access and quota. Use `docker compose -p ismail-live logs exporter`. The GitHub token is mounted read-only in live mode. No workflow dispatch or remote write is performed.

## Monitor every repository on the account

The same exporter can cover the whole account. It cannot cover an unlimited organization: GitHub allows 5,000 authenticated API calls per hour, and each repository costs several calls per poll.

1. Grant the token **Actions: Read-only**, **Contents: Read-only** and **Pull requests: Read-only**. Metadata is required to list repositories. For an organization, the token must be allowed to see that organization.
2. Set one discovery entry. Archived repositories are skipped. The 20 most recently updated repositories are kept.

```dotenv
REPOSITORIES=ismailyoussefyo/*
POLL_SECONDS=180
```

3. Reapply live mode and confirm one `cicd_collection_up` line per repository. `cicd_repositories` is the number discovered, before the limit of 20.

```sh
./run.sh live
curl -fsS http://localhost:9108/metrics | grep -E '^cicd_(collection_up|repositories)'
```

A named list still works, and can be mixed with discovery:

```dotenv
REPOSITORIES=ismailyoussefyo/ismail-terraform-module,ismailyoussefyo/ismail-terraform-workspace
```

## Add another repository

1. Confirm the repository exists on GitHub and grant the token the read access above.
2. Edit the single `REPOSITORIES` line in your local `.env`. Keep existing names and append each new `owner/repository` with a comma. Omit URLs, branch names, and the `.git` suffix.
3. Reapply the live configuration and check collection after the first poll.

```sh
./run.sh live
curl -fsS http://localhost:9108/metrics | grep '^cicd_collection_up'
```

Expect one line ending in `1` per accessible repository. If the new name is missing, check for a shell variable overriding `.env` and run `unset REPOSITORIES` before retrying. For a zero, check the exporter logs for permission or repository errors. Prometheus still scrapes a single exporter, so adding a repository requires no new scrape target or Grafana data source. Demo mode always uses the built-in fixtures.

## Stop the stack

```sh
./run.sh stop
```

If you used the dedicated Colima profile and no other containers need it, run `colima stop monitoring`. The named Prometheus volumes remain available for the next start.

## Metric definitions and limitations

GitHub Actions REST API → Python exporter → Prometheus → Grafana. Prometheus also evaluates alerts and sends them to Alertmanager. Notifications go to the local exporter inbox only. If the exporter itself goes down, inspect the independent Alertmanager UI. An external receiver is needed for reliable off-machine alerts. Ports bind to loopback. Grafana uses anonymous viewer access. Do not expose these services publicly.

The exporter uses Python's standard library and polls every 120 seconds in live mode (configurable from 60 to 600 seconds). It reads the latest 20 workflow runs per repository, including pushes, pull requests and manual runs. Each run contributes its latest attempt. Job details use a cache keyed by repository, run ID and attempt. An attempt with more than 100 jobs reports a collection error. A failed poll suppresses workload samples. Watch collection health before interpreting totals.

These are the signals used to improve a pipeline, not only to watch it fail:

| Signal | Metric | What to do with it |
|---|---|---|
| Success rate | `cicd_success_percent` | A falling rate means the checks or the code are unstable. |
| Run time, P50 and P95 | `cicd_duration_seconds` | The slow tail is what developers wait for. Speed up the slowest check. |
| Queue time | `cicd_queue_seconds`, `cicd_job_queue_seconds` | Time before a runner starts. High values mean too few runners, not slow tests. |
| Check time | `cicd_check_duration_seconds` | Shows which of fmt, validate, test, TFLint, Checkov or Gitleaks to optimise. |
| Check failures | `cicd_check_failures` | The check that fails most often is the one to fix or make less noisy. |
| Reruns | `cicd_reruns` | A rerun that later passes is a flaky pipeline. |
| Trigger mix | `cicd_runs_by_event` | Pull request, push, schedule and manual runs are counted separately. |
| Failure streak | `cicd_failure_streak` | Three failures in a row alert. |
| Time to merge | `cicd_merge_seconds` | Pull request opened until merged. Includes review wait. |
| Time to approval | `cicd_review_seconds` | Pull request opened until the first approval. |
| Merge to plan | `cicd_apply_seconds` | Merge until Terraform Cloud reports a successful plan on that commit. |
| Waiting to apply | `cicd_pending_applies` | Merged, but the latest Terraform Cloud status is not success. |
| Deploys to main | `cicd_merges` | Merges on `main` in the latest sample. This lab applies by hand in HCP Terraform, so a merge is not yet a finished deployment. |

- Success percentage is successful runs divided by successful plus failed runs. Timeouts and other unsuccessful terminal errors count as failures. Cancelled, skipped, neutral and active runs are excluded.
- Duration uses run start to last update. P50 and P95 use nearest rank. Window counts are gauges, not lifetime counters.
- Check names match the six Terraform checks, including the `Checks / terraform-fmt` form used by the workspace pipeline.
- A failure streak ignores active runs. A cancellation, skip or other nonfailure breaks the streak.
- DORA deployment frequency and recovery time need a recorded apply. Until HCP Terraform applies are collected, use merges and the pending-apply age as the delivery view.
- External notification channels are outside this release. Alertmanager delivers to the local inbox.

## Verification

```sh
python3 -B -m unittest discover -s tests -v
docker compose config -q
python3 -B tools/preview.py
python3 grafana/generate.py
```

The included GitHub Actions workflow validates generated files and configuration, runs the Compose stack, checks both Grafana dashboards, and exercises firing and resolved notifications. No live token is needed for CI.
