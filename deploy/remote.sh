#!/usr/bin/env bash
# Runs ON the server, fed to `bash -s` over SSH by the deploy workflow:  bash -s -- <image> <app-directory>
# Checks the server is set up for a public site, pulls the new image, restarts the app on it, waits for the health checks, and puts the
# previous image back if the new one does not come up.
set -euo pipefail

image="${1:?image to deploy}"
dir="${2:?app directory}"
trap 'docker logout ghcr.io >/dev/null 2>&1 || true' EXIT  # the workflow's registry token is only for this run

cd "$dir"
fail() { echo "$*" >&2; exit 1; }
if [ ! -f .env ]; then
  fail "There is no .env in ~/$dir yet. Create it from .env.example (see docs/deployment.md), then run the deploy again."
fi
val() { grep -E "^$1=" .env | tail -1 | cut -d= -f2- | tr -d "\"' " || true; }  # a setting from .env, or nothing

# The app reads .env itself and lets it win over the container's own settings. A line copied from .env.example that binds the app to 127.0.0.1
# makes it unreachable from outside its own container (Caddy and the published port get "bad gateway"), while the health check still passes.
bind="$(val GRADIO_SERVER_NAME)"
case "$bind" in ''|0.0.0.0*) ;; *) fail "GRADIO_SERVER_NAME is set to ${bind%%#*} in ~/$dir/.env, which keeps the app unreachable from outside its container. Delete that line (the container sets it itself).";; esac

[ -n "$(val SANDBOX_TOKEN)" ] || fail "SANDBOX_TOKEN is empty in ~/$dir/.env. Set it to a long random string (openssl rand -hex 24): the app and the code sandbox share it."

# Caddy (HTTPS) is part of a public deploy. COMPOSE_PROFILES in .env can name other profiles to run instead.
export COMPOSE_PROFILES="${COMPOSE_PROFILES:-$(val COMPOSE_PROFILES)}"
export COMPOSE_PROFILES="${COMPOSE_PROFILES:-public}"
case ",$COMPOSE_PROFILES," in
  *,public,*)
    site="$(val SITE_ADDRESS)"
    { [ -n "$site" ] && [ "$site" != localhost ]; } || fail "SITE_ADDRESS is not set in ~/$dir/.env. Put the domain name that points at this server there (for HTTPS)."
    [ -f Caddyfile ] || fail "~/$dir/Caddyfile is missing; the workflow copies it. Run the deploy again from the workflow."
    # A public site with open sign-up must not be able to run up the model bill: insist on a daily limit for the whole site.
    total="$(val DAILY_MODEL_CALLS_TOTAL)"
    case "$total" in ''|*[!0-9]*|0) fail "DAILY_MODEL_CALLS_TOTAL must be a number above 0 in ~/$dir/.env (the most model calls the whole site may make per day).";; esac
    [ -n "$(val DAILY_MODEL_CALLS_PER_USER)" ] || echo "Note: DAILY_MODEL_CALLS_PER_USER is not set, so one account can use the whole daily total." >&2
    [ "$(val COOKIE_SECURE)" = 1 ] || fail "Set COOKIE_SECURE=1 in ~/$dir/.env: the site is served over HTTPS, so the session cookies must be marked Secure."
    [ "$(val TRUSTED_PROXY)" = 1 ] || fail "Set TRUSTED_PROXY=1 in ~/$dir/.env: Caddy is in front of the app, and without it every visitor counts as the same address for the sign-in and sign-up limits."
    ;;
esac

# the app runs as uid 1000 inside the container, so the folders it writes to must belong to a user that can write them
for d in data sessions resume; do
  if [ ! -w "$d" ]; then
    fail "~/$dir/$d is not writable by $(id -un). Create it as that user (mkdir -p) or run: sudo chown -R $(id -un) ~/$dir"
  fi
done

prev="$(docker inspect -f '{{.Config.Image}}' prepdeck 2>/dev/null || true)"

export IMAGE="$image"
docker compose pull
# `up` fails as soon as the app is unhealthy (Caddy waits for it). Go on, so that its log is shown and the old version comes back.
docker compose up -d --no-build --remove-orphans || echo "docker compose up failed; checking the health of what it started." >&2

healthy() { [ "$(docker inspect -f '{{.State.Health.Status}}' "$1" 2>/dev/null || echo none)" = healthy ]; }
for _ in $(seq 1 45); do
  if healthy prepdeck && healthy prepdeck-sandbox; then
    docker compose up -d --no-build  # starts Caddy if the app was slow and `up` had given up on it
    echo "Deployed $image"
    docker image prune -af --filter "until=168h" >/dev/null  # keeps whatever is in use, drops week-old builds so the disk does not fill
    exit 0
  fi
  sleep 4
done

echo "The new version was not healthy after 3 minutes. Last log lines:" >&2
docker logs --tail 60 prepdeck >&2 || true
docker logs --tail 30 prepdeck-sandbox >&2 || true
if [ -n "$prev" ] && [ "$prev" != "$image" ]; then
  echo "Putting the previous version back: $prev" >&2
  old=docker-compose.prev.yml  # the settings the previous image ran with (the workflow keeps them)
  [ -f "$old" ] || old=docker-compose.yml
  IMAGE="$prev" docker compose -f "$old" up -d --no-build
fi
exit 1
