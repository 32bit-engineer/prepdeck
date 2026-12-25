# Troubleshooting

Where to look first: `logs/app.log` when you run without Docker, `docker compose logs interviewer` (the app) and `docker compose logs sandbox` with Docker.

## Starting up

| Problem | Fix |
| --- | --- |
| The page does not load, or "address already in use" | Another program uses port 7860. Without Docker, set `PORT=7861` in `.env`. With Docker, set `HOST_PORT=7861` (leave `PORT` alone) and run `./start.sh --docker` again. |
| `docker compose` says `SANDBOX_TOKEN` is not set | Use `./start.sh --docker`, which creates it, or add `SANDBOX_TOKEN=<a long random string>` to `.env` (`openssl rand -hex 24`). |
| Docker: "permission denied" on `data/` | The container's user must own `./data`. Set `APP_USER` in `.env` to `$(id -u):$(id -g)` on Linux, or `0` on Docker Desktop for Mac or Windows. |
| Docker is unhealthy after an upgrade | `docker compose ps` and `docker compose logs interviewer`. A line `GRADIO_SERVER_NAME=127.0.0.1` in `.env` makes the app unreachable from outside its container: delete it. |
| "The database in DATABASE_URL cannot be used" | The rest of the line says why: a wrong password or name, a server that does not answer, or a package that is missing (`pip install -r requirements.txt`). See [Database](configuration.md#database). |
| "DB_MIGRATE is on, but ... already has data of its own" | Somebody has used that database already, so nothing was copied. Point `DATABASE_URL` at an empty one, or remove `DB_MIGRATE` to use it as it is. |
| All accounts are gone after setting `DATABASE_URL` | They are still in `data/`. Set `DB_MIGRATE=1` and restart, before anybody signs up on the new database. |
| The Problems page is empty or shows an error | The problem bank is still downloading or failed. See [the problem bank](configuration.md#problem-bank). |

## Models

| Problem | Fix |
| --- | --- |
| Errors about the model, or "connection refused" on port 11434 | Ollama is not running or the model is not downloaded: `ollama serve`, then `ollama pull <LLM_NAME>`. With an API provider, check the key and that exactly one LLM block is active. |
| Generating a problem stops with "did not answer in time" | The model did not reply within `LLM_TIMEOUT`. Try again, pick a faster model on the **Models** page, or raise the timeout (see [limits](configuration.md#limits-and-timeouts)). |
| The Models page **Test** button says "Not reachable" | The message names the reason: a missing key in `.env`, a model server that is not running, or a name that is not a valid `provider:model`. |

## Running code

| Problem | Fix |
| --- | --- |
| "No JDK found", "Node.js was not found" or "No C++ compiler found" | Without Docker, install that language's toolchain (a JDK 17+, Node.js, `clang`/`gcc`; on macOS `xcode-select --install`, on Debian or Ubuntu `sudo apt install build-essential`), check it works in the same terminal, and restart the app. Docker has them all. |
| "The code runner is not reachable right now" | With Docker, the sandbox container is not running or its `SANDBOX_TOKEN` differs from the app's. Check `docker compose ps` and `docker compose logs sandbox`. |
| "Running code is off because the app is exposed beyond localhost" | You run without Docker and set `GRADIO_SERVER_NAME` to something other than `127.0.0.1`. Use Docker, or set `ALLOW_CODE_RUN=1` only if you trust everyone who can open the app. |
| "Running code is off because this system has no sandbox for it" | You run without Docker on Linux or WSL, where the code could read your keys and files. Use `./start.sh --docker`, or set `ALLOW_CODE_RUN=1` to run it unprotected on your own machine. |
| Run tests or Submit says "available in Java, Python, JavaScript and C++" | The bank's hidden tests need typed values, which plain C functions cannot take. In C you can still Run, Compile, Debug and run your own scalar or string test cases; switch language to Submit. |

## Voice

| Problem | Fix |
| --- | --- |
| You can only type during a call | The note on the call says why: the browser cannot turn speech into text, the microphone was blocked, or the service refused. Stop voice, press Talk and choose another provider for "Turns your speech into text". |
| The interviewer answers its own words, or stops when nobody spoke | It hears itself through the speakers. Use headphones or turn the volume down. |
| The browser's voice sounds robotic | Pick another voice in the chooser, install a Premium or Enhanced one, use Edge, or choose a speech service. |

## Accounts

| Problem | Fix |
| --- | --- |
| No sign-up code arrives | Without SMTP the code is in the log. With SMTP, check the credentials; for Gmail use an App Password. |
| Signed out after a day | By design: the refresh token expires 1 day after sign-in. |

## Starting over

Stop the app and delete `data/` to remove accounts, history and the problem bank. With `DATABASE_URL`, empty that database too. To clear only some progress, use **Reset progress** on the Dashboard.
