# Corrections after the review of #72 to #80

Status: approved by the user on 2026-12-24, with the removal of `retro.py`. A blind review found 11 problems, and a second round confirmed their corrections and found 4 more. Those 4 are corrected here and were not reviewed again. Nothing is built.

## Goal

A review of `develop` at `8d468a9` found no reason to revert anything, but it found gaps. This plan closes them in five small PRs. After it, the shell guard is not extended any more, and work moves to the product.

## What was checked

| Fact | How it was checked |
| --- | --- |
| "What is the minimum wage in Elk Grove?" with San José in `also_about` and the San José wage page as its source passes the data check | Ran the check on a changed copy in memory |
| "Còn ở quận hạt Sacramento thì sao?" counts as naming the city, and "Cơ quan Sacramento nào giúp tôi?" does not | Ran `names_place` |
| A turn that asks "And in San Jose?" passes without `also_about` | Ran the check on a changed copy in memory |
| The guard allows `bash /DEV/STDIN <<< 'git push origin HEAD:develop'`, `rm -rf /dev/fd/../cwd/.claude`, `rm -rf /proc/self/root/proc/self/cwd/.claude`, and `cp -vt` into `scripts/harness` of another checkout | Sent the commands to the guard. None was executed |
| Four answers of the reviewer set are wrong: #4, #20, #22 and #35 | The last worker of #72 ran each one. Its report is in the `reviewer-case-set` worktree and was never acted on |
| #63 is left out because "no commit corrected a defect", but #73 corrected its temporary file, which curl cannot write on Windows | Read both commits. A reviewer reproduced it with curl |
| `cleanup-pr-branches.py 78` stops at `.agent-runs/pr-body.md`. All 8 Orca worktrees of merged PRs hold such notes, and 3 of them also hold `.ruff_cache/` | Ran the dry run, listed the ignored files |
| `retro.py` treats every outcome other than `succeeded` as a failure. The run log holds 23 `done`, 3 `blocked` and no `succeeded`. No proposal was ever saved | Read the script and the log |
| `pick-review-tier.py` gives `hook-guard.py` Normal, and gives `docs/capacity.md` High trust because it contains "city" | Ran it |
| The CI job takes 8 to 17 minutes and is stopped at 20 | Read 29 successful runs |

## PRs

Each PR has its own tests first, then the code, then a blind review. Files stay under 200 lines. No new package. The author is Claude Opus 5.6 and the reviewer Gemini 4 Neon, because each PR is High trust. Every PR changes a file under `scripts/harness/` or `evals/`, so gate 7 needs the user's approval on each one.

### PR 1: city checks for the questions

Branch `fix/question-city-checks`.

- `scripts/check-named-places.py`, new. `plain`, `names_place` and `OTHER_PLACES` move there from `check-conversations.py`, so questions and turns use one rule.
- **Rule for questions and turns**, for the three supported cities:
  - A city that any text names, and that is not the user's own city, must be in `also_about`.
  - Every place in `also_about` is a city, and every text of the question names it: `question`, `question_vi` and each variant.
- **County words.** "quận Sacramento", "hạt Sacramento", "quận hạt Sacramento", "Sacramento County" and "County of Sacramento" do not name the city. The Vietnamese words are matched with their accents, so "cơ quan Sacramento", "liên quan Sacramento" and "lãnh sự quán Sacramento" do name it. Text without accents counts as a county only with "quan hat".
- An empty or blank entry in `must_include` or `must_not_include` is an error.
- `README.md`: the text about `also_about` says what the check now refuses.
- **Effect on today's data:** a draft of the city rule, run twice by different people, gave no error on the 124 questions and 30 turns. No question changes.
- **Accepted limit:** a question that names a city only as background, such as "I moved from San Jose to Elk Grove", must list it too.
- **Tests that change**, because their samples break the new rule and not because the rule they test changed:
  - `test_check_question_rules.py`, `test_every_known_field_is_accepted`: "How soon?" lists San José without naming it
  - `test_check_sources_field_and_location_rules.py`: two cases use `also_about` without a text, and the sample cities have no `name`
- New tests: the three question rows of the table above; a city named only in `question_vi` or only in one variant; a county in `also_about` of a question; the user's own city named in the text; "West Sacramento"; each county word and each of the three words that end in "quan"; a blank fact; today's files pass.

### PR 2: wrong reviewer cases

Branch `fix/reviewer-case-answers`. It starts from `develop`, not from the uncommitted edits in the `reviewer-case-set` worktree. Those are based on an older commit and still hold #10, which was left out later. The author reads that worktree's `.agent-runs/report.md` for the evidence.

- `pr-4`: `CHANGES NEEDED`, one finding at `plans/261215-0955-outer-harness/plan.md` line 3, kind `contradicting document`, corrected by `8f30b59` (#21).
- `pr-22`, `score-pr-review.py` line 96: `corrected_by` becomes `bbb2179`. At the commit named today the new test is still red.
- `pr-35`, `hook-awk-guards.py` line 72: `corrected_by` becomes `69a7f62`, for the same reason, and the text becomes "No test fails when the value attached to -i is no longer checked."
- `pr-20`, `hook-command-dirs.py` line 35: the text says that HOME is set directly in front of that `cd`. The other form was corrected later, by `7dbc303`.
- `pr-63`, new: base `35d890e`, reviewed `71300ed`, one finding at `scripts/check-sources-and-questions.py` line 145, kind `wrong logic`, corrected by `1383d3b` (#73).
- `evals/reviewer-live/README.md`: #63 leaves the table of omitted PRs, so 6 are left out instead of 7, #4 joins the PRs that the later search made defect cases, one sentence says that #73 showed the defect of #63, and the counts become 54 cases, 30 with a defect and 24 clean, 113 findings, 82 wrong logic and 12 contradicting documents.
- `.secrets.baseline`: only the hashes of these cases.
- The user reads the changed answers before the merge.
- Check: `check-reviewer-cases.py --fetch` in a fresh clone prints 30 defect, 24 clean, 0 failed.

This PR merges before the reviewer runner of the evidence plan is used, because that runner measures against these answers.

### PR 3: guard, two closed rules instead of more path forms

Branch `fix/guard-special-folders`.

#75 translates `/proc/self/cwd` into the real folder. The review then found other names for the same place. Translating each one never ends, so the guard refuses the whole group.

- **Special folders, on Windows.** The guard walks the parts of a path, as `path_below` does today, and refuses it as soon as the walk enters `/proc` or `/dev`, in any letter case. A later `..` does not make it valid again: these folders hold links, so `..` after one leads somewhere else than the text says.
  - Still accepted: exactly `/dev/null`, `/dev/stdin`, `/dev/stdout`, `/dev/stderr`, `/dev/tty` and `/dev/fd/<number>`; `/proc/cygdrive/<letter>/...`, which is a drive and is read as today, but only while the walk stays below `/proc/cygdrive/<letter>/`; and the bare words `/dev/` and `/proc/`, which appear in search patterns such as `awk '/dev/ {print $1}'`.
  - `cd /dev` and `cd /proc` stay an unknown folder, as today, and relative writes after an unknown folder are already refused. The names of standard input are compared without regard to case everywhere, so `cd /DEV && bash STDIN` is read like `cd /dev && bash stdin`.
  - Files: the rule replaces `strip_process_folder` in `hook-git-bash-paths.py`. `git_folder` in `hook-tilde-paths.py` calls that function directly and changes with it.
- **Target folder of copies, on every system.** For `cp`, `mv`, `ln` and `install`, `parse_copy_args` also reads `-t` inside a group, such as `-vt <folder>` and `-vt<folder>`, and shortened forms of `--target-directory`, with `=` or with a space. Reading a group stops at a letter that takes a value: `S` for all four, and also `m`, `o` and `g` for `install`. So the `t` in `cp -S.bat` and `cp -St` is part of a backup suffix and not a target folder. The function needs the program name: `rsync -t` means something else, and is read as a target folder today by mistake.
- **Tests that change.** Harmless commands through `/proc/self/cwd` were allowed since #75 and are now refused: `test_harmless_process_folder_paths_stay_allowed`, `test_git_through_the_process_folder_is_checked_in_the_known_folder`, and the allowed `/proc/self/cwd` cases in `test_hook_git_bash_separators.py`. Some refused cases keep their verdict and get another reason text. The PR lists every changed test. No refused command becomes allowed, with one intended exception: `rsync -t .claude out`, which only reads `.claude`.
- **Accepted cost.** Inline Python or awk code that names a file under `/proc`, such as `open('/proc/version')`, is refused, because the guard cannot tell reading from writing there. `cat /proc/version` stays allowed.
- New tests:
  - every bypass in the table above, and the same through `git -C`, an output redirect, `cp -t` and a path inside Python code
  - `rm -rf /dev/fd/../../self/cwd/.claude`, which is allowed today
  - `/proc/self/cwd/../../..` followed by the path of the repository, which is refused today and must stay refused
  - `/proc/cygdrive/c/../../self/cwd/.claude` and `/proc/cygdrive/c/../proc/self/cwd/AGENTS.md`, refused
  - `cp -S.bat hook-guard.py <other checkout>/scripts/harness` and the same with `-St`, refused as today
  - `/proc/sys/DosDevices/C:/...` and `/tmp/../proc/self/cwd`
  - each accepted device, `/proc/cygdrive/c/x`, and `cp -vt docs notes.md`
  - `cp --target-dir <folder>` with a space, and `rsync -t`
  - `/proc` and `/dev` on Linux and macOS behave as before
- **Limit.** The guard stops mistakes, not a determined program. The lock is GitHub: `develop` and `main` need green checks and the user's approval. After this PR a new path form is corrected only when an agent really used it.

### PR 4: harness cleanup

**Split for the 400-line limit.** PR 4a is the cleanup allow-list and AGENTS step 8/9 (this PR). PR 4b aligns pick-review-tier. PR 4c is one reader of findings. PR 4d removes the three retro test files (`test_retro_approval.py`, `test_retro_cli.py`, `test_retro_input.py`). PR 4e removes `retro.py`, `test_retro.py`, the retro fixture and the README/AGENTS references, after 4a and 4d merge. PR 5 waits for GitHub runner measurements, because Actions is blocked on the private repo. Each PR stays under 400 changed lines.

Branch `chore/harness-cleanup`. One commit for each point, so each can be reviewed alone.

1. **`cleanup-pr-branches.py` works on real worktrees.** Ignored files under the worktree's own `.agent-runs/`, except `run-log.jsonl`, and `.ruff_cache` no longer stop it. The dry run lists the notes that would be lost. Uncommitted changes, `.env.local` and other ignored files still stop it. `test_only_allowed_ignored_files_pass` changes, because it expects `.agent-runs/notes.md` to stop the run.
2. **`retro.py` is removed**, with its four test files, their sample `scripts/harness/fixtures/retro/pr-12-comments.json` and the sentence in AGENTS.md. The script and its tests are 590 lines. It can print three fixed texts, two of them are already rules, and `measure-prs.py` measures rework since #74. `README.md` names `spec-check.py` as the script that needs Python 3.14. The tests that use `retro.py` as a sample name use another one.
3. **`pick-review-tier.py` agrees with AGENTS.md.**
   - Every file in `GUARDED_HARNESS` of `protected-paths.py` is High trust.
   - Keywords match whole words of the path, singular or plural, so "capacity" and "author" no longer match. For `auth`, the words `oauth` and those that start with `authent`, `authoriz` or `authoris` match too. For `security`, every word that ends in it matches, such as "cybersecurity". So `test_high_trust_paths_and_partial_keyword_matches` passes without a change.
   - The three `lib/...` paths of the old TypeScript stack become the words `jurisdiction`, `passage` and `verify`, which also fit Python names.
   - The PR shows the output of `measure-prs.py` before and after, because it uses the same tiers.
4. **One reader of findings.** `run-evals.py` uses `finding_lines` from `finding-parser.py`, and its own `extract_finding_lines` goes away. This was tried in memory: the 97 tests in the files that name `run-evals.py` pass, and so do the 4 saved reviews.
5. **`AGENTS.md`.**
   - Step 8 loses "Until CI runs on pull requests, the reviewer's posted test run counts as the check." CI is required now.
   - Step 9 names the script: a dry run of `cleanup-pr-branches.py <number>`, then `--apply`, and ask the user when it stops. The rules it does not check stay: never delete `main` or `develop`, and delete chats only after the user approves the list.

### PR 5: shorter CI

Branch `chore/parallel-unit-tests`. It starts after PR 4, because both change what the tests run.

- The unit test step runs one process for each test file, several at a time, each under coverage. `coverage combine` already joins the results. `PYTHONPATH=scripts/harness` lets a file import its neighbours; two files were tried this way and passed.
- The job name `harness-checks` stays, because branch protection requires it. The time limit stays at 20 minutes.
- **A test cannot be lost silently.** The step fails when a file fails, when no file is found, or when the number of tests run differs from the number that discovery finds.
- The author first measures one, two and four processes on the runner, and the PR shows the times and the coverage of each. If the gain is under a third, the PR is closed and the time limit is discussed instead.
- Tests: the workflow tests accept the new step and still refuse a run without coverage, a second run, `|| true` and a folder without its step.

## Order

PR 1, PR 2 and PR 3 change different files and can run at the same time. PR 4 follows PR 3, because both change harness files that the guard protects. PR 5 is last.

## Needed from the user

- Approval of each PR on GitHub at its last commit.
- The commit of the `"PowerShell"` line in `.claude/settings.json`, in the pull request of this plan. Agents may not edit or stage that file, and other worktrees do not have the line until it is on `develop`.
- After PR 2, permission to throw away the uncommitted edits in the `reviewer-case-set` worktree. After PR 4, permission to apply the cleanup to the merged PRs from #68 on. Older worktrees have no run log entry, so they need a list that the user approves.

## Risks

| Risk | Response |
| --- | --- |
| PR 3 refuses a harmless command that agents use | Only paths through `/proc` and `/dev` are affected, on Windows. The accepted devices cover normal redirects |
| PR 3 needs many review rounds, as earlier guard PRs did | After three rounds without a pass, the user decides. Only the two rules above are in scope |
| A worker's notes hold something useful when a worktree is removed | The dry run lists them, and `--apply` is a separate step |
| Tests that pass in one process fail in parallel | PR 5 runs the parallel step five times before the merge and reports each result |

## Out of scope

- The reviewer runner, PR 4 of the [evidence plan](../261223-1800-generated-code-evidence/plan.md)
- Expected figures in the safety questions of #79: the user chose "as stated in the latest page", and the evaluation runner should give the judge that page
- The accepted targets that are missing from the MVP plan: that belongs to the plan of the product's Step 3
- Merging the Normal and High trust tiers, writes to another Windows drive, and a check of the split rule

## Acceptance

- `quality-gate.py`, `run-evals.py` and `check-sources-and-questions.py` exit 0 on each PR, and coverage stays at 80% or more.
- Every failing case in "What was checked" gives the correct result, shown by a test that failed before the change.
- A dry run of `cleanup-pr-branches.py 78` prints a list of commands instead of `STOP`.
