# Platform readiness: what Probeora has, what it misses, what to do next

Written 24 December 2026 from reading the code. Nothing here was load-tested. Claims link to the file they come from. What I could not confirm is listed in section 8, and "I found no" means a search, not proof. **[FIXED]** marks bugs found in this audit and repaired in the same round. The repairs are covered by [test_consistency.py](../tests/test_consistency.py).

Effort: **S** = up to a day, **M** = a few days, **L** = a week or more. These are rough guesses for one developer.

## 1. Verdict

Probeora is a good single-server app. Sign-in, key storage, the code sandbox and per-user separation are solid. It is not ready to charge money for, for three reasons: there is no backup, a person cannot delete their account or take their data out, and nobody is told when something breaks.

Do these first, in this order:

| # | Priority | Why | Effort |
|---|---|---|---|
| 1 | Backups, and one practised restore | One lost disk loses every account. No backup exists today. | S |
| 2 | Safe writes: atomic grading, no duplicate or stale saves | Lost or doubled work destroys trust fastest. | [FIXED], one gap left (2.3) |
| 3 | Account deletion and data export | Expected of any hosted service, and usually a legal duty. | M |
| 4 | Error alerts, a real health check, wider tests in CI | Today you learn about failures from users. | S to M |
| 5 | Numbered migrations, retention limits, saved background jobs | Needed before the data grows or the schema changes often. | M |

Leave billing, teams and Postgres until these are done.

## 2. Sessions and interviews

### 2.1 Interview states

An interview is a group of one or more attempts. Both have a status in [db.py](../api/db.py).

| State | How it gets there | What the user can do |
|---|---|---|
| Active | Start interview | Write code, chat, submit |
| Ended, not graded | End is pressed: `ended_at` is set | Nothing more is accepted while the grade is written |
| Finished | The feedback is stored | Read it in History |
| Reopened | Grading failed: `ended_at` is cleared | Carry on, or press End again |
| Expired | Idle for 120 minutes by default, or a timed interview is 2 minutes past its deadline | Continue it as practice |

### 2.2 Practice states

| State | How it gets there | Notes |
|---|---|---|
| Active | A problem is opened | Never expires. Reopening the problem continues the last attempt |
| Continued elsewhere | Newer code was saved from another page | The older page stops saving and offers the newer code |
| Deleted | Reset progress, or removed in History | The open page is told, and stops saving |

### 2.3 What happens when something goes wrong

| Event | Today | Gap |
|---|---|---|
| Page reload | Code and chat come from the server. The interview reopens, or a banner offers it | A reload during grading lost the grade. [FIXED]: grading goes on in the background, is not started twice, and is taken up again after a restart ([jobs.py](../api/jobs.py)) |
| Second tab, same browser | The first tab closes the problem and says so ([routing.js](../ui/assets/routing.js)) | A stale tab could overwrite a newer chat. [FIXED] |
| Second browser or device | Practice refuses the older page's code | In an interview the last code write wins. Give it the same check (S) |
| Server restart or crash | Saved code and chat survive. The browser puts back unsaved typing ([draft.js](../ui/assets/draft.js)) | A reply or download in progress is lost. A grade is written after the restart, within about a minute |
| Model fails on "Next problem" | The previous problem stays open, so nothing is lost | It used to be closed first. [FIXED] |
| Model fails at the start | An error is shown | An empty "active" interview stayed behind. [FIXED] |
| Idle interview | Marked expired the next time a page checks | There is no scheduler. Fine for users, but counts can be out of date |
| Access token ends (10 min) | Renewed quietly | None |
| Refresh token ends (1 day) | Sign in again, then continue from the banner | Never extended, so it can cut an interview. A live voice call ends too |

**Recommendation for sign-in:** extend the refresh token while the person is active, up to 30 days, and replace it on each use (M). As a stopgap, let the token last until a running interview ends.

### 2.4 Clearing a session

| Action | Clears | Keeps |
|---|---|---|
| Reset chat | The conversation, on screen and saved | Code, submissions, clock |
| End interview | Nothing | Everything, now read-only |
| Reset progress ([reset.py](../api/reset.py)) | The groups you tick, in one transaction | Account, keys, follows, community posts |
| Sign out | This device's refresh token and tab storage | All data. An access token already issued works for up to 10 minutes |
| Password reset | Refresh tokens on every device | Same 10-minute limit |
| Delete account | **Does not exist** | |
| Sign out everywhere, list of devices | **Does not exist** as its own button | |

## 3. Data: what to store

There is one shared database, one database per user and one per guest. All are SQLite files under `data/`. With `DATABASE_URL` the shared one and the users' are one PostgreSQL or MySQL database instead ([Database](configuration.md#database)).

### 3.1 Per user

| Data | Decision | Why | Suggested retention |
|---|---|---|---|
| `problems`, `attempts`, `interviews` | Keep | This is the product: history, scores, progress | Life of the account |
| Feedback and scores | Keep | Small, and the most valuable thing here | Life of the account |
| `messages` | Keep, trim | Useful for review, but grows with every interview. The whole chat is rewritten each turn | Full text 12 months, then feedback only |
| `attempt_events` | Keep | What was said, run, proposed and accepted in a Build with AI interview, line by line, for the grade. At most 2,000 lines an attempt | Life of the account |
| `submissions`, judged | Keep | Drives solved counts, streaks and rank | Life of the account |
| `submissions`, no verdict | Keep, trim | A full copy of the code each time it changes between messages. No limit | Last 5 per attempt, once graded |
| `attempts.drafts` and `code` | Keep | Needed to reopen a problem | Latest only, as now |
| `solutions` | Keep | Costs a model call to make again | Life of the account |
| `saved` (with page copy) | Keep, trim | The page copy is the largest single item: up to 4 MB of HTML plus 3 MB of images before packing ([archive.py](../api/archive.py)). I found no limit per user | Limit total size, e.g. 100 MB each |
| `learn_pages` | Keep, trim | A copy of public text that can be fetched again | Drop if unread for 90 days |
| `plans`, `plan_tasks`, `sprint_reviews` | Keep | User's own work | Life of the account |
| `lists`, `list_items`, `activity` | Keep | Small | Life of the account |
| `settings` | Keep | Small. `quiz_round` holds a whole round as JSON | Drop a round when it ends |
| Guest databases ([stores.py](../api/stores.py)) | Keep short | At most 300, 8 MB each, 24 hours | Good. They are only cleaned when a new guest arrives |

### 3.2 Shared

| Data | Decision | Why | Suggested retention |
|---|---|---|---|
| `users`, `old_usernames`, `follows` | Keep | Accounts | Until deletion |
| `llm_keys` | Keep, encrypted | Needed to make calls | Until the user removes it |
| `refresh_tokens`, `otps` | Keep short | Security. Expired tokens are cleared at sign-in, but unused codes are not | Clear expired rows daily |
| `community_solutions`, `community_images` | Keep | User content. Unused uploads are dropped after a day, at most 100 pictures each | Decide what deletion does (section 5) |
| `profile_views` | Keep, trim | One row per visitor per day, forever | 90 days, then a daily count |
| `feed_items`, `feed_seen`, `feed_pages` | Keep, trim | Cache, already limited to 2,000 items a kind ([feed.py](../api/feed.py)) | As now |
| `bank_solutions`, `problem_bank.db` | Keep, no backup for the bank | The bank can be rebuilt | As now |
| `grading_jobs` | Keep short | Grades still to be written: whose, which interview, and the last error. The row goes once the grade is there | As now |
| `llm_usage` | **Do not store** | Nothing uses it since the daily limit was removed | Drop the table |
| `refresh_tokens.used` | **Do not store** | Unused column | Drop, or use it when tokens are replaced on use |

### 3.3 Files and browser

| Data | Decision | Why |
|---|---|---|
| `sessions/*.md` | Self-host only, as now | A second copy of History. Two in one minute used to overwrite each other. [FIXED] |
| `data/interviews.before-*.db` | **Delete once checked** | Old copies of personal data that nothing reads |
| `data/workspaces` | **Delete once checked** | Left over from the removed Workspaces page; nothing reads or writes it now |
| Voice recordings | **Do not store** | I found no code that saves audio. Keep it so |
| Resume | Keep only what the interview needs | It is personal data and is part of the interview's prompt. Say so on the upload form |
| Browser: theme, layout, voice choices | Keep | Harmless preferences |
| Browser: draft of open code | Keep, per tab | Protects typing during a dropped connection |
| Browser: API keys or tokens | **Never** | Sign-in cookies are HttpOnly. I found no key in browser storage |

### 3.4 Never store

Provider keys in plain text, card numbers, raw audio, prompts in logs, full IP addresses for longer than abuse checks need.

### 3.5 Backups

A search of the code, docs and deploy scripts found **no backup of any kind**. The deploy script can roll back the program but not the database ([remote.sh](../deploy/remote.sh)).

1. Copy each database nightly with SQLite's own backup command. Copying the live files can give a broken copy, because recent writes sit in a separate file. With `DATABASE_URL`, use `pg_dump`, `mysqldump` or the provider's backups.
2. Send the copies, encrypted, to storage outside the server. Keep 7 daily and 4 weekly.
3. Store `KEY_ENCRYPTION_KEYS` somewhere else. Without it saved API keys are unreadable. Next to the backup, it protects nothing.
4. Copy the databases before every deploy.
5. Restore into an empty folder once a month and open the app on it.

## 4. Reliability

| Area | Has | Missing or wrong | Effort |
|---|---|---|---|
| Transactions | Steps that belong together are stored together or not at all ([db.py](../api/db.py), `transaction`) | Exit, rename and password reset were several separate writes. [FIXED] | |
| Grading | Closed attempts refuse late saves | A group could be half graded. [FIXED] | |
| Repeats | A repeated click or a second tab counts once | Quiz answers, problem rows, revision tasks and one-time codes could be doubled. [FIXED] | |
| Sign-up race | Email is unique in the database | The second of two sign-ups at once got a server error. [FIXED] | |
| Plan race | Changes are written together | "Adjust" could write into a plan that had replaced the one it read. [FIXED] | |
| Model switches | | Two tabs changing "turned off" models could lose one change. [FIXED] | |
| Links between tables | Declared | I found nothing that turns enforcement on, so orphan rows are possible | M |
| Migrations | New tables and columns are added on first open | No version number, no way back, and a file only changes when its owner returns | M |
| Background jobs | Threads in the app. Grades are also a row in the shared database, so they survive a restart and are tried three times | Other jobs are lost in a restart. A saved post is fetched again when opened | S |
| Model calls | Limits on time, retries and parallel calls (6 by default) | One slow provider can use all 6 slots for everyone. Add a limit per user | S |
| Code runs | Isolated container, no network, read-only, limits on memory and processes ([docker-compose.yml](../docker-compose.yml)) | One run at a time for the whole site by default. Raise it on a bigger server | S |
| Abuse limits | Sign-in, sign-up, codes, 40 code runs a minute, guest allowlist | Held in memory, so a restart clears them. I found no general limit on chat, uploads or saved pages | M |
| Error messages | Users get a plain message, details go to the log ([errors.py](../utils/errors.py)) | Nobody is alerted | S |
| Monitoring | Container logs, 10 MB × 3 | No error tracker, metrics or disk alert found | S to M |
| Health check | Loads `/login` | Does not check the database, disk space or sandbox | S |
| CI | Unit tests run before each deploy ([deploy.yml](../.github/workflows/deploy.yml)) | Browser tests are skipped, and so are two resource tests that can be switched back on. Pull requests are not tested | S |

### What lives only in memory

These break if you run a second copy of the app. The [deployment guide](deployment.md) already says to run only one.

- Every open page's state, and the event queue (Gradio)
- Sign-in attempt counts ([auth.py](../api/auth.py))
- One-time tickets for live voice ([relay.py](../api/relay.py))
- Code-run limits ([runner.py](../api/runner.py)) and model-call slots ([llm.py](../api/llm.py))
- Saved-post downloads and the feed refresh lock

A restart only costs a short interruption. A second copy would give wrong limits and failed voice calls.

## 5. Security and privacy

| Area | Has | Missing |
|---|---|---|
| Passwords | bcrypt, 8+ characters, same answer whether or not an email exists | No way found to change the password while signed in, other than the reset email. No second factor |
| Email | Confirmed by code | No way found to change it |
| Cookies | HttpOnly, SameSite, Secure over HTTPS | |
| API keys | Encrypted, tied to their owner, last 4 shown, can be rotated ([keys.py](../api/keys.py)) | |
| Signing secret | Can be set in `.env` | If it isn't, it sits in the shared database in plain text. Always set `JWT_SECRET` when hosting |
| Custom servers | HTTPS and public addresses only ([netguard.py](../api/netguard.py)) | |
| Admin | Accounts named in `.env`, checked on every action. No chats, code or keys shown ([admin.py](../ui/admin.py)) | All or nothing: no moderator role |
| Audit | Admin edits and deletes of posts go to the log | No lasting record of sign-ins, key changes, resets or admin views. Logs rotate away |
| Content reports | Admin can edit or delete a post | I found no "report" button |
| Legal | | A text search found no privacy policy or terms page |

### Account deletion, as it should work

1. Ask for the password, then lock the account and sign out every device.
2. Wait 7 days, so a mistake or a stolen session can be undone.
3. Delete the user's database file, keys, tokens, follows, profile views and picture.
4. Community posts: delete them, or keep them under "deleted user". Let the person choose.
5. Backups drop the data when they expire. Say so in the privacy text.

### Data export

One zip: History as JSON and Markdown, submissions as code files, plans, lists and saved links. Because each user has their own database, most of this is one read of one file (S to M). The plan can already be exported to Excel.

## 6. Before SaaS

### Database: SQLite, or a server when you need one

Both work now: PostgreSQL (also Supabase), MySQL and MariaDB are a setting, and so is moving the data ([Database](configuration.md#database)). SQLite is the default.

| | One SQLite file per user (default) | Postgres or MySQL |
|---|---|---|
| Separation between users | Very strong: a missed filter cannot leak another person's rows | Strong: the app adds the account to every query itself and refuses one it cannot read ([servers.py](../api/servers.py), `limit`) |
| Export and deletion | One file | Many tables |
| Running it | Nothing to run | A service to run, tune and pay for |
| More than one server | No | Yes |
| Reports across users | Opens every file. The admin page already stops at 500 accounts | Possible in one query. The admin page still asks once per account |
| Schema changes | Once per file | Once |
| Billing, teams, shared data | Awkward | Natural |

**Recommendation:** keep SQLite and one server through phases 1 and 2.

Move when any of these is true:
- you start work on billing or teams
- one server is no longer enough, or you need deploys with no interruption
- the admin page or reports become slow

A database server alone does not allow a second copy of the app. The in-memory items in section 4 must move too, and Gradio needs each visitor kept on the same copy.

### What SaaS needs

| Feature | Today | Build | When |
|---|---|---|---|
| Roles | Admin or not | A `role` column (user, moderator, admin) and one permission check | Before a second person helps you |
| Entitlements | None | One function, `can(user, feature)`, read from a plan table | Before billing |
| Billing | None | A hosted checkout. Never touch cards. Handle each payment message once, by its id | Phase 3 |
| Quotas | Removed, because people bring their own keys | Only for what costs you: code runs, storage, saved pages | With entitlements |
| Hosted AI (your key) | None | Needs usage metering and a spending cap per user first | Only if you sell it |
| Teams | None | Organisation, members, invitations, shared data | Last. It changes who owns data |
| Feature switches | `.env` only | A small table | Phase 2 |
| Product numbers | Admin totals | Sign-up, first interview, finished interview, return visit | Phase 2 |

With users bringing their own keys, your costs are the server, storage and email. Pricing can follow features rather than AI usage.

**Can wait:** teams, single sign-on, a public API, several regions, Kubernetes, splitting into services.

## 7. Roadmap

### Phase 1: safe to host

| Task | Effort |
|---|---|
| Nightly off-server backup, copy before deploy, one tested restore | S |
| Give interviews the same "newer code elsewhere" check that practice has | S |
| Error tracker, disk alert, deeper health check | S |
| Run the browser tests and the two skipped resource tests in CI, and test pull requests | M |
| Set `JWT_SECRET`, delete old database copies | S |

**Done when:** a restore has worked, and a deliberate error reaches you within minutes.

### Phase 2: safe to grow

| Task | Effort |
|---|---|
| Account deletion and data export | M |
| Change password and email, sign out everywhere, longer sign-in | M |
| Numbered migrations that update every user file at deploy | M |
| A saved job, as grading has, for saved posts and daily clean-up | S |
| Retention rules from section 3, storage limit per user | M |
| Lasting audit record | S |
| Limits on chat, uploads and saved pages | S |

**Done when:** killing the app in the middle of anything loses no saved work, and a deleted user leaves no rows behind.

### Phase 3: ready to sell

| Task | Effort |
|---|---|
| Roles and permission check | M |
| Move to a database server: `DATABASE_URL` and `DB_MIGRATE=1` | S |
| Plans, entitlements, hosted checkout | L |
| Privacy policy, terms, refund text (get legal advice) | M |
| Load test, then decide on server size | M |

### Phase 4: only when customers ask

Teams (L), a second server (L), hosted AI with metering (L).

## 8. Not checked

- No load test, so there is no figure for how many users one server holds.
- The live server, its `.env` and its disk were not looked at.
- A page that goes away during grading is tested by closing the stream, as Gradio does, not with a real browser.
