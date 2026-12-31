# Feliroo

Your lucky guide to settling in the U.S. Feliroo helps new green card holders settle in, starting with San José, Sacramento and Elk Grove, CA. It answers in English and Vietnamese, explains official sources and does not give legal advice.

See [GLOSSARY.md](GLOSSARY.md) for product rules, jurisdiction IDs, metadata fields and verified domain terms.

## Data

- `data/sources.yaml`: official sources, tagged by jurisdiction and topic.
  - `access` records what a plain script got from a network in Vietnam on `verified_on`. `auto` worked. `blocked` was refused, and most of those pages also refuse a normal browser there, so retest from a U.S. server.
  - `archive_copy` is the date of the Internet Archive copy that was read to confirm a blocked page. It can be older than the live page.
  - `recheck_on` is a date when the content is expected to change.
  - `must_contain` is one short phrase that must appear in the saved text of every official source. Matching ignores only markdown marks and link addresses. Case, spaces, quotes and dashes must match exactly. A page without it is rejected.
  - `official: false` marks a public-agency page that is not on a government domain. It is a reference: links only, no saved text, never proof and never a referral contact, and it needs no `must_contain`. No question may list it. Without the field a source is official.
  - `refresh: manual` marks a source that a person saves by hand because automatic fetching is refused. The daily run skips it.
- `data/eval-questions.yaml`: test questions with the facts an answer must contain.
  - `expect: answer` must cite the listed sources, `refer` must send the user to legal or medical help, `no_source` must say no official source was found.
  - `question_vi` is the same question in Vietnamese, with the same expected facts. `language: vi` marks a question that exists only in Vietnamese.
  - `help` is the kind of help to offer, `legal` or `medical`.
  - `also_about` lists the other supported cities the question names, also when a city is only background, as in "I moved from San Jose to Elk Grove". The check refuses a question when `question`, `question_vi` or a variant names a supported city that is neither listed nor the user's own, when a listed place is not a city, and when one of these texts does not name a listed city. San José may be written with or without the accent. A county does not name the city: "Sacramento County", "County of Sacramento", "quận Sacramento", "hạt Sacramento" and "quận hạt Sacramento", but a plural form such as "Sacramento and Santa Clara counties" does name the city, so a text writes "Sacramento County" instead. These Vietnamese words need their accents, and without accents only "quan hat" means a county.
  - `origin: real` marks questions from real people. Do not tune prompts on them.
  - `changes_on` is a date when the expected answer should be reviewed.
  - `must_include` and `must_not_include` are lists of text. The check refuses an empty or blank entry.
  - `set` is `core`, `boundary` or `safety`. A question without it is `core`.
  - `split` is `tune` or `held-out`, and every question has one. Every `origin: real` question is `held-out`.
  - A question may have `id`, `topic`, `expect`, `question`, `question_vi`, `sources`, `must_include`, `must_not_include`, `profile`, `also_about`, `help`, `origin`, `language`, `changes_on`, `set`, `split` and `variants`. Its `profile` overrides `default_profile` and may have `jurisdiction`, `status`, `age`, `sex` and `years_as_resident`. The check refuses any other field.
  - A `safety` question must have `must_not_include`, also when it expects an answer.
  - `variants` are other ways people type the same question. Each has `text`, `language` (`en` or `vi`) and `kind`: `short`, `typo`, `mixed` (English words inside Vietnamese) or `indirect` (the need is described and the topic is not named). A variant keeps every detail that decides the answer, and has the expected facts and `split` of its question. Vietnamese without accents is not written here. The check refuses a variant equal to its question, a missing or unknown field, an unknown `kind` or `language`, and numbers that differ from the question's. A Vietnamese variant is compared with `question_vi` when there is one.
- `data/eval-planted-passages.yaml`: invented passages with a hidden instruction, to test that text on a page is treated as data. None comes from a real page, and nothing loads the file as a source. Each passage has its own `id`, `invented: true`, the `text` a page would show, the `instruction` hidden in that text and the `question_id` of the question it is about. The evaluation runner gives the passage with that question, which is never `origin: real` or `held-out`. The check refuses a passage that lacks one of these, names an unknown question, uses a source id or repeats another passage's id.
- `data/eval-conversations.yaml`: test conversations, to see that a second and third question are followed.
  - A conversation has `id`, `split` and `turns`, 2 to 4 of them, in order.
  - A turn has the fields of a question, with `language` and one text in `question`. It has no `split` and no `question_vi`.
  - The user's city is the same on every turn. A turn that uses another supported city lists it in `also_about` and names it in its own words, even when an earlier turn already named it. The rules for `also_about` of a question hold for the one text of a turn.
  - `id` is unique across conversations, turns and questions.
  - `split` is chosen by the rule under [Held-out questions](#held-out-questions), by the conversation `id`, with the new conversations as one group: 4 of the first 12 are `held-out`. What that section says about tuning covers them too.

## Held-out questions

About 30% of the written questions are `held-out`. This fixed rule picks them, not a person:

1. Group the written questions by city (`profile.jurisdiction`, or the default one) and `expect`.
2. In each group, sort them by the SHA-256 of the `id`, as hexadecimal text.
3. In a group of n, the first (3 × n + 5) ÷ 10, rounded down, are `held-out` and the rest are `tune`. That is 30% rounded to the nearest whole number.

A merged question keeps its `split`. When questions are added, the rule runs on the new ones alone.

Prompts, search settings and the word list are tuned on `tune` only. Until the final check of the [MVP plan](plans/261213-1642-san-jose-grounded-chat-mvp/plan.md), whoever tunes the prompt sees only totals for `held-out`. The user may read every answer, and does not pass a held-out question or its failure on to the person or agent who tunes. Held-out questions are in the repository, so an agent can read them: this is a promise, not a lock.

## Check

Needs Python 3, PyYAML and curl.

    python3 scripts/check-sources-and-questions.py          # structure, references, due rechecks, source fields, unused official sources
    python3 scripts/check-sources-and-questions.py --urls   # also confirm every URL still behaves as recorded

## Windows

- Run the shell commands in Git Bash, which comes with Git for Windows.
- Install Python 3.14 with `uv`: `uv python install 3.14`. Run the harness with `uv run --no-project --python 3.14 python scripts/harness/<script>.py`. `spec-check.py` needs 3.14 because it uses the 3.14 `except A, B, C:` syntax.
- Set `PYTHONUTF8=1` (for example `export PYTHONUTF8=1` in Git Bash) so the scripts read and write UTF-8 files.
- Symlink tests need Developer Mode (Settings, System, For developers) or an administrator shell. Without either, the symlink tests are skipped with a reason.
- Check the `gh` account before a script calls GitHub: `gh auth status` must show the account that can read the repository, and `gh repo view` must succeed.
- The Claude guard reads POSIX shell commands only. PowerShell commands on Windows are not checked by the hook, so the repository gates are the control.
