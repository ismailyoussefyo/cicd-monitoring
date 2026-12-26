#!/bin/sh
set -eu
cd "$(dirname "$0")"
check_docker() {
  if ! command -v docker >/dev/null 2>&1; then
    echo "Docker is unavailable. Use ./run.sh preview for the Python demo." >&2
    exit 1
  fi
  if docker info >/dev/null 2>&1; then return 0; fi
  context=$(docker context show 2>/dev/null || echo unknown)
  echo "Docker is unreachable in context '$context'. No containers changed." >&2
  if [ "$context" = colima ]; then
    echo "Run colima start, then docker info and retry ./run.sh $1." >&2
    if docker context inspect desktop-linux >/dev/null 2>&1; then
      echo "Or start Docker Desktop, wait for the engine, then run DOCKER_CONTEXT=desktop-linux ./run.sh $1" >&2
    fi
  else
    echo "Start the Docker engine and verify docker info before retrying." >&2
  fi
  echo "For a demo without Docker, run ./run.sh preview or open preview.html." >&2
  exit 1
}
case "${1:-preview}" in
 demo|live|stop) check_docker "$1" ;;
esac
case "${1:-preview}" in
 preview) export MODE=demo; exec python3 -B exporter/server.py ;;
 healthy|failure|recovery) printf '%s\n' "$1" > demo/scenario; echo "Demo set to $1";;
 demo|live)
   export MODE="$1"
   export COMPOSE_FILE=compose.yaml
   if [ "$1" = live ]; then
     test -s .secrets/github_token || { echo "Missing .secrets/github_token"; exit 1; }
     docker compose -p ismail-demo down
     export COMPOSE_FILE=compose.yaml:live.yaml
   else
     docker compose -p ismail-live down
   fi
   export EXPORTER_USER="$(id -u):$(id -g)"
   docker compose -p "ismail-$1" up -d --build
   echo "Preview http://localhost:9108 • Grafana http://localhost:3000/d/ismail-ci" ;;
 stop) docker compose -p ismail-demo down; docker compose -p ismail-live down ;;
 *) echo "Choose preview, demo, failure, recovery, healthy, live or stop"; exit 2;;
esac
