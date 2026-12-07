#!/usr/bin/env bash
# Update a Docker install: pull the latest code, rebuild the image and
# restart the bridges. The S5 (roborock-mqtt) always restarts; the Qrevo
# (roborock-qrevo) restarts too when .env.qrevo exists.
#
# Usage: ./update.sh [--no-pull]
#   --no-pull  rebuild and restart from the code already checked out
#
# Runs from the repo root whatever the current directory, so the compose file
# and the env files are the ones next to this checkout.
set -euo pipefail

# Everything lives in main so bash has read the whole script before
# `git pull` rewrites this file.
main() {
  local pull=1
  for arg in "$@"; do
    case "$arg" in
      --no-pull) pull=0 ;;
      -h|--help)
        sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
        exit 0
        ;;
      *)
        echo "unknown option: $arg" >&2
        echo "usage: ./update.sh [--no-pull]" >&2
        exit 2
        ;;
    esac
  done

  cd "$(dirname "$0")"

  if [ ! -f .env ]; then
    echo "error: .env is missing; copy .env.example to .env and fill it in." >&2
    exit 1
  fi

  local services=(roborock-mqtt)
  if [ -f .env.qrevo ]; then
    services+=(roborock-qrevo)
    # Turn the Qrevo's profile on for this run, keeping any profile already set
    export COMPOSE_PROFILES="${COMPOSE_PROFILES:+$COMPOSE_PROFILES,}qrevo"
  fi

  if [ "$pull" = 1 ]; then
    local before
    before="$(git rev-parse --short HEAD)"
    git pull --ff-only
    echo "code: $before -> $(git rev-parse --short HEAD)"
  fi

  docker compose up -d --build "${services[@]}"
  docker compose ps "${services[@]}"
  sleep 5
  local service
  for service in "${services[@]}"; do
    echo
    echo "Last log lines of $service (follow with: docker compose logs -f $service):"
    docker compose logs --tail 20 "$service"
  done
}

main "$@"
