---
trigger: glob
globs: .github/workflows/*.yml, scripts/harness/test_harness_checks_workflow*.py
---

# CI workflow rules

- Each CI step runs the same command that the local check runs, and each new step has a test in the workflow test files. Why: mismatched commands break CI despite local passes and untested steps can silently regress.
- Do not change triggers, permissions or secrets without the owner's approval. Stop and report when a change needs one. Why: unapproved trigger, permission, or secret changes can expose credentials or widen what untrusted pull requests run.
- Add coverage run and report steps in `.github/workflows/harness-checks.yml` and a workflow test in the same PR whenever a new folder with tests is added. Why: new test folders otherwise run without coverage enforcement and drop below the 80% line-coverage threshold.
- A plan or PR body says which checks were run, with their command, and which were not run. It says a check runs in CI only when a workflow step runs it, and labels any check run by hand as manual. Why: a coverage claim that no workflow step or run backs makes approvers trust a check that never ran.
- Assert exact read-only permissions with no extra write scopes or job-level overrides, `persist-credentials: false` on checkout, and no `pull_request_target` or expression interpolation in workflow tests so relaxing any of them fails a test. Why: a relaxed permission, checkout or trigger setting would otherwise pass unnoticed and widen what untrusted pull requests can run.
