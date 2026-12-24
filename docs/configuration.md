# Configuration

All settings live in one file, `.env`. It is created from [`.env.example`](../.env.example) on first start, and the example documents every setting. Restart the app after changing it. Never commit `.env`: it is in `.gitignore` because it holds your keys.

- [Models](#models)
- [Accounts and sign-in](#accounts-and-sign-in)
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

### Token-saving settings

| Setting | Default | Effect |
| --- | --- | --- |
| `HISTORY_MESSAGES` | 10 | Only the last N messages are resent each turn; older turns fold into a short memo. |
| `MAX_TOKENS_CHAT`, `MAX_TOKENS_PROBLEM`, `MAX_TOKENS_FEEDBACK` | 400, 600, 2000 | Output caps (a reasoning budget is added on top when reasoning is on). |
| `MEMO_MAX_CHARS` | 1500 | Size of the memo of older turns. |
| `CODE_LIMIT_CHARS` | 24000 | The most of the candidate's code sent with a message. Longer code is cut in the middle, and the model is told. |
| `RESUME_MAX_CHARS` | 6000 | Resume text is cut to this and sent once per session. |
| `REMOTE_IDE` | off | On a Mac the IDE tab opens VS Code or IntelliJ itself. On a server (Linux, a container) it cannot reach your screen, so the tab offers **Download project** (a zip to open on your computer) and **Upload it back** (your folder, zipped, to bring the code back). `1` forces that on a Mac too. |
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

## Resume

**Resume grill.** Put your resume (PDF, `.md` or `.txt`) in the `resume/` folder (the first file is used), upload it in the app, or set `RESUME_PATH`. The resume is sent once and condensed into a short list of claims that the interviewer works through. It leaves your machine only in that one request to your chosen model.

## Voice interviews

Open an interview (or a practice problem) and press **Talk to the interviewer** (or **Talk to your teacher**). You pick a price (**Free**, **Budget** or **Premium**), who provides the voice and which model, and you can paste a missing API key right there. While you talk, the chat is closed; stop the voice to type again.

| | Live voice (Premium) | Step-by-step voice (Free and Budget) |
| --- | --- | --- |
| How it works | One speech model listens and speaks at the same time, so you can interrupt it. | Your speech becomes text, your own chat model answers, and the answer is read aloud. |
| Providers | OpenAI, Gemini, Grok, or a server with the OpenAI Realtime protocol (`LIVE_URL`) | Listening and speaking are chosen separately: OpenAI, Gemini, Grok, Groq, your own server, or your browser |
| Chat model | Any. It checks your code when the voice asks it to. | Any, including Claude and local models |
| Speech cost for 45 minutes | About $1 to $2.40, by provider, when 15 of them are silent | Free with the browser or your own server, otherwise about $0.15 to $0.30 |

- **Free:** your browser listens and speaks, and a chat model that costs nothing answers: a Gemini model on [a key without billing](https://aistudio.google.com/apikey), or a model on your computer. Google limits free use per day and may use what is said to improve its products.
- **Silence:** after 20 seconds without a word a live session is paused, and it comes back when you speak. Gemini, Grok and `LIVE_URL` servers are disconnected meanwhile; OpenAI goes on standby, at $0.02 instead of $0.05 a minute.

- **Claude** has no speech API, so it cannot be the voice itself. It works as the interviewer behind either kind of voice.
- **Model names** are suggestions. Type any other model of that provider.
- **"May not use this model":** keys can be limited to some models. Allow the speech model in the provider's project settings, or pick another provider.
- **Your own server, from the page:** choose *Your own server* and give its address, for example `http://localhost:8000/v1`. Your browser talks to it directly, so the server has to allow this site (CORS).
- **Your own server, for the whole app:** set `STT_*`, `TTS_*` or `LIVE_*` in `.env`. Used only with `SELF_HOST=true`.
- Chrome's own speech recognition sends your audio to Google.
- The interviewer follows your editor, test results and diagram as text. It never sees your screen or camera.
- A microphone needs `https://` or `localhost`. API keys and the interviewer's instructions stay on the server; the browser never receives them.
- Audio is passed through and never stored. The words are kept in the chat and graded with it, communication included.
- Each voice request counts toward the daily model limits: one per live call (with OpenAI one more when it goes on standby, and per check-in after a long silence), and one per thing said or read aloud in step-by-step voice.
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

**Spend limits for public sites** (`DAILY_MODEL_CALLS_PER_USER`, `DAILY_MODEL_CALLS_TOTAL`, `REGISTER_PER_IP_HOUR`, `CODE_RUNS_PER_MINUTE`) are described in [deployment](deployment.md#public-server).

## What is created on first run

None of this is in the repository. It is created on first start and is listed in `.gitignore`, so a fresh clone needs no manual setup.

| What | Where | Created by |
| --- | --- | --- |
| Settings | `.env` | copied from `.env.example` |
| Accounts, history, plans, scores, workspaces | `data/*.db`, `data/users/`, `data/workspaces/` | the app, when first needed (empty databases and the login secret are generated) |
| Problem bank (about 2,600 problems with test cases) | `data/problem_bank.db` | downloaded and built automatically, see below |
| Interview transcripts | `sessions/` | the app, after each finished interview (only with `SELF_HOST=true`) |
| Logs | `logs/app.log` | `start.sh` |
| Learn pages and the Dashboard feed | inside the database | fetched in the background when first opened; later refreshes (at most every 12 hours) fetch only posts not saved yet |

### Problem bank

The problems come from the public [LeetCodeDataset](https://huggingface.co/datasets/newfacade/LeetCodeDataset) on Hugging Face (`api/bank.py` shows how they are converted). On first start the app downloads it (about 100 MB, once) and builds `data/problem_bank.db` in the background.

- The app is usable straight away. The **Problems** tab shows the progress and fills in by itself. `[problem bank] ...` lines in the log show it too.
- **No internet at first start?** The Problems tab says so. Connect, then click **Try again** (or restart). A half-finished download resumes file by file.
- **Prefer to do it yourself?** Put `BANK_AUTO_DOWNLOAD=0` in `.env`, then run `python -m api.bank --download` once. Offline: copy `LeetCodeDataset-train.jsonl` and `LeetCodeDataset-test.jsonl` into a folder and run `python -m api.bank <folder>`.
- To rebuild it, delete `data/problem_bank.db` and start the app.
