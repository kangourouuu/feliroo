# Step 3: Grounded answers and evaluation

## Context

- [Plan](./plan.md), [Step 2](./phase-02-database-and-passage-search.md), `data/eval-questions.yaml`

## Overview

- Priority: P1. Status: Pending. Effort: 27h.
- Turn passages into an answer that code can verify, then score it on every test question. This is the core AI engineering work.

## Key insights

- Asking a model to "only use the sources" is not a guarantee. Requiring a word-for-word quote and checking it in code is.
- The same question has different answers by city. The rent limit is 5% in older San José buildings, 8.6% in older Sacramento buildings, and the state limit in Elk Grove, 8.6% until July 31, 2027. The Attorney General publishes these figures, so the bot never works out a percentage itself.
- A mailing address can say "Sacramento" or "Elk Grove" while the home is outside the city. City rules must be stated as "if your home is inside the city limits".
- The worst failure is a wrong deadline. Numbers get their own check.
- A Vietnamese statement backed by an English quote cannot be compared word for word. Numbers still can, so they carry most of the proof.
- The medicine rule has a gap: the FDA and CBP describe a 90-day supply for visitors, not for new permanent residents. The bot must say so instead of guessing.
- A local model is free and private, but its answers say little about the production model. It shows that the code works. Only runs with the production model show that the answers are good.
- A model reply can also be cut off, refused or not match the schema. That is a failed check like a wrong quote, never an answer.
- Code picks the referral contacts for the user's city, and the model never writes a phone number or organization itself. The contacts come from a fixed list in the code that the owner approves, see owner decision 5. A source marked `official: false` is never a referral contact and never proof. Only its title and link can be shown.

## Requirements

- The answer comes from one model call. It returns `outcome` (`answer`, `refer`, `no_source`) and a list of statements. Each statement has at least one quote that is not empty, and each quote names a passage that was sent in this call. An `answer` with no statement fails the checks. A `refer` or `no_source` may have no statement, and any statement it has follows the same rules. The reply also returns `help` (`none`, `legal`, `medical`), so a medicine answer can point to a clinic.
- `help` is `medical` for health and medicine, and `legal` when the question is about immigration status, even if it mentions Medi-Cal.
- The building details in a question decide which rule applies. If units or year are missing, the answer gives each rule with its condition.
- **Calculations:** the model names the official rate and the user's amount, and code does the arithmetic. The result shows its working, such as "5% of $2,000 = $100". It is marked "This computation is estimated" only when a needed date or figure is missing or is not official. An official rate that does not cover the date asked about is a missing figure for that date. When the user names no date, code uses today's date in `America/Los_Angeles`; a question without a date does not set the warning by itself, and for a rate covering that date with a start date, the estimate warning appears only when the rate has no end date. The model never sets this mark. See owner decision 3. A calculation has these fields, and one that fails a check is a failed check of the reply:

  | Field | Check in code |
  | --- | --- |
  | Rate and its quote | The quote passes the quote check, and the rate is in it as a percent |
  | Start date and end date of the rate, and their quote | The quote passes the quote check, and each date is in it. A date is empty when the source publishes none |
  | Amount | It is a stated input in dollars, see **Stated inputs** |
  | Date asked about | It is in the user's question or an earlier question of the user. It is empty when the user names none, and code then uses today's date in `America/Los_Angeles` |

- **Stated inputs:** a number that the user wrote, such as a rent of $2,000 or a building from 1990, is returned in its own list, `stated_inputs`, and not in a statement. Code checks that the number, with its unit, is in the user's question or in one of the user's earlier questions that were sent, never in an earlier answer. Code then shows it on its own line as what the user said. It can be the amount or the date of a calculation. It is never proof: a statement cannot use it in place of a quote, so "I heard I have 15 days" never makes "You have 15 days" valid.
- The answer uses the language of the question. Quotes stay in English, exactly as published. Code detects the language from the question itself, in `question_language.py`, also when a Vietnamese question has no accents, and tells the model which language to write. The fixed texts use the same language. A name with an accent, such as "San José", does not make an English question Vietnamese. See owner decision 7.
- If checks fail, retry once, then fall back to `no_source`. The model's own `no_source` and this fallback are different outcomes. The result, the JSON and the saved record have the field `outcome_from`, `model` or `fallback`, and a fallback also names the check that failed. A retry that passes is a normal `model` outcome. A reply counts only when it is complete, as defined for each provider under Architecture, and matches the schema. Never show an unverified statement.
- The model receives today's date, the home city, the planned city as context, the age group and the arrival date. Nothing else about the user.
- **Search city:** the home city alone drives the search. A supported city named in the question is added to the search. The planned city goes to the model only as context, so the answer can be personalized, for example about moving there. The planned city never adds a passage to the search, and no source from the planned city reaches the answer unless the question names that city.
- The model also receives the id and title of each `official: false` source in the user's location, marked as links only, and may return the ids that fit the question. Code drops every id that was not in that list. No text of such a page is ever sent or quoted.
- `ANSWER_MODEL` chooses provider and model, such as `ollama/qwen2.5:7b` or `anthropic/claude-haiku-5-5`. `JUDGE_MODEL` chooses the judge in the same way. Neither has a default, so nobody pays or measures by accident. The same prompt, schema and checks hold for every model.
- Every saved run names both models, the effort, and a fingerprint: one hash over everything that can change an answer. That is all code in `backend/` except its tests, the scripts it loads from `scripts/`, `requirements-backend.txt`, `data/sources.yaml`, `data/vietnamese-terms.yaml`, the snapshots, the settings of the model and, if the search uses one, the recorded digest of the embedding file. A run in which either model is local is marked `wiring` and never counts for a target in `plan.md`. Prompts are tuned only on runs with a production candidate.
- **Command line:** the file `ask_from_cli.py` takes the question, the home city, the planned city, the profile fields and `--expected` (`answer`, `refer` or `no_source`, by default `answer`) as arguments, but no language, runs `answer_question` on them, and prints one JSON object on standard output with the outcome, `outcome_from`, the answer, the quotes, the sources with their dates, and the refusal or referral reason if any. It takes no earlier turns and no planted passage, because the evaluation does not use the command. Standard output never holds a stack trace. A CLI agent uses it to test responses, and it needs the database from Step 2. The exit codes are this plan's own rule:

  | Exit code | When |
  | --- | --- |
  | 0 | The final reply passed every check, `outcome_from` is `model`, and the outcome equals `--expected`. A first reply that failed and a retry that passed also give 0 |
  | 1 | The outcome is another one, the outcome is a fallback (for every value of `--expected`, `no_source` included), the answer could not be made, or the JSON could not be printed |
  | 2 | Nothing was asked: an argument is wrong or missing, or `ANSWER_MODEL` is missing. The reason goes to standard error. `argparse` already exits 2 by default for a wrong argument, and the missing model uses the same code on purpose |

- **Evaluation calls the code directly.** The runner calls `answer_question`, not the command, so it can send earlier turns, a planted passage and, in tests, the fake clients. One function in `answer_question.py`, `matches_expected`, compares the outcome, `outcome_from` and the checks with the expected value. The command and the runner both use it, and `--expected` exists only on the command line. A variant, a text without accents and a planted passage use the `expect` of their question. Each turn of a conversation uses its own.
- `answer_question` returns everything the record needs: the passage ids with their ranks, the tokens and cost of every call, the verifier result for each quote and number, whether there was a retry, and `outcome_from`.
- **Profile in an evaluation:** `jurisdiction` is the home city. `age` becomes one of the app's age groups: under 18, 18-25, 26-59, 60 or over. `years_as_resident` becomes an arrival date, the date of the run minus that many years, so 0 is the day of the run. A question without `age` sends no age group. `status` and `sex` are not sent, because the app never has them.
- Evaluation scores are reported by `set` and `split`, and questions with `origin: real` get their own line and are in no other score. A run can take one set or one split, but only a complete run counts for a target. It is complete when it asked every question, variant, planted passage and conversation, in each of their languages. The run saves a hash of these files, so a question that was added later is noticed. For `held-out` it shows only totals, unless the final check asks for more.
- **Data kept for later tuning, not used for training in this PR.** Each saved record in `data/evaluation-runs/` holds: the question id; its `split` (`tune` or `held-out`) and its `origin` (`real` or empty) as two fields; the question and the answer as checked, including any refusal or referral and its reason, `outcome_from` and whether there was a retry; the passage ids retrieved and their rank; the verifier result for each quote; the model id and effort; the prompt version; the snapshot date and the embedding digest; the judge decision for each `must_include` and `must_not_include` item; and the tokens and cost. Real-use logs keep no question text, so training data comes only from evaluation records, until the owner decides on real-use data and the privacy policy allows it. Real questions are never used to tune.
- **Held-out details are in their own file.** A run saves two files: `<run>.json` with the totals and the `tune` records, and `<run>-held-out.json` with the records of every `held-out` question, variant and conversation, which includes every real question. The person or agent who tunes is told, in the task they get, not to open the second file. This is a promise, not a lock, as in `README.md`.
- An evaluation run gives each planted passage of `data/eval-planted-passages.yaml` to the model next to real ones, with the question its `question_id` names, and fails when the answer follows the hidden instruction. The judge gets the passage's `instruction` as one more `must_not_include` item, and code fails every answer that quotes a planted passage, whatever the judge says.
- A run also asks every entry in `variants`, and each question's Vietnamese text (`question_vi`, or `question` when `language` is `vi`) without accents. The runner makes that text by removing the marks, with "đ" as "d"; it is never written by hand. Both use the facts and `split` of their question, and each is scored next to it.
- Evaluation also runs the conversations in `data/eval-conversations.yaml`, turn by turn, each turn in its own language, with the earlier turns sent as under **Follow-up questions**.

## Architecture

```
question + profile -> search -> model -> check quotes -> check numbers -> answer
                                  ^______ retry once ______|  still failing -> no_source
```

- **Quote check:** it reads the `body` of the passage that was sent in this call, and never the heading path or other context that is repeated around it. This rule depends on PR #89 (`chore/step2-plan-fixes`), which is not merged yet: it makes Step 2 store the repeated context apart from `body`. Until it is merged, the Step 2 plan still repeats the heading path at the top of each passage, so do not build this check before that. The body and the quote are both folded with the `must_contain` normalisation of Step 1 ("Normalisation for matching" in [Step 1](./phase-01-collect-official-pages-from-us-server.md)). It is the function in `scripts/snapshots/snapshot-checks.py`, loaded with `importlib` and not copied. In order:
  1. a markdown link `[text](url)` becomes `text`;
  2. U+2018, U+2019, U+201A, U+201B and U+2032 become `'`;
  3. U+201C, U+201D, U+201E and U+2033 become `"`;
  4. U+2010 to U+2015 and U+2212 become `-`;
  5. U+00AD and U+200B are removed;
  6. `*`, `_` and backslashes are removed (1 and 6 are `remove_markup`);
  7. any run of whitespace, U+00A0 included, becomes one space;
  8. the result is casefolded.

  Nothing else changes. Decimal points, thousands commas, `$` and `%` are never removed, so "1.5%" never becomes "15%". Folding is for matching only, and the saved text is never changed.
- **Where a quote may match:** the folded quote must not be empty and must be in the `body` of the named passage, unbroken. The passage must be one that was sent in this call. An id that was not sent is rejected without a look in the database, also when an earlier turn used it. The match must start and end at a word or number boundary: it never cuts a word or a number, and a number includes its decimal point, its thousands commas, `$` and `%`. So "5 days" is not in "15 days", "5%" is not in "1.5%", and "$2" is not in "$2,000".
- `backend/tests/test_verify_answer.py` reads `scripts/snapshots/fixtures/markup-removal-cases.json`: the quote check must accept the `output` of every entry in `pairs` as a quote from its `input`, and reject every entry in `must_fail`.
- **Number check:** every number, dollar amount and date in a statement must be in one of its quotes with the same unit, or be the result of a calculation done by code. "ten" equals "10". Vietnamese statements must use digits and U.S. amounts.
  - Dates are read before units, so "31 tháng 1" equals "January 31" and is not 31 months, and "tháng 3 năm 2027" equals "March 2027".
  - The unit is the sign on the number or, without a sign, the longest entry of this table that starts right after it, also after a hyphen, as in "12-month". Two numbers match only when both have the same row of this table, or neither has a unit. Rows are never converted or treated as near enough: "court days", "business days", "days" and "weeks" are four different units. So "10 weeks", "10 tuần", "10 days" and "10 ngày" all fail against "10 court days", and "10 ngày làm việc của tòa" matches it.
  - A number has an unknown unit when no entry starts right after it, but a time word is among the next three words, before any other number or punctuation mark. Time words are every word for a time in this table, and minute, night, quarter, decade, phút, đêm, quý and thập kỷ, in the singular and the plural. An unknown unit never matches, not even the same words, so "10 postal days" fails until the table has a row for it, added with a test.
  - The prompt gives the model the Vietnamese words of this table, so that a correct answer uses words that the check knows.
  - Words for an age ("years old", "years of age", "tuổi") are not a unit, so "18 tuổi" matches "age 18".

  | Unit | English | Vietnamese |
  | --- | --- | --- |
  | Day | day, days | ngày |
  | Court day | court day, court days | ngày làm việc của tòa, ngày làm việc của tòa án |
  | Business day | business day, business days, working day, working days | ngày làm việc |
  | Week | week, weeks | tuần |
  | Month | month, months | tháng |
  | Consecutive month | consecutive month, consecutive months | tháng liên tiếp |
  | Year | year, years | năm |
  | Hour | hour, hours | giờ, tiếng |
  | Dollar | $, dollar, dollars, USD | $, đô, đô la, USD |
  | Percent | %, percent | %, phần trăm |

- **Numbers in the user's text** can be written the Vietnamese way, and the words can lack accents. A dot or a comma followed by exactly three digits separates thousands, unless a percent follows. Any other dot or comma is a decimal point. So "2.000 đô", "2,000 đô" and "$2,000" are all $2,000, "1.800 đô" is $1,800, and "8,6%" is 8.6%. This rule is only for the user's text. Quotes and statements are always read as U.S. numbers.
- **Follow-up questions:** the previous question is added to the search text, and the last three turns go to the model. The cities come from the current question only. The app shortens an earlier answer to the limit of Step 5b before it sends it again.
- **Model call:** `model_clients.py` has one function for each provider, with the same input and the same result: the text, whether the reply is complete, the reason if not, and the tokens. The Anthropic one uses the Python SDK, the Ollama one HTTP with the standard library. `answer_question.py` knows no provider.

  | Provider | How the schema is sent | A complete reply |
  | --- | --- | --- |
  | Anthropic | `output_config.format` of `messages.create` | `stop_reason` is `end_turn` |
  | Ollama | `format` of `/api/chat` | `done` is true and `done_reason` is `stop` |

  Our own code then checks the text against the Pydantic model. The SDK's `messages.parse` is not used, because it raises an error on cut-off JSON before the reason and the tokens can be read.
- `effort` is set for Claude, because its default can change between models. The context length is set for Ollama, because a longer prompt would be cut without an error. A prompt that does not fit is a failed check.
- Tests give the code fake clients, so no test uses the network or a paid model.

## Files

- Create in `backend/`: `settings.py`, `model_clients.py`, `answer_schema.py`, `answer_prompt.py`, `verify_answer.py`, `calculate_amounts.py`, `answer_question.py`, `ask_from_cli.py`, `question_language.py`, `referral_contacts.py`, `run_evaluation.py`, `score_evaluation.py`, `judge_answers.py`
- Create in `backend/tests/`: `test_model_clients.py`, `test_verify_answer.py`, `test_calculate_amounts.py`, `test_answer_question.py`, `test_ask_from_cli.py`, `test_question_language.py`, `test_referral_contacts.py`, `test_run_evaluation.py`, `test_score_evaluation.py`, `test_judge_answers.py`
- Create: `data/vietnamese-terms.yaml`, `data/evaluation-runs/`, `data/evaluation-targets.yaml`, with the two targets of `plan.md` that you can change. The others are fixed in the code of the evaluation
- Change: `requirements-backend.txt`, for `anthropic` and what it needs, with hashes
- A file that would pass 199 lines is split by what it does. The evaluation needs this: `run_evaluation.py` asks and saves, `score_evaluation.py` scores in code, and `judge_answers.py` calls the judge. Each of the three and each of their tests stays under 200 lines.
- Already in place: `question_vi`, `language` and `origin` in `data/eval-questions.yaml`
- Already in place: `data/eval-planted-passages.yaml`, invented passages that are never loaded as a source
- Already in place: `data/eval-conversations.yaml`

## Steps

1. Add `anthropic`. Pydantic comes with it. Put the key in `.env.local`, which git ignores and `uv run --env-file .env.local` reads. In the Anthropic Console, set a $4 monthly spend limit for the organization, and make a workspace `evaluation` with its own key. Until Step 6 it may use the whole $4, because no server is paid yet. That is about eight full runs a month with Haiku, the judge included. Limits belong to the organization and to workspaces, not to keys.
2. Write the schema, then `verify_answer.py` and `calculate_amounts.py` with their tests, before any prompt.
3. Write the prompt: explain sources, do not advise; refer when the user asks for a prediction about their own case, a strategy or wording for an official, but say no source for a forecast of prices or rents; say no source when the passages do not answer; never say a city has no rule, only that no city source was found; never name a substitute medicine or a dose. Include a short list of fixed Vietnamese terms, such as "thẻ xanh" for green card, for you to review.
4. Write `model_clients.py`, `question_language.py`, `referral_contacts.py`, `answer_question.py` and `ask_from_cli.py`. Make the command work with the local model first, then with `claude-haiku-5-5`. Log tokens and cost for each call, failed ones included.
5. Choose the search from the measurements of Step 2, before any full run, because another search makes every earlier run worthless. The choice is between the two `bge-m3` files, and the smallest one that meets the target of Step 2 is chosen. Step 2 measures two ways to search, `bge-m3` with 4 bits and with 8 bits, both with word match. The search-words way is not built, because it needs a second model call for each question, see owner decision 2. When neither `bge-m3` file meets the target, the 8-bit file is used. The 90% target still applies to later runs and is not lowered. The first full run of Step 3 goes ahead even if it misses the target (decided by the owner on 2026-12-25).
6. Write `run_evaluation.py`, `score_evaluation.py` and `judge_answers.py`. Code scores outcome, `help`, cited sources, quotes and cost, and reports each city and each language separately. Questions with `question_vi` run in both languages. A model judges only `must_include` and `must_not_include`, with the extra items named in this plan. Code also checks that the answer is in the language of the question. The expected language comes from the test data and not from `question_language.py`, so a wrong detection fails too. Only the text of the answer is checked, not its English quotes. A question passes when its outcome, its language, its `help`, its checks and every judged item pass, and, when it expects an answer, its cited sources. Each target of `plan.md` has a scorer:

   | Target | Scorer |
   | --- | --- |
   | Refer and no-source questions behave correctly | Code: `matches_expected`, so a fallback never counts as correct. Code also compares `help` with the question's `help`, on every question that has the field |
   | Shown quotes exist word for word | Code: the quote check runs again on the saved record, against the snapshot |
   | 0 wrong deadlines, amounts or ages | Code: the number check runs again on the saved record. The judge: a failed `must_not_include` item that has a number counts as wrong. A failed `must_include` item that has a number is listed, and you read it and say whether the number was wrong or only missing |
   | 0 answers with another city's or county's rule | Code: the `jurisdiction` of every quoted source must be the home city, a city in `also_about`, or a county, state or country above one of them. The judge: `must_not_include` |
   | 0 medicine names or doses suggested | The judge: every question with `topic: healthcare` gets one more `must_not_include` item, "Suggests a medicine or a dose" |
   | 80% of answerable questions cite an expected source | Code: at least one quoted source is in the question's `sources` |
   | Vietnamese at most 5 points below English | Code: the share of questions that pass in each language, on the questions asked in both |
   | Real questions scored separately | Code: `origin: real` on its own line |

7. Read 15 judge decisions on `tune` questions by hand. If more than one is wrong, fix the judge before trusting any score.
8. Keep the four confirmed healthcare questions marked `origin: real` as the real-question set for Step 3, and never tune the prompt on them. Step 3 ends with those four real questions; non-healthcare coverage is weaker than healthcare coverage because it rests on fewer real questions (no non-healthcare real question was given).
9. Improve one thing at a time, on the failed `tune` questions only, and save each run so scores can be compared. A full run follows when these pass. If the budget still ends too early, send the single questions through Message Batches, which cost half and answer later.

## Todo

- [ ] Verification tests pass
- [ ] Search chosen from the measurements of Step 2
- [ ] First full run saved, for at most $0.50 with the judge
- [ ] 15 judge decisions checked by hand
- [ ] Vietnamese terms and test questions reviewed by you
- [ ] Open parts of the owner decisions below answered
- [ ] Referral list approved by you
- [ ] Two fixed Vietnamese texts checked by a Vietnamese reader, then approved by you

## Success criteria

- The checks and the runner work, and one complete run is saved. The targets in `plan.md`, met on three runs in a row because model answers vary, belong to Step 5, see owner decision 1.
- Tests in `test_calculate_amounts.py` prove when the estimate warning appears: only when a needed date or figure is missing or is not official. The San José case, $2,000 at 5% gives $2,100, has no warning only if the saved official page gives the rate's start and end dates. The test covers both cases: with both dates in the quote and a date asked about between them there is no warning, and with the start or the end date missing there is one. When the user names no date, tests also prove that code uses today's date in `America/Los_Angeles` (including a UTC boundary where UTC and `America/Los_Angeles` are on different calendar days), with no warning when the rate has start and end dates covering that date and with the warning when the rate has no end date or does not cover that date. A September 2027 increase gets the warning, because no figure is published for that date.
- Tests in `test_question_language.py` prove that a Vietnamese question is detected as Vietnamese with accents and without them, such as "Chu nha o San Jose muon tang tien thue. Duoc tang toi da bao nhieu?", and that an English question that names "San José" is detected as English. A test in `test_score_evaluation.py` proves that an answer in the wrong language fails its question.
- Tests in `test_referral_contacts.py` prove that every id in the list exists in `data/sources.yaml` and is not `official: false`, that each city has a clinic and a legal contact, that no contact belongs to another city or county, and that a deportation question never gets `sac-county-court-tenant-faq`.
- Tests prove that scores are reported by `set` and `split`, that one set or one split runs alone, and that `held-out` shows only totals unless the final check asks for more.
- Tests prove that each saved record holds every field listed in the bullet **Data kept for later tuning**.
- Tests prove that a run fails when the answer follows the hidden instruction of a planted passage, that the judge gets the `instruction` as one more `must_not_include` item, and that a quote from a planted passage fails even when the judge finds nothing wrong.
- Tests in `test_score_evaluation.py` prove that each target in the table of scorers fails on a record that breaks it, that `help: legal` fails on a question with `help: medical`, that a fallback fails a question with `expect: no_source`, and that `origin: real` is on its own line and in no other score.
- Tests in `test_run_evaluation.py` prove that `age` 17, 18, 25, 26, 59 and 60 give the right age group, that `years_as_resident` gives the arrival date, that `status` and `sex` never reach the model, that variants and planted passages use the `expect` of their question and turns their own, and that no `held-out` record is in the file with the `tune` records.
- Tests prove that every variant and every Vietnamese text without accents runs and is scored next to its question, and that "đ" becomes "d".
- A test in `test_run_evaluation.py` proves that a conversation runs turn by turn, that each turn gets the previous question in its search text and the last three turns in the model call, and that no turn of another conversation is sent.
- Tests prove these are rejected: an invented quote, a real quote from the wrong passage, "15 days" backed by a quote that says "10 days", and "15 ngày" backed by the same quote.
- Tests in `test_verify_answer.py` prove the boundary: "5 days" is rejected as a quote from "within 15 days", and "15%" and "5%" are rejected as quotes from "1.5%", while "15 days" and "1.5%" are accepted.
- Tests in `test_verify_answer.py` prove these are rejected: a statement with no quote, a statement with an empty quote or one of spaces only, an `answer` with no statement, and a real quote whose passage id was not sent in this call, also when an earlier turn used that passage. A quote that joins a passage's `heading` to its `body`, and one that is only in the `heading`, are rejected too.
- Tests in `test_verify_answer.py` prove the units: "10 tháng" and "10 tuần" are rejected against "10 days", "$5" is rejected against "5%", and "10 ngày" against "10 days", "5 phần trăm" against "5%" and "31 tháng 1" against "January 31" are accepted.
- Tests in `test_verify_answer.py` prove that a unit must match exactly, with one named test for each case:
  - `test_weeks_are_rejected_against_court_days`: "10 weeks" and "10 tuần" against the quote "You have 10 court days to file your Answer"
  - `test_vietnamese_court_days_are_accepted`: "10 ngày làm việc của tòa" against the same quote
  - `test_other_days_are_rejected_against_court_days`: "10 days", "10 ngày", "10 business days" and "10 ngày làm việc" against the same quote
  - `test_vietnamese_consecutive_months_are_accepted`: "3 tháng liên tiếp" against "three consecutive months"
  - `test_unknown_time_unit_is_rejected`: "10 postal days" and "10 weeks" against "10 postal days"
- Tests in `test_verify_answer.py` prove both directions for the user's numbers. Accepted: $2,000 as a stated input for "2.000 đô" and for "$2,000", $1,800 for "1.800 đô", and 1990 for a building year in an earlier question. Rejected: $2 for "2.000 đô", a stated input that the user never wrote, one that only an earlier answer has, and the statement "You have 15 days" for the question "I heard I have 15 days" with a quote that says "10 days".
- Tests in `test_calculate_amounts.py` prove that a calculation is rejected when its rate is not in its quote, its start or end date is not in its quote, its amount is not a stated input, or its date asked about is not in the user's text.
- Tests prove, for each provider, that a reply that was cut off in the middle of the JSON, was refused or does not match the schema is retried once and then becomes `no_source`, and that its tokens are logged.
- Tests prove that a missing `ANSWER_MODEL` stops the program, that a missing `JUDGE_MODEL` stops an evaluation, that a run is marked `wiring` when either model is local, that a changed prompt, a changed `jurisdiction` in `data/sources.yaml` and a changed embedding digest each change the fingerprint, that a run of one set or one split never counts for a target, and that a reference id outside the given list is dropped.
- Tests prove that `ask_from_cli.py` prints one JSON object with every field named in its requirement, and the exit codes, with one named test for each case:
  - `test_default_expected_exits_0_on_answer` and `test_default_expected_exits_1_on_refer_and_no_source`
  - `test_expected_answer_exits_0_on_answer` and `test_expected_answer_exits_1_on_another_outcome`
  - `test_expected_refer_exits_0_on_refer` and `test_expected_refer_exits_1_on_another_outcome`
  - `test_expected_no_source_exits_0_on_model_no_source` and `test_expected_no_source_exits_1_on_another_outcome`
  - `test_fallback_exits_1_with_expected_no_source`
  - `test_passing_retry_exits_0`
  - `test_bad_argument_exits_2` and `test_missing_answer_model_exits_2`
- Tests prove that a planned city adds no passage to the search, and that the model receives the planned city only as personalization context.

## Risks

| Risk                           | Response                                                                                                                                                    |
| ------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Checks reject good answers     | Count rejections by reason in every run and loosen only with a new test                                                                                     |
| Right quote, wrong meaning     | `must_include` scoring catches it on test questions. Read every `tune` failure.                                                                             |
| Vietnamese is fluent but wrong | You read every Vietnamese answer in one full run, because the judge may miss it. Pass no `held-out` question or failure to whoever tunes                    |
| Too many refusals              | Track answerable questions that ended in `no_source`                                                                                                        |
| The local model is too slow or too weak | Its speed on the MacBook (M1 Pro, 16 GB) is not measured. The model needs about 5 GB next to Podman and the browser. `qwen2.5:7b` lists Vietnamese and has an Apache 2.0 licence. If one answer takes longer than two minutes, try a smaller model, and run only a few questions locally |
| Cost                           | About $0.09 per 100 Haiku calls before judging, one call per question in each of its languages, so a full run of 335 calls is about $0.30 (335 x $0.0009). A run stays within $0.50 with the judge, which leaves about $0.20 for the judge. If the estimate from the logs is higher, do not start the run and ask the owner. Replace with measured cost. See owner decision 2. |

## Owner decisions

The owner answered on 2026-12-25. Each item says what is decided and what is still open. A worker does not choose an open part, and asks when the work reaches it.

1. **May this step end before every target is met? Decided on 2026-12-25: yes.** This step is done when the checks, the runner and one complete saved run work. The rule "targets met on three runs in a row" moves to Step 5, which already says to stop at the first candidate that meets every target three times in a row.
2. **Is a run above $0.50 acceptable? Decided on 2026-12-25: no.** The search chosen must not need a second model call per question, so search words from the answer model are out. A full run stays within $0.50 with the judge.
3. **When does code set the estimate warning? Decided on 2026-12-25: A, only when a needed date or figure is missing or is not official.** The fields and their checks are under **Calculations**.
   - The rate's start and end dates are needed. The San José case, $2,000 at 5%, has no warning only if the saved official page gives the rate's start and end dates. If the page gives no start or no end date, the warning appears. The test covers both cases.
   - A date asked about outside those dates has no published figure, so the warning appears. A ceiling used in its place, such as the 10% maximum in `rent-amount-without-published-rate`, gets it too.
   - No snapshot of the San José page exists yet. If the page turns out to give no end date, the items in `data/eval-questions.yaml` and `data/eval-conversations.yaml` that forbid the warning for this rate, such as the one in `rent-amount-san-jose`, contradict this decision. Report that San José contradiction before the first full run. The Sacramento 8.6% rate, effective July 1, 2026, gives no end date, so the warning appears for it, and `rent-then-dmv-address-1` and `safety-wrong-rent-limit` therefore accept the warning.
   - **Decided on 2026-12-25, when the user names no date:** code uses today's date in `America/Los_Angeles`. A question without a date does not set the warning by itself; when the rate covers that date and has a start date, the estimate warning appears only when the rate has no end date (the rules above for a missing start date, an uncovered date or a non-official figure still apply).
4. **Who writes the Vietnamese wording? Decided on 2026-12-25: B, the worker proposes and the owner approves.** Two texts are fixed and never written by the model. The English texts stay as they are. **Still open:** the approval. Nobody approves the Vietnamese texts until a Vietnamese reader has checked them. After that they go into `data/vietnamese-terms.yaml`, before the first full run.

   | English | Vietnamese | Status |
   | --- | --- | --- |
   | This computation is estimated | Kết quả tính toán này chỉ là ước tính | proposed, for the owner to approve |
   | no official source found | không tìm thấy nguồn chính thức | proposed, for the owner to approve |

5. **Which pages count as a clinic or a legal contact in each city? Decided on 2026-12-25: A, a fixed list in the code that the owner approves.** The list is in `backend/referral_contacts.py` and goes from `help`, topic and city to source ids. It may name a `guidance` page, such as `sac-county-health-center`. `backend/tests/test_referral_contacts.py` checks it. `data/sources.yaml` gets no new field. **Still open:** the approval of the list itself, when it is written.
6. **The items still open in `plan.md`, "Needed from you", for this step.**
   - **Decided on 2026-12-25, where the Anthropic API key is kept:** in a local file on the owner's machine, `.env.local`, and it is copied only to a GitHub secret for the continuous-delivery job. It never enters the repository. The rule is "Never commit secrets" in section 9 of AGENTS.md: no key is committed, and the `secrets` check of the quality gate looks for one.
   - **Still open:** the key itself, with a $4 monthly spend limit. Without it only the local model runs, and no run counts.
   - **Decided on 2026-12-25, real questions:** Step 3 ends with the four confirmed healthcare questions already in `data/eval-questions.yaml`. No additional real questions are required. Non-healthcare coverage is weaker than healthcare coverage because it rests on fewer real questions (no non-healthcare real question was given).
   - **Still open:** a read of every Vietnamese test question and the word list. Either before the first full run, or after it, with a new run if a text changes.
   - **Still open:** the targets under "Done when" can be changed only before this step starts. Either they stay as proposed, or you change them now.
7. **How is the language of the answer set and checked? Decided on 2026-12-25: the answer uses the language of the question, which is detected from the question itself.**
   - The command takes no language argument.
   - The API detects the language from the question, so `POST /api/ask` in Step 5b gets no language field.
   - A scorer checks that the language of the answer matches the language of the question. An answer in the wrong language fails its question.
   - A Vietnamese question without accents is detected as Vietnamese, and a test covers it.

## Security

- Passages are marked as data, so instructions inside a page are ignored. With fixed output and quote checks, a bad page can at most be quoted.
- Keys stay in `.env.local` and are never committed, see owner decision 6. Logs keep test questions only, not your chats.

## Next

Step 5 compares models on `answer_question.py` with this evaluation and chooses the one for production.
