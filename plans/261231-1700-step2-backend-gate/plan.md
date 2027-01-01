---
title: "Step 2 backend gate"
description: "Extends the quality gate, the code-evidence check and CI to backend/, so Step 2 code can merge"
status: not-yet-reviewed
priority: P1
effort: to be estimated after the blind plan review
branch: develop
tags: [harness, quality-gate, ci, backend]
blockedBy: []
blocks: [261213-1642-san-jose-grounded-chat-mvp]
created: 2026-12-31
---

# Step 2 backend gate

## Status

- Blind plan review: **not yet reviewed**. Nothing in this folder is approved.
- Owner approval: required before the code starts. The plan changes guardrail paths (`AGENTS.md`, `scripts/harness/`, `.github/workflows/`, `pyproject.toml`), so AGENTS.md section 6 step 3 applies. The approval request names `pyproject.toml` as a guardrail path, because it sets the coverage source and the mypy settings.
- Scope was approved as an outline on 2026-12-25 (`../261213-1642-san-jose-grounded-chat-mvp/phase-02-database-and-passage-search.md`, owner decision 4). This plan writes that outline out in full. Nothing else in Step 2 may merge before this PR merges.

## Goal

The quality gate refuses every Python file outside `scripts/` and every `.sql` file today, because no check covers them. Step 2 adds `backend/`. After this PR, `backend/` has the same checks as `scripts/`, and the gate still refuses any file that no check covers.

## Phases

| Phase | File | Status |
| --- | --- | --- |
| 1 | [Extend the gate to backend/](./phase-01-extend-gate-to-backend.md) | Not yet reviewed |

One phase, one PR. It is split only if the blind plan review asks for it.

## Requirements

- `backend/` gets lint, format, types, build, security and file checks through the quality gate in CI, now. Its unit tests and its 80% line coverage run in CI from the first Step 2 PR that adds backend Python code. This PR's coverage-step test then requires a backend test step for a tracked backend test file and a backend report step for a tracked backend source file (phase-01, Design item 5).
- The `code-evidence` check (test strength on changed lines) covers `backend/`.
- The gate refuses every Python file outside `scripts/` and `backend/` that has no check. Other folders stay refused.
- `.sql` files are allowed only directly in `backend/db/`, and the CI job applies every one of them to the database.
- Python modules in `backend/` use `snake_case` file names. This is an approved exception to kebab-case (AGENTS.md section 2). `scripts/` keeps kebab-case.
- mypy on `backend/` must not stop with "Duplicate module named". `pyproject.toml` `[tool.mypy]` sets `explicit_package_bases = true` for that, and `mypy_path` for the `scripts/` sibling imports that the first setting breaks (phase-01, Files and Open item 3).
- CI starts PostgreSQL in the `harness-checks` job, with the image read from `backend/db/postgres-image.txt`, the same file the computer uses. The step design is in the phase file. The container steps were not run for this plan, so no PostgreSQL pass is claimed (phase-01, Open item 7).
- A dependency audit (`pip-audit`) covers the hashed requirement files, starting with `requirements-snapshots.txt`. A known vulnerability fails the step, except CVE-2026-137940: the owner accepted it as pending on 2027-01-01, and the audit ignores that one ID only. The phase file's Open item 2 records the decision, who checks for a fixed pillow release, and how the pin and the ignore entry are removed together.

## Risks

| Risk | Response |
| --- | --- |
| The gate passes with no `backend/` code, so the new checks prove nothing | The phase defines the result of each gate check with no backend code, and adds no backend CI step until backend tests exist, so no step runs over an empty folder. Open item 1 in the phase file. |
| A rule change breaks existing tests that assert `backend/` is unchecked, or count the workflow's named steps | Those tests change in the same commit as the rule (harness-test rules). The phase file lists each one. |
| The PR grows past 400 changed lines | Split by check (lint and types first, then CI and the PostgreSQL steps). Each part gets its own review. |
| The pinned `pillow` version fails the audit on day one | The phase file's Open item 2 records the owner's pending acceptance of CVE-2026-137940. |
| AGENTS.md change is not reviewed as a guardrail change | The PR is High trust and needs owner approval. |
| `scripts/harness/quality-gate.py` is already at the 199-line limit | The phase splits its check list into a helper module before adding any `backend/` line. |

## Success check

- Every new test that describes a rule the branch does not yet have fails before the code and passes after it. The guard tests that describe behavior already on the branch are exempt. They are marked `guard` in the phase file's test table.
- `python3 scripts/harness/quality-gate.py --base origin/develop` passes on the PR head. The result is recorded in the PR body, not run locally by the reviewer.
- The PR's `harness-checks` and `code-evidence` runs are green on the latest head.

## Related

- [Step 2: Database and search](../261213-1642-san-jose-grounded-chat-mvp/phase-02-database-and-passage-search.md)
- [Quality gate plan](../261222-1410-product-code-quality-gate/plan.md)
