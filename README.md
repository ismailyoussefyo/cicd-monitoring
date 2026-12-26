# Ismail CI/CD monitoring

A local GitHub Actions monitor for the Terraform module and workspace repositories. No AWS resources, credentials or changes to the monitored pipelines are needed for the demo.

## First look

Open [preview.html](preview.html) in a browser. Select Healthy, Three failures, and Recovery. This standalone simulation works offline. The three failures affect formatting, validation and Terraform tests. After recovery the streak resets while the recent failure count stays at three.

## Run the complete demo

Start Docker with Compose v2 or newer. If you use Colima, start it first. Run these commands from the repository root.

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

Live mode uses a fine-grained GitHub token limited to selected repositories with Actions read permission. Choose ismail-terraform-module and ismail-terraform-workspace. If only the module is published, copy .env.example to .env and set REPOSITORIES=ismailyoussefyo/ismail-terraform-module. Only select repositories you are authorized to monitor.

Create the token file from a private terminal in the project directory. Input is hidden. Keep the file local and out of Git.

```sh
python3 -c 'import os,getpass,pathlib; os.umask(0o077); p=pathlib.Path(".secrets/github_token"); p.parent.mkdir(exist_ok=True); p.write_text(getpass.getpass("GitHub token: ")); p.chmod(0o600)'
./run.sh live
```

Check for the GitHub source label and a successful collection for each repo. Trigger an existing workflow to generate data. The first live poll can take longer while job details load. A 403 or 404 in exporter logs usually warrants checking repository names, access and quota. Use `docker compose -p ismail-live logs exporter`. The GitHub token is mounted read-only in live mode. No workflow dispatch or remote write is performed.

## How it works

GitHub Actions REST API → Python exporter → Prometheus → Grafana. Prometheus also evaluates alerts and sends them to Alertmanager. Notifications go to the local exporter inbox only. If the exporter itself goes down, inspect the independent Alertmanager UI. An external receiver is needed for reliable off-machine alerts. Ports bind to loopback. Grafana uses anonymous viewer access. Do not expose these services publicly.

The exporter uses Python's standard library and polls every 120 seconds in live mode (configurable from 60 to 180 seconds). It reads the latest 20 workflow runs per repository, including pushes, PRs and manual runs. Each run contributes its latest attempt. Failed attempts use a bounded cache keyed by repository, run ID and attempt. An attempt with more than 100 jobs reports a collection error. A failed poll suppresses workload samples. Watch collection health before interpreting totals.

- Success percentage is successful runs divided by successful plus failed runs. Timeouts and other unsuccessful terminal errors count as failures. Cancelled, skipped, neutral and active runs are excluded.
- Duration uses run start to last update for completed successes and failures. P95 uses nearest rank. Window counts are gauges, not lifetime counters.
- Check counts use six recognized module CI job names. Older combined Terraform jobs and workspace jobs still contribute to overall run totals. A workflow can fail more than one check.
- A failure streak ignores active runs. A cancellation, skip or other nonfailure breaks the streak. Alerts also cover collection errors, stale snapshots, low quota and exporter availability.
- The workflow health of a workspace does not independently verify Terraform Cloud apply status. Direct HCP run telemetry, approval timing and external notification channels are outside this first release.

## Verification

```sh
python3 -B -m unittest discover -s tests -v
docker compose config -q
python3 -B tools/preview.py
python3 grafana/generate.py
```

The included GitHub Actions workflow validates generated files and configuration, runs the Compose stack, checks both Grafana dashboards, and exercises firing and resolved notifications. No live token is needed for CI.
