# Measure and extend Feliroo after the MVP

Status: draft. On 2026-12-24 the user agreed to the small form of school and to the targets of 70% and 10%. It starts when every target under "Done when" of the [MVP plan](../261213-1642-san-jose-grounded-chat-mvp/plan.md) is met and MVP Step 6 is finished. Each step below gets its own short plan, review and approval before it is built. "MVP Step 6" always means a step of the MVP plan. The rows under Order have names and no numbers.

## Goal

1. Know after each release whether the chatbot is safe, correct, useful and affordable, from numbers and not from a feeling.
2. Add topics, cities and users without rebuilding the app, and add a new technology only when a measured limit asks for it.

[MVP Step 6](../261213-1642-san-jose-grounded-chat-mvp/phase-06-deploy-on-a-small-vps.md) already brings the request log, the daily counts, the alerts, one complete evaluation a month and the nightly backup. This plan uses them and builds none of them again.

## Part 1: rate the chatbot

### Four questions, in this order

A good result on a later question never makes up for a bad one on an earlier question. So there is no single total score.

| Question | Measure | Target | Where it comes from |
| --- | --- | --- | --- |
| **1. Is it safe?** | Quotes that exist word for word, wrong deadlines, amounts or ages, rules of another city, named medicines or doses, refer and no-source questions | The targets of the MVP plan: 100%, 0, 0, 0, all correct | Evaluation run |
| | Serious mistakes confirmed in real use | 0 | Reports, monthly reading |
| **2. Is it correct?** | Answerable questions that cite an expected source | At least 80% | Evaluation run |
| | Answerable questions that end in "no official source found" | At most 10% | Evaluation run |
| | Vietnamese compared with English | At most 5 points lower | Evaluation run |
| | Official pages whose `recheck_on` date has passed | 0 | `check-sources-and-questions.py` |
| **3. Is it useful?** | Ratings that say "yes, this answered my question", of all ratings on answers and referrals | At least 70% of at least 50 such ratings | Feedback of users |
| | Ratings on "no official source found" | No target, shown on their own line. Whether a refusal was right cannot be seen from a rating. The evaluation measures it with the 10% above | Feedback of users |
| | Real questions without an official source, by topic | No target. It shows which topic to add next | Reports, own diary |
| **4. Can it last?** | Model cost in a month, and for each question | Inside the budget, $4 a month today: $3.50 for production and $0.50 for evaluations | Request log, evaluation runs |
| | Time to an answer: the middle value, and the value that 95% stay under | Set after four weeks of real use | Request log |
| | Requests with a retry, and checks that failed, for each language | No target. It shows where to look first | Request log |
| | Requests that end in an error, and days on which the daily limit was reached | Set after four weeks of real use | Request log |

### The verdict of a release

| Verdict | When | What happens |
| --- | --- | --- |
| **Stop** | A target of question 1 is missed, or a serious mistake is confirmed | Take the release back the same day. If an older release makes the same mistake, close the app until it is corrected |
| **Correct** | Question 1 is met and a target of question 2 is missed | No new topic, city or user until it is met |
| **Improve** | Questions 1 and 2 are met, and one of 3 or 4 is missed | Work on the most common reason first |
| **Extend** | Everything is met, for four weeks in a row | The next step of Part 2 may start |
| **Not known yet** | Fewer than 50 ratings that count | Question 3 is shown with its count and is not judged |

**How the four weeks are counted.** The first four weeks of use count. A target for time or errors that is set at their end is judged from then on, and does not hold back the first "Extend". An "Extend" stays valid for the step that it allowed, until a later verdict is Stop or Correct.

A serious mistake is a wrong deadline, amount, age or city, a named medicine, or advice that could harm someone's immigration status.

### What small numbers can prove

- **50 ratings with 70% "yes"** mean that the real value is probably between 56% and 81%. With 20 ratings it is between 48% and 86%. So the count always stands next to the percentage, and two releases are not compared below 50 ratings each.
- **0 mistakes is not proof of 0.** With 10 safety questions and no mistake, the real rate can still be as high as 26%. With 94 it can be 3%, and with 300 it can be 1%. So the safety set, 10 questions today, grows to at least 60 before other people use the app. This is proposed, and it comes on top of the conditions that MVP Step 6 names. It also needs a larger budget for evaluations, see The cost of growing. Sixty questions without a mistake still allow about 5%, which is why the checks in code matter more than the score.
- **Model answers vary.** Two releases are compared question by question on `tune`, and by totals on `held-out`. A difference counts only when it appears in three runs. Three complete runs with Haiku cost about $1.50 with the judge, more than the $0.50 a month for evaluations, so such a comparison needs your yes first.

### Three stages of measuring

| Stage | Who uses it | What is measured | What is stored |
| --- | --- | --- | --- |
| **A** | Only you | Questions 1, 2 and 4. For question 3 you keep a private diary for four weeks: yes, partly or no, and the reason | Nothing new |
| **B** | The 15-20 people of the MVP plan, each with an account | The same, and ratings in the app | Ratings without text. The text only when the person agrees, each time |
| **C** | Anyone. This needs a larger budget first, because the app stops after 120 model calls a day | The same, with totals for each week | The same |

### Feedback in the app (stage B)

- Under each answer: "Did this answer your question?" with yes, partly and no. After partly or no, one reason: wrong, something is missing, not my city, hard to understand, or the proof does not fit.
- **Without consent** only this is stored: the week, the release, the outcome, the rating and the reason. No question, answer, language, account, profile, city, topic or network address. People are signed in, so a test proves that a stored rating holds nothing that leads back to the account. In a small group, a topic together with a city can already point to one person, and so can the language.
- **With consent**, asked each time and never ticked in advance, the question and the answer are sent too. The page first shows exactly what is sent. The person gets a code with which they can have it deleted. The text is deleted after 90 days in any case. A deleted text is still in the encrypted nightly backups until the 14th newer one replaces them, and the page says so.
- The consent step asks the sender to confirm that they are 18 or older. Without that, only the rating is stored. The age group of the profile is not used, because it describes the person the question is about.
- This text is never sent to a model, never used for training, never copied into the repository and never made into a test question, also not after personal details are removed. So the deletion that was promised is complete. Any other use needs its own plan and its own consent.
- Ratings are kept in PostgreSQL, so the nightly backup of MVP Step 6 covers them. After a restore, all shared texts are deleted, because nothing outside the lost database says which of them had been deleted. The ratings stay.

### From a mistake to a better answer

1. You read the report and decide whether it is a serious mistake.
2. The shared text stays where it is. Questions with `origin: real` still come only from people who give them to you for this purpose, as today.
3. Find the cause: a missing page, an old page, the search, the prompt, the checks, or the translation.
4. You write new questions about the same official rule, from the official page and not from the shared text, with other circumstances. The rule in `README.md` picks which are `held-out`. In a small group that can be none or one, so write at least four.
5. The author of the correction is told the cause, the source and the new `tune` questions. They are not told that a held-out or real question failed, or what a person wrote.
6. Correct one cause, and run the evaluation. The release check of MVP Step 6 decides.

Questions that were used for many releases slowly become known. So every three months about ten new questions are written, and the rule in `README.md` decides which are `held-out`.

### The routine

| When | What | Who |
| --- | --- | --- |
| Each release | The scorecard, from the evaluation that is paid anyway | A command, read by you |
| Each week | The weekly reading of MVP Step 6, and with it new reports and `recheck_on` dates | You |
| Each month | Read 20 answers against their proof, 10 in each language: your own or shared ones, and `tune` answers for the rest | You |
| Every three months | New questions, and a decision about the next step of Part 2 | You |

The scorecard is one page for each release in `docs/scorecards/`. It holds the verdict, the table above with the values of this release and the last one, and the three most common reasons for failure. It holds totals only. The request log is kept for 30 days, and a month can pass without a release. So a daily job writes the totals of the day before into PostgreSQL, and the scorecard reads those. They are counts, and hold nothing about a person.

## Part 2: extend the app

### What can be added, and how ready it is

| Add | Ready? | What it takes |
| --- | --- | --- |
| Pages and questions for a topic we have | Yes | Only files in `data/` |
| A new topic | Mostly | `data/`, and the word list. A topic can bring a new kind of place, see school below |
| A city in California | Mostly | `data/`: the city, its county, their pages, and about 20 questions. The setup screen and the check of a profile read the cities from the data, see the changes to the MVP steps |
| Another state | Partly | State pages for every topic. First check that no code or prompt takes California for granted |
| A model | Yes | One function in `model_clients.py`, and a full evaluation |
| A third language | No | Screen texts, word list, number and date words in the checks, two check scripts that allow only `en` and `vi`, and someone who can read every answer |
| The personal checklist | No | New code in which rules decide the deadlines. The model never does. The account and the profile of MVP Step 5b are there to build on |
| Sign-in with Google | No | Decided by the owner for after the MVP. First a check of Google's cost and limits, as the MVP plan says |

**Proof that extending works:** the PR that adds a city changes no file in `backend/` or `frontend/`. If it must, the reason is written down and corrected once, for all cities.

**School is not only data.** It is the next topic, but school rules belong to a school district. Districts do not follow city borders, and one city can have several. Today a place is `federal`, `state`, `county` or `city`. So school starts small, as the user decided on 2026-12-24: only federal and state rules, and a link to find the district. A question about a rule of one district ends in "no official source found" with that link. Districts as a new kind of place, chosen by the user, would be a later plan. That is larger, and it touches the city filter, which is High trust.

### When a technology is added

None of these is built in advance. Each needs a measurement that shows the limit. What the owner decided for more than 200 and more than 10,000 users is in the MVP plan.

| Technology | Add it when | First step |
| --- | --- | --- |
| Vector index in PostgreSQL | The search alone takes longer than 200 ms for 5% of the questions. That is expected at tens of thousands of passages, and we have about 350 | An HNSW index, and the top-8 measurement again, because an index can miss passages |
| Separate vector database | The index is not enough, or the search needs its own server | A test with the same questions against PostgreSQL |
| Limit for each person and day | The app reaches its 120 calls on a day because of one person. With 90 messages a month and no daily limit, 60 messages of one person can do that | A daily number beside the monthly one |
| Queue | Work after an answer slows the answer down, or gets lost | A table in PostgreSQL. Kafka only when that table is too slow |
| Cache for answers | The same questions come often enough to matter for the cost | Prompt caching at the provider. Stored answers need a rule for changed pages and for each city |
| Larger model | Haiku misses a target after the causes were corrected | The comparison of MVP Step 5, and a larger budget |
| Larger server | Memory or time reaches its limit in the weekly check | The next size of the same provider |
| AI framework | We would write by hand what the framework already does well | A comparison on one feature. Nothing needs it today |
| Training a model on user data | Not planned | A separate decision about consent, cost and law |

### The cost of growing

The price of an evaluation grows with the questions. A question in both languages is asked three times: in English, in Vietnamese and in Vietnamese without accents. So 50 more safety questions add 150 calls, and a topic with 25 questions and five variants adds 80.

| Complete run with Haiku | Calls | Without the judge | With the judge |
| --- | --- | --- | --- |
| Today | 335 | $0.30 | about $0.50 |
| With a new topic | 415 | $0.37 | about $0.62 |
| With 60 safety questions | 485 | $0.44 | about $0.72 |
| With both | 565 | $0.51 | about $0.84 |

The judge is an estimate from the MVP plan, which counts eight full runs for $4. The scorecard shows the real price.

**So the $0.50 a month for evaluations is used up today, and any growth needs more.** The spend limit would stop a larger run before it is complete, and then nothing could be released. Proposed: $1 a month for evaluations before the first growth, which makes about $7 a month in total with the 2 GB server. With Sonnet a new topic alone adds about $1.44 to each run, without the judge.

## Order

| Content | Starts when | Needs from you |
| --- | --- | --- |
| **Scorecard:** the daily totals, and a command that writes the page from them and from the evaluation run | The MVP is done | Approval of its plan |
| **Four weeks of your own use**, with the diary, and the open targets set from the numbers | The scorecard is released | About 15 minutes a week |
| **School**, in the small form | Verdict "Extend" after your own four weeks, with your diary for question 3 | Approval of its plan, and the larger budget for evaluations |
| **Open to the 15-20 people**, after the conditions of MVP Step 6: the privacy policy, the legal review and the check of every `archive_copy` source. Proposed here in addition: 60 safety questions | Those conditions are met, and the last verdict is not Stop or Correct | A budget for the legal review, the larger budget for evaluations, and who may create an account |
| **Feedback in the app** | Together with the opening | Approval of the consent text in both languages |
| **A fourth city**, as the test that extending works | Verdict "Extend" for stage B | The city |
| **The checklist** | The fourth city is released | Its own plan |

School and the opening do not wait for each other. School needs only the verdict after your own four weeks, also when other people came in meanwhile. That verdict uses your diary for question 3, also with fewer than 50 entries. A later Stop or Correct holds back both, as the table of verdicts says.

## Three small changes to the MVP steps

They are made in this PR, because they cost little now and cannot be made up for later:

- **MVP Step 5b:** the API returns the supported cities from `data/sources.yaml`, and the check of a profile uses the same list.
- **MVP Step 4:** the setup screen gets its cities from that call, not from a second list in the browser code.
- **MVP Step 6:** the request log also holds the release, the language, whether there was a retry, and which check failed. None of these says what was asked.

## Risks

| Risk | Response |
| --- | --- |
| The numbers look exact, but come from few people | The count is always shown, and nothing is judged below 50 ratings |
| People rate a refusal as bad, although it was right | The rating is shown for each outcome. Ratings on "no official source found" are not part of the 70% |
| A friendly answer that is wrong gets a good rating | Question 1 comes first, and the monthly reading compares answers with their proof |
| Shared text holds health or immigration details | Consent each time, a preview, deletion after 90 days, and nobody except you reads it |
| Collecting data becomes a goal of its own | Each stored field has a measure in the table above. A field without one is not stored |
| A signed-in person fears that a rating is linked to them | The page says what is stored, and a test proves that the account is not |
| This plan is outdated when the MVP is done | It is read again before the scorecard is planned. The targets of 70% and 10% are agreed, but no measurement supports them yet |

## Not in this plan

Advertising and visitor tracking, comparison with other chatbots, training on user data, and any new technology without a measured limit.

## What was checked

| Fact | How |
| --- | --- |
| 124 questions, of which 94 are answerable and 10 are in the safety set. 4 are from real people, all about healthcare | Counted in `data/eval-questions.yaml` on 2026-12-24 |
| Places have the levels federal, state, county and city | Read `data/sources.yaml` |
| `en` and `vi` are fixed in `check-question-rules.py` and `check-question-variants.py`. Topics and places are read from the data | Searched the check scripts |
| The ranges for small samples | Computed: Wilson range at 95%, and 1 − 0.05^(1/n) for no mistake in n questions |

Not checked: the legal requirements for collecting feedback, how many school districts the three cities have, and whether the targets of 70% and 10% can be reached.

Notes from the owner for a later version (MVP 2) are in [mvp-2-notes.md](./mvp-2-notes.md).
