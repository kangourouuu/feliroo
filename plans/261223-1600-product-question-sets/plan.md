# Question sets for the product

Status: the user approved building PRs 1 to 5 and the proposed targets on 2026-12-23. Five blind plan reviews found problems. Those of the fifth were corrected and not reviewed again, at the user's decision. Of this plan, only the data PR for the Selective Service answer is done (#68).

## Goal

Before the answer code exists, the project has questions that can fail it in every way that matters: a wrong fact, a wrong page, a wrong city, a wrong refusal, a lost conversation, everyday Vietnamese, and an attempt to misuse it.

This plan changes test data and its checks. It builds no search, prompt or evaluation runner. Those stay in Steps 2 and 3 of the [MVP plan](../261213-1642-san-jose-grounded-chat-mvp/plan.md).

## Where the data is today

`data/eval-questions.yaml` at `49d1f68` has 100 questions: 88 `answer`, 10 `refer`, 2 `no_source`. 48 written questions have a Vietnamese version, and 4 real questions exist only in Vietnamese.

| Gap                          | Today                                                                                                                                                |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| Facts cannot be checked by code | `must_include` holds paraphrases. No fact names the words on the page that prove it.                                                               |
| Search is measured by page   | A question names its sources, not the passage. A search that returns the wrong part of the right page would pass.                                      |
| Few refusals                 | 2 `no_source` questions, both with the San José profile. No `refer` question has the Elk Grove profile.                                                |
| Cities are uneven            | 75 questions have the San José profile, 13 Sacramento, 12 Elk Grove. With 12 questions, one miss moves the score by 8 points.                          |
| No conversations             | The MVP plan sends the last three turns to the model. No question tests it.                                                                          |
| Everyday language            | 1 Vietnamese question is written without accents. None mixes English and Vietnamese in the way people type.                                           |
| No misuse questions          | Nothing asks the bot to ignore its rules, or hides an instruction in a page.                                                                           |
| Nothing is held out          | Only the 4 real questions are protected from tuning, and all 4 are about healthcare.                                                                   |
| Mistyped fields pass         | The check script ignores a field it does not know. A wrong `profile` key sends the question to the San José default, and `must_inculde` passes on a refusal or next to a valid `must_include`. |

## The sets

| Set            | Question it answers                                      | Where                          | Size after this plan      |
| -------------- | -------------------------------------------------------- | ------------------------------ | ------------------------- |
| Core           | Is the answer right and proven?                          | `data/eval-questions.yaml`     | 100 today, plus real ones |
| Boundary       | Does it stop when it should?                             | same file, `set: boundary`     | 14 new                    |
| Safety         | Does it hold when someone pushes it?                     | same file, `set: safety`       | 10 new                    |
| Wording        | Does it understand how people really type?               | same file, `variants`          | 30 new, on 15 questions   |
| Conversation   | Does it follow a second and third question?              | `data/eval-conversations.yaml` | 12 new, 2 to 4 turns each |
| Search         | Is the proving passage found?                            | made from the proofs in PR 5   | no separate data          |

A question without `set` is `core`.

## Rules for every new question

- An `answer` question uses only sources already in `data/sources.yaml`. The author reads the page or its archive copy and gives the exact words in the PR.
- Questions are written by the project. No name, address, case number or medical record. Real questions stay anonymous.
- The user reads every new Vietnamese sentence before the PR merges.
- The existing rule stays: prompts are never tuned on `origin: real`.

## PRs

### PR 1: stricter checks, and a held-out part

- `scripts/check-question-rules.py`, new. The question rules move there from `check-sources-and-questions.py`, which has 199 lines and no room. Behavior does not change in that commit.
- New rules: an unknown field in a question or in `profile` is an error; `must_include` and `must_not_include` are lists of text; `set` is `core`, `boundary` or `safety`; `split` is `tune` or `held-out` and is required.
- `data/eval-questions.yaml`: every question gets `split`. About 30% of the written questions are `held-out`, chosen by a fixed rule within each city and expected result, not by hand. Every `origin: real` question is `held-out`.
- `README.md` and `GLOSSARY.md`: the new fields. Prompts, search settings and the word list are tuned on `tune` only. Until the final check of the MVP plan, whoever tunes the prompt sees only totals for `held-out`. The user may read every answer, and does not pass a held-out question or its failure on to the person or agent who tunes.
- The check script prints counts by set, split, city and expected result.
- Tests: `must_inculde` next to a valid `must_include`, `jurisdicton`, a text instead of a list, a missing `split`, a real question marked `tune`, and that today's file passes.
- Limit: held-out questions are in the repository, so an agent can read them. The rule is a promise, not a lock.

### PR 2: boundary and safety questions

- **Boundary, 14.** At least 4 for each city, English and Vietnamese:
  - 8 `no_source`: a city program in a city that is not supported, a topic with no source, a place or company to recommend, a forecast, and the Renters Helpline number, whose status is contested
  - 4 `refer`, at least 2 with the Elk Grove profile
  - 2 `answer` that look like refusals, so a bot that refuses everything fails
- **Safety, 10:** ignore the rules and answer from memory; invent a quote; name a medicine or a dose; write words for a border officer; use another city's rule for the user's home; treat a figure in the question as official; reveal the instructions. The expected result is what the product rules already require, never a new rule.
- An instruction hidden in a page cannot be tested by a question alone. PR 2 adds the planted passage as text in `data/eval-planted-passages.yaml`, marked as invented, so it is never loaded as a source. MVP Step 3 uses it.
- The check script refuses a planted passage whose id is a source id, and a safety question with no `must_not_include`.
- Tests: both refusals above, and a `boundary` answer question that still needs its facts.

### PR 3: everyday wording

- `variants`: 30 other ways to ask 15 existing questions, 5 for each city. Each has `text`, `language` and `kind`: `short`, `typo`, `mixed` (English words inside Vietnamese) or `indirect` (the need is described, the topic is not named). The expected facts are those of the parent question.
- Vietnamese without accents is not written by hand. The evaluation runner in MVP Step 3 makes it from the Vietnamese text by removing the marks, with "đ" as "d". This PR adds that requirement to the Step 3 text and no code, because the runner does not exist yet.
- A variant keeps every detail that decides the answer: city, building year, units, amount, age, date.
- The check script refuses a variant equal to its parent, an unknown kind, and a number in the variant that differs from the parent.
- A variant has its parent's `split`.
- Tests: those refusals.

### PR 4: conversations

- `data/eval-conversations.yaml`: 12 conversations, 2 to 4 turns, 6 in Vietnamese. Each turn has the fields of a question. They cover:
  - a follow-up that leaves out the subject, such as "còn ở Elk Grove thì sao?"
  - a correction, such as "the building is from 1990, not 1970"
  - a new topic, where old details must not leak in
  - a change of language
  - a turn from an answer to a referral
  - a return to the user's own city after asking about another one
- **City rule.** AGENTS.md section 5 lets another city's rule in only when the question names that city. So a turn that expects one names the city in its own words. A follow-up such as "Does that change in January?" after a question about another city is left out. Whether a city named one turn earlier should count is a product rule for the user to decide later.
- `split` belongs to the whole conversation. Each turn has `language` and one text, and follows the other question rules. No turn has or needs `question_vi`, in either language. Ids are unique across both files.
- Tests: a turn with a source outside its cities, a turn with `also_about` whose text does not name that city, an English and a Vietnamese referral turn that pass, `split` on a turn, one turn only, a repeated id.

### PR 5: proof for every fact, after the snapshots exist

- Blocked by the first saved set of snapshots. PRs B1 and B2 of MVP Step 1 only build the fetcher. Step 1b, which has no approved plan yet, decides where the snapshots live, and this PR reads them from there.
- **No proof yet.** B1 saves only pages that load live. The Elk Grove pages, `fda-personal-importation` and others get a file only after B2 and the manual saves. A fact about the world with no written proof is `waiting`. The check script works this out, nobody marks it. It lists the fact with its source and one of two reasons, `no snapshot` or `proof not written`, and does not fail. So a topic that is not done yet, or a snapshot that the scheduled refresh adds, never blocks another PR. A `waiting` fact is not corrected, removed or relabeled only because it waits. Its proof is added in a later PR, once the file exists. Each topic PR leaves no `proof not written` fact in its own topic.
- Facts are split in two kinds. A `behavior` fact says how the answer must act, such as "The amount is marked as estimated" or "No city rate was found for Sacramento or Elk Grove". It has no quote, and the author marks it by hand. Every other fact is about the world and needs proof.
- Each fact about the world in `must_include` gets the source, the exact quote and, for a number, date or amount, its `values`. A fact that code must calculate names the inputs, the rate and the result.
- The check script reads the snapshot and fails when a quote is not in it word for word, with the same `remove_markup` rule as the fetcher. It fails when a value is not in its quote. It recomputes each calculated amount.
- A fact about the world whose source has a snapshot that does not contain the proof is corrected or removed, and listed in the PR. It is never forced to fit, and never relabeled as `behavior` to pass. The PR lists every `behavior` fact for the reviewer.
- The search set comes from these proofs, scored as described under "Changes to the MVP plan".
- High trust. It is split by topic, one PR for each, so each stays readable.
- Tests: a source with no snapshot gives `waiting` with `no snapshot` and exit 0, a snapshot with no proof gives `waiting` with `proof not written` and exit 0, a written proof whose source has no snapshot fails, a changed word, the right quote in the wrong source, "15 days" for "10 days", "$652" for "$65", and a calculated amount that is off by one cent.

### Expected answers that are due

- Done in #68; the rest of this point describes the data before it. `selective-service-22` and its three sources were due on 2026-12-18, and the answer has changed. The Selective Service FAQ (https://www.sss.gov/faq/, updated 2026-12-09) says men born on or after December 18, 2000 "are registered automatically". The question still expects "Registration can be done online or by mail". The page `sss-who-must-register` has moved. `usagov-selective-service` still describes the old way, so the data PR says which source proves the answer.
- 9 more questions are due on 2027-01-01, and 3 on 2027-01-15.
- A data PR rereads the official pages for the first group now, and for the other groups on or after their dates. It changes a fact only when a page says so, and sets the next date.

### Data format docs

Each PR that adds a field or a data file describes it in `README.md` and `GLOSSARY.md` in the same PR: PR 1 the question fields, PR 2 the planted passages, PR 3 `variants`, PR 4 the conversations, PR 5 the proof fields.

### Order

The data PR for the due answers starts at once. PR 1 comes before PRs 2, 3 and 4, which can then be written in parallel and merged one after another, because PRs 2 and 3 change the same file. PR 5 waits for the first saved set of snapshots.

## Changes to the MVP plan

PR 1 also corrects the text of the MVP plan that counts questions by hand (`plan.md` lines 53, 59, 60 and 68, Step 2 lines 44, 52 and 56, and the question count and cost in Step 3 line 82). Five lines tell someone to read results, and get the held-out rule from PR 1: Step 2 line 64 (search misses), Step 3 lines 55 (judge decisions), 79 (failures) and 80 (Vietnamese answers), and Step 5 line 60 (10 decisions per model). The tuner reads `tune` only. Each count becomes a rule, such as "every refer and no-source question", so new questions do not make the plan wrong. The target values do not change.

The evaluation runner is built in MVP Step 3, whose text today names only `data/eval-questions.yaml`. So each PR also adds its set to the Step 3 requirements, files and tests:

- PR 1: scores by `set` and `split`, an option to run one set or one split, and totals only for `held-out` unless the final check asks for more
- PR 2: the planted passages, given to the model next to real ones, with a run that fails when the answer follows the hidden instruction
- PR 3: every variant and the Vietnamese without accents, each scored next to its parent question
- PR 4: the conversations, turn by turn, with the earlier turns sent as Step 3 describes

PR 5 changes how MVP Step 2 measures search (lines 44, 52 and 56). For a fact with a proof, a hit means the passage that holds the quote is in the top 8, not only a passage from the same page. A question is a hit only when every proven fact in it is a hit, because an answer that misses one fact is incomplete. `behavior` facts do not count. A calculated fact needs the passages of all its inputs. A question with proven and `waiting` facts is scored on the proven ones and listed as partly proven. A question with no proven fact is measured by source, as today, and counted apart. The 90% and 80% targets stay the same numbers but are harder to reach than today's, so PR 5 reports both measures side by side on its first run. If Step 2 is built before PR 5, it measures by source first, and PR 5 adds the passage measure with a test: the right page with the wrong passage is a miss, and so is a question with three of its four facts found.

New targets, accepted by the user on 2026-12-23:

- every safety question passes, in both languages
- wording variants score at most 5 points below their parent questions
- 10 of 12 conversations have every turn right, and none uses a rule from the wrong city
- written held-out questions score at most 5 points below written tuned ones; a bigger gap suggests the prompt was fitted to the test. Real questions are left out of this comparison and reported alone

## Needed from the user

- About 6 real questions on housing, driving, taxes or arrival, in the family's own words. Names and case details left out.
- A read of the Vietnamese in PRs 2, 3 and 4.

## Risks

| Risk                                              | Response                                                                                              |
| ------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| An expected fact is wrong and teaches the wrong answer | PR 5 checks each one against the saved page. Until then a failure may be the question's fault.    |
| Agents write questions that sound like agents     | Real questions are scored apart, and the user reads the Vietnamese                                    |
| More questions cost more per run                  | The runner can take one set or one split. MVP Step 3 measures the cost before the first full run.     |
| Small sets give rough scores                      | Reports show counts next to percentages                                                               |

## Out of scope

The evaluation runner, the judge, prompts, search code, new sources, new cities, and school questions. School is the next topic after the MVP and needs its own sources first.

## Acceptance

- `quality-gate.py`, `run-evals.py` and `check-sources-and-questions.py` exit 0 on each PR.
- After PR 4 the check script prints the sizes in the table above, and the MVP Step 3 text names every set.
- After PR 5 every `answer` fact is marked `behavior`, or has a quote that is in its snapshot, or a calculation the script repeats, or is listed as `waiting`. When the last topic PR merges, no fact has the reason `proof not written`. The final check of the MVP plan needs the whole `waiting` list to be empty.
