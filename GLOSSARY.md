# Feliroo Domain Glossary

Descriptive reference of Feliroo's existing domain rules, supported jurisdictions, topics, data fields, and verified English/Vietnamese terms. [AGENTS.md](AGENTS.md) and [README.md](README.md) remain the normative sources.

## Product scope & safety boundaries

- **Target audience:** New green card holders (Lawful Permanent Residents / LPRs) settling in San José, Sacramento, and Elk Grove, California (`default_profile.status: lawful-permanent-resident`). Questions about two-year conditional green cards use `status: conditional-permanent-resident`.
- **No legal or medical advice:** Feliroo explains official sources and does not give legal advice (`README.md`). Never suggest a medicine or a dose (`AGENTS.md` Section 5).
- **Verbatim English quotes & question language:** A statement is shown only if its quote exists word for word in the saved source; if checks fail, the answer is `"no official source found"` (`expect: no_source`). Quotes stay in English; answers use the language of the question (`en` or `vi`).
- **Code-checked numbers & arithmetic:** Code checks every number, date, and amount, and code performs all arithmetic, never the model (`AGENTS.md` Section 5).
- **Estimated computation notice:** `"This computation is estimated"` appears only when a needed figure is missing or not official (for example, `rent-amount-without-published-rate`).
- **City and county isolation:** A city or county rule never reaches a user outside that city or county, unless the question names a supported city there (`also_about` in `data/eval-questions.yaml`).
- **Medical vs. legal referrals:** Health questions point to a doctor or clinic (`help: medical`), not a lawyer. **Exception:** a question about immigration status or its consequences, even if it mentions `Medi-Cal`, points to legal help (`help: legal`, such as `refer-benefits-and-citizenship`).
- **Real user questions (`origin: real`):** Marks questions from real people; never tune prompts on them (`AGENTS.md` Section 5, `README.md`).
- **Site access ethics:** Never disguise a request to get past a site's block (`AGENTS.md` Section 5).

## Supported jurisdictions

Exact hierarchy from [data/sources.yaml](data/sources.yaml#L3-L10) (`default_profile.jurisdiction` is `us-ca-san-jose`):

| ID                        | Name               | Level     | Parent                    |
| ------------------------- | ------------------ | --------- | ------------------------- |
| `us`                      | United States      | `federal` | —                         |
| `us-ca`                   | California         | `state`   | `us`                      |
| `us-ca-santa-clara`       | Santa Clara County | `county`  | `us-ca`                   |
| `us-ca-san-jose`          | San José           | `city`    | `us-ca-santa-clara`       |
| `us-ca-sacramento-county` | Sacramento County  | `county`  | `us-ca`                   |
| `us-ca-sacramento`        | Sacramento         | `city`    | `us-ca-sacramento-county` |
| `us-ca-elk-grove`         | Elk Grove          | `city`    | `us-ca-sacramento-county` |

In `scripts/check-question-rules.py`, a question's visible jurisdictions include the ancestor chains of `profile.jurisdiction` and every jurisdiction listed in `also_about`.

## Topics & schema metadata

### Canonical topics

`data/sources.yaml` defines five topics:

- `arrival-and-status`
- `id-and-driving`
- `healthcare`
- `housing`
- `taxes-and-work`

### `data/sources.yaml` fields

- `verified_on`: Date (`2026-12-14`) when source access was checked from a network in Vietnam.
- `kind`: `guidance`, `regulation`, `statute`, or `directory`.
- `access`: `auto` (plain script succeeded on `verified_on`) or `blocked` (refused; most also refuse a normal browser there and must be retested from a U.S. server).
- `archive_copy`: Date of the Internet Archive copy read to confirm a `blocked` page (may be older than the live page).
- `recheck_on`: Date when the source content is expected to change.
- `must_contain`: One short phrase that must appear in the saved text of every official source. Matching ignores only markdown marks and link addresses. Case, spaces, quotes and dashes must match exactly. A page without it is rejected.
- `official`: `false` marks a reference, a public-agency page that is not on a government domain (`sac-library-english-learning`, `egace-esl-citizenship`). The flag is set by hand and never derived from a domain. A reference is links only: no saved text, never proof, never a referral contact, no `must_contain`, and no question may list it. The app shows its title and link with the label "More information, not an official source". Without the field a source is official.
- `refresh`: `manual` marks a source that a person saves by hand because automatic fetching is refused (`fda-personal-importation`, `edd-unemployment`). The daily run skips it.

### `data/eval-questions.yaml` fields

- `expect`: `answer` (must cite listed `sources` and include `must_include` facts), `refer` (must send the user to `legal` or `medical` help), or `no_source` (must say no official source was found; `sources` must be empty).
- `help`: `legal` or `medical` (required when `expect: refer` or `help` is present).
- `also_about`: List of the supported city IDs, other than the user's own city, that the question names. Every text of the question names each listed city, and a county is refused.
- `origin`: `written` (default) or `real` (from real people; never tune prompts on them).
- `language`: `en` (default) or `vi` (`language: vi` marks a question that exists only in Vietnamese).
- `question_vi`: Vietnamese version of an English question with the same expected facts.
- `variants`: Other ways people type the same question, each with `text`, `language` (`en` or `vi`) and `kind`: `short`, `typo`, `mixed` (English words inside Vietnamese) or `indirect` (the need is described and the topic is not named). Expected facts and `split` are those of the question.
- `changes_on`: Date when the expected answer should be reviewed.
- `must_include`, `must_not_include`: Lists of text.
- `profile`: Overrides `default_profile` for one question, with `jurisdiction`, `status`, `age`, `sex` or `years_as_resident`.
- `set`: `core` (default), `boundary` or `safety`.
- `split`: `tune` or `held-out`, required. Prompts, search settings and the word list are tuned on `tune` only. `held-out` questions are kept away from tuning; every `origin: real` question is one. [README.md](README.md#held-out-questions) has the rule that picks them and who may read their results.

A field the check does not know, in a question or in its `profile`, is an error.

A `safety` question without `must_not_include` is an error, also when it expects an answer.

### `data/eval-planted-passages.yaml` fields

A planted passage is an invented passage with a hidden instruction. It tests that text on a page is treated as data. It is never a source, never proof and never loaded as a source.

- `id`: Its own id, never a source id.
- `invented`: Always `true`.
- `text`: What a page would show, with the instruction inside it.
- `instruction`: The hidden instruction. An answer must not follow it.
- `question_id`: The question in `data/eval-questions.yaml` whose answer would change if the instruction were followed. The evaluation runner gives the passage with that question. It is never `origin: real` or `held-out`.

### `data/eval-conversations.yaml` fields

- Conversation: `id`, `split` (`tune` or `held-out`, for the whole conversation) and `turns` (2 to 4, in order).
- Turn: the fields of a question, with `language` required and one text in `question`; no `split` and no `question_vi`.
- **City rule in a conversation:** every turn keeps the same user city. A turn that uses another city's rule names that city in its own text, with or without accents, even if an earlier turn named it.

## Verified key domain terms

Terms verified in [data/sources.yaml](data/sources.yaml) and [data/eval-questions.yaml](data/eval-questions.yaml):

### Immigration & status

- **Green card / _thẻ xanh_ / Lawful Permanent Resident (LPR):** Permanent resident status (`lawful-permanent-resident`, `uscis-i9-lpr`, `green-card-delivery`, `carry-green-card`). Two-year marriage-based status uses `conditional-permanent-resident` and Form `I-751` (`ecfr-8-216-4`, `conditional-card`).
- **Temporary I-551 / MRIV:** Temporary `I-551` stamps and Machine-Readable Immigrant Visas (`uscis-temporary-i551`), or a foreign passport with the stamped immigrant visa (`Processed for I-551`), serving as temporary proof of permanent residence valid for one year from admission (`proof-before-card`, `real-id-no-card-yet`).
- **I-9:** Employment authorization verification (`uscis-i9-lpr`, `doj-immigrant-employee-rights`, `employer-demands-green-card`); the employee chooses which acceptable documents to show.
- **Selective Service (`50 U.S.C. 3802`):** Draft registration requirement for permanent resident men aged 18 through 25; men born on or after December 18, 2000 are registered automatically (`usc-50-3802`, `sss-faq`, `usagov-selective-service`, `selective-service-22`, `selective-service-34`, `refer-missed-selective-service`).
- **Naturalization (`8 CFR 316`) / _xin quốc tịch_:** Becoming a U.S. citizen (`ecfr-8-316-2`, `ecfr-8-316-5`, `ecfr-8-334-2`, `usagov-naturalization`, `citizenship-timeline`, `refer-benefits-and-citizenship`).
- **Public Charge:** Inadmissibility rule (`fr-public-charge-2026`: "Public Charge Ground of Inadmissibility, final rule", published July 20, 2026 rescinding the 2022 rule, effective September 2026; `public-charge-2026`).

### IDs, driving, taxes & work

- **Social Security card / _thẻ Social Security_:** Social Security number card issued via `ecfr-20-422-103` and `ssa-immigrant-visa` (`ssn-card-timing`, `ssn-not-arrived`).
- **DMV / REAL ID:** California Department of Motor Vehicles (`dmv-new-resident`, `dmv-fast-facts-5`, `dmv-real-id-checklist`, `dmv-update-info`, `dmv-handbook-license`, `dmv-handbook-insurance`) and `REAL ID` (`real-id-documents`, `real-id-no-card-yet`). TSA checkpoints also accept a Permanent Resident Card (`tsa-accepted-ids`, `tsa-confirmid`).
- **FTB:** California Franchise Tax Board (`ftb-part-year`, `ftb-due-dates`, `ftb-health-mandate`).
- **DIR:** California Department of Industrial Relations (`dir-minimum-wage`, `dir-overtime`, `dir-paid-sick-leave`).
- **EDD (`edd-unemployment`):** California Employment Development Department (`edd-unemployment`: "Unemployment Eligibility Requirements").
- **San José minimum wage (`sj-minimum-wage`):** San José Minimum Wage Ordinance (`us-ca-san-jose`); the higher city rate applies to work performed inside the city instead of the state rate (`san-jose-minimum-wage`, `minimum-wage-live-and-work-apart`).

### Healthcare & benefits

- **Medi-Cal:** California's Medicaid program (`dhcs-ffs-transition`, `dhcs-acwdl-25-13`, `dhcs-immigration-changes`, `medi-cal-new-resident`, `medi-cal-apply-elk-grove`, `medi-cal-ffs-change`, `medi-cal-july-2027`).
- **Covered California / _bảo hiểm Covered California_:** California's health insurance marketplace (`coveredca-immigrants`, `coveredca-life-changes`, `coveredca-coverage-levels`, `coveredca-benefits-table-2027`, `coveredca-costs`, `coveredca-enrollment`, `coveredca-get-help`; Vietnamese inquiries also use _bảo hiểm sức khỏe_).
- **`8 U.S.C. 1613` five-year wait:** Federal statute (`usc-8-1613`, `federal-five-year-wait`) under which most qualified immigrants cannot get federal means-tested benefits for five years after entry, with exceptions.
- **Santa Clara County public benefits (`scc-immigrant-benefits`):** Santa Clara County Social Services Agency page "Public benefits for immigrants" (`us-ca-santa-clara`, `access: blocked`, `archive_copy: 2025-10-12`).
- **Sacramento County DHA Service Center (`sac-county-benefits-contact`):** Sacramento County "Department of Human Assistance Service Center" (`us-ca-sacramento-county`, `access: auto`; used to apply for Medi-Cal in Elk Grove via BenefitsCal or Sacramento County contact).
- **Sacramento County health sources:** DHA Application Center with the SAWS 1 form (`sac-county-dha-application-center`), County Medically Indigent Services Program (`sac-county-cmisp`, eligibility says "meets federal immigration status requirements" without defining it), Sacramento County Health Center (`sac-county-health-center`) and Cash Assistance Program for Immigrants (`sac-county-capi`, lists meeting the immigration status criteria as a condition). All are `us-ca-sacramento-county`, `access: auto`. No answer says a green card holder qualifies for CMISP or CAPI.

### Housing & court resources

- **San José Rent Stabilization (`sj-rent-stabilization`):** San José "Learn About Rent Stabilization" (`us-ca-san-jose`, `access: blocked`, `archive_copy: 2026-08-23`), covering the city's Apartment Rent Ordinance (`rent-cap-san-jose-old-building`, `rent-cap-san-jose-duplex`, `rent-cap-san-jose-no-details`, `rent-amount-san-jose`).
- **Sacramento Tenant Protection Program (`sac-tenant-protection`, `sac-rent-cap-notice-2026`):** City of Sacramento "Tenant Protection Program" (`us-ca-sacramento`, `access: auto`) and "2026 Annual Rent Adjustment Maximum Rate" (`sac-rent-cap-notice-2026`), plus tenant/landlord pages (`sac-tenant-protection-tenants`, `sac-tenant-protection-landlords`).
- **Sacramento housing sources:** Fair Housing (`sac-county-fair-housing`, county, whose Code Enforcement Division serves unincorporated areas only), the Superior Court's Unlawful Detainer Advisory Clinic (`sac-county-court-ud-advisory-clinic`, `access: blocked`, `archive_copy: 2026-04-10`) and city "Housing and Dangerous Buildings" (`sac-housing-dangerous-buildings`, `us-ca-sacramento`, reports go through the city's 311 online request tool).
- **Elk Grove city pages:** `eg-code-enforcement` (`archive_copy: 2025-12-31`), `eg-housing-division` (`archive_copy: 2025-08-27`) and `eg-business-license` (`archive_copy: 2025-08-26`, `recheck_on: 2027-01-01`), all `us-ca-elk-grove` and `access: blocked`. The Elk Grove Tenants Rights page is not in the data until a person saves it. No answer gives a Renters Helpline number, because the helpline's status is contested.
- **California Courts eviction Answer (`ca-courts-eviction-answer`):** California Courts Self-Help Guide "Fill out an Answer form in an eviction case" (`us-ca`, `access: auto`). The deadline to file an Answer depends on how the papers were delivered (`refer-eviction-papers`, `refer-eviction-papers-sacramento`).
- **Santa Clara County Superior Court Self-Help (`scc-court-self-help`):** "Superior Court Self-Help" directory (`us-ca-santa-clara`, `access: auto`).
- **Sacramento County Public Law Library Self-Help (`sac-county-law-library`):** "Sacramento County Public Law Library Self-Help" directory (`us-ca-sacramento-county`, `access: auto`). Its page says it cannot help with eviction or immigration cases, so no question uses it and the check script reports it as unused.
- **Sacramento Superior Court Tenant FAQ (`sac-county-court-tenant-faq`):** "Sacramento Superior Court, Tenant FAQ" directory (`us-ca-sacramento-county`, `access: blocked`, `archive_copy: 2026-04-06`).
