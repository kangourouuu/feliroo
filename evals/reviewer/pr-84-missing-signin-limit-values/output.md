CHANGES NEEDED
Reviewed commit 31519b6196232ae3f163746f6c6007080e9011a7

`quality-gate.py`: exit 0

Blind review of the plan documents and the PR body. Three findings. The first one blocks on its own; the other two are small.

## Findings

**1. The PR body still describes Google as the MVP sign-in, and lists it as an owner decision (items 1, 2 and 4).**
File: PR #84 body, lines 11, 14, 26 and 33:
- "What changes", Step 5b: "the backend API and Google sign-in, before the web app"
- "What changes", Step 6: "behind HTTPS and a Google sign-in, with a daily limit"
- "How it works": "then the backend API and Google sign-in (Step 5b)"
- "Decided by the owner on 2026-12-24": "Production is behind a Google sign-in, and stops after 120 model calls a day"

The body never mentions e-mail and password sign-in, or that the decision was reversed on 2026-12-25.

Failing case: the owner approves the PR from its body and approves Google sign-in, while `plan.md:25`, `plan.md:53` and `phase-05b-backend-api-and-sign-in.md:18` say e-mail and password, with Google after the MVP. The squash commit or a later worker reading the body gets the reversed decision.

**2. The failed sign-in limits are called "proposed", but no value is proposed anywhere (items 2 and 4).**
File: `plans/261213-1642-san-jose-grounded-chat-mvp/phase-05b-backend-api-and-sign-in.md:20`, with `plan.md:113`.
`plan.md:113` asks the owner to confirm "values proposed in the Step 5b plan". Line 20 of that plan says "The limit values are proposed until the owner confirms them" and gives no number of attempts, no time window and no lock time.
Failing case: the owner opens Step 5b to confirm the values and finds none. The test in line 50 ("failed sign-ins are limited per account") has no number to test, so a limit of 1,000 attempts would pass. Either write the values, marked proposed, or say that they are still to be proposed.

**3. The risk table still treats the 2 GB server as a choice to be made (item 2).**
File: `plans/261213-1642-san-jose-grounded-chat-mvp/phase-06-deploy-on-a-small-vps.md:156`.
It answers "The search does not fit the server" with "The choices are a server with 2 GB or a smaller search". The owner already chose 2 GB on 2026-12-25 (`plan.md:32`, and line 69 of the same file).
Failing case: the 8-bit `bge-m3` does not fit in the 1.7 GB left for containers on the chosen server. The first response offered is the server the owner already has, so it solves nothing.

## Checked, no finding

- **Item 1, plan files:** no Google-first sign-in, shared password, named list as a rule, other budget or cap, unencrypted backup, private key on the server, other backup hour or other number of copies. Snapshots reach `develop` only with a release.
- **Item 3, arithmetic:**
  - Month: 120 x 30 x $0.0009 = $3.24, below the $3.50 production limit. $3.50 + $0.50 = $4. $2 + $4 = $6. $2.50 + $4 = $6.50.
  - Hours: 13 + 27 + 8 = 48, and 14 + 48 = 62.
  - Caps: 20 people x 3 = 60 messages, x 2 calls = 120.
  - Questions for $4: 4 / 0.0009 = 4,444; 4 / 0.0035 = 1,143; 4 / 0.018 = 222; 4 / 0.036 = 111.
  - One run of 335 calls: $0.30, $1.17, $6.03, $12.06. Three runs: $0.90, $3.52, $18.09, $36.18. The table rounds these correctly.
  - 335 calls, recounted from the data: 124 questions + 72 `question_vi` + 76 Vietnamese texts without accents + 30 variants + 3 planted passages + 30 conversation turns = 335.
  - Search words: 94 + 42 = 136 texts, x $0.0009 = $0.1224.
  - Sources: 96, of which 94 are official.
- **Item 4, order:** the step table and every Next section follow 2, 3, 5, 5b, 4, 6.
- **Item 5, cities:** the planned city adds no passage in Steps 2, 3 and 5b, and tests are named for it.
- **Item 6, tables:** every row in the nine files has as many cells as its header, checked with a script.
- **Item 7, files:** no file is created by two steps. Step 4 and Step 6 change `backend/api.py` and say so.
- **Privacy policy timing:** no conflict. "Before the first backup" (`phase-06:77`) is the stricter deadline, and meeting it also meets "before any account is admitted for real traffic" (`phase-06:165`) and "before anyone else uses it" (`plan.md:119`).
- **Parts written without a brief:** the renamed files are used consistently, the risk row for the e-mail sender is correct, and the sender's credentials are in the secrets list. The password criterion has only the gap in finding 2.
- **`Corrects a defect from PR: none` and `Reverts PR: none`:** I found no reason to dispute them from the diff. I did not run `git blame` on each changed line.

## Notes, not findings

- `phase-06:101` gives the missed-night alert a threshold of 26 hours without marking it proposed. The other alert thresholds are marked. The owner may want to confirm it with them.
- `plan.md:75` says production-model runs are started by hand, and `phase-06:120` proposes one "scheduled" run a month. If that means an automatic run, the two disagree.

## Checks

`python3 -m unittest discover -s scripts/harness -p "test_*.py"`: exit 0

```
Ran 918 tests in 402.297s
OK (skipped=2)
```

`python3 scripts/harness/quality-gate.py --base origin/develop`: exit 0

```
unchecked-code: pass
lint: pass
format: pass
types: not applicable
build: not applicable
security: not applicable
line-limit: pass
names: pass
comments: pass
test-isolation: pass
symlinks: pass
secrets: pass
```

`git diff --stat origin/develop 31519b6` (`origin/develop` at c284145):

```
 ...ase-01-collect-official-pages-from-us-server.md |   5 +-
 .../phase-02-database-and-passage-search.md        |  66 +++++---
 .../phase-03-grounded-answers-and-evaluation.md    |  71 ++++++---
 .../phase-04-web-app-with-visible-proof.md         |  66 ++++++--
 .../phase-05-model-comparison-and-final-check.md   |  42 +++--
 .../phase-05b-backend-api-and-sign-in.md           |  69 ++++++++
 .../phase-06-deploy-on-a-small-vps.md              | 175 +++++++++++++++++++++
 .../261213-1642-san-jose-grounded-chat-mvp/plan.md |  72 +++++++--
 .../261222-1410-product-code-quality-gate/plan.md  |   6 +-
 9 files changed, 484 insertions(+), 88 deletions(-)
```

