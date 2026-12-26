#!/bin/sh
set -eu
cd "$(dirname "$0")"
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
