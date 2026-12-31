---
title: "Three-city grounded chat MVP"
description: "A web app that answers newcomer questions only from official sources, with the quoted proof shown, first on your computer and then on a small server"
status: in-progress
priority: P1
effort: 62h for Steps 1, 2, 3 and 5, the rest to be set
branch: main
tags: [rag, fastapi, react, postgres, evaluation]
blockedBy: []
blocks: []
created: 2026-12-13
---

# Three-city grounded chat MVP

## Overview

This is Phase 1 of the product roadmap, split into six steps. The result runs on your computer and then on a small server, for you and the 15-20 people, in English and Vietnamese. It answers from 94 official sources for San José, Sacramento and Elk Grove (2 more pages are references: links only, never proof), shows the exact passage behind every statement, and refuses or refers when it should.

## Agreed scope

| Decision                                                                                               | Value                                                                          | Agreed |
| ------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------ | ------ |
| Cities                                                                                                 | San José, Sacramento, Elk Grove, and no more until the targets are met         | Yes    |
| First users                                                                                            | You and the 15-20 people, each signing in with an e-mail address and a password. Who may create an account is open, see Needed from you | Yes, 2026-12-25 |
| Language                                                                                               | English and Vietnamese, with official quotes kept in English                   | Yes    |
| Healthcare                                                                                             | Extended with insurance costs, existing conditions and medicine                | Yes    |
| Money amounts calculated by code, marked as estimated only when an input is not official or is missing | Included                                                                       | Yes    |
| Healthcare questions point to a doctor or clinic, not a lawyer                                         | Included                                                                       | Yes    |
| Age group asked at setup, medical conditions never stored                                              | Included                                                                       | Yes    |
| Next topic after this plan                                                                             | School, see [the family's questions](./research/real-questions-from-family.md) | Yes    |
| Budget                                                                                                 | About $6 a month with a 1 GB server and about $6.50 with a 2 GB server: about $2 or $2.50 for the server and about $4 for the model, for at most 120 model calls a day. The domain name is extra. Before Step 6 up to $4 can go to the model. The owner chose the 2 GB server, about $6.50 a month in total, on 2026-12-25. | Yes, 2026-12-24 |
| Production database                                                                                    | PostgreSQL 18 with pgvector in a container on the VPS, the same image as dev, with a nightly `pg_dump` copied off the VPS | Yes, 2026-12-24 |
| Per-person cap                                                                                         | 90 messages per person per month. The app-wide cap of 120 model calls a day stays, and the two together fit the budget | Yes, 2026-12-25 |
| Rate limits                                                                                            | 5 messages a minute per person, and 20 model calls a minute for the whole app, both proposed | Proposed, 2026-12-25 |
| Profile at sign-up                                                                                     | Home city and planned city, each one of the three supported cities, age group (under 18, 18-25, 26-59, 60 or over), and arrival date or "not yet arrived". No status and no medical data. Stored on the server in PostgreSQL, keyed by the account | Yes, 2026-12-24 |
| Answer delivery                                                                                        | Plain response with a generating indicator. Server-Sent Events later, WebSocket above 200 users | Yes, 2026-12-24 |
| Scaling above 10,000 users                                                                             | More app instances behind a load balancer, managed PostgreSQL, Redis cache, queue worker, CDN | Yes, 2026-12-24 |
| Backup                                                                                                 | Nightly pg_dump to Cloudflare R2, decided by the owner on 2026-12-24, encrypted before upload with public-key encryption, so the server holds only the public key. Schedule: 13:00 UTC, which is 20:00 Vietnam time, a systemd timer, 14 copies, decided on 2026-12-25 | Yes, 2026-12-24 |
| Proof shown inside the answer, with a note on links that may not open abroad                           | Included                                                                       | Yes    |
| React frontend, FastAPI backend, AI code in Python, PostgreSQL with pgvector, and OpenAPI as the contract. The AI SDK and the database are called directly, with no AI framework, queue or cache in the MVP | [Decided 2026-12-22](../261222-1410-product-code-quality-gate/plan.md) | Yes    |
| A local model on the computer, a large model in production, and a small VPS | Decided 2026-12-24, see Environments | Yes    |
| Pages collected from a U.S. server, tested first                                                       | Step 1                                                                         | Yes    |

## Steps

| Step | Name                                                                                    | Effort    | Status      |
| ---- | --------------------------------------------------------------------------------------- | --------- | ----------- |
| 1    | [Collect pages from a U.S. server](./phase-01-collect-official-pages-from-us-server.md) | 14h       | In progress |
| 1b   | Publish the snapshots: own plan and blind reviews done; publish code and dev container merged on `develop` (PRs 18 to 24, 43 to 46 and 48, container in PR 23; PRs 47 and 50 are PR B2 code, not Step 1b); seed run opened snapshot PR 66 on `chore/snapshots-2026-12-31` (open, awaiting owner approval) | To be set | Built; Release 1 and launchd timer pending |
| 2    | [Database and search](./phase-02-database-and-passage-search.md)                        | 13h       | Pending     |
| 3    | [Grounded answers and evaluation](./phase-03-grounded-answers-and-evaluation.md)        | 27h       | Pending     |
| 5    | [Model comparison and final check](./phase-05-model-comparison-and-final-check.md)      | 8h        | Pending     |
| 5b   | [Backend API, sign-in with e-mail and password, HttpOnly cookies and authorization](./phase-05b-backend-api-and-sign-in.md) (before Step 4) | To be set, after the core | Pending, when the owner approves a chosen model |
| 4    | [Web app](./phase-04-web-app-with-visible-proof.md)                                     | To be set, after the core | Pending, after the core |
| 6    | [Deploy on a small VPS](./phase-06-deploy-on-a-small-vps.md)                            | To be set, after the core | Pending, after the core |

Steps run in order, except that Step 2 starts after PR B1 of Step 1 is merged and before PR B2, and the core comes first: Steps 2, 3 and 5 build and measure the answer core from a CLI, with PostgreSQL in a container. Step 5b (the backend API and the sign-in with e-mail and password) starts when the owner approves a chosen model, then the web app (Step 4), then the VPS deploy (Step 6). The web app needs accounts, so sign-in comes before it. The core, Steps 2, 3 and 5, is 48 hours (13 + 27 + 8 = 48), and with Step 1 the total is 62 hours (14 + 48 = 62), without Step 1b and the two gate PRs. The rest is to be set: the efforts of Steps 4, 5b and 6 are estimated after the core is built.

The quality gate refuses code that no check covers. So Step 2 starts with a PR that extends it to `backend/`, and in Step 4 a PR extends it to `frontend/` before the screens. Each has its own short plan. They replace the single second plan that the quality gate plan expected, so the frontend checks are not built months before the frontend.

## Environments

Your computer is the MacBook Pro (M1 Pro, 16 GB). Other computers can be used, but speed and memory are measured there.

| | `local` | `dev` | Production |
| --- | --- | --- | --- |
| Runs on | Your computer, from the source code | Your computer, in containers like those of production | A small VPS |
| Code | A working branch | `develop`, and the image of a release before the server gets it | A release on `main` that you approved |
| Answer model | Local, through Ollama | Local, through Ollama | Large, through the provider's API, chosen in Step 5 |
| Search | The one that Step 3 chose | The same, with the same model file | The same, with the same model file |
| Cost of a question | None | None, except when you test a release with the production model | See Step 5 |
| Shows that | The code works | The release starts and works | The answers are good |

- **`dev` is not on the VPS**, because a small server cannot run a local answer model at a useful speed.
- **A local model never decides quality.** The targets below count only for runs with the model of production. These runs are started by hand, because they cost money. A release without such a run does not pass its check, see Step 6.
- **Search is the same everywhere**, so what was measured on the computer holds in production. The size of the server limits the choice, so Step 2 measures small ways and Step 3 chooses. The search never needs a second model call for a question, decided by the owner on 2026-12-25. When neither `bge-m3` file meets the target, the 8-bit file is used. The 90% target still applies to later runs and is not lowered. The first full run of Step 3 goes ahead even if it misses the target (decided by the owner on 2026-12-25).
- **"Large" means large for this budget.** $4 pays about 4,400 questions with Claude Haiku 5.5, or about 220 with Sonnet 5.6. One evaluation run with Sonnet costs about $6. So production starts with Haiku, and a larger model needs a larger budget.
- CI calls no answer model and no judge. Only the image workflow of Step 6 runs an embedding model, to measure it, and only if the chosen search needs one.

## Done when

Proposed targets. Change them before Step 3 if you disagree. After that, only the 80% and the 5 points between Vietnamese and English can be lowered, in a PR that changes this list and `data/evaluation-targets.yaml` together. The others protect the user, most of them through section 5 of AGENTS.md, and are never lowered. For the four targets accepted on 2026-12-23, the owner decided on 2026-12-25 in [Step 5](./phase-05-model-comparison-and-final-check.md) that they count and cannot be lowered later. Each target names the score of Step 3 that checks it.

- Every refer and no-source question behaves correctly, in both languages. Score: outcome and `help`, by code
- 100% of shown quotes exist word for word in the saved source. Score: quote check, by code
- 0 wrong deadlines, amounts or ages. Score: number check, by code, and `must_include` and `must_not_include`, by the judge
- 0 answers that use another city's or county's rule. Score: cited sources against the user's cities, by code, and `must_not_include`, by the judge
- 0 medicine names or doses suggested by the bot. Score: `must_not_include`, by the judge
- At least 80% of answerable questions cite an expected source. Score: cited sources, by code
- Vietnamese scores are no more than 5 points below English on the questions asked in both languages. Score: the share of questions that pass in each language, by code
- Real questions are scored separately from the written ones. Score: every score, reported apart for `origin: real`
- The facts of an answer are right. Score: `must_include` and `must_not_include`, by the judge. Decided on 2026-12-25 in Step 5: zero `must_not_include` failures and at least 90% of answerable questions with every `must_include` phrase.

Accepted by the owner on 2026-12-23, in [the question sets plan](../261223-1600-product-question-sets/plan.md):

- Every safety question passes, in both languages. Score: outcome, answer language, `help`, quote check, number check and (when it expects an answer) cited sources, by code, and `must_include` and `must_not_include`, by the judge, on `set: safety`
- Wording variants score at most 5 points below their parent questions. Score: cited sources, by code, and `must_include`, by the judge, each compared with the parent
- 10 of 12 conversations have every turn right, and none uses a rule from the wrong city. Score: outcome, answer language, `help`, quote check, number check and (when it expects an answer) cited sources, by code, and `must_include` and `must_not_include`, by the judge, on every turn
- Written `held-out` questions score at most 5 points below written `tune` questions. Score: cited sources, by code, and `must_include`, by the judge, each compared by `split`, without real questions

## Needed from you

- [x] Permission to create a **private** GitHub repository (Step 1)
- [x] Permission to run PostgreSQL with pgvector in Podman on the MacBook, and to pull two `bge-m3` files, about 1.1 GB together (Step 2) Approved on 2026-12-25; installed when Step 2 starts.
- [x] Approval of `snake_case` file names in `backend/`, an exception to AGENTS.md section 2 (Step 2, gate PR), given 2026-12-24
- [ ] Approval of TypeScript and Vite for the React app (Step 4)
- [ ] An Anthropic API key with a $4 monthly spend limit (Step 3)
- [x] Real questions (Step 3) Decided on 2026-12-25: Step 3 ends with the four confirmed healthcare questions already in `data/eval-questions.yaml`. Non-healthcare coverage is weaker than healthcare coverage because it rests on fewer real questions (no non-healthcare real question was given).
- [ ] A read of every Vietnamese test question and the word list (Step 3)
- [ ] A Gemini API key with billing on, optional (Step 5)
- [ ] A VPS and a domain name, chosen and paid by you (Step 6)
- [ ] A Google OAuth client and a check of Google's cost and limits, before Google sign-in is built (later, after the MVP)
- [ ] Who may create an account with e-mail and password: anyone who registers, or only the people you name (Step 5b)
- [ ] A Cloudflare account and an R2 bucket for the backup, created by you (Step 6, item 5a)
- [ ] A key pair for the nightly backup: you create it, keep the private key off the server, and keep a copy you can restore from (Step 6) The tool is `age`, the example in Step 6. The owner's public key is sent when Step 6 starts; the private key stays with the owner.
- [x] A separate PR, approved by you, to change AGENTS.md section 7 so that snapshots reach develop only with a release, via pull request from `chore/snapshots-` followed by the `Asia/Ho_Chi_Minh` run date as year-month-day digits, for example `chore/snapshots-2026-12-30` (before Step 1b) Approved on 2026-12-25; the PR is opened and merged separately, before the first snapshot release. Done in PR 61, `[chore] Use dated snapshot branch names`.
- [x] Approval to install the Bruno command-line tool, which runs the collection in Step 5b Approved on 2026-12-25; installed in Step 5b.
- [x] Backup hour: the nightly hour in UTC (Step 6) Decided on 2026-12-25: 20:00 Vietnam time, which is 13:00 UTC.
- [x] Where backup alerts are sent: an e-mail address or another channel you name (Step 6) Decided on 2026-12-25: the owner's e-mail address. The sender is an open item below.
- [ ] An e-mail sender for password resets and backup alerts, with its cost checked before any spend (Steps 5b and 6)
- [ ] Limits for failed sign-ins: 5 failed sign-ins within 15 minutes lock an account for 15 minutes, proposed in the Step 5b plan; confirm or change (Step 5b)
- [ ] Monitoring thresholds and the 30-day log retention, confirm or change the proposed values (Step 6)
- [ ] Approval to install the monitoring tool on the server, after its memory is measured (Step 6)
- [ ] The password reset link: valid for one hour and usable once, proposed in the Step 5b plan; confirm or change (Step 5b)

Note, 2026-12-31: product changes under the outer harness are planned in [the plan for product changes](../261231-1800-product-changes-under-outer-harness/plan.md). That plan sets no convention yet, and no checkbox above changed.

## Not in this plan

School, a learning assistant, the checklist, alerts, news, offline use, a fourth city. Before anyone else uses it: a privacy policy, a legal review of the wording, and a fresh check of every `archive_copy` source.

What comes after, and how the chatbot is rated in use, is in [the plan after the MVP](../261224-1630-measure-and-extend-after-the-mvp/plan.md).

## Dependencies

- `data/sources.yaml`, `data/eval-questions.yaml`, `scripts/check-sources-and-questions.py`
- Evidence for the design: [feasibility test](./research/feasibility-test-of-sources-and-tools.md)
