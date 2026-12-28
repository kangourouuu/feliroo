# Step 4: Web app

## Context

- [Plan](./plan.md), [Step 3](./phase-03-grounded-answers-and-evaluation.md), [Step 5b](./phase-05b-backend-api-and-sign-in.md)

## Overview

- Priority: P2. Status: Pending. Effort: To be set, after the core. The gate PR below is set in its own plan.
- A small, phone-friendly web app where the proof is part of the answer.

## Key insights

- Many users will be abroad and cannot open the official links. The quote, page title and date must be enough without the link.
- Checks run on the full answer, so it appears all at once. Show progress text instead of streaming words that may be withdrawn.
- Python and the browser code share no types. The OpenAPI file is the contract, so a change on one side that the other does not know must fail a check.
- The quality gate refuses every `.ts` and `.tsx` file today, because no check covers them.

## Requirements

- **Setup, four questions:** home city, planned city, age group (under 18, 18–25, 26–59, 60 or over), and arrival date or "not yet arrived". They describe the person the question is about. The cities are San José, Sacramento and Elk Grove. The page gets them from `/api/cities` of Step 5b, so the browser code holds no second list. The answers are the profile, which is kept on the server. Setup asks for no status and no medical data.
- **Language:** a switch between English and Vietnamese for all screen text. Vietnamese answers show the English quote with a note that the official text is in English.
- **Age limits:** answers always state the exact ages in a rule, because an age group can span a cutoff.
- **Medical details:** the question box asks people not to enter names or medical records.
- **City limits:** the setup screen explains that a mailing address may name a city the home is not in, and links to the Sacramento County check.
- **Answer:** statements with numbered proof cards. Each card shows the quote, title, website name such as `www.sanjoseca.gov`, level of government, and date. The website name comes from the source's `url` and the level from its jurisdiction, because the data has no field for the agency.
- **Dates:** "Checked on" for live pages, "Saved copy from" for archive pages.
- **Links:** sources marked `blocked` show "This official site may not open outside the U.S."
- **References:** a source marked `official: false` appears only as its title and link with the label "More information, not an official source". It is never a proof card. Step 3 returns the ids that fit the question.
- **Refer and no-source answers** look different from normal answers and show where to get help, legal or medical.
- A permanent line says this is information, not legal advice.
- Works by keyboard, at phone width, in light and dark.
- The backend API with e-mail and password sign-in (Step 5b), with Google later, comes before this screen, because the screen needs an account. The page asks for a sign-in with e-mail and password before it shows any question.

## Architecture

```
browser: React page and session cookie only, profile on the server, keyed by the account
   |  POST /api/ask  (types generated from backend/openapi.json)
FastAPI on 127.0.0.1 -> answer_question.py -> PostgreSQL, Ollama, Anthropic
   |  also serves the built page, so there is one address and one process
```

- **Backend:** the API, its limits, the sign-in, the stored profile and the list of cities come from Step 5b. This step adds only the serving of the built page.
- **Contract:** the browser types are generated from `backend/openapi.json` of Step 5b, and CI fails when generating them again changes anything.
- **Frontend:** React with TypeScript, built by Vite, in `frontend/`. No router, state library or component library.
- While the answer is made, the page shows a generating indicator. The answer arrives as one response, with no streaming.
- Installable through a web manifest and icons in `frontend/public/`. The page links the manifest with `crossorigin="use-credentials"`, because Step 5b puts it behind a sign-in with e-mail and password, with Google later. No service worker yet.

## Order of the PRs

The API of Step 5b comes before these PRs.

1. **Gate for `frontend/`.** It brings the project files, one small page with a test, and the generated types, so each new check has something to check.
2. **Screens.**

The gate PR has its own short plan, blind plan review and approval, because it changes the gate, CI and AGENTS.md. This step only fixes its scope:

- `.ts` and `.tsx` files in `frontend/` get lint, format, types, tests with 80% coverage, a build, and the same limits for file length, comments and names. `.css` counts for the length limit.
- CI generates the browser types again from `openapi.json` and fails when they change.
- Installs use the committed lockfile and run no install scripts of packages, except those the plan names. A dependency audit covers it.

## Files

- Create in `frontend/`: `package.json`, `pnpm-lock.yaml`, `tsconfig.json`, `vite.config.ts`, `index.html`, `public/manifest.webmanifest` and icons
- Create in `frontend/src/`: `main.tsx`, `ask-page.tsx`, `sign-in-page.tsx`, `sign-up-page.tsx`, `password-reset-page.tsx`, `profile-setup.tsx`, `answer-view.tsx`, `proof-card.tsx`, `referral-view.tsx`, `profile.ts`, `screen-text.ts`, `ask-api.ts`, `styles.css`, the generated `api-types/`, and a test next to each file that decides something
- Create: `frontend/tests/ask-flow.spec.ts`, the browser test
- Change: `backend/api.py` and `backend/tests/test_api.py` from Step 5b, to serve the built page

## Steps

1. After the gate PR, which brings the browser types, call `/api/ask` of Step 5b with these types.
2. Build the setup screen, with "change" and "delete my data".
3. Build the answer, proof, referral and no-source views with plain CSS.
4. Add loading, error and empty states. The empty state offers five example questions.
5. Add the manifest and icons.
6. Change `backend/api.py` so that the FastAPI app also serves the built page. This small backend change is part of this step, not of Step 5b.
7. Build the sign-in page, the sign-up page and the password-reset page. They call the API of Step 5b, and they need no session.
8. Test in a real browser with Playwright: one answer, one referral, one no-source, and setup. The API runs with fixed answers, so the test needs no key. It also signs in, signs out, and resets a password with a test e-mail sender.
9. Use it yourself for a week and write down every confusing answer.

## Todo

- [ ] Gate PR planned, approved and merged
- [ ] Four states built: answer, refer, no source, error
- [ ] Browser test passes
- [ ] Checked at phone width and by keyboard
- [ ] One week of your own use

## Success criteria

- You can verify an answer without opening any link.
- Deleting data removes the profile from the server.
- A test proves that a new `openapi.json` without new browser types fails CI.
- A test proves that the page shortens an earlier answer of more than 6,000 characters, so the next question is accepted.
- The browser test covers all three outcomes, the same rent question in all three cities, and one question in Vietnamese.

## Risks

| Risk                              | Response                                                                |
| --------------------------------- | ----------------------------------------------------------------------- |
| Answers take too long             | Measure first. Lower the model's effort setting or send fewer passages. |
| Installing on a phone needs HTTPS | Expected. Phone install waits for hosting. Use the computer for now.    |
| A type generator does not support the newest TypeScript | On 2026-12-24 TypeScript is 7.1.2, `openapi-typescript` 7.13.0 asks for version 5, and `@hey-api/openapi-ts` 0.99.0 accepts 7 but was built with 6.0.3. The author tries `@hey-api/openapi-ts` first, and otherwise pins TypeScript 5. |

## Security

- Text is shown as text, never as HTML.
- The API key stays in the backend. No secret is in the browser code.
- With Claude as the answer model, location, age group, arrival date and questions are sent to the model provider, and the setup screen says so. With a local model they stay on the computer.

## Next

Step 6 puts the app on a small server.
