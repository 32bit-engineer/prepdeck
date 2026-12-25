# Prepdeck

**A free, open-source AI mock interviewer for DSA, low-level design and system design. Run it yourself, with your own model, even a free local one.**

Solve problems in an in-browser editor with hidden tests, design systems with a diagram canvas, then get grilled and graded by an AI interviewer that does not hand you the answer.

[Website](https://prepdeck-beta.vercel.app/) · [Try the app](https://13-127-38-212.sslip.io/)

![A voice interview with follow-up questions: the candidate explains the approach, writes the code, is asked to go deeper, and gets a score](docs/images/interview.gif)

- **Interviews, not only problems.** DSA, LLD, HLD, resume deep-dives, backend concepts and SQL, with a scored debrief at the end.
- **Talk, do not type.** Speak with the interviewer or the AI teacher while you code. Choose Budget (a speech service or your browser's voice, with any chat model, including one on a free key) or Premium (a live speech model from OpenAI, Gemini, Grok or your own server), and see the cost before you start.
- **Your model, your data.** [Ollama](https://ollama.com) on your own machine, or your own key for OpenAI, Anthropic, Google Gemini, OpenRouter, Groq or DeepSeek.
- **Practice with a teacher, or be interviewed.** Practice problems come with an optional AI teacher that explains the approach and why; interviews are graded and the interviewer never hands you the answer.
- **Useful without AI.** Coding, LLD and HLD problems open, run and save with no key at all.

```bash
git clone https://github.com/32bit-engineer/prepdeck.git
cd prepdeck
./start.sh --docker   # then open http://localhost:7860
```

Details, and how to run it without Docker, are under [Quick start](#quick-start).

![The roadmap: every DSA pattern as one tree](docs/images/roadmap.jpg)

## Features

### Interviews and practice

- Mock interviews for DSA, LLD, HLD, resume deep-dives, backend concepts, SQL or any custom topic, with optional timed multi-problem loops. A finished interview gets a scored debrief: verdict, scores, every mistake, what to study next.
- **Build with AI:** a warmup conversation about your work (your role, level and answers count, a resume is optional), then a build round: a small Python, Java or JavaScript codebase, a vague ticket and an assistant: one that only helps with the basics, or a coding agent whose changes you accept or decline. Then the interviewer comes back with a few questions about what you built. The debrief runs hidden checks on your code and looks at how you handled the ticket and the assistant.
- Before a graded interview you choose whether Prepdeck counts leaving the window, large pastes and leaving full screen. Only counts are kept, never what you pasted, and they never change your score. "Note nothing" is always there.
- Practice and interviews are separate screens, each with only its own controls. A graded interview narrows to the problem, the **Interviewer** chat, the editor and the tests, with an **End the interview** button.
- **AI teaching** (practice only, on or off with one switch, remembered per account). When it is on, the AI teacher explains how to approach the problem, why each decision is the right one, shows a small example, and says what a wrong choice would cause and what to do instead. It never writes the full solution. When it is off, the chat is disabled. Ask for **Get feedback** to get a written review of your session.
- **Voice**, in interviews and with the AI teacher. The interviewer follows your editor and test results, asks about what you wrote, and stops when you interrupt. See [Voice interviews](docs/configuration.md#voice-interviews).
- **Follow-up round** (DSA, LLD and HLD interviews, optional). Tick **Grill me with follow-up questions** before you start and pick how hard, from 25% to 100%. Once your solution is done, the interviewer keeps going deeper on it, and your answers count toward the grade.
- **LLD and HLD practice.** The **Design** view in Problems lists 18 low-level and 20 high-level design questions, each opening as a practice session. A design counts as done when its AI review scores 4 out of 5 or better (this needs your own key).

![Practising with the AI teacher: the learner thinks out loud, the teacher points at the next step, and the tests pass](docs/images/teacher.gif)

*Both recordings show the real app with scripted replies, and the waits are shortened.*

### Code editor

- Java, Python, JavaScript, C++ and C, with Run, Format, Compile, Debug, your own test cases and hidden tests on Submit. LLD gets a multi-file project view.
- Your code runs in an isolated sandbox with time and memory limits.

![The Design view: low-level and high-level design questions, each opening as practice](docs/images/design.jpg)

### Learn and track

- About 2,600 problems with test cases, 23 pattern ladders, and a **Roadmap**: all patterns as one tree, each with a diagram you can run on your own input, how to recognise the pattern, practice problems and a quiz.
- A **Dashboard** feed of engineering blogs and interview experiences, fetched once for everyone. **Save** a post to keep your own private copy of its full text, readable offline in **Saved**, along with saved problems and Learn topics.
- **Ready solutions** for about 1,000 problems, from brute force to optimal, with the idea, the code and its cost. They need no model or key, and the code passed the problem's own tests. Adapted from the MIT-licensed [NeetCode articles](https://github.com/neetcode-gh/leetcode).
- Quizzes, a daily challenge, short revision pages, XP, streaks, badges and per-topic progress.
- One **search** for every problem, Learn topic and page: Cmd K, or Ctrl K.
- A study **Plan** run as weekly sprints. Each sprint is rated from how you did and reviewed by two AI reviewers (a product owner and an engineering lead). Export the plan to Excel, edit it, and import it back.

### Self-hosted and private

- Anyone can browse problems without an account; running and submitting code, sharing and AI features need one. Share your solutions with the community and see others'.
- Sign-up with email and password, one private data set per account, light and dark themes, and layouts for tablets and phones.
- An admin account, set in `.env`, that sees every user and their activity and can edit or delete community solutions.
- On a site for other people, each user brings their own model key, stored encrypted, so they cannot run up your bill.

## Quick start

### With Docker (recommended)

You need [Docker](https://docs.docker.com/get-docker/) with the Compose plugin.

```bash
git clone https://github.com/32bit-engineer/prepdeck.git
cd prepdeck
./start.sh --docker
```

Open <http://localhost:7860> and create an account. Without email set up, the 6-digit sign-up code is printed in the log (`docker compose logs interviewer`). Stop it with `./stop.sh`; your data in `./data` is kept.

On Windows without WSL, run the commands under [Run with Docker Compose](docs/deployment.md#run-with-docker-compose) by hand.

### Without Docker

You need Python 3.11 or newer, plus a toolchain for each language you want to write code in: a JDK 17+ for Java (`javac -version`), Node.js for JavaScript, a C/C++ compiler for C and C++. Python needs nothing extra.

```bash
git clone https://github.com/32bit-engineer/prepdeck.git
cd prepdeck
./start.sh            # creates .venv, installs the requirements, starts the app
```

Open <http://localhost:7860>. `./start.sh --dev` reloads when the code changes, `./stop.sh` stops it, and the log is `logs/app.log`. On Windows, use WSL, or run `pip install -r requirements.txt` and `python app.py` by hand.

> In this mode the code you run in the editor runs on your own machine inside the macOS system sandbox. Linux and WSL have no such sandbox, so running code is off there: use Docker (or set `ALLOW_CODE_RUN=1` to run it unprotected). Use Docker if other people can reach the app.

### Connect a model

`SELF_HOST` in `.env` says who pays for the AI:

| Setting | For | Model keys |
| --- | --- | --- |
| `SELF_HOST=true` | running it for yourself | the ones in `.env`, as below |
| `SELF_HOST=false`, or not set | a site other people use | each user saves their own on the **Models** page, stored encrypted; the keys in `.env` are never used |

For a shared site, create an encryption key with `python -m api.keys new` and set it as `KEY_ENCRYPTION_KEYS`. To rotate it, set `NEW,OLD`, restart, then remove the old one. If it ever leaks together with the database, run `python -m api.keys forget-all`. Without a key of their own, users can still solve problems, run and submit code; visitors who are not signed in can read problems but not run anything.

Settings live in `.env`, which is created from `.env.example` on first start. Pick **one** "Active LLM" block in it, then restart.

| Provider | What to do |
| --- | --- |
| **Ollama** (default, free, local) | Install [Ollama](https://ollama.com/download). `./start.sh` pulls the model named in `LLM_NAME` for you. Small models suit DSA drills; HLD and resume grilling are sharper on an API model. |
| **OpenAI, Anthropic, Gemini, OpenRouter, Groq, DeepSeek** | Put your key in `.env` and uncomment that provider's block. Set a spend limit in the provider's console first. |
| **Any OpenAI-compatible server** (LM Studio, vLLM, ...) | Set `LLM_TYPE=OPENAI_API`, `LLM_URL` and `LLM_NAME`. |

You can also choose a different model for each kind of interview, the timed assistant, the grader and the problem writer on the **Models** page. Details: [docs/configuration.md](docs/configuration.md#models).

The problem bank (about 100 MB) is downloaded once on first start, in the background. The app is usable straight away, and the **Problems** page fills in when it is ready.

## Documentation

| Guide | Covers |
| --- | --- |
| [Configuration](docs/configuration.md) | models, reasoning and token settings, accounts and email, SQLite or a database server, resume and voice, limits and timeouts, what is created on first run |
| [Deployment](docs/deployment.md) | Docker Compose, a public server with HTTPS, GitHub Actions deploys, running on Kubernetes or another platform, security |
| [Troubleshooting](docs/troubleshooting.md) | the usual problems and their fixes |
| [Design system](docs/design-system.md) | for developers: colours, shared parts, how to add a page, how to check a change |

## Architecture

```text
app.py            starts everything (a Gradio UI on top of a small Starlette app)
api/              models and interviewer, problem bank, code runners, accounts, database
ui/               one file per page, plus ui/assets/ (CSS and JavaScript)
sandbox/          the service that runs untrusted code, in its own container
resources/        prompts, topics, ladders, pattern guides, quiz questions, email templates
deploy/           Caddy (HTTPS) settings and the server-side deploy script
tests/            unit tests, and tests/e2e for sessions and security over HTTP
```

Data is stored in SQLite files under `data/`: one database per account, plus the problem bank. That keeps setup to a single container, and it means one running copy per data folder. Set `DATABASE_URL` to use PostgreSQL (also Supabase), MySQL or MariaDB instead; `DB_MIGRATE=1` moves the data you have. See [Database](docs/configuration.md#database).

## Security at a glance

- `.env` and `data/` hold your keys, accounts and history. Both are in `.gitignore`; never commit them.
- The app listens on `127.0.0.1` only by default. Passwords are stored as bcrypt hashes, sessions use short-lived tokens that renew themselves for a day, and every response carries the usual security headers.
- With Docker, code from the editor runs in a separate container that has no keys, no databases and no internet, a read-only filesystem, and limits on memory, processes and CPU.
- Read [Security](docs/deployment.md#security) before putting the app on a network other people can reach.

## Development

```bash
python dev.py                                                # run with hot reload
python -m pytest tests -q --ignore=tests/e2e --ignore=tests/test_simulation.py
python -m pytest tests/e2e -q                                # sessions and security over HTTP (about a minute)
```

A few tests need a running model and are skipped in CI (`test_models.py`).

## Contributing

Issues and pull requests are welcome. Before you open a pull request, run the tests above, keep changes focused, and keep secrets, personal data and generated files (`.env`, `data/`, `logs/`, `sessions/`) out of commits. Prompts are in `resources/prompts.py` and topics in `resources/data.py`, which is a good place to start.

## License

Prepdeck is released under the [MIT License](LICENSE).
