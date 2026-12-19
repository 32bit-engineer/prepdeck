# Prepdeck

A mock-interview and interview-prep app that runs on your own machine. Practise **DSA, LLD, HLD, resume deep-dives and backend concepts** with an AI interviewer, solve problems in an in-browser Java editor with hidden test cases, and track your progress.

You bring the AI model: a free local one ([Ollama](https://ollama.com)) or an API key for OpenAI, Anthropic Claude, Google Gemini, OpenRouter, Groq or DeepSeek. Nothing is sent anywhere else, and everything you do is stored on your computer.

## What is in it

- **Interviews** for DSA, LLD, HLD, resume grilling, backend concepts, SQL or a custom topic. Chat with the interviewer, ask for hints (they cost you in the score), and finish for a scored debrief with a model solution and what to study next. Timed multi-problem interviews are supported too.
- **A code editor** in the browser for **Java, Python, JavaScript, C++ and C**, with Run, Format and hidden tests. Pick the language from the dropdown above the editor; each language keeps its own draft. Add and edit your own test cases.
- **Problem bank and pattern ladders**: about 2,600 problems with test cases, 23 pattern ladders (sliding window, two pointers, DP and more) with a guide to each pattern, and your own problem lists.
- **Quiz, Learn, Plan**: quizzes and a daily challenge, short revision pages, and a study plan towards a goal, run as weekly **sprints**. Each sprint is one week of study time filled with problems, reading and quizzes. It is rated out of 5 from how you did on its problems (counted from what you actually did) and from two AI reviewers: a Product Owner (did you deliver, how to plan the next sprint) and an Engineering Lead (how you solved the problems, what to practise). Both list what went well, what went wrong and how to improve. Ask for the review from the sprint card; it uses the grading model.
- **Plan as an Excel sheet**: on the Plan page, **Export to Excel** saves your plan as a workbook (a Plan sheet with its settings, and a Sprints sheet with one row per task, grouped by sprint). **Import from Excel** turns such a sheet into your plan, replacing the current one: tasks are taken in the order of the sheet and laid out again from today, with nothing marked done. A sheet written by hand works too; the Plan sheet of an export lists the columns.
- **Practice is not an interview**: opening a problem from Problems, Plan or History is practice (no timer, no grading, autosaved), and you can switch to another problem at any time. Only the Interview tab starts an interview, and only a running interview asks you to confirm before it is replaced.
- **Roadmap** (first view of the Problems tab): the 23 patterns as one tree, in learning order. Pick a pattern for a short panel: a diagram you can run on your own input, how to recognise the pattern, its practice problems, a link to the full lesson and a short quiz. The Dashboard points at the next pattern and its quiz.
- **Interview mode**: while a graded interview is running the sidebar is hidden, so you only see the problem, the interviewer chat, the code and the tests, plus an **End the interview** button. A timed interview ends by itself at zero. Practice problems keep the normal layout.
- **Dark and light themes**: switch with the button at the bottom of the sidebar. The choice is remembered in your browser, including for the code editor, the article reader and the sign-in page.
- **Progress, History, Achievements**: per-topic grades, every past attempt, XP, streaks, daily quests and badges. Progress can be reset selectively from the Dashboard.
- **Works on any screen**: on a phone or a narrow window the sidebar becomes an icon rail and the interview workspace stacks into one column.
- **Accounts**: sign up with an email and password; each account has its own data.
- Optional voice mode (speech-to-text and text-to-speech).

## What you need

| | |
|---|---|
| **Python 3.11 or newer** | to run the app |
| **A JDK (17 or newer)** | `javac` and `java` must be on your PATH. The editor compiles and runs your Java with them. Check with `javac -version`. |
| **A toolchain for each language you want to code in** | Only the languages you use need one. **Java**: a JDK 17+ (`javac -version`). **Python**: nothing, it uses the app's own. **JavaScript**: Node.js (`node -v`). **C++ / C**: `clang`/`clang++` or `gcc`/`g++` (macOS: `xcode-select --install`; Debian/Ubuntu: `sudo apt install build-essential`). |
| **An AI model** | Ollama (free, runs locally) or an API key, see [Choose a model](#choose-a-model) |
| **Internet on first start** | to download the problem bank (about 100 MB, once) |

macOS and Linux are the easiest. On Windows use the manual steps below (the `start.sh` helper needs bash, so use WSL or Git Bash for it).

## Quick start

```bash
git clone https://github.com/32bit-engineer/prepdeck.git
cd prepdeck
./start.sh          # first run: creates .venv, installs requirements, copies .env.example to .env, starts the app
```

Open <http://localhost:7860> and create an account (see [Accounts](#accounts-and-sign-in)).

```bash
./start.sh --dev    # same, with hot reload while you edit the code
./stop.sh           # stop it
tail -f logs/app.log
```

`start.sh` also starts Ollama and downloads the model named in `.env` if you use the default local setup. If you would rather use an API key, edit `.env` first (next section), then run `./start.sh`.

### Manual setup (any OS)

```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # Windows: copy .env.example .env
python app.py                        # or: python dev.py for hot reload
```

## First run: what gets created for you

Nothing below is in the repository. It is all created on first start and is listed in `.gitignore`, so a fresh clone needs no manual setup.

| What | Where | Created by |
|---|---|---|
| Settings | `.env` | copied from `.env.example` (put your API keys there) |
| Accounts, history, plans, scores, workspaces | `data/*.db`, `data/users/`, `data/workspaces/` | the app, when first needed (empty databases, tables and the login secret are generated) |
| **Problem bank** (about 2,600 problems with test cases) | `data/problem_bank.db` | downloaded and built automatically, see below |
| Interview transcripts | `sessions/` | the app, after each finished interview |
| Logs | `logs/app.log` | `start.sh` |
| Learn pages and the Dashboard feed | inside the database | fetched in the background when first opened; the feed is saved, and later refreshes (at most every 12 hours) fetch only posts not saved yet |

### Problem bank (first start only)

The problems come from the public [LeetCodeDataset](https://huggingface.co/datasets/newfacade/LeetCodeDataset) on Hugging Face (`api/bank.py` shows how they are converted). On the first start the app downloads it (about 100 MB, once) and builds `data/problem_bank.db` in the background.

- The app is usable straight away. The **Problems** tab shows the progress and fills in by itself when the bank is ready. `logs/app.log` shows it too (`[problem bank] ...`).
- **No internet at first start?** The Problems tab says so. Connect, then click **Try again** (or restart the app). A half-finished download is resumed file by file.
- **Prefer to do it yourself, or never download automatically?** Put `BANK_AUTO_DOWNLOAD=0` in `.env`, then run `python -m api.bank --download` once. On an offline machine, copy `LeetCodeDataset-train.jsonl` and `LeetCodeDataset-test.jsonl` into a folder and run `python -m api.bank <folder>`.
- To rebuild it, delete `data/problem_bank.db` and start the app.

## Choose a model

All model settings live in `.env`. Open it, pick **exactly one** "Active LLM" block (comment out the others by putting `#` in front of its lines), save, and restart the app.

**Free and local: Ollama (the default)**
1. Install [Ollama](https://ollama.com/download).
2. Leave the default block active (`LLM_URL=http://localhost:11434/v1`).
3. Run `./start.sh`. It starts Ollama and downloads the model in `LLM_NAME` if it is missing (about 5 GB for the default). If you use the manual setup, run `ollama pull qwen2.5:7b-instruct` yourself.

Small local models are fine for DSA and concept drills. For HLD and resume grilling an API model is noticeably sharper.

**An API provider**
1. Put your key in `.env`, for example `OPENAI_API_KEY=...` or `ANTHROPIC_API_KEY=...`.
2. Comment out the Ollama block and uncomment the block for your provider.
3. Restart.

| Provider | `LLM_TYPE` | Key variable |
|---|---|---|
| Local Ollama / LM Studio | `OPENAI_API` | none |
| OpenAI | `OPENAI_API` | `OPENAI_API_KEY` |
| Anthropic Claude | `ANTHROPIC_API` | `ANTHROPIC_API_KEY` |
| Google Gemini (OpenAI-compatible endpoint) | `OPENAI_API` | `GEMINI_API_KEY` |
| OpenRouter, Groq, DeepSeek | `OPENAI_API` | `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY` |

`.env.example` has a ready-made block for each, with suggested cheap, daily and premium model names. Any other OpenAI-compatible server works: set `LLM_TYPE=OPENAI_API`, `LLM_URL` and `LLM_NAME`.

Before adding a paid key, set a monthly spend limit in the provider's console, and start with a cheap model.

### Reasoning ("thinking") settings

Reasoning models spend output tokens before answering, and those tokens cost money. The app detects the provider from `LLM_TYPE` and `LLM_URL` and sets sensible defaults. You can override them in `.env`:

| Setting | Default | Meaning |
|---|---|---|
| `LLM_REASONING_EFFORT` | `auto` | `auto` picks a low setting per provider. `default` never sends one. Or set `none`, `minimal`, `low`, `medium`, `high` yourself (higher is slower and costs more). |
| `ANTHROPIC_THINKING` | `auto` | `adaptive`, `disabled` or `between_tools` for Claude models that support them. |
| `REASONING_TOKEN_BUDGET` | by effort | Extra output tokens allowed on top of the reply caps when reasoning is on. |
| `LLM_SEND_TEMPERATURE` | `auto` | Some current models reject `temperature`, so it is only sent where it is accepted. `1` forces it on, `0` off. |
| `LLM_PROVIDER` | `auto` | Force a provider if detection is wrong (for example Ollama on a different port). |

### Token-saving settings

| Setting | Default | Effect |
|---|---|---|
| `HISTORY_MESSAGES` | 10 | only the last N messages are resent each turn; older turns fold into a short memo |
| `MAX_TOKENS_CHAT` / `_PROBLEM` / `_FEEDBACK` | 400 / 600 / 2000 | output caps (a reasoning budget is added on top when reasoning is on) |
| `MEMO_MAX_CHARS`, `CODE_MAX_CHARS` | 1500 / 4000 | size of the memo and of carried code |
| `RESUME_MAX_CHARS` | 6000 | resume truncation (sent once per session) |
| `SKIP_LLM_TEST` | 0 | `1` skips the tiny health check at startup |
| `DEMO_WORD_LIMIT` | off | for example `60` forces very short replies |

Prompts are in `resources/prompts.py` and topics in `resources/data.py`.

## Slow or stuck models

A slow model never hangs the app. Every call to a model is bounded, and every limit can be changed in `.env` (they are listed at the bottom of `.env.example`):

| Setting | Default | What it does |
|---|---|---|
| `LLM_TIMEOUT` | 120 s | No reply at all for this long: the call is abandoned and the page shows a clear error. |
| `LLM_WHOLE_REPLY_TIMEOUT` | 240 s | The same, for answers that arrive in one piece (grading, study plans). |
| `LLM_MAX_SECONDS` | 300 s | The most a whole streamed answer may take, however slowly it trickles in. |
| `LLM_MAX_CONCURRENT` | 6 | Model calls running at once. Others wait up to `LLM_QUEUE_WAIT` (30 s), then are told the model is busy. |
| `QUEUE_CONCURRENCY` / `QUEUE_MAX_SIZE` / `MAX_THREADS` | 8 / 64 / 64 | How many events one function may run at once, how many may wait, and worker threads for the whole server. |
| `MAX_BODY_MB` / `MAX_UPLOAD_MB` | 2 / 12 | Largest request body, and largest resume upload. Bigger ones are refused with 413. |

Code you run in the editor, the speech services and the feed downloads have their own timeouts too, so nothing can hold a worker for ever. If a model takes longer than `LLM_TIMEOUT` to start answering (a large local model that is still loading, say), raise it.

## Accounts and sign-in

Anyone with access to the app can sign up with an email and password. A 6-digit code confirms the address, and the same flow handles **Forgot password**.

- **Without email set up (the default):** nothing is sent. The code is printed in the server log, so run `tail -f logs/app.log` (or watch the terminal if you ran `python app.py`), sign up, and copy the code from there. This is fine for use on your own computer.
- **With email:** fill the SMTP block in `.env` and restart. Any provider works.

  ```
  SMTP_HOST=smtp.example.com
  SMTP_PORT=587
  SMTP_USER=you@example.com
  SMTP_PASSWORD=your-app-password
  SMTP_FROM=you@example.com
  SMTP_SECURITY=starttls       # starttls | ssl | none
  ```

  Gmail needs the full address as `SMTP_USER` and a 16-character App Password (an account with 2-step verification), not your normal password.
- **Sessions:** the login token lasts 10 minutes and is renewed automatically, on any request, by the server. The refresh token lasts 1 day from sign-in and is never extended, so you sign in again once a day. Changing `JWT_SECRET` or restarting the app does not sign anyone out.
- **Running more than one copy:** browsers keep one set of cookies per host, not per port, so each copy names its session cookies after its port (`li_access_7860`) and refuses tokens signed by another copy. Two copies on `localhost` no longer sign each other out.
- **Behind HTTPS:** set `COOKIE_SECURE=1` so the session cookies are marked Secure. Every response carries `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` and `Permissions-Policy`; sign-in pages and `/auth/*` are never cached.
- **Your data is per account.** The first account you create inherits any history already in `data/interviews.db`.
- Passwords are stored as bcrypt hashes. The login signing key (`JWT_SECRET`) is generated for you; set it in `.env` only if you want to control it.

## Using it

1. **Interview** → pick a type, difficulty and topic (you can type any topic), optionally paste a job description or "Amazon SDE-2 bar" in the requirements box, then generate a problem.
2. Answer in the chat box (Enter sends, Shift+Enter is a new line). Code goes in the editor and is sent with your next message. Type `hint` when you are stuck.
3. **End the interview** → verdict, 1–5 scores, what went wrong, a model solution, follow-ups and what to study. Every finished session is also saved as markdown in `sessions/`.
4. **Problems** → work through a pattern ladder, search all problems, or build your own lists. Submit runs every hidden test case.

### Resume grill

Put your resume (PDF, `.md` or `.txt`) in the `resume/` folder (the first file is used), or upload it in the UI, or set `RESUME_PATH=/path/to/resume.pdf` in `.env`. Choose "Resume grill" and a focus topic. The resume is sent once and condensed into a short list of claims the interviewer works through. It stays on your machine except for that one request to your chosen model.

### Voice (optional)

The app is text-only by default (`SILENT=1`). For voice, fill the STT and TTS block in `.env` (for example OpenAI `whisper-1` and `tts-1`), remove `SILENT=1`, and install the extra package: `pip install webrtcvad-wheels`.

## Docker

```bash
cp .env.example .env     # then edit it: with Docker, Ollama on your computer is http://host.docker.internal:11434/v1
echo "SANDBOX_TOKEN=$(openssl rand -hex 24)" >> .env     # shared by the app and the code sandbox (see below)
docker compose up -d --build
docker compose logs -f
```

Open <http://localhost:7860>. `./data`, `./sessions` and `./resume` are mounted into the container, so your accounts, history and problem bank survive rebuilds. The problem bank downloads on first start.

Compose starts two containers. **The app**, and **a sandbox**, which runs the code you write in the editor (Run tests, Submit, Compile, Debug, in every language). The sandbox is the same image, locked down: it has no keys, no databases, no internet, a read-only filesystem, and limits on memory, processes and CPU, and every run gets its own folder and its own user id. So code you run cannot read your `.env` or your data. The app talks to it only over a private network, with the token above.

By default the app is reachable from your own computer only (`BIND_ADDR=127.0.0.1`). Without Docker, code runs on your own machine instead, in the macOS sandbox where there is one.

### Deploy to a server (Docker and GitHub Actions)

A public site needs more than the steps above: HTTPS, a limit on what each visitor can spend of your model key, and the sandbox. All three are part of this setup, and `deploy/remote.sh` refuses to deploy a public site that is missing them.

`.github/workflows/deploy.yml` tests every push to `main`, builds the image into GitHub's container registry, and starts it on your server over SSH. If the new version does not become healthy within 3 minutes, `deploy/remote.sh` puts the previous one back.

**Before you start**
- A Linux server with Docker and the Compose plugin, with at least 2 GB of memory (the sandbox is sized for that; see `SANDBOX_MEM_LIMIT` in `.env.example`).
- A domain name pointing at the server's public IP (an `A` record). On AWS, attach an Elastic IP first, because the ordinary public IP changes when the instance stops. Without a domain of your own, a free name that contains the IP works (for example `203-0-113-10.sslip.io` for `203.0.113.10`).
- Firewall (on AWS, the security group): allow `80` and `443` from anywhere, which Caddy needs for HTTPS, and `22` for the deploy. GitHub's runners have no fixed address, so SSH has to accept connections from anywhere; keep password logins off and use the key only.

**Once, on the server** (the deploy user must be in the `docker` group):

```bash
mkdir -p ~/prepdeck && cd ~/prepdeck
# create .env from .env.example (curl it from the repository, or paste it), then set at least:
#   SANDBOX_TOKEN=<openssl rand -hex 24>   shared by the app and the sandbox
#   SITE_ADDRESS=prepdeck.example.com      your domain name; Caddy gets the HTTPS certificate for it by itself
#   COOKIE_SECURE=1   TRUSTED_PROXY=1      the site is served over HTTPS through Caddy
#   DAILY_MODEL_CALLS_TOTAL=400            the most model requests the whole site may make per day
#   DAILY_MODEL_CALLS_PER_USER=40          the most one account may make per day
#   LLM_TYPE / LLM_URL / LLM_NAME / LLM_KEY for a cloud model (Ollama is not on the server)
#   SMTP_HOST and the other SMTP_ settings, so sign-up codes are emailed (otherwise they only go to the server log)
```

Choose the two daily limits from your budget: the most a day can cost is roughly the site limit times what one model request costs on your model. Sign-up is open, so a stranger can make accounts, but cannot use more than the per-user limit each, and all of them together cannot pass the site limit. Each address may also start only 10 sign-ups an hour (`REGISTER_PER_IP_HOUR`).

**Repository secrets** (Settings, Secrets and variables, Actions; on the repository, or on an environment called `production`, which is the one the deploy job uses):

| Secret | Value |
|---|---|
| `EC2_HOST` | the server's public IP or DNS name |
| `EC2_USER` | the login user (`ec2-user` on Amazon Linux, `ubuntu` on Ubuntu) |
| `EC2_SSH_KEY` | the private key of a key pair made only for deploying (the public half goes in the server's `~/.ssh/authorized_keys`) |
| `EC2_KNOWN_HOSTS` | the output of `ssh-keyscan -t ed25519 <the EC2_HOST value>`, so the workflow only talks to your server |

The image is built for `linux/amd64`. For an ARM (Graviton) server change `platforms` in the workflow to `linux/arm64`. Docker Desktop on a Mac or Windows needs `APP_USER=0` in `.env`; the container otherwise runs as user 1000.

**What a visitor can and cannot do.** Anyone can sign up and use the app within the limits above, and run their own code in the sandbox: one run at a time each, at most 40 steps a minute (a compile and a run are two), up to 25 seconds each, with the sandbox's memory and process limits. The sandbox can reach the app's own address on the private network, which is the same page the public can already open. If you want a closed site instead, do not publish the domain until you have added an invite step; there is none yet.

## Security and privacy

- **Never commit `.env` or `data/`.** They hold your API keys, SMTP password, accounts and history. Both are already in `.gitignore`.
- The app listens on `127.0.0.1` only, so only your own computer can open it. Setting `GRADIO_SERVER_NAME=0.0.0.0` exposes it to your network: sign-up is open to anyone who can reach it, so use a reverse proxy with HTTPS and think about who should have access.
- The code you write in the editor (any language) runs with time and memory limits. With Docker it runs in the separate sandbox container described above. Without Docker it runs on your machine, inside the system sandbox on macOS, and on other systems like any program you run yourself; there it is switched off automatically when the app is exposed beyond localhost (override with `ALLOW_CODE_RUN=1` only if you trust everyone who can reach it).
- What leaves your computer: your messages and code to the model you chose, the one-time problem bank download, public blog and experience feeds on the Dashboard, and Learn pages when you open them.

## Languages and state

- **Languages:** the dropdown above the editor switches between Java, Python, JavaScript, C++ and C for DSA and LLD problems. A new problem starts in the language you used last. Bank problems get a matching starter in every language; the interviewer is told which language you picked and reads your code as that language.
- **Limits:** the multi-file IDE view and the "Open in VS Code / IntelliJ" templates are Java only (LLD in another language is one file). Test cases you write for a problem outside the bank are in the syntax of the language you wrote them in (`twoSum([2,7], 9) => [0,1]` in Python and JavaScript, `vector<int>{...}` in C++), and are stored for Java only; other languages keep theirs for the current session.
- **Reloading keeps your place:** the page you were on (and a ladder, list or Learn topic opened inside it) is restored on reload. An open problem reopens as practice, with the same code, tests, chat and language. A timed interview reopens untimed.

## Troubleshooting

| Problem | Fix |
|---|---|
| "No JDK found" / "Node.js was not found" / "No C++ compiler found" when running code | Install that language's toolchain (see Requirements) and make sure it works in the same terminal, then restart the app. |
| Run tests / Submit says "available in Java, Python, JavaScript and C++" | The problem bank's hidden tests need typed values, which C's plain functions can't take. In C you can still Run, Compile, Debug and run your own scalar or string test cases; switch language to Submit. |
| "Running code is off because the app is exposed beyond localhost" | You are running the app without Docker and set `GRADIO_SERVER_NAME` to something other than `127.0.0.1`. Use Docker (the code then runs in the sandbox), or set `ALLOW_CODE_RUN=1` in `.env` only if you trust everyone who can open the app. |
| "The code runner is not reachable right now" | With Docker: the sandbox container is not running or its `SANDBOX_TOKEN` differs from the app's. Check `docker compose ps` and `docker compose logs sandbox`. |
| "You have used your N model requests for today" | The per-account daily limit (`DAILY_MODEL_CALLS_PER_USER`) is used up; it renews at midnight UTC. |
| The page does not load, or "address already in use" | Another program uses port 7860. Set `PORT=7861` in `.env` and restart. |
| Errors about the model, or "connection refused" on port 11434 | Ollama is not running or the model is not downloaded: `ollama serve` and `ollama pull <LLM_NAME>`. With an API provider, check the key and that exactly one LLM block is active. |
| Problems tab is empty or shows an error | The problem bank is still downloading or failed. See [Problem bank](#problem-bank-first-start-only). |
| No sign-up code arrives | Without SMTP the code is in `logs/app.log`. With SMTP, check the credentials, and for Gmail use an App Password. |
| Generating a problem stops with "did not answer in time" | The model did not reply within `LLM_TIMEOUT`. Try again, pick a faster model on the Models page, or raise the timeout (see [Slow or stuck models](#slow-or-stuck-models)). |
| Signed out after a day | By design: the refresh token expires 1 day after sign-in. |
| Want a clean slate | Stop the app and delete `data/` (accounts, history, problem bank). Use **Reset progress** on the Dashboard to clear only some things. |

## Development

```bash
python dev.py                                        # hot reload on code changes
python -m pytest tests -q --ignore=tests/test_simulation.py
```

`tests/e2e/` starts real servers on free ports with a throwaway data folder and tests sessions and security over HTTP: tokens expiring and being renewed, forced sign-out when the refresh token's day is up, server restarts, two copies on one host, forged tokens, files that must never be served, password guessing and headers. It takes about a minute: `python -m pytest tests/e2e -q`.

A few tests need real speech or model services and fail without them (`test_models.py` connection checks).

```
app.py            starts everything
api/              models, interviewer, problem bank, runner, accounts, database
ui/               one file per page, plus ui/assets/ (CSS and JavaScript)
resources/        prompts, topics, ladders, pattern guides, quiz questions, email templates
utils/            configuration and shared helpers
tests/            automated tests
```
