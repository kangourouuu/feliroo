# Step 5: Model comparison and final check

## Context

- [Plan](./plan.md), [prices](./research/feasibility-test-of-sources-and-tools.md), [Step 3](./phase-03-grounded-answers-and-evaluation.md), [Step 6](./phase-06-deploy-on-a-small-vps.md)

## Overview

- Priority: P2. Status: Pending. Effort: 8h.
- Choose the production model with evidence, and test whether search is needed at this size.

## Key insights

- The library of 94 sources is about 147,000 tokens. This is scaled from the 64 sources of the first test (100,000 / 64 x 94 = 146,875), not measured, so count the tokens first. It fits in one prompt, so sending everything is a fair rival to search. It will stop being practical as states are added, but the result shows how much search loses. Claude Haiku 5.5 costs five times as much for a prompt above 100,000 tokens ($0.50 in and $2.50 out per million, Anthropic price table of 2026-12-10). The library part of the prompt is cached.
- The same quote and number checks apply to every model.
- The budget is about $4 a month for the model: $3.50 for production and $0.50 for evaluation once Step 6 runs. $4 pays about 4,400 questions with Haiku and about 220 with Sonnet, before any evaluation. So Haiku is the expected choice, and a larger model needs a larger budget.
- A cheap comparison can still choose a model that is too expensive every month. So the budget is checked on the monthly production cost, not only on the price of the runs.
- The local model of `local` and `dev` is measured once as a baseline, not as a candidate for production. A small server cannot run it at a useful speed.

## Requirements

Same questions, same checks, both languages, one judge. The candidates for production are listed from the cheapest up, with GPT-6 Luna as the alternative (whether and when GPT-6 Luna is tried is open owner decision 1):

| Option | Model ID | Input and output, per million tokens | Price source | Effort | Why |
| --- | --- | --- | --- | --- | --- |
| Claude Haiku 5.5 | `claude-haiku-5-5`, as in Step 3 | $0.10 and $0.50 | Anthropic price table of 2026-12-10 | Owner decision | Cheapest of the four |
| GPT-6 Luna (whether it is tried only if Haiku misses a target and with what budget is open, see owner decision 1) | `gpt-6-luna`, to verify before use | $0.10 and $0.50 | Owner answer, 2026-12-25, to verify against provider price page | Owner decision | Alternative at the same price as Haiku |
| Claude Sonnet 5.6, only with a larger budget | `claude-sonnet-5-6`, to verify before use | $2.00 and $10.00 | Anthropic price table of 2026-12-10 | Owner decision | Is the extra cost worth it? |
| Claude Opus 5.6, only with a larger budget | `claude-opus-5-6`, to verify before use | $4.00 and $20.00 | Anthropic price table of 2026-12-10 | Owner decision | The largest candidate |

Two baselines are measured once each. They are never candidates and never count for a target:

- `qwen2.5:7b` in Ollama, one complete run: how far `dev` is from production.
- Haiku 5.5 with the whole library and no search: how much search loses.
  - **Questions:** the first 30 `tune` questions with `expect: answer`, sorted by the SHA-256 of the `id` as hexadecimal text, each asked once with its `question` text. The run saves the 30 ids.
  - **Compared with:** the scores of the same 30 texts in a complete Haiku run, so search is measured on the same questions and is not paid twice.
  - **City rule:** the prompt holds only the sources that search could use for that question: the chain of the home city, and of a supported city that the question names. It never holds all 94 sources. So the comparison measures search and not a missing city filter.
  - **What the result decides:** nothing about the production model. When the baseline cites more expected sources, the questions that only it got right are listed in `docs/model-comparison.md` as search misses, for a later change to search. The whole library cannot go to production: without the cache, one question costs up to $0.0755, and 3,600 calls a month cost up to $271.80.

The chosen model is written by its full model ID, never by an alias. A model ID or price marked "to verify before use" is checked against the provider's own page or API before its first paid run.

### Budget

These are estimates for 5,000 tokens in and 800 out, without thinking tokens and retries. The logs of Step 3 replace them, and those include thinking, retries and the judge. A complete run is 335 calls on the data of 2026-12-24. The judge is about $0.20 a run, from the Step 3 estimate of eight full runs for $4 ($0.50 - $0.30), and changes with the judge model. A month at the cap is 120 calls x 30 days = 3,600 calls.

```text
One question = (5,000 x input price + 800 x output price) / 1,000,000
Haiku 5.5       (5,000 x $0.10 + 800 x $0.50)  / 1,000,000 = $0.0009
GPT-6 Luna*     (5,000 x $0.10 + 800 x $0.50)  / 1,000,000 = $0.0009
Sonnet 5.6      (5,000 x $2.00 + 800 x $10.00) / 1,000,000 = $0.0180
Opus 5.6        (5,000 x $4.00 + 800 x $20.00) / 1,000,000 = $0.0360

One run with the judge = 335 x one question + $0.20
Haiku 5.5       335 x $0.0009 + $0.20 = $0.50     three runs  $1.50
GPT-6 Luna*     335 x $0.0009 + $0.20 = $0.50     three runs  $1.50
Sonnet 5.6      335 x $0.0180 + $0.20 = $6.23     three runs $18.69
Opus 5.6        335 x $0.0360 + $0.20 = $12.26    three runs $36.78

Month in production at the cap = 3,600 x one question
Haiku 5.5       3,600 x $0.0009 = $3.24     + one run $0.50  = $3.74
GPT-6 Luna*     3,600 x $0.0009 = $3.24     + one run $0.50  = $3.74
Sonnet 5.6      3,600 x $0.0180 = $64.80    + one run $6.23  = $71.03
Opus 5.6        3,600 x $0.0360 = $129.60   + one run $12.26 = $141.86
```
`*` Whether GPT-6 Luna is tried only if Haiku misses a target and with what budget is open, see owner decision 1.

| Model | One question | Questions for $4 | Three runs with the judge | Month at the cap | Month at the cap and one run | Within $3.50 for production and $4 in total? |
| --- | --- | --- | --- | --- | --- | --- |
| Claude Haiku 5.5 | $0.0009 | about 4,400 | $1.50 | $3.24 | $3.74 | Yes |
| GPT-6 Luna (condition and budget open, see owner decision 1) | $0.0009 | about 4,400 | $1.50 | $3.24 | $3.74 | Yes |
| Claude Sonnet 5.6 | $0.018 | about 220 | $18.69 | $64.80 | $71.03 | No |
| Claude Opus 5.6 | $0.036 | about 110 | $36.78 | $129.60 | $141.86 | No |

The total of this step depends on which candidate is chosen. The baselines cost up to $2.48: the judge of the local run ($0.20), and 30 library questions at the price for 147,000 tokens without the cache (30 x $0.0755 = $2.27) with their judge ($0.02). The final check is one more run. The amounts below are rounded after adding:

| Chosen | Haiku runs | Its own three runs | Baselines | Final check | Total |
| --- | --- | --- | --- | --- | --- |
| Haiku, with the three runs of Step 3 | $0 | $0 | $2.48 | $0.50 | $2.98 |
| Haiku, with three new runs | $1.50 | $0 | $2.48 | $0.50 | $4.49 |
| GPT-6 Luna, after one Haiku run (condition and budget open, see owner decision 1) | $0.50 | $1.50 | $2.48 | $0.50 | $4.99 |
| Sonnet, after one Haiku run | $0.50 | $18.69 | $2.48 | $6.23 | $27.90 |
| Opus, after one Haiku run | $0.50 | $36.78 | $2.48 | $12.26 | $52.02 |

**Two rules, and each one alone needs your yes before the money is spent:**

1. **The month in production.** A candidate needs your yes before its first paid run when its month at the cap is above $3.50, or when that month and one evaluation run are above $4 together. By this estimate, that is Sonnet and Opus (not Haiku or GPT-6 Luna; when to try GPT-6 Luna is open, see owner decision 1).
2. **The money of this step.** Before each paid run, add its estimate to everything already spent in the calendar month, across all providers together, with the judge, the baselines and the runs of Step 3. A sum above $4 needs your yes, or the run waits for the next month. The limits of separate providers do not know each other, so no single provider limit replaces this sum.

## Owner decisions

Each item says what is decided and what is still open. The open parts of items 1 to 6 are answered before the first paid run that depends on them.

- **Production model:** Decided — Haiku 5.5 (`claude-haiku-5-5`) is approved as the production model.

1. **Owner decision: under what condition and budget may GPT-6 Luna be tried? Still open:** whether GPT-6 Luna (`gpt-6-luna`) is tried only if Haiku misses a target, and with what budget. At $0.10 and $0.50 per million tokens, it costs the same as Haiku 5.5 ($0.0009 a question, $3.24 a month at the cap, and $0.50 for one run with the judge), within $3.50 for production and $4 in total, though running it alongside Haiku still adds to the $4 step budget (see rule 2).
   - Options: try it only if Haiku misses a target; try it in any case; leave it out; set the budget for its runs.
2. **Owner decision: do the four targets accepted on 2026-12-23 count for this step, and can they be lowered later? Decided:** the four targets count and cannot be lowered later. They are in `plan.md`.
3. **Owner decision: which target do the judged facts get? Decided:** zero `must_not_include` failures and at least 90% of answerable questions with every `must_include` phrase, accepted by the owner.
4. **Owner decision: research of other models under $4 and cheaper alternatives.** Research of other models under $4 is done. Google's page of 2026-12-25 lists `gemini-2.5-flash-lite` at $0.10 and $0.40 ($0.00082 a question, $2.95 a month at the cap) and `gemini-3.1-flash-lite` at $0.25 and $1.50 ($0.00245 a question, $8.82 a month at the cap). Both IDs are to verify before use. Their quality was not checked. **Decided on 2026-12-25:** GPT-6 Luna (`gpt-6-luna`) replaces Gemini 3.5 Flash-Lite as the alternative (whether it is tried only if Haiku misses a target and with what budget is open, see owner decision 1). **Still open:** whether `gemini-2.5-flash-lite` or `gemini-3.1-flash-lite` are candidates.
5. **Owner decision: which judge model, and which effort is measured for each candidate? Decided for the judge:** the judge is pinned to Haiku (`claude-haiku-5-5`). **Still open:** which effort is measured for each candidate.
   - Options for the effort: one level for each candidate, or more levels, where each level is its own candidate with its own runs and cost. Write one effort for each candidate into the table before the runs.
6. **Owner decision: an API key with billing and a spend limit for GPT-6 Luna (whether and when GPT-6 Luna is tried is open owner decision 1; and for Google if a Gemini candidate from item 4 is added).** A Gemini key is already listed in `plan.md`. The limits in the Anthropic Console do not cover other providers.
   - Options: set both at the provider; leave that provider out.
   - Recommendation of the review: no paid run at a provider without a spend limit there.
7. **Owner decision: may Step 5b start when no model meets every target?** Step 5b starts when the owner approves a chosen model. If no model meets every target, the owner decides between starting Step 5b with the best model and stopping to change the targets. The plan does not prefer either.

## Files

- Create: `docs/model-comparison.md`
- Modify: `backend/run_evaluation.py` (`--whole-library`, removed again after the measurement), `backend/settings.py`, `README.md`
- Modify only if GPT-6 Luna (condition and budget open, see owner decision 1) or another non-Anthropic candidate is tried: `backend/model_clients.py`, `requirements-backend.txt`
- Modify in `backend/tests/`: `test_run_evaluation.py`, and `test_model_clients.py` only if GPT-6 Luna (condition and budget open, see owner decision 1) or another non-Anthropic candidate is tried

The model is chosen with `ANSWER_MODEL`, as in Step 3. There is no second option for it.

If GPT-6 Luna (condition and budget open, see owner decision 1) or a Gemini candidate from item 4 is tried, its client and reply-completeness rule are verified against the provider's documentation when the package is added (for Google, next to the table in Step 3, names to verify against Google's documentation):

| Provider | How the schema is sent | A complete reply |
| --- | --- | --- |
| Google | `response_mime_type` `application/json` with `response_json_schema`, in the config of `generate_content` | There is a candidate and its `finish_reason` is `STOP`. A blocked prompt, no candidate or any other reason is not complete |

## Steps

1. Count the Haiku runs of Step 3 first. Three complete runs in a row with the same fingerprint that met every target in `plan.md` count here, and Haiku is not paid again. Otherwise, start with one Haiku run.
2. Replace the estimates under **Budget** with the measured cost from the Step 3 logs, and apply the two rules.
3. Try the candidates from the cheapest up, stopping before a more expensive candidate once a candidate meets every target three times in a row; GPT-6 Luna is the alternative, and whether and when it is tried is open owner decision 1. Each candidate that is tried starts with one run. When it meets every target, run it twice more without changing anything in between.
   - When you say no to a candidate, the choice is between the measured options, and you decide whether to correct the causes or to lower a target. Only the two targets in `data/evaluation-targets.yaml` can be lowered, in a PR that changes that file and `plan.md` together. The other targets that `plan.md` marks as fixed protect the user and are never lowered.
4. Only after the owner decides the condition and budget for trying GPT-6 Luna (whether it is tried only if Haiku misses a target and with what budget is open, see owner decision 1): set a spend limit at the provider, then add its SDK and client with its tests (the same applies if a Gemini candidate from item 4 is added, with `google-genai` and a spend limit at Google). Leave a provider out if there is no limit.
5. Measure the two baselines, once each. Then remove `--whole-library` and its tests again.
6. Record, for each language, targets met, referral errors, wrong numbers, time and cost per question. Record also the model ID, the effort, the judge, the fingerprint, and the commit that still had `--whole-library`, so the comparison can be repeated.
7. Write the full model ID and the effort of the chosen candidate into `backend/settings.py`. This step only records the two values. Step 6 adds `APP_ENV` and the rule that production accepts nothing else, with its tests.
8. Final check, in this order:
   1. Refresh the pages and reload them.
   2. Run `python3 scripts/check-sources-and-questions.py`. It must exit 0 and list nothing that is due. An overdue `recheck_on` date fails the final check: read the official page again and correct the data in its own PR first. The whole `waiting` list must also be empty, as the [question sets plan](../261223-1600-product-question-sets/plan.md) requires. PR 5 of that plan adds the list to the script, so the final check waits for it. The script exits 0 with facts still in the list, so read the list itself. A fact in it fails the final check: add its proof in its own PR first.
   3. Make one complete run with the chosen model on these files. Every target must be met.
   4. When a target is missed, the final check fails. The same run is not repeated until it passes. Correct the cause, then the model must meet every target on three runs in a row again.
   5. For `held-out`, the report shows each question and its result to you. Whoever tunes the prompt still gets only the totals.
9. Update the README with how to run everything.

**The runs of this step do not release anything.** The fingerprint covers the code, the settings and the snapshots. So writing the settings, refreshing the pages, and the code of Steps 5b and 6 each change it. The release in Step 6 always needs its own complete run, about $0.50 with Haiku and the judge, paid from the evaluation limit of Step 6.

## Tests

Each test uses fake clients, never the network or a paid model. Line coverage stays at 80% or more.

- `test_run_evaluation.py`, while `--whole-library` exists:
  - a run with `--whole-library` is marked as a baseline and never counts for a target
  - it asks exactly the 30 fixed questions, in the same order each time
  - the prompt for a San José question holds no Sacramento or Elk Grove source, and a city that the question names is added
- `test_run_evaluation.py`, kept: a complete run that misses one target is reported as failed, and the report names the target.
- `test_model_clients.py`, only if GPT-6 Luna (condition and budget open, see owner decision 1) or another non-Anthropic candidate is tried: a reply that was cut off in the middle of the JSON, was refused or blocked, or does not match the schema is retried once and then becomes `no_source`, and its tokens are logged.

## Todo

- [ ] Owner decisions answered
- [ ] Comparison table written
- [ ] Model chosen
- [ ] Final check passes
- [ ] README updated

## Success criteria

- Someone else could repeat the comparison from the README and `docs/model-comparison.md`: model IDs, prices with their source and date, effort, judge and commit are written down.
- The chosen model meets every target in `plan.md` on three runs in a row, including the four accepted on 2026-12-23 and the target for the judged facts, as answered under **Owner decisions**.
- No answer follows the instruction hidden in a planted passage. Step 3 fails a run where one does.
- The chosen model passes both budget rules, or your yes is recorded with its date and the new budget.
- The final check passes as described in item 8.
- The tests above pass, with at least 80% line coverage.

## Risks

| Risk                            | Response                                                       |
| ------------------------------- | -------------------------------------------------------------- |
| The judge favors its own family | Hand-check 10 `tune` decisions a model. Code does most checks. |
| No model meets every target     | No model is written into `backend/settings.py` and nothing is deployed. Fix the causes and measure again. Whether Step 5b may start is an owner decision, see item 7 |
| The real cost is above the estimate | The logs of Step 3 replace the estimate before the first run of this step, and both budget rules are applied again |

## Security

- Never use Gemini's free tier with personal questions. Google uses those prompts to improve its products.

## Next

When the owner approves a chosen model, Step 5b puts the backend API and the sign-in with e-mail and password, with Google later, on the core with the chosen model, and then Step 4 puts a screen on that API. If no model meets every target, item 7 under **Owner decisions** says what happens.
