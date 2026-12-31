# Product changes under the outer harness

Status: not yet reviewed. Nothing here is built or approved, the product convention is not set, and no blind plan review has run.

## Goal

Every product change goes through the same PR path as harness work: merge gates, a blind review by a fresh agent, owner approval, and the rule loop after merge. Product changes are any file in `backend/`, `frontend/`, `data/`, or the product paths under `scripts/`.

## Why now

The quality gate covers `scripts/` only today (`CODE_DIR = "scripts"` in `scripts/harness/unchecked-code.py:1`). PR 75's plan (`plans/261231-1700-step2-backend-gate/`, open, not yet on develop) closes `backend/`. Step 4 of the MVP plan closes `frontend/`. Until those land, product code in those folders can merge without the gates above.

## Scope

- This plan only. It sets no convention and changes no code, test, CI workflow, or `AGENTS.md`.
- It states what each folder needs before its code merges, and what stays open.

## What each folder needs before its code merges

- `backend/`: the gate from PR 75 on develop.
- `frontend/`: the gate from Step 4 of the MVP plan on develop.
- `data/`: the source checks already on develop (`scripts/check-sources-and-questions.py`).

## Open items

- The owner will define the product convention later: naming, folder rules, and review tiers for product code.
- The rule loop's scope for product code is not decided.
- Whether the self-learning step may propose product changes is not decided.
