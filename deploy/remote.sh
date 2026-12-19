#!/usr/bin/env bash
# Runs ON the server, fed to `bash -s` over SSH by the deploy workflow:  bash -s -- <image> <app-directory>
# Pulls the new image, restarts the app on it, waits for the health check, and puts the previous image back if the new one does not come up.
set -euo pipefail

image="${1:?image to deploy}"
dir="${2:?app directory}"
trap 'docker logout ghcr.io >/dev/null 2>&1 || true' EXIT  # the workflow's registry token is only for this run

cd "$dir"
if [ ! -f .env ]; then
  echo "There is no .env in ~/$dir yet. Create it from .env.example (set JWT_SECRET and a model key), then run the deploy again." >&2
  exit 1
fi

# the app runs as uid 1000 inside the container, so the folders it writes to must belong to a user that can write them
for d in data sessions resume; do
  if [ ! -w "$d" ]; then
    echo "~/$dir/$d is not writable by $(id -un). Create it as that user (mkdir -p) or run: sudo chown -R $(id -un) ~/$dir" >&2
    exit 1
  fi
done

prev="$(docker inspect -f '{{.Config.Image}}' prepdeck 2>/dev/null || true)"

export IMAGE="$image"
docker compose pull
docker compose up -d --no-build --remove-orphans

for _ in $(seq 1 45); do
  status="$(docker inspect -f '{{.State.Health.Status}}' prepdeck 2>/dev/null || echo none)"
  if [ "$status" = healthy ]; then
    echo "Deployed $image"
    docker image prune -af --filter "until=168h" >/dev/null  # keeps whatever is in use, drops week-old builds so the disk does not fill
    exit 0
  fi
  sleep 4
done

echo "The new version was not healthy after 3 minutes. Last log lines:" >&2
docker logs --tail 60 prepdeck >&2 || true
if [ -n "$prev" ] && [ "$prev" != "$image" ]; then
  echo "Putting the previous version back: $prev" >&2
  IMAGE="$prev" docker compose up -d --no-build
fi
exit 1
