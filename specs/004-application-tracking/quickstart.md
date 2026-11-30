# Quickstart: validating Application Tracking (004)

Everything below uses synthetic data and the test doubles; no real mail, no real AI, nothing sent.

## Prerequisites

- Dev stack: `docker compose -p job-agent up --build -d`, then `GET http://127.0.0.1:8000/api/v1/health` is ok.
- Backend tests: `PYTHONPATH=backend backend/.venv/Scripts/python.exe -m pytest backend/tests -q`.
- E2E: `node frontend/e2e/prepare.mjs`, `docker compose -p hiretitan-e2e -f docker-compose.yml -f docker-compose.e2e.yml up --build -d`, then `npx playwright test` in `frontend/`.

## Scenarios

1. **Known confirmations (US1, SC-001)**: put the synthetic LinkedIn, Wellfound and Workable confirmations in the fake Gmail folder; run "Check job-alert mail". Expected: three jobs in In pipeline as applied with the email's dates, sources LinkedIn, Wellfound, Company site (Workable); Home shows "3 applications added from email"; the fake LLM recorded no call.
2. **Personal data (FR-011, SC-003)**: the Workable fixture contains a name, an email address, a resume file name and screening answers. Expected: none appears in any table (security test scans the database) or in any recorded AI request.
3. **Undo (FR-016)**: open the summary from the Home notice, press Undo on one change. Expected: the job goes back to where it was (or disappears if created); after 7 days (clock moved) Undo answers "too late".
4. **Alerts are not applications (US2, SC-002)**: the synthetic Indeed recommendation and LinkedIn alert emails. Expected: jobs in Explore, none applied.
5. **Unknown format (US2, SC-004)**: a synthetic confirmation from an unlisted platform added as a confirmation sender; the scripted AI answers `confirmation`, then `unsure` for a second email. Expected: the first is applied; the second is in Explore with "check whether you applied". Real model: `PYTHONPATH=backend backend/.venv/Scripts/python.exe -m evals.run confirmations --models fast --yes`.
6. **Mark as sent (US3, US4)**: on a job page with an email draft press Mark as sent, choose Application. Expected: applied via email, Undo shown. For a connection request draft, pick a contact. Expected: inquired via connection request, contact shown in the job's outreach history.
7. **Asked once (FR-020)**: leave a draft unmarked, open a new Mikasa conversation. Expected: one "Did you send it?" card; after Not yet, a further new conversation shows no card.
8. **Pasted links (US5, SC-008, SC-009)**: paste a link to the synthetic Greenhouse posting (job shown to add, no AI), a LinkedIn job link (no request made; "paste the description"), `http://127.0.0.1/admin`, `file:///etc/passwd` and a short link that redirects to a private address (all refused with a reason, no request to the target).
9. **Source tags (FR-017a)**: Explore and In pipeline rows show a coloured tag per source with its name; the theme contrast test passes in light and dark.
