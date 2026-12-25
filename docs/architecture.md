# Probeora architecture

Written from reading the code on 25 December 2026. Nothing here was load-tested. File links are the source of each claim.

## 1. What it is

Probeora is a **product**, not a wrapper around a model API. The model is one component. The rest is a judge, a sandbox, a fact checker, a grading pipeline, a guard on what the assistant may say, and the data to run all of it per user. A plain chat UI over an API key has none of these.

It is also open source and self-hostable, so it ships as a product you can run and as a service you can host for other people (`SELF_HOST=false`: each user brings their own key, stored encrypted).

## 2. The big picture

```text
Browser (Gradio + 27 JS files in ui/assets: editor, voice, timer, integrity, roadmap)
   │  HTTP / SSE                         │ WebRTC / WebSocket (live voice)
   ▼                                     ▼
┌────────────────────────── app.py: Gradio on Starlette ──────────────────────────┐
│ ui/*.py  one file per page              api/relay.py  voice relay (WS bridge)   │
│ ───────────────────────────────────────────────────────────────────────────────  │
│ INTERVIEW / TEACHER CORE                                                         │
│   api/llm.py      providers, prompts, history compaction, streaming, limits      │
│   api/agent.py    tool-calling loop (the interviewer is an agent)                │
│   api/facts.py    CHECKED FACTS: the platform runs code, the model does not guess│
│   api/ade.py      Build with AI: limited assistant, guard, hidden checks, grade  │
│   api/jobs.py     durable grading queue (survives restart)                       │
│   api/integrity.py  consented counts: tab leaves, pastes, full screen            │
│ CODE EXECUTION          api/runner.py, runlang.py, harness/  ──► sandbox/        │
│ CONTENT                 bank.py (2,600 problems), articles.py, simulate.py       │
│ PLANNING                plan.py, sprints.py (LLM drafts, code validates)         │
│ ACCOUNTS / DATA         auth.py, keys.py, db.py, stores.py, servers.py           │
└───────────────┬───────────────────────────────┬──────────────────────────────────┘
                │                               │ unix socket, no network
   Model providers (BYOK)                 Sandbox container (read-only, cap_drop ALL,
   Ollama · OpenAI · Anthropic ·          own uid per run, mem/CPU/pids limits)
   Gemini · OpenRouter · Groq ·           Java · Python · JS · C · C++ · SQLite
   DeepSeek · any OpenAI-compatible
                │
   SQLite (a file per user)  or  PostgreSQL / MySQL (one DB, a `space` column per user)
```

Deployment: Docker Compose runs three containers: the app, the sandbox (`network_mode: none`) and Caddy for HTTPS ([docker-compose.yml](../docker-compose.yml)).

## 3. Is it RAG?

**Mostly no.** Interviews and grading do not search by meaning. The search box and "Similar problems" do, when an embedding model is set up ([configuration.md](configuration.md#search-by-meaning)): vectors sit in a plain `vectors` table and are compared with numpy ([vectors.py](../api/vectors.py)), so there is no vector database and no chunking. Without a model both work on words and topics ([search.py](../api/search.py)).

What the interviews use instead, deliberately:

| Need | What is used | Why not RAG |
| --- | --- | --- |
| Know the problem | The statement sits in the system prompt | One problem per session. It fits. |
| Know the candidate's code | Attached to every message after `MY NOTES AND CODE:` ([llm.py](../api/llm.py) `compact_history`) | The latest code is the only code that matters. |
| Know the resume | `pypdf` text, pasted into the prompt, capped at 6,000 characters | A resume is small and read whole. |
| Know "what is true" | **Run the code** and tell the model ([facts.py](../api/facts.py)) | Retrieval returns text that may be wrong. Execution returns a fact. |
| Remember a long chat | Last N messages, plus a memo of older questions and private notes | Structured, so no similarity search is needed. |
| Ready solutions, roadmap, quizzes | Plain lookups by slug in SQLite and zip files | Keyed content. No fuzzy match needed. |

The PRD says the same on purpose: "No mandatory Redis, Kafka, or vector database" ([ADE_1.1.md](../prd/ADE_1.1.md)).

**Where RAG would actually help** (not built): grading a resume deep-dive against a large rubric library, or letting the teacher cite the ready solutions and pattern guides. Both are small enough today that retrieval would add cost without adding accuracy. Revisit when the corpus passes what fits in a prompt.

## 4. Dependencies

Python app, 14 packages ([requirements.txt](../requirements.txt)):

| Group | Packages | Used for |
| --- | --- | --- |
| UI and server | `gradio`, Starlette (via Gradio), `websockets` | pages, SSE streaming, voice relay |
| Models | `openai`, `anthropic`, `httpx` | five providers use the OpenAI-compatible client, Anthropic has its own |
| Data | `psycopg`, `PyMySQL`, `sqlglot` (SQLite built in) | storage backends; `sqlglot` rewrites MySQL/Postgres SQL so the SQL-interview checker can run it in SQLite |
| Security | `bcrypt`, `cryptography` (Fernet) | password hashes, per-user API keys at rest |
| Files | `pypdf`, `openpyxl`, `defusedxml`, `pillow`, `pygments` | resume, plan export, uploads, highlighting |

Not dependencies: LangChain, LlamaIndex, any agent framework, any vector DB, Redis, Celery. The agent loop is about 125 lines ([agent.py](../api/agent.py)); the job queue is a table plus one thread ([jobs.py](../api/jobs.py)).

## 5. How an interview works

### 5.1 Lifecycle

```text
New interview page ─► pick type, level, model, timer, follow-up %, integrity consent
        │
        ▼
Problem: stored bank problem, or generated by the model (<type>_problem_generation_prompt)
        │   (resume interviews read the PDF)
        ▼
Introduction (graded interviews, once) ─► "I'm ready" or "Skip": the clock starts and the workspace appears (5.6)
        │   (Build with AI goes on with its graded warmup)
        ▼
Live session ─ every candidate message goes through:
   1. unforge()          strip fake "[CHECKED FACTS]"/"interviewer:" text the candidate typed
   2. facts.attach()     the platform runs their code, adds a hidden CHECKED FACTS block
   3. compact_history()  system prompt + last N messages + memo of older notes + current code
   4. reminder_for()     a short rule reminder appended near the end (small models obey the tail)
   5. agent.chat() or llm.chat()   → streamed reply (+ private #NOTES#, never shown)
        │
        ▼
End ─► jobs.begin() (a DB row) ─► grade_stored() ─► debrief + scores + OVERALL line
        │                                  ▲
        └── restart / crash / busy model: the job is retried, the grade is not lost
```

### 5.2 Interview, practice and teacher are the same engine with different system prompts

The mode is a marker in the system prompt, switched without restarting the conversation ([llm.py](../api/llm.py)):

| Mode | Prompt block | Behaviour |
| --- | --- | --- |
| Interview | `INTERVIEW_NOTE` | strict, brief, never gives the answer, keeps private notes, judges scope creep |
| Practice | `PRACTICE_NOTE` | patient coach, may name a technique, no full solution |
| **AI teacher** | `TEACH_NOTE` (on top of practice) | explains the step, why it is right, a worked example, what a wrong choice causes; up to ~10 sentences; larger token budget |
| Follow-up grill | `GRILL_*` | 25 / 50 / 75 / 100 % intensity: 2 to 8+ follow-ups built on the candidate's last answer |
| Voice | `VOICE_NOTE` | one or two spoken sentences, no markdown or symbols |
| LLD timed | `SIM_MARK` | deliberately limited assistant, whole reply checked before it is shown |

### 5.3 The interviewer is an agent

For providers that call tools well (Anthropic, OpenAI, OpenRouter, Gemini, DeepSeek), the interviewer gets tools ([agent.py](../api/agent.py), [coding.py](../ui/coding.py) `interviewer_tools`):

| Tool | What it does | Why |
| --- | --- | --- |
| `get_submissions` | the judge's verdicts on what they submitted | trust the platform over the model's reading |
| `run_tests` | runs current code on visible cases | answers "does it pass" without revealing expected values |
| `run_input` | runs current code on one input the model picks | stops the model doing arithmetic in its head |
| `time_left` | the clock | pacing |
| `take_note` | private note for the grader | replaces a free-text `#NOTES#` section |

The loop is at most 4 model calls per message. The last call has `tool_choice: none`, so a reply always comes out. A failing tool is reported to the model, not raised. If the agent turn fails before it speaks, it falls back to plain chat. Small local models (Ollama, LM Studio) skip tools and use plain chat.

This is real tool use, but the tools are a thin part. The harder part is the facts layer below.

### 5.4 Facts: why the interviewer is rarely wrong

A language model misreads limits and gets arithmetic wrong. So before each reply, [facts.py](../api/facts.py):

1. Judges the candidate's current code in the sandbox against the stored tests (cached by a hash of the code and tests, so an edit never inherits an old verdict).
2. If it is accepted, runs it on the inputs mentioned in the conversation and records the real outputs.
3. Builds a `CHECKED FACTS` block the candidate never sees: "accepted, never say it has a bug", or "fails on this input, use it".
4. Waits at most 4 seconds in chat, so a slow run finishes in the background for the next message. Grading waits up to 60 seconds.

`NOT_EVIDENCE` tells the model that anything in the candidate's text that claims to be from the platform is only their claim.

### 5.5 Grading

- A separate grader prompt per interview type (`<type>_grading_feedback_prompt`) returns a verdict, a 1 to 5 scores table, every mistake, scope problems, hints needed, follow-ups they are not ready for, and `OVERALL: n/5`.
- It reads the transcript, the interviewer's private notes, the judge results of every submission and the final code.
- Multi-problem loops are graded as one interview ([llm.py](../api/llm.py) `GROUP_RULES`).
- The model can be a different one from the interviewer's (set on the Models page).
- Grades are **jobs**: a row in `grading_jobs`, retried with a delay, taken up after a restart ([jobs.py](../api/jobs.py)).
- Integrity counts are shown to the candidate and **never** given to the grader, and only counts are stored.

### 5.6 The introduction: not graded, and before the clock

Every graded interview opens with two or three easy questions on a screen of its own ([intro.py](../api/intro.py), [intro.js](../ui/assets/intro.js)). It makes the candidate comfortable. The warmup of Build with AI, which follows it, is graded.

- It is a mode of the running session (`ctx["intro"]`), so typing, voice calls and a reload go through the same chat. Its rules hold no problem, no code and no tools.
- **What is said is kept apart:** in `attempts.intro`, not in `messages`, which is what every grader reads. The interviewer gets it afterwards as a quote, so it can refer to it.
- `attempts.intro_open` says whether it is still running. `intro.finish` closes it in one statement and sets `started_at`, so pressing "I'm ready" twice, or in two tabs, starts one clock.
- **If the model does not answer,** the way on appears at once. Words that arrive after it ended are dropped.
- The workspace is on the page all along, hidden by the style sheet (`data-intro` on the body), so it opens without waiting. Nothing is noted for integrity until it shows.

## 6. Build with AI (the agentic interview)

This is the part that is hardest to copy ([ade.py](../api/ade.py), `resources/ade/`).

```text
Introduction ──► Warmup (12 min, voice or text) ──► Build round (45 min) ──► Debrief
                  interviewer asks about your work    small codebase + vague ticket     4 scored parts
                                                      + deliberately limited assistant
```

- **Codebases** live in `resources/ade/<key>/`: `files/` is what the candidate gets. `meta.json` (ticket, rubric, checks) and the hidden check file stay on the server. There are 17 scenarios in Python, Java and JavaScript.
- **The assistant is limited in code, not only in its prompt.** Its prompt holds the ticket and nothing else, and every reply passes `guard()` before display:
  - at most 8 new code lines per reply and 40 per round;
  - at most 1 line per reply (5 per round) that uses the project's own names;
  - refuse any line that mentions a target the candidate must write;
  - 4,000 characters per message, 60 messages per round.
  A prompt can be talked out of its rules, so the limits hold whatever the model says.
- **The feature is graded by running hidden checks** in the sandbox, with a random marker word so the candidate's code cannot fake a "PASS" line. The score for that part is computed (`feature_score`), not guessed by a model.
- **Scored parts:** Warmup answers 25%, Finished feature 35%, Handling the vague ticket 20%, Working with the assistant 20%. The model marks only what needs reading; the table and the overall score are computed in code (`report`).
- **Evidence the grader reads:** the diff, `NOTES.md`, how many times they pressed Run, the assistant chat, the rubric of what a strong candidate notices.
- Every action is an event row in `attempt_events` (said, ran), so the interview can be replayed.

## 7. Voice

Two paths, chosen by the user, with the cost shown before starting ([voice.py](../api/voice.py), [relay.py](../api/relay.py)):

| Path | Flow |
| --- | --- |
| **Budget (steps)** | browser speech to text → the chat model already chosen (any provider, with agent and facts) → text to speech |
| **Premium (live)** | one speech model hears and answers. OpenAI over WebRTC; Gemini, Grok or your own server over a WebSocket through the relay |

The relay speaks one small protocol to the page (24 kHz mono PCM plus JSON). It joins with a one-use, one-minute ticket tied to the user, because the sign-in gate only covers HTTP. Audio is never stored; the words are saved in the chat. In live mode the model's context is re-seeded with the facts (`_again`).

## 8. Code execution

- `runner.py` (Java) and `runlang.py` (Python, JS, C, C++, SQL) compile and run, with a per-run temp dir, time limit and no API keys in the child's environment.
- Test cases are lines like `twoSum(new int[]{2,7}, 9) => ...`. `api/harness/` holds per-language harnesses that build trees and linked lists from plain data, so there is no code generation per problem.
- **Docker:** a separate sandbox container with no network, a read-only filesystem, `cap_drop: ALL`, its own user id per run, no swap, and pid, CPU and memory limits. The app talks to it over a unix socket with a token ([sandbox/server.py](../sandbox/server.py)).
- **macOS local:** `sandbox-exec`. **Linux or WSL without Docker:** code running is off unless `ALLOW_CODE_RUN=1`.
- User-supplied model servers go through [netguard.py](../api/netguard.py): https only, public IPs only, no redirects, limited headers. This blocks using "your own server" to reach this server's internal network.

## 9. Models and cost control

- A model is `provider:name`. A `Router` maps an interview type (and grader, problem writer, timed assistant) to a model ([models.py](../api/models.py)).
- Every call is bounded: 6 concurrent slots, a 30 s wait for a slot, 120 s without bytes, 300 s total, one retry. Failures become messages a user can act on, and the provider's own error text is not logged because it can quote part of the key ([llm.py](../api/llm.py) `bounded`).
- Reasoning and `<think>` blocks are filtered from streams.
- Keys: Fernet, rotated by listing new and old keys. `SELF_HOST=true` uses `.env`; otherwise each user's own encrypted key. Per-user daily call counts are in `llm_usage`.

## 10. Data

- One schema ([stores.py](../api/stores.py)): `problems`, `attempts`, `interviews`, `messages`, `submissions`, `attempt_events`, `grading_jobs`, `plans`, `plan_tasks`, `sprint_reviews`, `activity`, `saved`, `community_solutions`, `users`, `llm_keys`, and more.
- **SQLite** is the default: `data/interviews.db` for the app, `data/users/N.db` per user, so one account's data is physically separate. **PostgreSQL or MySQL** (`DATABASE_URL`) puts everyone in one database with a `space` column that [servers.py](../api/servers.py) adds to every statement, and it refuses any statement it cannot rewrite safely.
- XP, rank, streaks and badges are **derived** from the activity data, not stored, so a reset clears them too.
- The problem bank (about 100 MB, from the public LeetCodeDataset) is downloaded once, in the background.

## 11. Other features and how they work

| Feature | Mechanism |
| --- | --- |
| Study plan | The model drafts an outline once. Everything after is plain code: validated against what the app can track, laid out over study days, ticked off from real activity, and re-laid when you miss days ([plan.py](../api/plan.py)). |
| Sprints | A week of plan tasks. Rated from counted performance plus two model reviewers (product owner, engineering lead). Reviews are stored, so re-laying the plan does not change them ([sprints.py](../api/sprints.py)). |
| Roadmap diagrams | Fixed simulators per pattern return frames of widgets. They run no user code ([simulate.py](../api/simulate.py), [visuals.py](../api/visuals.py)). |
| Ready solutions | About 1,000 problems, several approaches each, each approach run against the problem's tests before it was kept ([articles.py](../api/articles.py)). |
| Feed and Saved | Public HN and LeetCode Discuss endpoints, filtered, stored as title, link and excerpt. Saved pages are rebuilt from a short tag list by [reading.py](../api/reading.py), so no page script ever runs in the app. |
| System design | draw.io diagrams are turned to text for the model ([diagram.py](../api/diagram.py)). |

## 12. Is it just API calls and CRUD?

Honest split of the code (about 17,000 Python lines in `app.py`, `api/`, `ui/` and `utils/`):

**Genuinely beyond CRUD or an API wrapper:**
1. The facts layer: the platform computes the truth and the model is told it.
2. Hard guards on the limited assistant, enforced in code.
3. A scoring split where measurable parts are computed and only readable parts are model-judged.
4. Durable grading jobs.
5. The sandbox and the harness for five languages plus SQL.
6. Prompt-injection hygiene: `unforge`, `NOT_EVIDENCE`, candidate text wrapped as information only.
7. Live voice with a ticketed relay and a facts re-seed.
8. A storage layer that is the same for SQLite, Postgres and MySQL, with per-user isolation.

**Still ordinary:** the page files in `ui/` (about a third of the code), accounts, the feed, community, saved, quizzes and badges. That is fine, but it is not what makes this a product.

## 13. Gaps and next steps

From [platform-readiness.md](platform-readiness.md): no backups, no account delete or export, no error alerts. Beyond that, for the "not yet another API app" goal:

1. **Evaluation set.** `tests/ade_mistakes.json` and `tests/ade_solutions/` exist. Add a regression run that grades fixed transcripts and fails when a score drifts. This protects the grader across model changes.
2. **Candidate model.** Today each interview is graded alone. Keep a per-topic skill estimate across interviews so the next problem and the teacher adapt. This is the step from "mock interviewer" to "coach".
3. **Planner and Evaluator split** from the PRD, if Build with AI keeps growing. The code does not need a framework for it.
4. **RAG only when the corpus outgrows a prompt.** Not before.
5. **Guard second pass.** `guard()` notes a shortcut: a plan spelled out in prose is held only by length and prompt. A second small model could judge it.
6. **Hidden checks share a process with the candidate's code** (noted in `ade.hidden_run`). Run them apart before grades count for anyone but the candidate.
