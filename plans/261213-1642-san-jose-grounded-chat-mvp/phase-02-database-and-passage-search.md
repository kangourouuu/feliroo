# Step 2: Database and search

## Context

- [Plan](./plan.md), [Step 1](./phase-01-collect-official-pages-from-us-server.md), [quality gate plan](../261222-1410-product-code-quality-gate/plan.md)

## Overview

- Priority: P1. Status: Pending. Effort: 13h, plus the gate PR below, to be set in its own plan.
- Split the snapshots into passages and find the right ones for a question and a location.

## Owner decisions

The owner answered decisions 1 to 4 and 6 on 2026-12-25. Decision 5 is decided by the owner on 2026-12-25.

1. **Decided by the owner on 2026-12-25: when this step may start.** It starts after PR B1 of Step 1 is merged and before PR B2.
   - The Elk Grove city pages are missing until PR B2 merges. `measure_search` is measured again after PR B2 merges.
   - `data/snapshots/` does not exist yet, and PR B1 alone does not publish it: Step 1b does, and its plan is not approved. Until the first snapshots exist, the code is built on test pages and nothing can be measured.
2. **Decided by the owner on 2026-12-25: what the 90% and 80% count.** The owner answered "yes" to the recommendation, which has two parts:
   - A question whose expected sources all lack a snapshot is left out. For `tune` the left-out questions are listed by id, and for `held-out` only their count is printed. Of the 13 answerable Elk Grove questions, 4 depend only on Elk Grove city pages. If they counted as misses, Elk Grove could not get above 69% before PR B2 (9 of 13), so no search could pass. With them left out, Elk Grove can pass although its own city pages were never searched.
   - The target covers both splits, 94 questions: `tune`, 62 questions, and `held-out`, 32 questions.
   - As before, the search is measured again when the missing pages arrive.
3. **Decided by the owner on 2026-12-25: the publisher of the two smaller `bge-m3` files is `gpustack/bge-m3-GGUF` on Hugging Face.** Ollama's own `bge-m3` page lists only the 1.2 GB file.
   - Both files, as listed on 2026-12-25 and not yet downloaded: `bge-m3-Q4_K_M.gguf`, 438 MB, SHA-256 `6d39681b26c61279ac1f82db35a04a05009e94c415b51c858ff571489a82fc06`, and `bge-m3-Q8_0.gguf`, 635 MB, SHA-256 `950f4a8e5e19477a6d3c26d2f162233c20002c601f75e4b002e3239997821167`.
   - The SHA-256 of each file is checked on download, before the file is used. A file with another digest is never given to Ollama. The test is `test_model_file_with_wrong_digest_is_never_added` in `test_add_model_file.py`.
4. **Decided by the owner on 2026-12-25: the gate PR is approved as an outline.** The written gate PR plan still needs its own blind plan review before its code is written. No code of this step merges before the gate PR is approved and merged.
5. **Decided by the owner on 2026-12-25:** when neither bge-m3 file meets the target, the 8-bit file is used. The 90% target still applies to later runs and is not lowered. The first full run of Step 3 goes ahead even if it misses the target.
6. **Decided by the owner on 2026-12-25: a full run must not need a second model call per question.** So no search-words way is offered.

## Key insights

- About 350 passages means an exact scan is fast. No vector index.
- Search needs both meaning and exact words. "AR-11" and "I-751" are poor matches for meaning-based search alone.
- Sources are in English, so word matching does nothing for a Vietnamese question except codes such as "I-751". `bge-m3` supports both languages, but its quality here is untested.
- Production embeds every question too, on a server of 1 or 2 GB. The full `bge-m3` is 1.2 GB on disk, too large for 1 GB and tight in 2 GB. Smaller files of the same model exist: 635 MB with 8 bits and 438 MB with 4 bits. So the choice of search is also a choice of server.
- Location is a hard filter in SQL, not a hint to the model. The home city alone drives the search. A Sacramento user can never receive a San José rule by accident. A supported city named in the question is added to the search, so people can compare cities or ask about a job elsewhere. Sacramento and Elk Grove share county sources but not city ones.
- The quality gate refuses every Python file outside `scripts/` and every `.sql` file today, because no check covers them. No code of this step can merge before the gate covers `backend/`.

## Requirements

- Reloading is repeatable: unchanged passages are not embedded again, and removed text disappears.
- `body` is an exact, unbroken piece of the snapshot text. Repeated context is stored apart from it, and the quote check reads `body` only. Otherwise a repeated heading followed by a later paragraph would pass as a quote that the page does not contain.
- A table that fits in one passage stays whole. A longer one is cut between rows, never inside a row, and every later part keeps the header row in `table_header`, so the Medi-Cal table keeps its meaning.
- Each passage keeps its source, heading path and position.
- Retrieval skips every source marked `official: false`. They have no snapshot and are never loaded, searched or used as a referral contact.
- After each load the database matches `data/sources.yaml` and the snapshots: a source that was removed, became `official: false` or lost its snapshot is gone with its passages, and every other `sources` row has its current values.

## Architecture

- `sources(id, title, url, jurisdiction, kind, access, origin, captured_on, last_checked, embedding_digest)`
- `passages(id, source_id, position, heading, table_header, body, content_hash, embedding vector(1024), search tsvector generated)`
- **Context and body.** `heading` is the path of the headings above `body` and of the heading that starts `body`, joined with ` > `. A heading with no text before the next heading of the same or higher level adds nothing to the path, and a later heading of the same or higher level replaces the earlier one in the path. `table_header` is empty unless the passage continues a table. Heading path, table header and body are joined for the embedding, the word match and the prompt only. `content_hash` covers the joined text, so a changed heading is embedded again. Dated note (2027-01-02): this heading rule replaces the earlier wording, which left out the heading that starts `body`. The owner chose the new rule because some official sources have headings only at the top, and the section name is still useful and official (PR 84).
- Search: keep passages where the jurisdiction is in the chain of the user's home city or of a supported city named in the question, rank by embedding distance and by text match, then merge both lists by reciprocal rank. Return 8. The planned city never adds a passage to the search, and no source from the planned city reaches the answer unless the question names that city.
- **Merge.** Each list gives its first 20 passages. A passage scores 1 / (60 + rank) in each list that has it, and equal scores are ordered by source id and position. When no word matches, the embedding list decides alone.
- **Word match.** The PostgreSQL configuration is `english`, for passages and questions. The words that `to_tsvector` gives for the question are joined with OR (`|`), because `plainto_tsquery` joins them with AND: a Vietnamese question with "I-751" would then need every Vietnamese word in the English passage. The list is ranked with `ts_rank`.
- **Form codes.** One to four letters, a hyphen of any kind and one to four digits, with an optional letter at the end, become one word before `to_tsvector`: "I-751" becomes "I751" and "AR-11" becomes "AR11". One immutable SQL function in `db/schema.sql` does this for the passages and for the question. The stored `body` does not change.
- Python calls the database directly through `psycopg`, with no ORM. One function, `embed_text`, calls Ollama over HTTP with the standard library. Vectors of two models, or of two sizes of one model, cannot be compared, so every environment uses the same file.
- **Model digest.** `data/embedding-models.yaml` names both `bge-m3` files, each with its publisher, file name, SHA-256 and the digest that Ollama reports, and says which one the app uses. `sources.embedding_digest` is the Ollama digest of the model that made that source's vectors.
  - `embed_text` stops when the digest that Ollama reports is not the one in the file.
  - The loader embeds every passage of a source again when its `embedding_digest` differs from the model in use, although the text is unchanged.
  - The search refuses to run when any loaded source has another digest than its own model.
- **No silent cut.** `embed_text` sends `truncate: false`, so Ollama returns an error for a text longer than its context instead of a vector for part of it. It also refuses a vector that does not have 1,024 numbers.

## The gate PR, before any code of this step

It has its own short plan, blind plan review and approval (owner decision 4), because it changes the gate, CI and AGENTS.md. This step only fixes its scope:

- `backend/` gets every check that `scripts/` has: lint, format, types, build, security, file checks, type hints and 80% coverage in CI. The `code-evidence` check covers it too.
- `.sql` files are allowed only in `backend/db/`, with a check or a test that runs them.
- **File names.** Modules in `backend/` import each other, and Python cannot import a name with a hyphen in the normal way. They use `snake_case`. AGENTS.md section 2 and the `names` check say so. `scripts/` keeps kebab-case.
- Two modules may not stop mypy with "Duplicate module named", and no `__init__.py` is needed for it.
- CI starts PostgreSQL for the search tests from the image named in `backend/db/postgres-image.txt`, the same file that the computer uses. The tests that need it are in their own files and use invented vectors, so CI never loads `bge-m3`.
- A dependency audit of the hashed requirement files.

## Files

- Create: `requirements-backend.txt`, `data/embedding-models.yaml`, and in `backend/`: `db/schema.sql`, `db/postgres-image.txt`, `database.py`, `jurisdictions.py`, `split_into_passages.py`, `add_model_file.py`, `embed_text.py`, `search_passages.py`, `load_snapshots_into_database.py`, `measure_search.py`
- Tests in `backend/tests/`: `test_split_into_passages.py`, `test_add_model_file.py`, `test_embed_text.py`, `test_jurisdictions.py`, `test_load_snapshots_into_database.py`, `test_search_passages.py`, `test_measure_search.py`
- Test page: `backend/tests/fixtures/dhcs-medi-cal-table.md`, from the source `dhcs-immigration-changes`. It is the saved page, or its archive copy of 2026-12-07 while there is no snapshot, turned into text by the extractor of Step 1. It is trimmed to the heading, the header row and enough rows that the table is cut and the row "LPR subject to the 5-year waiting period" is not in the first part. The PR names its URL and save date. Tests never read the live snapshot, because it changes with each refresh.
- A file that would pass 199 lines is split by what it does.

## Test cases

`test_load_snapshots_into_database.py` and `test_search_passages.py` need PostgreSQL. The others do not. No test calls Ollama: a fake one gives invented vectors.

| File | What the tests prove |
| --- | --- |
| `test_split_into_passages.py` | Every `body` is a substring of its snapshot text. Every word of the text is in exactly one `body`. |
| | With the heading "Rent increases", paragraph A and a later passage B "The limit is 5%", the text "Rent increases The limit is 5%" is in no `body`, and B has the heading in `heading`. |
| | In the Medi-Cal test page, the row "LPR subject to the 5-year waiting period" is whole in one `body`, with the column headers in its `table_header`. A table under the limit is one passage. |
| | A paragraph over the limit, a page with no headings, and one table row over the limit are split as step 5 says. |
| | New passage at each heading, `test_each_heading_starts_a_new_passage`: the short sections "Rent increases" and "Evictions", together under 1,600 characters, give two passages, and each `body` starts with its own heading line. The same holds for a subheading under a section that has text. It fails when short sections are packed into one passage. |
| | Empty heading, `test_empty_heading_stays_with_the_next_heading`: "# Housing" directly above "## Rent increases" and its text gives one passage, whose `body` starts with "# Housing" and holds both headings and the text. It fails when a passage holds only "# Housing". |
| `test_add_model_file.py` | Model file digest, `test_model_file_with_wrong_digest_is_never_added`: a small invented file with one changed byte is an error, and a fake Ollama gets no call. The same file with the listed SHA-256 is added once. It fails when the file is added before or without the check. |
| `test_embed_text.py` | Each of these is an error: Ollama is down, a vector of the wrong size, a text longer than the context, and a digest that is not the one in `data/embedding-models.yaml`. The request holds `truncate: false`. |
| `test_jurisdictions.py` | Each of the three cities gives its own four-level chain. |
| | "o San Jose" and "ở San José" add San José. "quận hạt Sacramento", "quan hat Sacramento" and "Sacramento County" do not add the city of Sacramento. |
| `test_load_snapshots_into_database.py` | Loading twice embeds nothing the second time. |
| | On a changed page, only the new passages are embedded, and the removed text is gone. A passage that only moved gets its new `position` and is not embedded again. A changed heading updates `heading`. |
| | Only a heading changed, `test_changed_heading_alone_embeds_the_passage_again`: "Limits for 2026" becomes "Limits for 2027", and a later passage under it keeps the same `body`. That passage gets a new `content_hash` and is embedded again, and passages under other headings are not. The same holds when only the `table_header` of a later table part changed. It fails when `content_hash` covers `body` only. |
| | Embedded text, `test_embedded_text_holds_heading_and_table_header`: the text sent to the fake Ollama holds the heading path, the table header and the `body`. It fails when only `body` is sent. |
| | An `official: false` source is never loaded. |
| | A source that is removed from the list, becomes `official: false` or loses its snapshot is deleted with its passages, one test each. |
| | A `jurisdiction` corrected from `us-ca-sacramento-county` to `us-ca-sacramento`, with the same text, is updated, and an Elk Grove search no longer returns the source. |
| | A source without a snapshot is listed in the output. When no snapshot exists at all, the loader stops and deletes nothing. |
| | When Ollama is down or returns a vector of the wrong size, the source keeps its old passages. |
| | With another model digest and the same text, every passage is embedded again. |
| `test_search_passages.py` | A Vietnamese question that contains "I-751" finds the I-751 passage by word match alone. The same holds for "AR-11". A long English question matches a passage that has only some of its words. |
| | Word match outside `body`, `test_words_only_in_heading_or_table_header_are_found`: a word that is only in `heading` finds the passage by word match, and so does a word that is only in `table_header`. It fails when `search` covers `body` only. |
| | Form code, hyphen of any kind: a page that writes "I‑751" with a non-breaking hyphen (U+2011) or "I–751" with an en dash (U+2013) is found by word match for the question "I-751", and the other way round. The stored `body` keeps the character of the page. |
| | Form code, letter at the end: "I-864A" gives the one word "i864a" in the passage and in the question, and does not match a passage that has only "I-864". |
| | Form code, length: "EOIR-42B" and "I-1234" each become one word. "COVID-19", with five letters, and "CA-95110", with five digits, are not joined. |
| | Merge, one list only: a passage that only the embedding list has, and one that only the word list has, are both returned. |
| | Merge, no matching word: a Vietnamese question whose words are in no passage returns the 8 nearest passages by embedding, in that order. |
| | Merge, score: a passage with ranks 5 and 14 in the two lists comes before one with ranks 1 and 20, and a passage with ranks 1 and 13 comes before one with ranks 5 and 8. A constant below 60 fails the first case, and one above 60 fails the second. |
| | Merge, equal scores: of two passages that are each first in one list only, the lower source id comes first, and within one source the lower position. Both cases hold when the passages are loaded in the opposite order. |
| | Merge, 20 from each list: a passage at rank 20 in both lists comes before one that is first in one list only. A passage at rank 21 in one list gets no score from that list. One test for each list. |
| | A search returns no `official: false` source. |
| | The search refuses to run when its model and the database have different digests. |
| | The city cases under Success criteria. |
| `test_measure_search.py` | Results are separate by city, by language and by split. Vietnamese without accents has its own line, and "đ" becomes "d". |
| | A question whose expected sources all lack a snapshot is left out. For `tune` it is listed by id, and for `held-out` only the count of these questions is printed. The results are shown with and without these questions. |
| | For `held-out`, no question, question id or missed source is printed. |

## Steps

1. On the MacBook, when this step starts and not before: run PostgreSQL with Podman on `127.0.0.1:5432`, and pull the two `bge-m3` files. The owner approved both on 2026-12-25 (`plan.md`, Needed from you), so do not ask again.
   - **Podman.** Use the existing Podman if there is one, and leave its other containers and settings alone. Version 6.0.2 was there on 2026-12-25, with its machine stopped. The approval does not mention installing Podman, so ask the owner if it is missing.
   - **Image.** `docker.io/pgvector/pgvector:1.0.0-pg18@sha256:63e9cea029fb69c2afb405eadc3e39e40d0619028d7745d203c04fd3352d3f2d`, read from Docker Hub on 2026-12-25. It covers the MacBook (arm64) and an amd64 server. It is written only in `backend/db/postgres-image.txt`, which the computer, CI and later the server read. The tag `pg18` alone moves, so it is not used.
   - **Model files.** Record both files of owner decision 3 in `data/embedding-models.yaml`, and download only those. `add_model_file.py` compares the SHA-256 of a downloaded file with the one recorded there, and gives the file to Ollama only when they are equal. Then record the digest that Ollama reports. This needs `pyyaml` from step 2.
   - Ollama and `qwen2.5:7b` (4.7 GB) were there on 2026-12-13. Ollama runs directly on macOS and not in a container, because a container on macOS cannot use the graphics processor.
2. Write `requirements-backend.txt` with `psycopg[binary]`, `pgvector` and `pyyaml`, every transitive package pinned with its hash, in the way Step 1 pins its packages.
3. Write `db/schema.sql`. The database address comes from `DATABASE_URL` in `.env.local`, which `uv run --env-file .env.local` reads.
4. **Tests first.** For `add_model_file.py` in step 1 and for each of the steps 5 to 8, write its tests from the table above, run them, confirm that they fail for the expected reason, and commit them. Then write the code.
5. Write the splitter. The limit is about 400 tokens, counted as 1,600 characters of `body`, so the splitter needs no model.
   - A new passage starts at each heading, and the heading line is the start of its `body`. A heading with no text of its own stays with the heading below it.
   - A section over the limit is cut between paragraphs. A paragraph over the limit is cut at the end of a line, else at the end of a sentence, else at a space.
   - A table over the limit is cut between rows. One row over the limit stays whole.
   - A page with no headings, such as eCFR or PDF text, has an empty `heading` and is cut by paragraph in the same way.
6. Write the loader. In one transaction per source: update the `sources` row on every run, also when no passage changed, hash each passage, embed only new ones through Ollama, update the `position` of the others, and delete passages that no longer exist. Then delete every source that is not in the list, is `official: false` or has no snapshot, with its passages. List the official sources without a snapshot. If no snapshot exists at all, stop before any change, because a wrong folder would empty the database.
7. Write the search query and `jurisdictions.py`, which turns `us-ca-san-jose` into its four-level chain. All three cities use the same code and differ only in `data/sources.yaml`. The names of cities in a question are found by the rule in `scripts/check-named-places.py` (#83, merged), not by a second one. They are read from the current question only, never from the search text, which also holds the previous question.
8. Write `measure_search.py`: for every answerable question, how often an expected source is in the top 8. Report each city, English and Vietnamese, and `tune` and `held-out` separately. For `held-out` it prints only totals: how many were asked, found and left out. The list of left-out questions by id is printed for `tune` only. Every result is shown with and without the questions whose expected sources all lack a snapshot, and the numbers without them are compared with the target (owner decision 2). Each Vietnamese question is also asked without accents, made by code as in Step 3, and reported on its own line. Measure again after PR B2 merges, and when other missing pages arrive.
9. Two ways to search are compared, and the smallest one that meets the target is chosen. Both are small `bge-m3` files with word match, because a full run must not need a second model call per question (owner decision 6). This step builds and measures both and records the numbers. Step 3 makes the choice from them, before its first full run:
   1. `bge-m3` with 4 bits, with word match
   2. `bge-m3` with 8 bits, with word match
   - When neither bge-m3 file meets the target, the 8-bit file is used, as recorded in owner decision 5.

## Todo

- [x] Owner decisions 1 to 4 and 6 answered on 2026-12-25 and written here
- [x] Owner decision 5 answered on 2026-12-25
- [ ] PR B1 of Step 1 merged, before this step starts
- [ ] Gate PR planned, approved and merged
- [ ] PostgreSQL running, and both `bge-m3` files added after their SHA-256 was checked
- [ ] Every official source that has a snapshot loaded, the missing ones listed, and none of the 2 references
- [ ] Loading twice embeds nothing the second time
- [ ] Both `bge-m3` files measured on every answerable question, in both languages, and in Vietnamese without accents
- [ ] Measured again after PR B2 merges, and when other missing pages arrive

## Success criteria

- An expected source is in the top 8 for at least 90% of the answerable questions, and no city or language falls below 80%. This covers both splits, and questions whose expected sources all lack a snapshot are left out (owner decision 2): listed by id for `tune`, and only counted for `held-out`. When neither `bge-m3` file reaches this, the numbers are recorded and the first full run of Step 3 goes ahead anyway (owner decision 5).
- Every test under Test cases passes.
- Each city returns only its own city, county, state and federal passages, unless the question names another supported city. Automated test for all three cities and for one question that names a second city.
- For an Elk Grove user, "And in San Jose?" adds San José, and the next turn, "OK, and for a job back where I live?", does not, although the previous question is in the search text. Automated test.
- A question that names Sacramento County does not add the city of Sacramento. Automated test.
- The Medi-Cal row "LPR subject to the 5-year waiting period" is in one passage with its column headers. Automated test.

## Risks

| Risk | Response |
| --- | --- |
| Search misses the 90% target | Read only the `tune` misses. Usual causes: splitting or missing words, not the model. |
| A smaller `bge-m3` file finds less | That is measured, and the 8-bit file is the next choice. It needs a server with 2 GB |
| `bge-m3` is weaker than a paid model | Only one function creates embeddings, and reloading everything takes minutes |
| A source has no snapshot yet, because its site refuses every server | The loader lists it. `measure_search.py` counts questions that depend on it separately, so a missing page does not look like bad search |
| The gate PR grows into more harness work | Its scope is the list above. Anything else waits |

## Security

- PostgreSQL listens only on this computer. All queries use parameters.

## Next

Step 3 calls `search_passages.py`. Its quote check reads `body` only.
