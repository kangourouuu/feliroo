# Feasibility test, 2026-12-13

## Page access

- The computer used is on a network in Vietnam. 46 of 64 sources load there and 18 are refused, most of them in a normal browser too.
- Archive copies exist for all 18 refused sources and were read.
- **Not tested:** whether those sites accept a U.S. server.

## Library size

All 64 sources hold about 70,000 words, roughly 100,000 tokens, or 250 to 350 passages. A vector index is not needed at this size.

## Text extraction

42 sources were checked for a key fact after extraction.

| Method                                                               | Result                                                                                                |
| -------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| `trafilatura` default                                                | Lost the key fact on 7 pages, including the REAL ID document list and the 60-day health plan deadline |
| `trafilatura` with `favor_recall`                                    | Still failed on 4 of those 7                                                                          |
| Take `<main>`, or `<body>` if absent, and convert with `markdownify` | Kept the fact on all 7, and on 2 control pages including the Medi-Cal table                           |

Two special cases: the Federal Register API returns only a summary, so fetch its `body_html_url`. eCFR returns XML.

## Tools

- `pgvector` 1.0.0 from Homebrew supports `postgresql@18` and `@19`, not `@17`.
- `ai` 7.1.5 works with `ollama-ai-provider-v2` 4.1.0, which needs `zod` 4.
- Structured output uses `generateText` with `Output.object({ schema })`.
- Installed: Node 24, pnpm, uv, Ollama with `qwen2.5:7b`, `gh` signed in. Missing: PostgreSQL, Docker.

## Prices per million tokens

| Model                 | Input | Output | Source                                  |
| --------------------- | ----- | ------ | --------------------------------------- |
| Claude Haiku 5.5      | $0.10 | $0.50  | Anthropic price table cached 2026-11-03 |
| Claude Sonnet 5.5     | $2.00 | $10.00 | Same                                    |
| Gemini 3.5 Flash-Lite | $0.30 | $2.50  | Google price page, 2026-12-13           |
| Gemini 3.8 Flash      | $1.50 | $7.50  | Same, rates from 2027-01-01             |

Google uses free-tier prompts to improve its products. Paid-tier prompts are not used.

## Cost estimate

Assumes 5,000 input and 800 output tokens per question. Replace with measured numbers in Step 3.

| Model                 | One question | All 61 questions |
| --------------------- | ------------ | ---------------- |
| Claude Haiku 5.5      | $0.001       | $0.05            |
| Gemini 3.5 Flash-Lite | $0.004       | $0.21            |
| Gemini 3.8 Flash      | $0.014       | $0.82            |
| Claude Sonnet 5.5     | $0.018       | $1.10            |

## Update, three cities

The scope grew to San José, Sacramento and Elk Grove after this test.

- 73 sources: 53 load from Vietnam and 20 are refused. 58 are federal or state sources shared by every city.
- City of Sacramento and Sacramento County pages load. Elk Grove and the Sacramento court refuse. The Elk Grove tenant page has no archive copy, so its one fact is unconfirmed.
- The `<main>` method kept the checked facts on 7 of 7 new web pages.
- 72 questions: 61 answerable, 9 refer, 2 no-source. One full run costs about $0.06 with Haiku 5.5, $0.25 with Flash-Lite, $0.97 with Gemini 3.8 Flash and $1.30 with Sonnet 5.5.
- No official page says Elk Grove has no rent cap. Only property management sites say so. The bot states the state limit and says no city rule was found.

## Update on 2026-12-14: healthcare questions and Vietnamese

- 82 sources: 60 load from Vietnam and 22 are refused. The 9 new ones cover plan costs, existing conditions, medicine and clinics.
- 83 questions: 71 answerable, 10 refer, 2 no-source. 29 also have a Vietnamese version and 4 are real Vietnamese questions, so a full run is 112 answers and about $0.10 with Haiku 5.5.
- The 2027 price table extracts "$65" as "$652" and "$100" as "$1001", because footnote marks join the price. Dropping digits that are smaller than the one before them fixed all affected prices in `pdfplumber`.
- FDA and CBP pages allow temporary visitors a 90-day supply of medicine. The FDA page defines that group as people who are not permanent residents. Neither page says what applies to someone arriving on an immigrant visa.
- `bge-m3` is described as supporting more than 100 languages. Its quality on these Vietnamese questions is not tested yet.

## Update on 2026-12-14: after the question review

- 83 sources and 90 questions: 78 answerable, 10 refer, 2 no-source. 37 have a Vietnamese version, so a full run is 127 answers.
- `oag.ca.gov/rentcaps` loads from Vietnam and lists the state cap by county and date. Santa Clara and Sacramento counties are both 8.6% for increases starting 2026-08-01 to 2027-07-31.
- The same page lists local rent laws. San José and Sacramento are there and Elk Grove is not. This is official support for "no city rule was found", but not proof that none exists.
- Its Vietnamese link is Google Translate, so it is not used as a wording reference.
- San José's wage page says its rate covers "work performed within the City", so the place of work decides, not the home address.

## Access test from a U.S. server on 2026-12-14

The GitHub runner reported `loc=US`. Page titles and sizes were checked, not only the status code.

| Result                                      | Sources                                                                                                                                                                                                                 |
| ------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 13 of 22 refused sources now load           | 6 USCIS, 2 TSA, 3 DHCS, Selective Service, CBP                                                                                                                                                                          |
| 9 still refused                             | `ssa-immigrant-visa`, `hrsa-health-centers`, `scc-immigrant-benefits`, `scc-immigrant-resources`, `sj-rent-stabilization`, `sj-tenant-resources`, `sj-minimum-wage`, `sac-county-court-tenant-faq`, `eg-tenants-rights` |
| 2 load from Vietnam but not from the runner | `fda-personal-importation` (404), `edd-unemployment` (403)                                                                                                                                                              |

- Location explains the 13. The other 11 may refuse data center addresses, which is not confirmed. They are not bypassed.
- 72 of 83 sources can refresh daily on the runner. FDA and EDD can be saved from the developer's computer.
- 8 of the 9 have an archive copy. `eg-tenants-rights` has none.
