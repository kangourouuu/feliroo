# Step 5b: Backend API and sign-in

## Context

- [Plan](./plan.md), [Step 4](./phase-04-web-app-with-visible-proof.md)

## Overview

- Priority: P2. Status: Pending, after the core. Effort: To be set, after the core.
- Put an API with e-mail and password sign-in on the answer core, so the web app of Step 4 has something to call.

## Requirements

- **API:** FastAPI. `POST /api/ask` checks its input with Pydantic models and calls `answer_question.py`. The request carries the question and up to three earlier turns, because the server keeps no question or answer.
- **Limits of a request:** a question of at most 1,000 characters, at most three earlier turns, each with a question of at most 1,000 and an answer of at most 6,000 characters, clear errors, and a limit for the whole request, the retry included: 60 seconds in production, longer for a local model.
- **Settings:** the answer model, the time limit and the allowed host names are settings, because `local`, `dev` and production differ.
- **Contract:** `backend/openapi.json` is written by a command from the FastAPI app and committed. A test fails when the file and the app differ.
- **Sign-in:** with an e-mail address and a password. Who may create an account is open, see Needed from you in the plan. Google sign-in is a later step, after the MVP. A request with no valid session gets no answer.
- **Password:** it is stored only as a slow hash, and this step's build chooses the hash function. A person who forgets the password resets it through a link sent by e-mail. The link is valid for one hour and can be used once. These values are proposed until the owner confirms them. The reset e-mail needs an e-mail sender, see Needed from you in the plan.
- **Failed sign-ins:** they are limited per account. An account is locked for 15 minutes after 5 failed sign-ins within 15 minutes. The counter for each account is kept in PostgreSQL. These values are proposed until the owner confirms them.
- **Cookie:** the session cookie is HttpOnly, Secure and SameSite. Sessions are stored in PostgreSQL. The browser keeps only this cookie.
- **Profile:** the home city, the planned city, the age group, and the arrival date or "not yet arrived". It is stored in PostgreSQL, keyed by the account. The API saves, changes and deletes it, and reads it for each question. A request reaches only the profile of its own account.
- **Cities:** `GET /api/cities` returns the supported cities, which are the places with `level: city` in `data/sources.yaml`. The check of a profile uses the same list, so no code names the cities. The call needs a session.
- **Caps:** 90 messages a month per person, and 120 model calls a day for the whole app, retries included. The app says so when a cap is reached.
- **Rate limits:** 5 messages a minute for each person and 20 model calls a minute for the whole app. Both are proposed until the owner confirms them. A message over a limit is refused with a plain wording that says when to try again.
- **Server:** it listens only on `127.0.0.1`, answers only requests for `127.0.0.1` and `localhost`, and sends no CORS header, so another website open in the browser cannot use it. This needs FastAPI 0.132.0 or later, which refuses JSON without its content type. Step 6 changes the address, not these rules.
- **Bruno:** the Bruno collection for the API is built in this step, with the backend. No thin HTTP endpoint is built before then.
- This step does not serve the page. Step 4 adds that.

## Files

- Create in `backend/`: `api.py`, `api_models.py`, `write_openapi_file.py`, `openapi.json`, `password_sign_in.py`, `sessions.py`, `profiles.py`, `usage_limit.py`
- Create in `backend/tests/`: `test_api.py`, `test_openapi_file.py`, `test_password_sign_in.py`, `test_sessions.py`, `test_profiles.py`, `test_usage_limit.py`, and `serve_fixed_answers.py`, which serves the app with fixed answers for the browser test of Step 4
- Create: `backend/bruno/`, the folder of the Bruno collection, with no secrets
- Create: `backend/bruno/collection.json`, the export of the Bruno collection, with no secrets, for import into the Bruno app
- Change: `backend/settings.py`, for the settings above, `db/schema.sql`, for accounts, sessions, profiles and the monthly count per person and the daily count of model calls for the app, and `requirements-backend.txt`, for `fastapi` and `uvicorn`, with hashes

## Steps

1. Add the tables for accounts, sessions, profiles and the monthly count per person and the daily count of model calls for the app.
2. Build the sign-in with e-mail and password, the password reset, the limit on failed sign-ins, the sessions and the cookie, with their tests. An account is created by sign-up with an e-mail address and a password, and the password is stored only as a slow hash. Who may create an account is open, see Needed from you in plan.md. The sign-in, sign-up and password-reset pages are built in Step 4, which calls this API.
3. Build the profile part of the API, and the call that returns the cities.
4. Build `/api/ask` with its limits, behind the session check.
5. Add the two caps. Count before each model call.
6. Write `openapi.json` and the test that compares it with the app.
7. Build the Bruno collection for the API, and the test that runs it against the API. Export the collection to `backend/bruno/collection.json` so the owner can import it into the Bruno app. First check in Bruno's own documentation that its export format can be imported again. If it cannot, write a Needed from you item in plan.md instead of guessing a format.

It is Python plus the Bruno collection. The gate of Step 2 covers the Python. The Bruno command-line tool runs the collection. The owner approved the installation on 2026-12-25, so this step installs it. Tests use a fake e-mail sender, fixed passwords and fixed answers, so no test uses the network or a paid model.

## Success criteria

- Tests prove that a password is stored only as a slow hash, and that a forgotten password is reset through the link sent by e-mail.
- Tests prove that sign-up creates one account per e-mail address and stores only the hash of its password.
- Tests prove that a reset link stops working after one hour and after its first use.
- Tests prove that after 5 failed sign-ins within 15 minutes an account is locked for 15 minutes, that a correct password is refused during the lock, and that the lock ends after 15 minutes. These values are proposed until the owner confirms them.
- Tests prove that the session cookie is HttpOnly, Secure and SameSite.
- Tests prove that a request with no valid session gets no answer and reaches no model, and that one account cannot read, change or delete the profile of another.
- Tests prove that the 121st model call of the app on one day does not reach the model.
- A test proves that `answer_question` receives the home city, the other profile fields, the question and the earlier turns of the request, for all three cities.
- Tests prove that an earlier turn that is too long, a question of 1,001 characters, a fourth earlier turn and an unknown city are refused with a clear error.
- A test proves that `/api/cities` returns the three cities, and that a fourth city in a test copy of `data/sources.yaml` is returned and accepted in a profile without a change to the code.
- A test proves that a changed answer field without a new `openapi.json` fails CI.
- A test proves that the Bruno collection runs against the API.
- Tests prove that the 91st message of a person in a month is refused, that the 6th message of a person in one minute is refused, and that the 21st model call of the app in one minute is refused, with the values named in the Requirements as proposed.

## Risks

| Risk | Response |
| --- | --- |
| Strangers sign in and use up the calls | The two caps and the spend limit of Step 6 bound the cost |
| The e-mail sender is not available | Nobody can reset a password, and the app says so. Sign-in with a known password still works |
| A rebuild of the passages removes accounts or sessions | The loader never touches these tables, as Step 6 requires |

## Next

Step 4 puts a screen on this API.
