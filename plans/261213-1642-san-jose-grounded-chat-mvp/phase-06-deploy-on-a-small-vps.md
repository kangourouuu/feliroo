# Step 6: Deploy on a small VPS

## Context

- [Plan](./plan.md), [Step 4](./phase-04-web-app-with-visible-proof.md), [Step 5](./phase-05-model-comparison-and-final-check.md)

## Overview

- Priority: P2. Status: Pending. Effort: To be set, after the core.
- Run the app on one small server, for you and the 15-20 people, behind sign-in with e-mail and password, so it works on a phone and without your computer.

## Key insights

- The large model runs at the provider, so the server needs no graphics card. What else runs there depends on the search that Step 3 chose, because with an embedding model every question must be embedded with the model that embedded the passages.
- The budget is about $6 a month with a 1 GB server and about $6.50 with a 2 GB server: about $2 or $2.50 for the server and about $4 for the model. The domain name is extra.
- **About $2 buys 1 GB of memory.** Comparison pages of October and November 2026 list 1 GB from $1.83 a month when a year is paid at once, and 2 GB from $2.41 a month without a term. The offers themselves were not checked.

  | Search | Expected server | Left for the model |
  | --- | --- | --- |
  | `bge-m3` with 4 or 8 bits | 2 GB | about $4 |

  The memory is an estimate and is measured before a server is rented.
- The MacBook has an ARM processor and a cheap server usually an x86 one, so they cannot run the same image file.
- The database holds the official passages, which can be built again from `data/snapshots/`, and the sign-in data of the 15-20 users: accounts with their profiles, sessions and the count of messages per person in the current month. Accounts and sessions cannot be rebuilt, so the nightly `pg_dump` in Step 6, item 5a is required.
- An open address with a paid model behind it lets strangers spend your money. The app asks for a sign-in with e-mail and password before its first deploy. Who may create an account is open, see Needed from you in the plan.

## Requirements

- `APP_ENV` is `local`, `dev` or `production`. It has no default, and the app does not start without it.
- In production the app starts only with the model and effort that Step 5 wrote into `backend/settings.py`, and only when no setting is missing. Another model needs a PR.
- **Nothing unmeasured is released.** A check on the release PR computes the fingerprint of Step 3 from the files of the release. It fails unless `data/evaluation-runs/` holds a complete run with the same fingerprint and the same questions, with the production model, that met every target. The run is started by hand. With Haiku it costs about $0.30 and the judge, so the evaluation limit of $0.50 allows about one release a month.
- **The order of a release:** merge the refreshed snapshots via pull request from `chore/snapshots-` followed by the `Asia/Ho_Chi_Minh` run date as year-month-day digits (for example `chore/snapshots-2026-12-30`) into `develop`, run the evaluation, merge the saved run, open the release PR. Between the run and the release, nothing that changes the fingerprint or the questions is merged. Snapshots reach `develop` at no other time, which is a condition for Step 1b.
- The app accepts questions only when the database matches the snapshots of its image and was built by the same embedding model. Until then it says that it is starting, never that no source was found.
- Only the web proxy is reachable from outside, over HTTPS. The app, PostgreSQL and Ollama are not.
- Every page and every request needs a session of a person signed in with e-mail and password. The sign-in page, the sign-up page, the password-reset page and the calls they make need no session; every other page and call does. The session cookie is HttpOnly, Secure and SameSite, and its value is stored in PostgreSQL, so a restart of the app does not change it. A request with no valid session gets no answer.
- The app stops asking the model after 120 model calls a day, retries included, and says so. That is two calls for each of 60 messages a day across all people. The per-person cap is 90 messages a month, which is about 3 a day for each of 20 people. With Haiku it is about $3.24 a month (120 calls x 30 days x $0.0009) for calls of 5,000 tokens in and 800 out, and about $8 when every call has full earlier turns and long thinking. The spend limit below stops it before that, and the app then says so until the next month. The count is written to the database before each call, in a table that a rebuild of the passages keeps. The input limits of Step 5b bound the cost of one call. The cap of 90 messages a month per person is enforced as well.
- The app limits each person to 5 messages a minute and the whole app to 20 model calls a minute, both proposed, so a burst cannot use up the provider's rate limit or the budget in one hour.
- Logs hold the time, release, language, outcome, tokens, cost and duration of a request, whether there was a retry, and the name of a check that failed. They never hold a question, an answer or a profile. This includes errors: only the type of an error and its place in the code are written, because error texts can contain the input.
- A release can be taken back in one step.

## Architecture

```
phone or computer -> HTTPS -> Caddy -> FastAPI and the built page, after sign-in with e-mail and password
                                                    |-> PostgreSQL 18 with pgvector, in a container on this server
                                                    |-> bge-m3, only if Step 3 chose it
                                                    |-> Anthropic API
```

- One compose file runs three or four containers with Podman, as a user without root rights. A second small file holds what differs in `dev`: there is no public address, and both models come from the Ollama that runs directly on the MacBook, because a container on macOS cannot use its graphics processor.
- **Release:** you approve the release PR from `develop` to `main`. GitHub Actions builds the image on `main` for both processors, names it by its commit and puts it in the private registry of the repository. Before that, it starts the x86 image itself with fixed answers and `APP_ENV=dev`, and asks it one question, so the server never gets an image that was not started. You start the ARM image of the same commit in `dev`, and then the x86 image on the server, with commands from the README. Until the owner confirms the deploy job proposed in the next point, this manual start is the path. The app's environment file on the server must hold the Anthropic key before the first start, and how the key gets there without the deploy job is open.
- **Deploy job, proposed.** The workflow file that holds it is open, for the owner to confirm. GitHub holds the production Anthropic key as a secret, and only the deploy job uses it: at deploy time it writes the key to the app's environment file on the server. For that the job needs its own access to the server, proposed: a separate SSH key, also a GitHub secret, that can only write that file. Both secrets are open only to jobs on `main`, proposed, so a pull request cannot read them. No agent has either key.
- **Snapshots** are part of the image. On a start, the loader runs first and embeds only new passages. The app waits for it. A page refresh reaches production with the next release, and each answer shows the date of its page.
- **Taking back a release:** set the previous image name, start again, and the loader restores the passages of that image. Passages are rebuilt from the image. Accounts, sessions and the monthly count per person and the daily count of model calls are never rebuilt. A schema change to them is a migration that keeps the data, so a rebuild never removes an account or a session.

## Files

- Create: `.containerignore`, `deploy/Containerfile`, `deploy/compose.yaml`, `deploy/compose.dev.yaml`, `deploy/Caddyfile`, `.github/workflows/build-image.yml`
- Create in `backend/`: `request_log.py`, `check_release_evaluation.py`, `tests/test_production_settings.py`, `tests/test_request_log.py`, `tests/test_start_order.py`, `tests/test_check_release_evaluation.py`
- Change: `backend/settings.py` from Step 3, for the production checks, `backend/api.py`, for the log, `load_snapshots_into_database.py`, for the state of the load, `.github/workflows/harness-checks.yml`, for the check on release PRs, and `README.md`, with how to deploy, take back a release and manage the sign-in settings
- Open: the workflow file for the deploy job (proposed). It is not in the lists above, and the owner confirms it before the job is built.

## Steps

1. Write the image file. It copies only named folders, and `.containerignore` leaves out everything else, above all `.env*`. A check in the build lists the files of the image and fails on any `.env` file. Your computer holds the key in `.env.local`, and a build does not read `.gitignore`.
2. Write the workflow that builds the images. On a pull request that changes `deploy/` or the workflow, it builds and starts them and publishes nothing. On `main` it also publishes, and only that job can write to the image registry. It has no manual start, because GitHub offers one only for a workflow that is already on `main`. This step does not build the deploy job (proposed): its workflow file is open, and the owner must confirm it first.
3. Measure. The server's own system needs memory too: assume 300 MB until it is measured, so the containers together get 700 MB for a 1 GB server and 1.7 GB for a 2 GB one.
   - On the MacBook, run the compose files of production with the embedding model in its container too, if there is one, and the production model. Measure memory, and the time from question to answer.
   - In the workflow of the pull request, start the x86 image with the same memory limits, fixed answers and no key. Measure memory, and the time to embed a question if there is an embedding model.
4. From these numbers, choose the size of the server. You rent it for one month first and buy the domain name. A longer term follows only after the app ran on the server for a week and its memory was measured there. The price of $1.83 needs a year, so the first month can cost more. The plan names no provider. Check the price after the first term, because some offers cost two to four times as much then. The owner chose the 2 GB server on 2026-12-25; the memory measurement in `dev` still confirms it.
5. Prepare the server:
   - a user without root rights, SSH only with a key, a firewall that opens only the web and SSH ports, and automatic security updates
   - Podman, and the system setting that lets this user open ports 80 and 443
   - the containers start again after a reboot, tested with a real one
   - a sign-in to GitHub's image registry with a classic token that has only `read:packages`
   - only if Step 3 chose it: the `bge-m3` file, with its digest compared with the one in the repository

5a. Back up the database every night with `pg_dump` to Cloudflare R2, decided by the owner on 2026-12-24, encrypted before upload with public-key encryption, so the server holds only the public key, for example with `age`. The steps are in the Backup section below. The backup holds personal data, so the privacy policy in the gate below must exist first.

6. In the Anthropic Console, make a workspace `production` with its own monthly spend limit and key. From now on production gets $3.50 and the workspace `evaluation` $0.50 a month, and the organization $4, so an evaluation cannot stop production. 120 full calls a day cost about $3.24 a month (120 x 30 x $0.0009), so production covers a normal month with a margin, and one Haiku evaluation run costs about $0.30 plus the judge, so $0.50 allows about one run. With a 2 GB server the total is about $6.50 a month ($2.50 for the server + $4 for the model = $6.50), and the split above stays. As decided by the owner on 2026-12-25, the key is stored in a local file on the owner's computer, and the owner copies it only into a GitHub secret. The deploy job (proposed; workflow file open) writes it from there to the app's environment file on the server. It is never in the repository, a plan, a log or a commit.
7. Deploy, install the app on a phone, and ask one question of each outcome in both languages there.
8. Take back the release once, on purpose, and deploy it again.
9. Use it yourself for a week.

## Backup

**Steps of one backup run**

1. Dump the database with `pg_dump` in its custom format, run inside the database container from the same image as the server.
2. Encrypt the dump with `age` and the public key, while it streams into a file in `/run`, a memory-backed folder. The unencrypted dump is never written to disk. Only the public key is on the server.
3. Upload the encrypted file to one Cloudflare R2 bucket through the S3-compatible API. The object name holds the date. The R2 access key is limited to that bucket and is kept in a root-only file on the server.
4. Check that the uploaded object's size equals the local file's size. If it does not, the run fails. The local file is deleted in both cases.
5. Keep the last 14 nightly objects and delete older ones, only after a successful upload. The owner decided 14 nightly copies on 2026-12-25.
6. Write the result (date, object name, size, outcome) to a status file, and send an alert on failure.

**Schedule.** A systemd timer runs the job each night at 13:00 UTC, which is 20:00 in Vietnam time, decided by the owner on 2026-12-25, set in server time (UTC). The owner decided the systemd timer on 2026-12-25.

**When the database is down at the scheduled time.** The job does not dump, because `pg_dump` needs a running server. It records "database down", sends an alert, and retries every hour for six hours. It never restarts the database itself, because a restart could hide the fault. If the database is back within the six hours, the retry takes the backup.

**Planned stops.** The database's systemd unit runs the same backup before it stops, so a stop for maintenance always has a fresh copy. The stop waits for the backup. If the backup fails, the stop still goes ahead, and the alert is sent.

**Missed nights.** A separate check sends an alert when no successful backup is recorded for 26 hours, proposed. The check runs outside the VPS, so an outage of the VPS also triggers it.

**Restore.** Download the object. Decrypt it with the private key, which is kept off the server (`age -d -i <private key file>`). Load it into a scratch database with `pg_restore`. Do this once before the first release, and once a month after that.

**What a backup cannot do.** A database that has crashed cannot start a backup of itself. Protection against an unplanned crash is the last good night, plus the retries above.

## Monitoring and improvement

**What is watched.** Three groups.

- **The server.** An outside uptime check of the public address, which also notices a dead VPS. Alerts, proposed: disk above 80%, low memory, a failed systemd service, a container that restarts, and a TLS certificate that expires within 14 days. The backup status and the missed-night check come from the Backup section.
- **The model and the cost.** Counted each day from the request log: calls against the cap of 120 a day, tokens, cost against the production budget of $3.50 a month, errors by type, latency at the 50th and 95th percentile, and the count of answers, referrals and no-source answers. Also the share of answers that failed the quote check. Alerts, all proposed: 80% of the daily calls or of the monthly production budget; provider errors above 5% of calls over 10 minutes; a no-source share 10 points above its 7-day average over 24 hours; any change of the pinned model ID.
- **The answer quality.** Scored by the Step 3 runner with the production model, not from live traffic. Logs hold no question text, so live quality is read only through counts.

**The scoring loop.** This is how the answers improve again and again.

1. Every evaluation run saves a record in `data/evaluation-runs/`, with the model ID, the effort, the prompt version, the fingerprint and the snapshot date, as Step 3 already requires. Each run names the one change it tests, so two runs can be compared.
2. Each change is tested on the `tune` questions first. Only a change that passes there is run on `held-out` questions, and only a complete run counts for a target.
3. Before each release, a complete run with the production model is checked against `data/evaluation-targets.yaml`. A release that misses a target is not deployed, as Steps 6 and 3 already say.
4. Monthly, one complete run with the production model, started by hand as the plan's environments section says for runs that cost money, proposed. About $0.30 a run with Haiku, from the Step 3 estimate of 335 calls. The monthly run and any release run share the $0.50 evaluation budget, so one run fits a month and a second run in the same month needs the owner's yes.
5. Once a week, proposed, the owner reads the daily numbers and the last run. A change to a target, or to an alert threshold, goes through a PR, as Step 3 already says for the targets.

**Model changes.** The production model is pinned by its full model ID, never by an alias. When the provider announces a retirement or a new version, the switch is an evaluation run first, and the record shows the old and new model IDs.

**Privacy of the monitoring.** The monitoring holds counts, outcomes, latency, cost and error types. It never holds a question, an answer, a profile or a client address. Caddy's access log is off, or holds no client address, proposed. Evaluation records hold test questions only and are kept in git.

**Keeping the data.** Request logs are kept 30 days, proposed. The evaluation records are kept in git.

**Tools.** The monitoring tool is chosen when Step 6 measures memory in `dev`, and its memory must fit the server. Installing it needs the owner's approval under AGENTS.md section 9. Until it is chosen, the plan uses only the logs and the checks named above.

## Todo

- [ ] Memory and time measured in `dev`
- [ ] Server and domain name chosen by you
- [ ] First release answered from a phone
- [ ] A release taken back and deployed again
- [ ] Sign-in tested from a phone with an e-mail address and a password
- [ ] Each alert tested once in `dev`, and the scoring loop run once before the first release

## Success criteria

- From outside, only the web and SSH ports answer, and no page other than the sign-in, sign-up and password-reset pages opens without a signed-in person.
- Tests prove that the app does not start without `APP_ENV`, and that production does not start with a local model, with any model or effort other than the chosen one, or with a missing setting.
- Tests prove that the session cookie is HttpOnly, Secure and SameSite, and that a request with no valid session gets no answer.
- A test or a dry run proves that a backup run with the database down records the failure and does not dump, and that the restore procedure loads a backup into a scratch database.
- Tests prove that a request log line holds no question, answer, profile or client address, and that each alert is sent once when its threshold is crossed in `dev`.
- Tests prove that the release check fails without a matching run after a change to the prompt, the snapshots, the `jurisdiction` of a source or the questions, and that a `wiring` run and a run of one set or one split do not count. A test proves that a lowered value in `data/evaluation-targets.yaml` changes only its own target.
- Tests prove that no question is answered while the loader runs, after it stopped halfway, or with a database from another embedding model.
- Tests prove that a call after the daily limit does not reach the model, also after a restart and after the passages were built again.
- A test sends a marker word in a question, in a profile and in a model reply, once through a normal request and once through requests that fail, and finds it nowhere in the whole output of the app.

## Risks

| Risk | Response |
| --- | --- |
| The search does not fit the server | The measurement shows it before money is spent. The owner chose the 2 GB server on 2026-12-25, so the answer is a smaller search or a larger server later, and another search needs a new measurement and a new full run |
| Four dollars are not enough | The app stops for the day or the month and says so. You then raise the budget or lower the daily limit |
| The provider is down or the spend limit is reached | The app says that it cannot answer now. It never falls back to a local or unmeasured model |
| Strangers create accounts | Who may create an account is open, see Needed from you in the plan. The cap of 90 messages a month per person and the daily and spend limits bound the cost |
| Pages on the server get old | Each answer shows its date. Automatic refresh in production comes after Step 1b has run for some weeks |
| Quality drops without anyone noticing | The monthly complete run, the no-source alert and the quote-check rate. A change is not released before its run |

## Before anyone else uses it

The list under "Not in this plan" in [the plan](./plan.md) still holds: a privacy policy, a legal review of the wording, and a fresh check of every `archive_copy` source. The privacy policy, the legal review and the check of the `archive_copy` sources must be done before any account is admitted for real traffic.

## Security

- The server holds these secrets, readable only by its service user: the Anthropic key, the registry token, the database password and the credentials of the e-mail sender. None is in the image or the repository. Only the Anthropic key is also in GitHub, as a secret for the deploy job (proposed; workflow file open), and in a local file on the owner's computer.
- The secret scan of the quality gate (`scripts/harness/quality-gate.py`) checks the changed files of every pull request into `develop` for a committed key. It finds an Anthropic key on a settings line, such as `NAME=value`, but not one inside a sentence, so the rule for plans and logs also depends on care.
- As decided by the owner on 2026-12-24, the backup is encrypted before upload with public-key encryption, so the server holds only the public key. The private key stays off the server, with the owner. The R2 access key is kept on the server only.
- Location, age group, arrival date and questions go to the model provider in production. With a local model they stay on the computer.

## Next

[The plan after the MVP](../261224-1630-measure-and-extend-after-the-mvp/plan.md): how the chatbot is rated, then school as the next topic, a fourth city and the personal checklist, where rules decide the deadlines.
