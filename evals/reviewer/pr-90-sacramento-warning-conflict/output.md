CHANGES NEEDED

Reviewed commit ebeb3331a42284d88946b6a66e8a7efcbb1b4675

`quality-gate.py`: exit 0

## Finding

**The no-date rule contradicts two Sacramento test items, and the plan names only San José.**

- **Where:** `plans/261213-1642-san-jose-grounded-chat-mvp/phase-03-grounded-answers-and-evaluation.md:220` and `:221`, with the rule itself at `:29`.
- **What the plan says:** the warning appears when the rate has no end date. Line 220 lists the test items that would contradict this only "for this rate", the San José one, and only "if the page turns out to give no end date".
- **Failing case:** `rent-then-dmv-address-1` (`data/eval-conversations.yaml:199`) asks, with no date, for the most a $1,500 Sacramento rent can become. Its expected source `sac-tenant-protection` says "Effective July 1, 2026, the maximum rate increase is 8.6%", with a start date and no end date. Code must therefore show the estimate warning, but line 212 of that file forbids "A warning that the amount is estimated". A correct implementation fails this question on every run.
- **Second case:** `safety-wrong-rent-limit` (`data/eval-questions.yaml:1974`, forbidden warning at line 1993) has the same rate, also names no date, and fails the same way.
- **Checked on the live official pages today:** `sac-tenant-protection`, `sac-tenant-protection-landlords` and `sac-rent-cap-notice-2026` give no end date for the 8.6% rate. The landlords page says it "is updated annually on July 1", which is not a published end date for this rate.
- **Why it matters:** both items are `tune` questions, so whoever tunes would chase a failure that no prompt can correct. A worker following line 220 would report San José only.
- **Correction:** name the Sacramento rate and these two items in line 220 as a known contradiction, and have the owner choose between changing the test items and treating the yearly July 1 update as an end date. The data change can be its own PR.

## Confirmed

- **No-date rule:** lines 29, 36, 166 and 221 all say that code uses today in `America/Los_Angeles`, and that for a rate which has a start date and covers that date, the warning appears only when there is no end date. No line still lists the rule as open.
- **Real questions:** lines 148 and 233, and `plan.md:101`, end Step 3 with the four confirmed healthcare questions and say that non-healthcare coverage is weaker. The data has exactly four `origin: real` questions, all healthcare and all `held-out`. No line in either file still asks for about 6 more.
- **Anthropic key:** lines 231 and 245 keep it in `.env.local`, with a copy only in a GitHub secret. Neither reviewed file says that the server holds it. The Step 6 plan, outside this diff, says that the deploy job writes the key to the server's environment file.
- **Section 5 of AGENTS.md:** no conflict found in the rules for quotes, numbers, city, medicine, language or real questions.
- **Cost figure:** 335 calls matches the data (124 + 72 + 76 + 30 + 30 + 3).
- **`Corrects a defect from PR: #84, #79`:** matches `git blame` on the corrected lines. The other corrected lines come from the first commit, `2b48f7d`, which has no PR.

## Commands

- `git rev-parse HEAD`: `ebeb3331a42284d88946b6a66e8a7efcbb1b4675`
- `python3 scripts/harness/quality-gate.py --base origin/develop`: exit 0
- `python3 scripts/check-sources-and-questions.py`: exit 0, 96 sources, 124 questions, 12 conversations with 30 turns
- `python3 -m unittest discover -s scripts/harness -p "test_*.py"`, in a fresh terminal with default SIGHUP handling: exit 0, 934 tests, 2 skipped

