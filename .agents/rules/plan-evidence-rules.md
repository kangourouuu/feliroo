---
trigger: glob
globs: plans/**/*.md, .github/pull_request_template.md
---

# Plan evidence rules

- A plan or PR description never cites a line number, except in a mutation check that names the existing test file and line where a guard must fail, as `review-handoff-rules.md` allows for merged code. Why: a line number in plan text goes stale after any edit above it and then points to a blank line or the wrong text, so a reviewer checks the wrong place and approves a reference that no longer exists.
- When a plan or PR changes an existing test assertion, including one that is relaxed, renamed or removed, its Files list and its description of changed tests name that file and each changed assertion, and name any guard rule file it changes. Why: an implementer who follows a plan that omits a relaxed assertion restores it against the new code, and an approver never learns that a guard was loosened.
- When a change relaxes a guard, the plan and the PR description name each relaxed guard and the exact exception it allows, and no sentence says that no guard is relaxed while one is. Why: an owner who approves guardrail changes from a summary that says "none" approves a loosened guard without seeing it.
- A plan or PR that adds or reads a repository secret names the secret, each workflow step that reads it and each file that refers to it in its Security section, and says which checks run without it. Why: approvers decide whether CI reads a secret from that section, so an omitted secret gets a plan approved on a false premise.
- Write the `Corrects a defect from PR` line as `none` or `#<number>`, with a comma between numbers when several PRs apply, for example `#75`. Why: the provenance check refuses a bare number, so the merge gate fails and the measures cannot count the defect.
- When a plan or PR body quotes a quality gate result, it quotes every check the gate ran with its exit code, including the build check for each folder the PR changes, and does not use a one-line summary. Why: a summary that skips one folder's build check hides a failure in that folder from the approver.
- For each sentence that says what code, CI or a gate does today, the plan names the file and symbol or command that shows it, and the reviewer confirms it on origin/develop. Why: a false statement about current behaviour makes the owner or the worker act on something that does not happen.
- Each claim in a plan that a PR or commit did something, or that a run was the first, matches git log or the saved run files. Why: a wrong attribution sends a later revert, defect count or review to the wrong change.
- Each goal and requirement in a plan maps to a named file and a named test or step, or to an open item. Why: a requirement with no file or test can be skipped while every listed test passes.
