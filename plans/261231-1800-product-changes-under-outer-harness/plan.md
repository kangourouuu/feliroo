# Product changes under the outer harness

Status: three blind plan reviews have run. The first, on `e77372c`, found five issues, fixed in `8a59512`. The second, on `8a59512`, found two: the refused-file-type claims in Why now and the folder entries, and the owner approval claim in Open items. Both were fixed in round 2, commit `c96aa89`. The third, on `c96aa89`, found two: the `.py` exception in the file-type open item, and this Status line. Both are fixed in the round 3 commit on this branch. A new blind review is pending. Nothing here is built or approved, and the product convention is not set.

## Goal

Every product change goes through the same PR path as harness work: merge gates, a blind review by a fresh agent, owner approval, and the rule loop after merge. Product changes are any file in `backend/`, `frontend/`, `data/`, or the product paths under `scripts/` listed below. Owner approval for product PRs and the rule loop's product scope are open (see Open items).

## Why now

Today the quality gate refuses some code in `backend/` and `frontend/`. `scripts/harness/unchecked-code.py:3-23` lists the refused suffixes (`.ts`, `.tsx`, `.js`, `.sql` and others), and `find_unchecked_code` (`unchecked-code.py:36-42`) also refuses Python outside `scripts/`. So a PR that adds `backend/main.py` fails `unchecked-code` (run by `scripts/harness/quality-gate.py:164`), `harness-checks` is red, and the PR cannot merge. HTML, CSS and JSON are not refused by `unchecked-code`, so a PR that adds only `frontend/index.html` and `frontend/src/styles.css` is not refused by it either; that gap is listed in Open items. The merge gates in `scripts/harness/check-merge-gates.py:111-123` run on every PR whatever its folder, so the missing part is check coverage for those folders, not the gates. The quality gate covers `scripts/` only (`CODE_DIR = "scripts"` in `scripts/harness/unchecked-code.py:1`). PR 75's plan (`plans/261231-1700-step2-backend-gate/`) would extend coverage to `backend/`, and Step 4 of the MVP plan would extend it to `frontend/`. Until those land, the refused code stays blocked.

## Scope

- This plan only. It sets no convention and changes no code, test, CI workflow, or `AGENTS.md`.
- It states what each folder needs before its code merges, and what stays open.

## What each folder needs before its code merges

- `backend/`: Python outside `scripts/` is refused today (see Why now). It needs the PR that implements `plans/261231-1700-step2-backend-gate/`, merged to develop. PR 75 is open and adds only that plan, so no implementing PR exists yet.
- `frontend/`: `.ts`, `.tsx` and `.js` files are refused today (see Why now). It needs the PR from Step 4 of the MVP plan (`plans/261213-1642-san-jose-grounded-chat-mvp/plan.md:60`) that extends the gate to `frontend/`. That plan file does not exist yet.
- `data/`: the source checks already on develop (`scripts/check-sources-and-questions.py`, run by `.github/workflows/harness-checks.yml:50`). `data/snapshots/` also takes the snapshot merge path and the High trust review tier (`scripts/harness/pick-review-tier.py:36-40`).
- `scripts/check-*.py` (product data checks): checked by `unchecked-code.py`, run through `scripts/harness/run-harness-tests.py` (`.github/workflows/harness-checks.yml:34`), and held to the 80% coverage floor for `scripts/*.py` (`.github/workflows/harness-checks.yml:42`).
- `scripts/snapshots/` (product snapshot fetcher): checked by `unchecked-code.py`, run by `unittest discover` and held to the 80% coverage floor (`.github/workflows/harness-checks.yml:36` and `:44`). It is not a snapshot-only PR, so it takes the normal merge gates. Its review tier comes from `scripts/harness/pick-review-tier.py`, because `scripts/snapshots/` is not in `HIGH_TRUST_DIRS` (`pick-review-tier.py:36-40`).
- `scripts/harness/` is not product code. It is guardrail (`scripts/harness/protected-paths.py:84`), so it needs owner approval under the approval gate.

## Open items

- GitHub already requires one approving review on `develop` for every PR, with `enforce_admins` on (`plans/261227-1200-publish-snapshots/plan.md:60`, recorded 2026-12-28). PR 77 shows it now: `reviewDecision` is `REVIEW_REQUIRED` and `mergeStateStatus` is `BLOCKED` (checked 2026-12-31). The local approval gate does not match that. For a PR that changes only `backend/database.py`, it prints "no guardrail or dependency path changed, no approval needed" (`scripts/harness/check-merge-gates.py:83-88`), because it asks for owner approval only when a protected path changes or the PR is snapshot-only (`scripts/harness/approval-scope.py`, `scripts/harness/protected-paths.py:79-93`). GitHub still blocks that PR until one approving review is given. The recorded rule says one approving review but does not say it must come from the owner. Dropping approval for product code would also need a branch protection change on `develop`. `AGENTS.md:56` requires approval for plans that touch a guardrail path or a product rule, not for product PRs. The owner decides whether approval for product PRs comes from the owner, whether the local gate extends to product paths, or whether approval for product code is dropped from the Goal (with the branch protection change).
- Types the quality gate does not refuse: HTML, CSS, JSON and any file type outside `UNCHECKED_SUFFIXES` (`scripts/harness/unchecked-code.py:3-23`) except `.py`, in `backend/` and `frontend/`. Python outside `scripts/` is refused by `unchecked-code.py:41`. A PR with only those files passes `unchecked-code`. The blind review found that only the secret scan inspects them; this plan did not re-check that. The owner decides whether and when these types join a check.
- The rule loop already runs for product PRs. `AGENTS.md:52` runs it after each merge except rule PRs, and `scripts/harness/rule-scope.py:51-55` starts it on any trusted `CHANGES NEEDED` comment, whatever the path. What is open is which rule files product findings go to. No rule file in `.agents/rules/` names `backend/` or `frontend/`, and each rule file's `globs:` line names the files it covers (`.agents/rules/snapshot-fetch-rules.md:3` is an example). The owner decides whether product findings get their own rule files, and when they are created.
- The owner will define the product convention later: naming, folder rules, and review tiers for product code.
- Whether the self-learning step may propose product changes is not decided.
- The PR that implements `plans/261231-1700-step2-backend-gate/` is not opened. `backend/` stays blocked until it merges.
