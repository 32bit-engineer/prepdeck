# Configuration

All settings live in one file, `.env`. It is created from [`.env.example`](../.env.example) on first start, and the example documents every setting. Restart the app after changing it. Never commit `.env`: it is in `.gitignore` because it holds your keys.

- [Models](#models)
- [Accounts and sign-in](#accounts-and-sign-in)
- [Database](#database)
- [Resume](#resume)
- [Voice interviews](#voice-interviews)
- [Limits and timeouts](#limits-and-timeouts)
- [What is created on first run](#what-is-created-on-first-run)

## Models

Pick **exactly one** "Active LLM" block in `.env` (comment out the others with `#`), save, and restart.

| Provider | `LLM_TYPE` | Key variable |
| --- | --- | --- |
| Ollama or LM Studio (local) | `OPENAI_API` | none |
| OpenAI | `OPENAI_API` | `OPENAI_API_KEY` |
| Anthropic | `ANTHROPIC_API` | `ANTHROPIC_API_KEY` |
| Google Gemini (OpenAI-compatible endpoint) | `OPENAI_API` | `GEMINI_API_KEY` |
| OpenRouter, Groq, DeepSeek, Grok | `OPENAI_API` | `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY`, `XAI_API_KEY` |
| Any other OpenAI-compatible server | `OPENAI_API` | set `LLM_URL`, `LLM_NAME` and `LLM_KEY` |

### Local models (Ollama)

1. Install [Ollama](https://ollama.com/download).
2. Keep the default block active (`LLM_URL=http://localhost:11434/v1`).
3. `./start.sh` starts Ollama and downloads the model in `LLM_NAME` if it is missing. Otherwise run `ollama pull <LLM_NAME>` yourself.

With Docker, Ollama keeps running on your machine. Leave `LLM_URL` as `localhost`: inside a container the app maps `localhost`, `127.0.0.1` and `::1` to the host by itself.

Small local models are fine for DSA and concept drills. HLD and resume grilling are noticeably sharper on an API model.

### API providers

1. Put your key in `.env`, for example `OPENAI_API_KEY=...`.
2. Comment out the Ollama block and uncomment the block for your provider.
3. Restart.

`.env.example` has a ready-made block for each provider with cheap, everyday and premium model names. Before adding a paid key, set a monthly spend limit in the provider's console and start with a cheap model.

### One model per role

The **Models** page lets you choose a different model for each role: the interviewer for each interview type, the timed LLD assistant, and the grader that writes the debrief and the score. A strong model grades more honestly than a small local one. Changes apply from the next interview.

### Reasoning ("thinking") settings

Reasoning models spend output tokens before they answer, and those tokens cost money. The app detects the provider from `LLM_TYPE` and `LLM_URL` and picks sensible defaults. Override them in `.env`:

| Setting | Default | Meaning |
| --- | --- | --- |
| `LLM_REASONING_EFFORT` | `auto` | `auto` picks a low setting per provider. `default` never sends one. Or `none`, `minimal`, `low`, `medium`, `high` (higher is slower and costs more). |
| `ANTHROPIC_THINKING` | `auto` | `adaptive`, `disabled` or `between_tools` for Claude models that support them. |
| `REASONING_TOKEN_BUDGET` | by effort | Extra output tokens allowed on top of the reply caps when reasoning is on. |
| `LLM_SEND_TEMPERATURE` | `auto` | Some current models reject `temperature`, so it is sent only where accepted. `1` forces it on, `0` off. |
| `LLM_PROVIDER` | `auto` | Force a provider if detection is wrong (for example Ollama on another port). |

### Search by meaning

Optional. The search box and "Similar problems" work on words and topics without it. With an embedding model they also find problems by what they are about.

| Setting | Default | What it does |
| --- | --- | --- |
| `EMBED_URL`, `EMBED_NAME`, `EMBED_KEY` | automatic | Address, model name and key of any server with an OpenAI-style `/embeddings` API. Not set: `nomic-embed-text` in Ollama when `LLM_URL` is on this machine (run `ollama pull nomic-embed-text` once), else OpenAI's `text-embedding-3-small` when `OPENAI_API_KEY` is set, else none. |
| `EMBED_TIMEOUT` | 8 | Seconds one call may take. |

All problems are embedded once in the background, which can take several minutes on a local model. On a shared site (`SELF_HOST=false`) only `EMBED_URL` counts, so the server's own keys are never spent on it.

### Token-saving settings

| Setting | Default | Effect |
| --- | --- | --- |
| `HISTORY_MESSAGES` | 10 | Only the last N messages are resent each turn; older turns fold into a short memo. |
| `MAX_TOKENS_CHAT`, `MAX_TOKENS_PROBLEM`, `MAX_TOKENS_FEEDBACK` | 400, 600, 2000 | Output caps (a reasoning budget is added on top when reasoning is on). |
| `MEMO_MAX_CHARS` | 1500 | Size of the memo of older turns. |
| `CODE_LIMIT_CHARS` | 24000 | The most of the candidate's code sent with a message. Longer code is cut in the middle, and the model is told. |
| `RESUME_MAX_CHARS` | 6000 on this machine, 12000 for an API model | Resume text is cut to this, between paragraphs, with a note in the prompt and a warning on screen. |
| `SKIP_LLM_TEST` | 0 | `1` skips the tiny health check at startup. |
| `DEMO_WORD_LIMIT` | off | For example `60` forces very short replies. |

Prompts are in `resources/prompts.py` and `api/llm.py`, topics in `resources/data.py`.

## Accounts and sign-in

Anyone who can reach the app can sign up with an email and password. A 6-digit code confirms the address, and the same flow handles **Forgot password**.

**Email.** Without `SMTP_HOST` nothing is sent: the code is printed in the server log (`logs/app.log`, or `docker compose logs interviewer`). That is fine on your own computer. For real email, fill the SMTP block in `.env`:

```text
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=you@example.com
SMTP_PASSWORD=your-app-password
SMTP_FROM=you@example.com
SMTP_SECURITY=starttls       # starttls | ssl | none
```

Gmail needs the full address as `SMTP_USER` and a 16-character App Password (the account needs 2-step verification), not the normal password.

**Sessions.** The login token lasts 10 minutes and is renewed by the server on any request. The refresh token lasts 1 day from sign-in and is never extended, so a user signs in again once a day. Changing `JWT_SECRET` or restarting the app does not sign anyone out.

**More than one copy on a host.** Browsers keep one set of cookies per host, not per port, so each copy names its session cookies after its port and refuses tokens signed by another copy.

**Behind HTTPS.** Set `COOKIE_SECURE=1` so session cookies are marked Secure, and `TRUSTED_PROXY=1` only behind your own reverse proxy (see [deployment](deployment.md)). Sign-in pages and `/auth/*` are never cached.

**Your data is per account.** The first account created inherits any history already in `data/interviews.db` from an older single-user install. Passwords are bcrypt hashes. `JWT_SECRET` is generated for you and kept in the database; set it in `.env` only if you want to control it.

**The admin account.** Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` (12 characters or more) in `.env` and restart. The account is created for you, needs no email confirmation, and gets an **Admin** page: every user, what each one practised and submitted, and editing or deleting of community solutions. It never shows chats, code, resumes or API keys. The password in `.env` always wins: change it, restart, and every device that used the old one is signed out. `ADMIN_EMAILS` makes accounts that signed up normally admins too.

## Database

Without any setting the data is in SQLite files under `data/`, and there is nothing to run. To keep it on a database server instead, give the app an empty database of its own and set one of these in `.env`:

```text
DATABASE_URL=postgresql://user:password@host:5432/name     # PostgreSQL, also Supabase
DATABASE_URL=mysql://user:password@host:3306/name          # MySQL or MariaDB
```

Nothing else needs running: the app makes its tables, and the admin account of `.env`, when it starts. It does not make the database or its user, so make those first. A new install should have `DATABASE_URL` in `.env` before the first start (`cp .env.example .env`, edit, then `./start.sh`): `start.sh` makes `.env` and starts the app in one go, and what is signed up before that stays in SQLite.

```sql
-- PostgreSQL
CREATE USER prepdeck WITH PASSWORD 'choose-one';
CREATE DATABASE prepdeck OWNER prepdeck;

-- MySQL or MariaDB
CREATE DATABASE prepdeck CHARACTER SET utf8mb4;
CREATE USER 'prepdeck'@'%' IDENTIFIED BY 'choose-one';
GRANT ALL ON prepdeck.* TO 'prepdeck'@'%';
```

On PostgreSQL 15 and later, `GRANT ALL PRIVILEGES ON DATABASE` is not enough for a user who does not own the database: the app stops with "permission denied for schema public". Make the user the owner, as above, or run `GRANT ALL ON SCHEMA public TO prepdeck;` in that database. On a hosted service the user you are given can usually do this already.

Write special characters in the password as `%XX` (`@` is `%40`, `#` is `%23`). With Docker, `localhost` means your machine, as it does for `LLM_URL`, and no database container comes with the app: give it a server that is running. Tested with PostgreSQL 17, MySQL 8.4 and MariaDB 11.4. MySQL before 8.0.17 does not work. SQL Server, Oracle and other databases are not supported.

### Move your data from SQLite

This is off unless you switch it on.

1. Stop the app, so nothing is written during the copy.
2. Set `DATABASE_URL` and `DB_MIGRATE=1` in `.env`.
3. Start the app. A line that starts with `[migration]` in the log says how many rows were copied. To copy without starting the app, run `python -m api.migrate`.
4. Take `DB_MIGRATE=1` out again. If you forget, nothing happens: a finished copy is not repeated.

- **All or nothing.** The rows of every table are counted afterwards. If anything goes wrong nothing is copied, and the app stops with the reason.
- **The SQLite files are only read.** To go back, take out `DATABASE_URL` and restart. What was written on the server in the meantime stays there.
- **Only into an unused database.** The copy stops when somebody has already signed up or worked there. Having started the app on it before is fine.
- **Everybody stays signed in**, and ids and links stay the same.

### Good to know

- **`data/` is still needed.** The problem bank and the work of visitors without an account (kept for a day) stay on the app's own disk.
- **Encryption.** When the database is on another machine, add `?sslmode=require` for PostgreSQL, or `?ssl-mode=REQUIRED` for MySQL. To also check who is at the other end, use `?sslmode=verify-full&sslrootcert=/path/ca.pem` or `?ssl-mode=VERIFY_IDENTITY&ssl-ca=/path/ca.pem`.
- **Supabase.** Copy the address of the session pooler or the transaction pooler (**Connect** in the project). The direct address needs IPv6. The app's tables are closed to Supabase's public web API.
- **Distance.** A page asks the database several things in a row, so keep both in the same region.
- **Backups** are the server's job then (`pg_dump`, `mysqldump`, or your provider's own).
- **Still one copy of the app.** Sign-in limits and running interviews are kept in its memory.

## Resume

**Resume grill.** Put your resume (PDF, `.md` or `.txt`) in the `resume/` folder (the first file is used), upload it in the app, or set `RESUME_PATH`. The resume is sent once and condensed into a short list of claims that the interviewer works through. It leaves your machine only in that one request to your chosen model.

## Build with AI

- The warmup uses the interview model and the debrief the grading model, both set on the Models page. The assistant of the build round uses the "limited assistant" model, and a small one is fine.
- The assistant explains syntax, errors and where things are. It does not write the feature: the server checks every reply, and holds back one with more than 8 new lines of code or with any new line that uses the project's own names.
- The warmup lasts up to 12 minutes, the build round up to 45 and the review up to 5. "I need more time" adds half to each.
- While you answer the first question, the interview model writes a plan of three to six skills for your role, level and background (one short call). The interviewer follows it and keeps track of what your answers showed, and the debrief lists it. This needs a model from Anthropic, OpenAI, Google Gemini, OpenRouter or DeepSeek. With any other model, or when the call fails, the interviewer chooses the subjects alone.
- In the review the interviewer has read your changes, your `NOTES.md` and how you worked, and asks about them. If you close the page then, the interview is graded once the review's clock has run out.
- The marks in the debrief name the moments behind them. Those come from the stored history of the interview, not from the grading model, which only says which ones to show.
- The hidden checks run in the same runner as every other project, so the language has to be available there. Without a runner the feature gets no mark, and the rest is still graded.
- The role, background and resume text are stored with the interview in your own database, and go to the model that interviews and grades you.
- To add a codebase, copy a folder in `resources/ade/`, and put its solution in `tests/ade_solutions/`. The tests check that the starter fails and the solution passes.

### The coding agent (hidden)

There is a second assistant that is built and tested but switched off: a coding agent that reads the candidate's files, runs the checks and proposes changes, which they accept or decline one by one. It is hidden because the round is there to test the candidate's own code, and the agent would write it for them.

While it is off, nothing in the app offers it, and the server gives a request that asks for it the limited assistant. To offer it as a choice before the interview, set this in `.env` and restart:

```text
CODING_AGENT=true
```

- It uses the Build with AI model, which has to come from Anthropic, OpenAI, Google Gemini, OpenRouter or DeepSeek. One message can take up to 8 model calls (`MAX_TOKENS_AGENT` sets the length of each, 4000 by default), so it costs more than the limited assistant.
- It has no terminal and no files but the ones in the editor. Its code runs in the same runner as the candidate's. It does not get the hidden checks or the marking guide.
- Those interviews are graded on how the candidate directs the agent and checks its work, so their scores do not compare with the others.
- The code is in `api/coder.py`, and the switch is `agent_on()` in `api/ade.py`.

## Voice interviews

Open an interview (or a practice problem) and press **Talk to the interviewer** (or **Talk to your teacher**). You pick a price (**Budget** or **Premium**), who provides the voice and which model, and you can paste a missing API key right there. While you talk, the chat is closed; stop the voice to type again.

| | Live voice (Premium) | Step-by-step voice (Budget) |
| --- | --- | --- |
| How it works | One speech model listens and speaks at the same time, so you can interrupt it. | Your speech becomes text, your own chat model answers, and the answer is read aloud while it is still being written. |
| Providers | OpenAI, Gemini, Grok, or a server with the OpenAI Realtime protocol (`LIVE_URL`) | Listening and speaking are chosen separately: OpenAI, Gemini, Grok, Groq, your own server, or your browser |
| Chat model | Any. It checks your code when the voice asks it to. | Any, including Claude and local models |
| Speech cost for 45 minutes | About $1 to $2.40, by provider, when 15 of them are silent | Free with the browser or your own server, otherwise about $0.15 to $0.35 |

These costs, and the ones the app shows, are estimates from the providers' public price lists. What you actually pay may differ: your provider sets the price and bills you.

- **Free keys:** a key on a provider's free plan works in Budget too, within that provider's own daily limits. Google, for one, may use what is said on a key without billing to improve its products, so leave out private details.
- **Silence:** after 20 seconds without a word a live session is paused, and it comes back when you speak. Gemini, Grok and `LIVE_URL` servers are disconnected meanwhile; OpenAI goes on standby, at $0.02 instead of $0.05 a minute.

- **Taking turns (Budget):** the words decide how long a silence ends your turn. After a question or a plain yes it is about a second, after a full sentence a second and a half, and after "and", "so" or "um" five seconds. If you go on after it took your pause for the end, nothing is lost: the reply is dropped, both parts count, and it waits a little longer for the rest of the call.
- **Interrupting (Budget):** just start talking. The browser's own voice can be interrupted too: words that only repeat what it is saying are taken for its echo. Headphones make this more reliable.
- **The browser's own voice** depends on what is installed. Edge has natural voices. On a Mac, add a Premium or Enhanced one under System Settings > Accessibility > Spoken Content, then restart the browser. The best one found is used first; you can pick another in the chooser.
- **Browsers that cannot listen:** speech to text is built into Chrome, Edge, Safari 14.1 and later, and Firefox 160 and later on a computer (it downloads a language pack once and then works on the computer itself). In any other browser choose a speech service or your own server for listening. Without one you type, and the replies are still read aloud.
- **Who the interviewer is:** Lumi (Orb), Robin (Face), Toki (Dial), Pip (Dots), Kai (Waves) or Mica (Particles). Until you pick one, interviews have Pip and practice has Lumi. Pick one in the chooser or on the Models page; it is remembered in this browser. They say their name once, at the start of a session, and keep it when you change the look during it. Each of them can look calm, happy, thinking or sad. That follows the words they are saying, never a grade. With reduced motion switched on, it does not move by itself.
- **OpenAI's voice:** OpenAI closes `gpt-4o-mini-tts`, `tts-1` and `tts-1-hd` on January 6, 2027. From that day the app uses `gpt-realtime-2.1-mini` in their place, also for a `TTS_URL` that points at OpenAI. You can choose it before then.
- **Claude** has no speech API, so it cannot be the voice itself. It works as the interviewer behind either kind of voice.
- **Model names** are suggestions. Type any other model of that provider.
- **"May not use this model":** keys can be limited to some models. Allow the speech model in the provider's project settings, or pick another provider.
- **Your own server, from the page:** choose *Your own server* and give its address, for example `http://localhost:8000/v1`. Your browser talks to it directly, so the server has to allow this site (CORS).
- **Your own server, for the whole app:** set `STT_*`, `TTS_*` or `LIVE_*` in `.env`. Used only with `SELF_HOST=true`.
- **Claude as the interviewer:** works with Budget. Claude has no speech service of its own, so the listening and the voice come from another provider's key, your own server or the browser. With only a Claude key you get problems, test cases, typed chat and grading; Talk opens a chooser and starts once a speech provider with a key (or your own server, or the browser) is picked there.
- Chrome's own speech recognition sends your audio to Google. An online voice of your browser gets the text of the replies.
- The interviewer follows your editor, test results and diagram as text. It never sees your screen or camera.
- A microphone needs `https://` or `localhost`. API keys and the interviewer's instructions stay on the server; the browser never receives them.
- Audio is passed through and never stored. The words are kept in the chat and graded with it, communication included.
- Each voice request is a call on your own provider key: one per live call (with OpenAI one more when it goes on standby, and per check-in after a long silence), and one per thing said or read aloud in step-by-step voice.
- Behind a proxy, live voice needs WebSocket upgrades for `/voice/live`.
- A timed LLD simulation has no live voice, because its replies are checked before you see them.

## Limits and timeouts

A slow model never hangs the app. Every call to a model is bounded, and every limit can be changed in `.env` (they are at the bottom of `.env.example`).

| Setting | Default | What it does |
| --- | --- | --- |
| `LLM_TIMEOUT` | 120 s | No reply at all for this long: the call is abandoned and the page shows a clear error. |
| `LLM_WHOLE_REPLY_TIMEOUT` | 240 s | The same, for answers that arrive in one piece (grading, study plans). |
| `LLM_MAX_SECONDS` | 300 s | The most a whole streamed answer may take, however slowly it trickles in. |
| `LLM_MAX_CONCURRENT` | 6 | Model calls running at once. Others wait up to `LLM_QUEUE_WAIT` (30 s), then are told the model is busy. |
| `QUEUE_CONCURRENCY`, `QUEUE_MAX_SIZE`, `MAX_THREADS` | 8, 64, 64 | How many events one function may run at once, how many may wait, and worker threads for the whole server. |
| `MAX_BODY_MB`, `MAX_UPLOAD_MB` | 2, 12 | Largest request body, and largest resume upload. Bigger ones are refused with 413. |

If a model takes longer than `LLM_TIMEOUT` to start answering (a large local model that is still loading, say), raise it.

**Limits for public sites** (`REGISTER_PER_IP_HOUR`, `CODE_RUNS_PER_MINUTE`) are described in [deployment](deployment.md#public-server).

## What is created on first run

None of this is in the repository. It is created on first start and is listed in `.gitignore`, so a fresh clone needs no manual setup.

| What | Where | Created by |
| --- | --- | --- |
| Settings | `.env` | copied from `.env.example` |
| Accounts, history, plans, scores | `data/*.db`, `data/users/`, or the server in `DATABASE_URL` | the app, when first needed (empty databases and the login secret are generated) |
| Problem bank (about 2,600 problems with test cases) | `data/problem_bank.db` | downloaded and built automatically, see below |
| Interview transcripts | `sessions/` | the app, after each finished interview (only with `SELF_HOST=true`) |
| Logs | `logs/app.log` | `start.sh` |
| Learn pages and the Dashboard feed | inside the database | fetched in the background when first opened; later refreshes (at most every 12 hours) fetch only posts not saved yet |

### Problem bank

The problems come from the public [LeetCodeDataset](https://huggingface.co/datasets/newfacade/LeetCodeDataset) on Hugging Face (`api/bank.py` shows how they are converted). On first start the app downloads it (about 100 MB, once) and builds `data/problem_bank.db` in the background.

- The app is usable straight away. The **Problems** page shows the progress and fills in by itself. `[problem bank] ...` lines in the log show it too.
- **No internet at first start?** The Problems page says so. Connect, then click **Try again** (or restart). A half-finished download resumes file by file.
- **Prefer to do it yourself?** Put `BANK_AUTO_DOWNLOAD=0` in `.env`, then run `python -m api.bank --download` once. Offline: copy `LeetCodeDataset-train.jsonl` and `LeetCodeDataset-test.jsonl` into a folder and run `python -m api.bank <folder>`.
- To rebuild it, delete `data/problem_bank.db` and start the app.
