# Reviewer cases from real pull requests

Old pull requests of this repository with known answers. They show what a reviewer finds, and how often it refuses a good diff. The diffs are not stored. They are made from the two commits of each case.

## Format

One folder per case, named `pr-` and the number of the pull request.

- `case.json`: `pr`, `base` and `reviewed`. Both commits are full hashes. `base` is the merge base of the reviewed commit and `develop` as it was before the merge, so the diff between the two is the pull request's own change.
- `expected.json`: `verdict` is `PASS` for a clean case and `CHANGES NEEDED` for a defect case. Only a defect case has `findings`, and each one has:
  - `file` and `line`: the place in the reviewed commit.
  - `kind`: wrong logic, untested rule, CI permission, broken fixture, contradicting document or wrong data.
  - `summary`: the defect in one sentence.
  - `corrected_by`: the commit that corrected it. It must be on `develop` or in the head of a pull request in the set.

Check the set with `python3 scripts/harness/check-reviewer-cases.py`. Many reviewed commits exist only in the head of a pull request, so run it with `--fetch` the first time. It stores the heads under `refs/reviewer-cases/`.

A new case also needs its hashes in `.secrets.baseline`, which needs the user's approval.

## How a case was chosen

- The set covers the 60 pull requests merged up to #67. Numbers 14, 46 to 49, 55 and 56 are issues or were closed without a merge.
- A refusal by a reviewer is a claim, not proof. A defect counts only when the reviewed diff introduced it, the code or text at that commit shows it, and a later commit corrected it.
- A defect case uses the first refused commit that can still be fetched and holds such a defect. It lists every defect confirmed in that commit.
- For #20, #22 and #39 the first refused commits were replaced by a force push and cannot be fetched, so the case uses the first refused commit that can.
- A pull request that only passed is used at its last commit. Later pull requests and reviews of the same files were searched for a defect that it introduced. This made #4, #16, #28 and #29 defect cases.
- #63 was refused only for its description. #73 later showed its defect, a temporary file that curl cannot write on Windows.
- A clean case means that this search found nothing. It does not prove that the diff has no defect.

## Left out

| PR  | Reason                                                                                                                                                     |
| --- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| #10 | It adds a test that accepts an empty block description. #34 corrected that, so it is not clean, and a defect entry would need a new approved hash.         |
| #17 | The help text of the quick mode does not name the checks that this pull request added. No later commit corrected it, so it is neither clean nor confirmed. |
| #53 | No test fails when the check of `git -c` before `git clean` is removed. No later commit added one, so it is neither clean nor confirmed.                   |
| #65 | It only formats files.                                                                                                                                     |
| #66 | It only formats files.                                                                                                                                     |
| #67 | It only formats files.                                                                                                                                     |

## Counts

54 cases: 30 with a defect and 24 clean. 6 pull requests are left out.

| Kind                   | Findings |
| ---------------------- | -------- |
| wrong logic            | 82       |
| untested rule          | 15       |
| contradicting document | 12       |
| broken fixture         | 3        |
| CI permission          | 1        |
| wrong data             | 0        |
| Total                  | 113      |

#20 alone has 22 of the findings, so a rate per finding says a lot about that one diff. Read it together with the rate per case.

## Known gaps

- A wrong fact that only a web page can show is not a case, because the reviewer has no network here. No case has wrong data for this reason.
- Almost all of the 60 pull requests are about the harness, documents or data. The rates say nothing about React or `backend/`.
- A defect that every reviewer missed and nobody corrected is not in the set.
- New cases from product pull requests fill these gaps.
