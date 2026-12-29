#!/bin/sh
# Build Shelfgap from this folder and start it. Run it again to update.
# Most people don't need this: compose.yaml alone downloads a ready-made image.
set -eu
cd "$(dirname "$0")"
compose() { docker compose -f compose.yaml -f compose.build.yaml "$@"; }

# Drive health used to be a systemd job. If it is here, the add-on container takes over.
job=/etc/systemd/system/shelfgap-health
if [ -f $job.timer ] && ! grep -qs '^COMPOSE_PROFILES=' .env; then
    [ ! -s .env ] || [ -z "$(tail -c 1 .env)" ] || echo >> .env
    echo "COMPOSE_PROFILES=health" >> .env
fi

compose build
compose up -d

tries=0
until docker exec shelfgap python -c "import urllib.request as u; u.urlopen('http://localhost:8090/healthz', timeout=2)" >/dev/null 2>&1; do
    tries=$((tries + 1))
    if [ "$tries" -ge 30 ]; then
        compose logs --tail 20 >&2
        exit 1
    fi
    sleep 1
done

if [ -f $job.timer ]; then
    tries=0
    until [ -n "$(docker exec shelfgap ls /health)" ] || [ "$tries" -ge 30 ]; do tries=$((tries + 1)); sleep 1; done
    if [ "$tries" -lt 30 ]; then
        systemctl disable --now shelfgap-health.timer
        rm -f $job.timer $job.service /usr/local/lib/shelfgap/collect.py
        systemctl daemon-reload
        echo "Drive health now runs in its own container. The old hourly job is removed."
    else
        echo "The drive health container has no reading yet, so the old hourly job stays. Check: docker logs shelfgap-health" >&2
    fi
fi
echo "Shelfgap is running on port $(sed -n 's/^PORT=//p' .env 2>/dev/null | grep . || echo 8090)."
