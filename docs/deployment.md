# Deployment

- [Run with Docker Compose](#run-with-docker-compose)
- [Public server](#public-server)
- [Automated deploys with GitHub Actions](#automated-deploys-with-github-actions)
- [Kubernetes and other platforms](#kubernetes-and-other-platforms)
- [Security](#security)

## Run with Docker Compose

This is the same on a laptop and on a server. `./start.sh --docker` does the steps below for you; this is what it runs, for Windows without WSL or if you prefer to see it:

```bash
cp .env.example .env
echo "SANDBOX_TOKEN=$(openssl rand -hex 24)" >> .env    # any long random string
docker compose up -d --build
docker compose logs -f interviewer
```

Open <http://localhost:7860>.

Compose starts two containers from one image:

| Container | What it does |
| --- | --- |
| `prepdeck` | The app. It holds your keys and your data. |
| `prepdeck-sandbox` | Runs the code people write in the editor (Run, Submit, Compile, Debug, in every language). It has no keys, no databases, no network, a read-only filesystem, no extra privileges, and limits on memory, processes and CPU. Every run gets its own folder and its own user id. The app talks to it only through a socket file on a shared volume, with the shared `SANDBOX_TOKEN`. |

`./data`, `./sessions` and `./resume` are mounted into the app, so accounts, history and the problem bank survive rebuilds and upgrades. The problem bank is downloaded on first start.

**Settings that matter with Docker**

| Setting (in `.env`) | Default | Notes |
| --- | --- | --- |
| `SANDBOX_TOKEN` | required | The secret shared by the app and the sandbox. `./start.sh --docker` generates one. |
| `HOST_PORT` | `7860` | The port on your machine. The app inside the container always uses 7860, so do not change `PORT` here. |
| `BIND_ADDR` | `127.0.0.1` | Only your own computer can reach the app. `0.0.0.0` exposes it to your network without HTTPS. |
| `APP_USER` | `1000:1000` | The user the app runs as; it must own `./data`. `./start.sh --docker` sets it for you (`0` on Docker Desktop for Mac, your own user and group on Linux). |
| `MEM_LIMIT`, `SANDBOX_MEM_LIMIT`, `SANDBOX_CPUS`, `SANDBOX_MAX_PARALLEL` | 1000m, 640m, 1.5, 1 | Sized to run together on a 2 GB machine. Raise them on a bigger one. |

A model server on the same machine (Ollama, LM Studio) needs no change: `localhost` in `LLM_URL` is mapped to the host inside the container.

## Public server

A public site needs more than the steps above: HTTPS, a limit on what each visitor can spend of your model key, and the sandbox. All three are part of this setup, and `deploy/remote.sh` refuses to deploy a public site that is missing one.

**Before you start**

- A Linux server with Docker and the Compose plugin, with at least 2 GB of memory.
- A domain name pointing at the server's public IP (an `A` record). On a cloud provider, use a static or elastic IP, because an ordinary public IP can change when the instance restarts. With no domain of your own, a free name that contains the IP works, for example `203-0-113-10.sslip.io` for `203.0.113.10`.
- Open ports `80` and `443` to the internet (Caddy needs both to get and renew the HTTPS certificate), and `22` for deploys.

**Settings in the server's `.env`**

```text
SANDBOX_TOKEN=<openssl rand -hex 24>   # shared by the app and the sandbox
SITE_ADDRESS=prepdeck.example.com      # your domain; Caddy gets the HTTPS certificate for it by itself
COMPOSE_PROFILES=public                # starts Caddy, the HTTPS front
COOKIE_SECURE=1                        # the site is served over HTTPS
TRUSTED_PROXY=1                        # Caddy is in front: read each visitor's address from X-Forwarded-For
DAILY_MODEL_CALLS_TOTAL=400            # the most model requests the whole site may make per day
DAILY_MODEL_CALLS_PER_USER=40          # the most one account may make per day
LLM_TYPE=...  LLM_URL=...  LLM_NAME=...  LLM_KEY=...   # a cloud model (a local Ollama is not on the server)
SMTP_HOST=... and the other SMTP_ settings            # so sign-up codes are emailed (otherwise they only go to the log)
```

Then run `docker compose up -d --build` (or deploy with GitHub Actions, below). Caddy gets the certificate on the first request.

**Choose the limits from your budget.** A call is one request to the model (a chat message, a generated problem, a grading). The most a day can cost is about `DAILY_MODEL_CALLS_TOTAL` times the cost of one call on your model. Sign-up is open, so a stranger can create accounts, but each one is held to the per-user limit, all of them together to the site limit, and each address may start only 10 sign-ups an hour (`REGISTER_PER_IP_HOUR`).

**What a visitor can and cannot do.** Anyone can sign up and use the app within those limits, and run their own code in the sandbox: one run at a time each, at most 40 steps a minute (`CODE_RUNS_PER_MINUTE`; a compile and a run are two), up to 25 seconds each, within the sandbox's memory and process limits. The sandbox has no network at all, so code run in it cannot reach the app, the server or the internet. There is no invite system: if you want a closed site, keep the domain private or put your own access control in front.

## Automated deploys with GitHub Actions

[`.github/workflows/deploy.yml`](../.github/workflows/deploy.yml) tests every push to `main`, builds the image into your repository's GitHub Container Registry, and starts it on your server over SSH. If the new version is not healthy within 3 minutes, [`deploy/remote.sh`](../deploy/remote.sh) puts the previous one back. Pull requests never run it, so other people's code cannot reach your secrets.

**One-time setup on the server** (the deploy user must be in the `docker` group): create `~/prepdeck/` and put the `.env` from the section above in it. The workflow creates the rest.

**Repository secrets** (Settings, Secrets and variables, Actions; on the repository, or on an environment called `production`, which the deploy job uses):

| Secret | Value |
| --- | --- |
| `EC2_HOST` | The server's public IP or DNS name. |
| `EC2_USER` | The login user (for example `ec2-user` on Amazon Linux, `ubuntu` on Ubuntu). |
| `EC2_SSH_KEY` | The private key of a key pair made only for deploying. The public half goes in the server's `~/.ssh/authorized_keys`. |
| `EC2_KNOWN_HOSTS` | The output of `ssh-keyscan -t ed25519 <the EC2_HOST value>`, so the workflow talks only to your server. Use exactly the `EC2_HOST` value. |

The names say EC2, but any Linux server with SSH works.

**Notes**

- GitHub's runners have no fixed address, so SSH must accept connections from anywhere. Keep password logins off and use the key only.
- The image is built for `linux/amd64`. For an ARM server (such as AWS Graviton), change `platforms` in the workflow to `linux/arm64`.
- To approve each deploy by hand, add required reviewers to the `production` environment in the repository settings.

## Kubernetes and other platforms

Prepdeck is a standard container image, so it runs anywhere containers do. This repository ships no Kubernetes manifests, because the right ones depend on your cluster. What any platform has to provide:

| Need | Details |
| --- | --- |
| **The image** | Build it with `docker build -t prepdeck .` and push it to your registry. The same image runs the app (`python app.py`, the default) and the sandbox (`python -m sandbox.server`). |
| **Two workloads** | The app (port 7860, health check `GET /login`) and the sandbox (port 9000, health check `GET /health`). |
| **One shared secret** | Give both the same `SANDBOX_TOKEN`. Set `SANDBOX_URL` on the app to the sandbox's address, for example `http://sandbox:9000`. When both share a host, a socket file on a shared volume is safer, because the sandbox then needs no network: `SANDBOX_SOCKET=/run/sandbox/sandbox.sock` on the sandbox and `SANDBOX_URL=unix:/run/sandbox/sandbox.sock` on the app. |
| **An isolated sandbox** | The sandbox runs untrusted code, so deny it all egress except traffic from the app, give it a read-only root filesystem, writable in-memory volumes at `/work` (with `exec`) and `/tmp`, and CPU, memory and process limits. It needs root and the capabilities `CHOWN, DAC_OVERRIDE, KILL, SETUID, SETGID` to give each run its own user id; drop everything else and set `no-new-privileges`. Mirror the `sandbox` service in `docker-compose.yml`. It must not mount the app's volumes or secrets. |
| **Persistent storage** | Mount a volume at `/app/data` (accounts, history, problem bank), and optionally `/app/sessions` and `/app/resume`. The container user must be able to write to it (`APP_USER`, user 1000 by default). |
| **Settings** | Pass them as environment variables or mount a `.env` at `/app/.env`. The app reads `.env` itself and lets it win over the container's environment. |
| **HTTPS** | Terminate TLS at your ingress or load balancer and forward to port 7860 with streaming responses unbuffered (the interviewer's replies stream). Allow WebSocket upgrades on `/voice/live`, or live voice cannot connect. Set `COOKIE_SECURE=1` and `TRUSTED_PROXY=1`, and make sure your proxy appends the real client address to `X-Forwarded-For`. |
| **One replica** | Data is stored in SQLite files, so run exactly one app replica per data volume. Do not scale the app horizontally. |

## Security

- **Keep secrets out of git.** `.env` and `data/` are in `.gitignore`. On a server, `.env` should be readable only by the deploy user.
- **Reach.** By default the app listens on `127.0.0.1` only. Setting `GRADIO_SERVER_NAME=0.0.0.0` (or `BIND_ADDR=0.0.0.0` with Docker) exposes it to your network, where sign-up is open to anyone who can reach it. Put it behind HTTPS and decide who should have access.
- **Code execution.** With Docker, code from the editor runs in the separate sandbox container described above. Without Docker it runs on your machine: inside the system sandbox on macOS, and not at all on Linux, which has none. It is also switched off when the app is exposed beyond localhost. `ALLOW_CODE_RUN=1` overrides both: on Linux that code can then read your `.env`, so use it only if you trust everyone who can reach the app.
- **Accounts.** Passwords are bcrypt hashes; login tokens last 10 minutes and renew themselves; the refresh token expires 1 day after sign-in. Every response carries `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` and `Permissions-Policy`.
- **What leaves your server:** your users' messages and code to the model you chose, the one-time problem bank download, public blog and interview-experience feeds on the Dashboard, and Learn pages when someone opens them.
- **Spend.** Always set the daily model-call limits on a public site, and a spend limit in your model provider's console.
