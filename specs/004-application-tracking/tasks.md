---
description: "Task list for 004-application-tracking"
---

# Tasks: Application Tracking

**Input**: Design documents from `specs/004-application-tracking/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/rest-api.md](contracts/rest-api.md), [contracts/actions.md](contracts/actions.md), [quickstart.md](quickstart.md).

**Tests**: **Mandatory** (constitution V). Every test name carries the FR, SC, US or EC id it verifies. Every task is one red → green → refactor cycle and **one commit** (made when Ravi says so, with the commit skill). All fixtures are synthetic (Jane Doe, Acme); never the maintainer's real emails.

**Organization**: Setup, Foundational (migration, channels on marks, source tag), then US1 (known confirmations, mergeable alone), US2 (unknown formats and alerts), US3 (recording sent emails), US4 (LinkedIn outreach and contacts), US5 (pasted links), Polish. Implementation pauses for Ravi's review at the end of every phase.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1–US5 from spec.md; Setup, Foundational and Polish tasks have no story label
- Paths: `mail/…`, `search/…`, `drafts/…`, `actions/…`, `assistant/…`, `prompts/…` = `backend/src/hiretitan/…`; tests under `backend/tests/…`; frontend under `frontend/src/…`
- Frontend: format new code with `--no-semi --single-quote --print-width 100`; never run plain `prettier --write` on existing files. After an API change run `npm run gen:api` in `frontend/` and commit `backend/openapi.json` and `frontend/src/api/schema.d.ts` with the task.
- The no-send scanner bans `.delete()`/`.post()`/`.put()`/`.patch()` method-call names in scanned packages; name repo methods `remove`, `clear_*`, `set_*`, `save`.
- After each phase rebuild the dev stack: `docker compose -p job-agent up --build -d`, then wait for `/api/v1/health`.

---

## Phase 1: Setup

- [X] T001 Record the baseline on `004-application-tracking`: backend suite, ruff, ruff format, mypy --strict, lint-imports, frontend tests, eslint and build all green; note counts in `docs/CONTEXT.md`.

---

## Phase 2: Foundational (blocking prerequisites)

- [X] T002 Migration `backend/alembic/versions/0030_application_tracking.py` with models: `mail_senders.purpose` and `mail_read_messages.purpose` gain `application_update` (the existing column; as built instead of a new `kind`), `mail_senders.site` gains `wellfound`, `workable`; `jobs.applied_via` (`linkedin`, `wellfound`, `indeed`, `naukri`, `other_site`, `company_site`, `email`; nullable; "may be set only when `applied_on` is") and `jobs.inquired_via` (`email`, `linkedin_message`, `connection_request`; nullable; only when `inquired_on` is); `job_sources.kind` gains `email_confirmation` and `pasted_link`; `outreach_drafts.sent_on` (date) and `sent_asked_at` (timestamptz); `company_contacts.source` gains `mikasa`; new tables `application_readings` and `outreach_records` exactly as in data-model.md (bounded `company` 120, `title` 200, `place` 200; `message_id` unique; `undo_until`; `seen_at`; FKs SET NULL / CASCADE as listed). Tests first: `tests/integration/test_migration_0030.py` (upgrade, downgrade, check constraints reject bad values) in `mail/infra/models.py`, `search/infra/models.py`, `drafts/infra/models.py`.
- [X] T003 Marks carry a channel: `search/application/pipeline.py` `mark_applied(..., via=None)` and `mark_inquired(..., via=None)` set and clear `applied_via`/`inquired_via` with the date; unmark clears them; existing actions pass `None`. Tests: `tests/unit/search/test_pipeline_channel.py` (FR-017, FR-022, FR-023).
- [X] T004 [P] Source tag key on job cards and detail: `search/domain/source_tag.py` derives one of `linkedin`, `wellfound`, `indeed`, `naukri`, `other_site`, `company_site`, `email_alert`, `email`, `pasted`, `search` from the first source and `applied_via`; expose `applied_via`, `inquired_via`, `source_tag` in the jobs API; `npm run gen:api`. Tests: `tests/unit/search/test_source_tag.py`, `tests/api/search/test_job_source_tag.py` (FR-017).
- [X] T005 [P] `frontend/src/components/SourceTag.tsx` with one theme token pair per source key in `frontend/src/theme/theme.css` (the theme is dark only), the label always as text; replace the grey `Pill` source tags in `features/explore/PipelinePage.tsx`, the Explore rows and the job page. Tests: `SourceTag.test.tsx` and the theme contrast test (FR-017a).

**Checkpoint**: rebuild the stack; Ravi reviews the coloured source tags.

---

## Phase 3: User Story 1 - Confirmation emails from known platforms mark jobs applied (P1) 🎯 MVP

**Goal**: LinkedIn, Wellfound and Workable confirmations become applied jobs in In pipeline with no AI. **Independent test**: quickstart scenarios 1–3.

- [X] T006 [P] [US1] Classifier `mail/domain/confirmations/classify.py`: confirmation vs invitation wording on subject and first lines; invitation wins. Tests `tests/unit/mail/test_confirmation_classify.py` with ≥20 synthetic alert/recommendation emails (Indeed "could be a strong match", LinkedIn alerts) rejection, interview-invite and withdrawal emails (none is a confirmation; EC), and the three confirmations (FR-006, SC-002).
- [X] T007 [P] [US1] Personal-data cut `mail/domain/confirmations/cut.py`: keep lines up to the job heading block; drop from markers ("Personal information", "Here's a copy of your application", "Answers", "Resume", "Name", "Email", "Phone"). Tests `tests/unit/mail/test_confirmation_cut.py` with a Workable-style fixture carrying a name, email, file name and salary / notice answers (FR-011).
- [X] T008 [P] [US1] Fixed readers `mail/domain/confirmations/{linkedin,wellfound,workable}.py` → `ConfirmationJob(company, title, place, applied_on, platform, link, pay_text)`; LinkedIn "Applied on <date>"; Wellfound title kept whole with its dash, "You applied today" = received date, `₹…K` pay line; Workable "for the <title> job". Synthetic fixtures in `tests/fixtures/mail/confirmations/`; tests `tests/unit/mail/test_confirmation_readers.py` (FR-004, FR-005, US1-AS1/3/4).
- [X] T009 [US1] Confirmation senders: `mail/domain/senders.py` and `mail/infra/seed.py` seed the three confirmation senders with `kind='confirmation'`; `SITES` gains `wellfound`, `workable`; `GET/POST /mail/senders` carry `kind` and `platform`. Tests `tests/api/mail/test_confirmation_senders.py` (FR-002).
- [X] T010 [US1] Application use case `search/application/applications.py`: match by canonical link or platform id (LinkedIn `jobs/view/<id>` → `ats_vendor='linkedin'`), else same company and similar title; one match moves to applied (keeps an earlier applied date; inquired becomes applied); none creates the job in `applied` with source `email_confirmation`, skipping rules and relevance; two or weak matches → `left_for_person` with a possible duplicate; stores the confirmation's `pay_text` on the job when the job has none (FR-018); writes an `application_readings` row with `before` and `undo_until = +7 days`; never adds a company. Tests `tests/integration/search/test_applications.py` (FR-013..015, FR-019, SC-005, US1-AS1/2/5, EC same job/two jobs/hidden/deleted/read twice).
- [X] T011 [US1] Check routing `mail/workflow/check.py`: Gmail query covers confirmation senders; a confirmation goes cut → fixed reader → applications port; an email body is never stored; summary counts `confirmations`, `applications_changed`. Tests `tests/workflow/mail/test_check_confirmations.py` with the fake Gmail, asserting no LLM call and no HTTP request at all during a check over link-bearing fixtures (FR-001, FR-003, FR-010, FR-012, SC-001).
- [X] T012 [US1] Undo and the readings API `mail/api/applications.py`: `GET /mail/applications`, `GET /mail/applications/notice`, `POST /mail/applications/seen`, `POST /mail/applications/{id}/undo` (`409 undo_expired`, `409 changed_since`, `404 not_found`) per contracts/rest-api.md; `npm run gen:api`. Tests `tests/api/mail/test_applications_api.py` (FR-016, FR-016a, SC-007, US1-AS6).
- [X] T013 [P] [US1] Privacy test `tests/security/mail/test_confirmation_private.py`: after a check over the fixtures no stored row or recorded AI request contains the fixture's name, email, phone, file name or screening answers (SC-003).
- [X] T014 [US1] Frontend: Home notice "N applications added from email" (`features/home/`) opening a summary list with each change and Undo; In pipeline shows `applied_via` through `SourceTag` and the salary note on the job page. Tests in `features/home/*.test.tsx` and `features/explore/PipelinePage.test.tsx` (FR-016a, FR-017, FR-018).
- [X] T015 [US1] Playwright journey `frontend/e2e/application-tracking.spec.ts` part 1 with synthetic confirmations in the fake Gmail folder (`frontend/e2e/prepare.mjs`): check → notice → In pipeline → Undo.

**Checkpoint**: rebuild; Ravi reviews US1 (mergeable alone).

---

## Phase 4: User Story 2 - Unknown confirmation formats and recommendations are told apart (P2)

**Goal**: only real confirmations mark applied; unsure never does. **Independent test**: quickstart scenarios 4–5.

- [X] T016 [P] [US2] Prompt `prompts/read_application_email/v1/` (`system.md`, `schema.py`, `checks.py`, `meta.yaml` tier `fast`): input the cut text; output `{kind, company, title, place, applied_on}`; checks keep only words of the email and a date in it. Tests `tests/unit/prompts/test_read_application_email.py` (FR-007).
- [X] T017 [US2] AI fallback `mail/workflow/ai_read.py` and `check.py`: a confirmation-sender email no fixed reader reads goes through the quarantined path; `confirmation` → applications port; `unsure` or failure → job to Explore with the note "this email may be an application: check whether you applied"; no key or unavailable AI → `needs_ai`, counted. Tests `tests/workflow/mail/test_confirmation_ai.py` with the scripted fake LLM (FR-007..009, US2-AS2..4).
- [X] T018 [US2] Resolve a `left_for_person` reading: `POST /mail/applications/{id}/resolve` (`{job_ref}` or `{add_as_new: true}`, `409 already_resolved`) and the summary UI choice. Tests `tests/api/mail/test_applications_resolve.py` and a component test (FR-013).
- [X] T019 [P] [US2] Eval `backend/evals/confirmations/` (cases, runner, `evals/run.py` choice): synthetic unknown-platform confirmations and recommendations; scores SC-004; harness tested with a scripted AI in `tests/unit/evals/test_confirmations_eval.py`.

**Checkpoint**: rebuild; Ravi reviews US2; Ravi runs `python -m evals.run confirmations --models fast --yes` before merge.

---

## Phase 5: User Story 3 - Mikasa records an email the person sent (P2)

**Goal**: a sent email draft becomes applied or inquired via email. **Independent test**: quickstart scenarios 6 (email) and 7.

- [X] T020 [US3] Use case `drafts/application/sent.py` `record_sent(draft, purpose, contact, sent_on, recorded_by)`: email needs `purpose` (`application` → applied via email; `question` → inquired via email); applied jobs keep their state; writes `outreach_records` with `before` and `undo_until = +7 days`; sets `outreach_drafts.sent_on`; undo restores (`changed_since` check). Tests `tests/integration/drafts/test_record_sent.py` (FR-021..023, FR-025, US3-AS2/4/5).
- [X] T021 [US3] API `POST /drafts/{id}/sent` (`422 purpose_needed`), `POST /drafts/{id}/sent/ask-dismissed`, `POST /outreach/{id}/undo`, `GET /jobs/{id}/outreach`, draft items gain `sent_on` and `ask_sent`; `npm run gen:api`. Tests `tests/api/drafts/test_sent_api.py` (FR-020, FR-025, FR-026).
- [X] T022 [US3] (as built: "Mark as sent" and the one-time card under each draft; "What you sent" with Undo on the job page; in a new Mikasa conversation the app itself asks about up to three settled drafts from `GET /outreach/to-ask`, with "Open the draft" and "Not yet"; tests `OutreachHistory.test.tsx`, `SentQuestions.test.tsx`, `test_sent_api.py`) Frontend: "Mark as sent" under every draft in `features/drafts/DraftPanel.tsx` (email asks Application or Question), the job page outreach history, and the one-time "Did you send it?" card on the job page and in a new Mikasa conversation (`features/assistant/`), answered or dismissed once. Tests in `DraftPanel.test.tsx`, `MikasaPanel.test.tsx` (FR-020, FR-026, US3-AS1/3).
- [X] T023 [US3] Mikasa: action `record_sent_draft` (small) in `actions/outreach.py` per contracts/actions.md; prompt `mikasa_chat` v2 with the sent-draft rule. Tests `tests/workflow/assistant/test_record_sent.py` with the scripted LLM (FR-020, FR-022).

**Checkpoint**: rebuild; Ravi reviews US3.

---

## Phase 6: User Story 4 - Mikasa records LinkedIn outreach and who it went to (P3)

**Goal**: LinkedIn messages and connection requests become inquiries with a contact. **Independent test**: quickstart scenario 6 (connection request).

- [X] T024 [US4] `record_sent` with a contact: pick by ref from the company's contacts, or a new contact (name required; role and `linkedin_url` optional; `source='mikasa'`; an existing same-name contact is offered instead of a duplicate); `409 company_not_listed` unless `add_company`. Tests `tests/integration/drafts/test_record_sent_contact.py` (FR-024, US4-AS1..3, EC same-name contact).
- [X] T025 [US4] (as built: the contact fields and `add_company` are arguments of `record_sent_draft`; Mikasa asks before passing `add_company`, so there is no separate card) Mikasa actions `add_contact_and_record_sent` (small) and `add_company_for_job` (risky card) in `actions/outreach.py`; prompt v2 rule to ask whom it went to, offering contacts by ref. Tests `tests/workflow/assistant/test_linkedin_outreach.py` (FR-024, US4-AS4).
- [X] T026 [US4] Frontend contact picker on "Mark as sent" for LinkedIn drafts (company contacts, or add name, role, profile link; add company after confirming). Tests `ContactPicker.test.tsx` (FR-024).
- [X] T027 [P] [US4] Extend the `mikasa` eval (`backend/evals/mikasa/cases.py`) with recording cases: email as application vs question, picking a contact, a new contact; scored under its own label "004 SC-006 recorded in at most two answers" so it is not confused with 002m's SC-006; 002m's checks stay green with the scripted model.

**Checkpoint**: rebuild; Ravi reviews US4.

---

## Phase 7: User Story 5 - A pasted job link is read when the site allows it (P3)

**Goal**: permitted links are read safely; everything else asks for a paste. **Independent test**: quickstart scenario 8.

- [X] T028 [P] [US5] Link guards `search/domain/link_safety.py`: only `http`/`https`; no user name or password; forbidden hosts (`linkedin.com`, `naukri.com`, `indeed.*`, `wellfound.com`, `angel.co`, `cutshort.io`, `instahyre.com`, `foundit.in`, `glassdoor.*` and sub-domains) refused before any request. Tests `tests/unit/search/test_link_safety.py` (FR-028, FR-028a).
- [X] T029 [US5] (as built: `search/infra/link_reader.py`, since it needs the infra fetcher and parser; the fetcher checks the link guards at every hop and reports a `reason`; a page without JSON-LD job data asks for a paste, the AI page reader is not used because its prompt lists jobs rather than reading one) `search/application/link_job.py`: vendor link → public-API description reader (no AI); other hosts → careers-page fetcher (private-address block, ≤3 redirects each re-checked including the forbidden list, robots.txt, 2 MB, 10 s), JSON-LD `JobPosting` or `extract_jobs_from_page` when a key is set, else `paste_needed` with a reason and sentence; untrusted text screened. Tests `tests/integration/search/test_link_job.py` with intercepted requests and `tests/security/search/test_link_attacks.py` (local and private addresses, DNS to private, `file:`/`javascript:`, credentials, redirect chains to private or forbidden hosts, oversized body) asserting no request reaches the target (FR-027, FR-027a, FR-028a/b, FR-029, SC-008, SC-009).
- [X] T030 [US5] (as built: action test in `tests/unit/actions/test_read_job_link.py`; prompt v2 reads a link only when the person did not give the title and company; one `mikasa` eval case for a forbidden link) API `POST /jobs/from-link` per contracts/rest-api.md (never 5xx for an unreadable page) and Mikasa action `read_job_link` (read) with the prompt v2 rule; `npm run gen:api`. Tests `tests/api/search/test_from_link_api.py`, `tests/workflow/assistant/test_read_job_link.py`.
- [X] T031 [US5] (as built: "Read the link" fills the fields for the person to check and save; "Open posting" shows the real domain beside it; the mismatch flag is not built because the app never shows link text from emails or pages, only "Open posting") Frontend: the Add a job dialog takes a link, shows the read job to add or the plain reason with the paste field; links show their real domain and open as plain links in a new tab, a text/target domain mismatch is flagged (FR-028c). Tests in `features/jobs/PasteJobDialog.test.tsx` and `lib/` link tests.

**Checkpoint**: rebuild; Ravi reviews US5.

---

## Phase 8: Polish & cross-cutting

- [X] T032 [P] Docs: `docs/user-guide/application-tracking.md`, `docs/architecture.md` section, `specs/004-application-tracking/success-criteria-map.md`, `docs/CONTEXT.md` entry.
- [ ] T033 Ravi runs the evals on his key: `confirmations --models fast` and `mikasa --models fast`; commit the reports; SC-004 and Mikasa's SC-002..SC-006 must pass on `fast` before merge.
- [ ] T034 Final review and gates: reviewer agents (Python/FastAPI, security, database, React) over the branch; full backend suite with the coverage gate; all Playwright journeys twice; rebuild the stack; open the PR. *(2026-11-30: everything done except the PR, which waits for T033 and Ravi's OK to commit.)*

---

## Dependencies & execution order

- Setup → Foundational (T002 blocks everything; T003 blocks US1 and US3; T004–T005 are independent of each other).
- US1 (T006–T015) needs Foundational. US2 needs US1's routing (T011) and use case (T010). US3 needs T002–T003. US4 needs US3 (T020–T021). US5 needs only Foundational and can run beside US1–US4.
- Polish after the stories Ravi wants in this PR.

## Parallel opportunities

- T004 and T005; T006, T007 and T008; T013 beside T012; T016 and T019; T027 beside T024–T026; T028 beside any US3/US4 task.

## Implementation strategy

- MVP: Setup + Foundational + US1 (known confirmations) is mergeable alone and gives the main value at zero AI cost.
- Then US2 (safety for unknown formats), US3 and US4 (outreach), US5 (links). Pause after every phase for Ravi's review.
