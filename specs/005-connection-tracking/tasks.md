---
description: "Task list for 005-connection-tracking"
---

# Tasks: Connection Tracking

**Input**: Design documents from `specs/005-connection-tracking/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/rest-api.md](contracts/rest-api.md), [contracts/actions.md](contracts/actions.md), [quickstart.md](quickstart.md).

**Tests**: **Mandatory** (constitution V). Every test name carries the FR, SC, US or EC id it verifies. Every task is one red → green → refactor cycle and **one commit** (made when Ravi says so, with the commit skill). All fixtures are synthetic (Jane Doe, Priya Sharma, Acme); never the maintainer's real emails. The acceptance and alert fixtures follow the layouts recorded in research.md R1 and R10, with invented names and slugs.

**Organization**: Setup, Foundational (migration, the `connections` module, recording without a draft), then US1 (record a request), US2 (acceptances from email), US3 (waiting reminders), US4 (Connections tab), US5 (second Gmail account and the LinkedIn alert reader fixes), Polish. Implementation pauses for Ravi's review at the end of every phase.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1–US5 from spec.md; Setup, Foundational and Polish tasks have no story label
- Paths: `connections/…`, `mail/…`, `drafts/…`, `search/…`, `actions/…`, `assistant/…` = `backend/src/hiretitan/…`; tests under `backend/tests/…`; frontend under `frontend/src/…`
- Frontend: format new code with `--no-semi --single-quote --print-width 100`; never run plain `prettier --write` on existing files. After an API change run `npm run gen:api` in `frontend/` and commit `backend/openapi.json` and `frontend/src/api/schema.d.ts` with the task.
- The no-send scanner bans `.delete()`/`.post()`/`.put()`/`.patch()` method-call names in scanned packages; name repo methods `remove`, `clear_*`, `set_*`, `save`.
- After each phase rebuild the dev stack: `docker compose -p job-agent up --build -d`, then wait for `/api/v1/health`.

---

## Phase 1: Setup

- [X] T001 Record the baseline on `005-connection-tracking`: backend suite, ruff, ruff format, mypy --strict, lint-imports, frontend tests, eslint and build all green; note counts in `docs/CONTEXT.md`.

---

## Phase 2: Foundational (blocking prerequisites)

- [X] T002 Migration `backend/alembic/versions/0031_connection_tracking.py` with models in `connections/infra/models.py`, `mail/infra/models.py`, `drafts/infra/models.py`: new table `connection_requests` exactly as in data-model.md (`job_id` FK `jobs` CASCADE; `contact_id` FK `company_contacts` SET NULL, nullable; `contact_name` text "1-200"; `outreach_record_id` FK `outreach_records` CASCADE, unique; `sent_on` date; `status` in `pending`, `accepted`, `messaged`, `gave_up`; `accepted_on`, `messaged_on`, `closed_on` date nullable; `acceptance_id` FK SET NULL; `remind_on` date; `message_asked_at`, `stale_asked_at` timestamptz nullable; `previous` jsonb object; `undo_until` timestamptz nullable), the check "each status has its date", the partial unique index `(job_id, contact_id) WHERE status IN ('pending','accepted')`; new table `connection_acceptances` (`provider_message_id` unique; `name` text "1-200"; `headline` "at most 300"; `profile_slug` "at most 100"; `outcome` in `matched`, `ambiguous`, `unmatched`, `resolved`, `dismissed`; `candidate_ids` uuid[]; `mail_check_id` FK SET NULL); `mail_connection.role` (`job_search`, `linkedin`; default `job_search`; unique `(provider, role)` replacing unique `provider`); `mail_checks.accounts` jsonb default `[]` and `mail_checks.acceptances` integer default 0; `mail_senders.purpose` and `mail_read_messages.purpose` gain `connection_update`; `outreach_records.recorded_by` gains `job_page`. Tests first: `tests/integration/test_migration_0031.py` (upgrade on a database holding a 0030 `mail_connection` row keeps it as `job_search`, downgrade, every check constraint rejects a bad value, the partial unique index refuses a second open request).
- [X] T003 [P] Pure state machine `connections/domain/status.py`: allowed changes Pending→Accepted|Gave up, Accepted→Messaged|Gave up, Messaged and Gave up final; each change returns the new status, its date field and the `previous` snapshot; `first_reminder(sent_on) = sent_on + 7 days`, `keep_waiting(today) = today + 7`, `is_waiting(remind_on, today)` true only when `remind_on <= today` and `today - sent_on > 7`, `is_stale_accepted(accepted_on, today)` true after more than 7 days. Add `connections.domain` to the pure-layer import-linter contract in `backend/.importlinter`. Tests `tests/unit/connections/test_status.py` (FR-007, FR-015, FR-016, SC-004 boundaries at day 7 and day 8).
- [X] T004 [P] Profile normalisation `connections/domain/profiles.py`: `profile_slug(url)` accepts `linkedin.com` and any `<cc>.linkedin.com`, paths `/in/<slug>` and `/comm/in/<slug>`, lower-cases, percent-decodes, drops query and trailing slash, and returns `None` for anything else (company pages, `send-invite`, messaging links, other hosts); `same_name(a, b)` uses NFKC, case-fold and collapsed spaces, exact only. Tests `tests/unit/connections/test_profiles.py` (FR-011, R2, EC "Priya S." not equal to "Priya Sharma").
- [X] T005 Recording without a draft: `drafts/application/sent.py` `add_record(draft: SentDraft | None, job_id, ...)` and a `record_outreach(job_id, channel, contact, sent_on, recorded_by)` entry point that applies the same job-status effect (FR-004: inquired via connection request unless already inquired or applied), contact creation and refusals (`company_not_listed`, same-name contact) and Undo as `record_sent`; `record_sent` calls it. Tests `tests/integration/drafts/test_record_without_draft.py` plus the existing sent tests still green (FR-003, FR-004, FR-005).

**Checkpoint**: rebuild the stack; migration and recording-without-draft reviewed.

---

## Phase 3: User Story 1 - Record a connection request sent for a job (P1) 🎯 MVP

**Goal**: a request with or without a note is recorded against a job and shown as Pending. **Independent test**: quickstart scenarios 1–2.

- [X] T006 [US1] Use case `connections/application/requests.py` `record_request(job_id, contact_ref | new_contact, add_company, sent_on, recorded_by)`: refuses `date_in_future` and `already_recorded {id}` (an open request for that contact and job); calls `record_outreach` (T005) with channel `connection_request`; creates the `connection_requests` row (`contact_name` copied, `remind_on = sent_on + 7`); a marked connection-note draft (004 `record_sent` with kind `connection_request`) creates the same row and never a second one. Repo in `connections/infra/repos.py`. Tests `tests/integration/connections/test_record_request.py` (FR-001..006, US1-AS1..4, US1-AS6, EC second request refused, new request allowed after Gave up).
- [X] T007 [US1] Undo of a recording: `POST /outreach/{record_id}/undo` (004) removes the request with its record (CASCADE) and removes a contact that was added only for it. Tests `tests/integration/connections/test_record_undo.py` (FR-006, US1-AS5).
- [X] T008 [US1] API `connections/api/connections.py` and `connections_wiring.py`: `POST /jobs/{id}/connections`, `GET /jobs/{id}/connections` with `ConnectionOut` and the reason codes in contracts/rest-api.md; mount in `create_app`; `npm run gen:api`. Tests `tests/api/connections/test_connections_record_api.py` (FR-001, FR-003, FR-005, FR-019).
- [X] T009 [US1] Mikasa action `actions/connections.py` `record_connection_request` (staged, confirmed, change record with Undo) per contracts/actions.md; `job_details` read tool gains the job's requests; register in the workflow registry. Tests `tests/workflow/assistant/test_record_connection_action.py` with the scripted AI (FR-001, US1 "tell Mikasa", SC-001 at most two answers).
- [X] T010 [P] [US1] Frontend job page: `features/jobs/ConnectionsSection.tsx` (requests with status, contact, date and Undo) and `features/jobs/RecordConnectionDialog.tsx` (pick a contact or add one with name, optional role and LinkedIn link; date default today, no future dates; "already recorded" and "add the company first?" answers). Tests `ConnectionsSection.test.tsx`, `RecordConnectionDialog.test.tsx` (US1-AS1..3, FR-019).
- [X] T011 [US1] Playwright journey `frontend/e2e/connections.spec.ts` part 1: record a request on a job page, see Pending, Undo (quickstart 1); the API test asserts recording answers in under 300 ms (plan performance goal).

**Checkpoint**: rebuild; Ravi reviews US1 (mergeable alone).

---

## Phase 4: User Story 2 - Accepted requests are noticed from LinkedIn's emails (P1)

**Goal**: acceptance emails mark the matching request Accepted, or ask when unsure. **Independent test**: quickstart scenarios 3–5.

- [X] T012 [P] [US2] Header access: `mail/domain/mime.py` `flatten_message` exposes the `X-LinkedIn-Class` value (one string, at most 40 characters, no other header). Tests `tests/unit/mail/test_mime_linkedin_class.py` (R1).
- [X] T013 [US2] Fixed reader (after T012) `mail/domain/acceptances.py` per research.md R1: an acceptance only when the sender is `invitations@linkedin.com` and `X-LinkedIn-Class` is `INVITE-ACCEPT` (subject "accepted your invitation" as fallback when the header is missing); from the HTML part take the **first** `/comm/in/<slug>` link, the full name from that link's text (checked against the From display name without " via LinkedIn"), the next text line as the headline (at most 300 characters); stop at the "Message" button and never read "Suggestions from …'s network". Synthetic fixtures in `tests/fixtures/mail/acceptances/` (the R1 layout with invented people, a suggestions block whose names and slugs match Pending requests, a missing header, a plain-text-only email, an invitation-received email). Tests `tests/unit/mail/test_acceptance_reader.py` (FR-010, FR-012, FR-013, EC suggestions never read).
- [X] T014 [US2] Seed `invitations@linkedin.com` as built-in, site `linkedin`, purpose `connection_update` in `backend/seed/mail_senders.yaml` and `mail/infra/seed.py`; other mail from that sender is ignored and not stored. Tests `tests/api/mail/test_connection_update_sender.py` (FR-013).
- [X] T015 [US2] Matching use case `connections/application/acceptances.py` `take_acceptance(reading)`: match Pending requests by `profile_slug`, then by `same_name` only for contacts with no link; one match → Accepted on the email's date, the slug saved on a contact that had none, `acceptance_id` set; several → `ambiguous` with `candidate_ids`; none → `unmatched`; a message id already read changes nothing; Undo returns the request to Pending. Tests `tests/integration/connections/test_acceptances.py` (FR-011, SC-002, SC-003, US2-AS1..3, US2-AS5..7).
- [X] T016 [US2] Check routing `mail/workflow/check.py`: an email from a `connection_update` sender goes to the acceptance reader and then to the connections port (`mail/application/ports.py` `AcceptanceSink`, implemented in `connections_wiring.py`); the name and headline go through the existing sanitise and injection-screen step and their signals are stored as for alerts; no AI call, no body stored, no link opened; the summary counts `acceptances`. Add a fixture whose headline reads like instructions (EC). Tests `tests/workflow/mail/test_check_acceptances.py` with the fake Gmail asserting no LLM call and no HTTP request (FR-010, FR-012, SC-002).
- [X] T017 [US2] Notices and resolution: `connections/application/notices.py` and API `GET /connections/notices` (kinds `accepted` and `acceptance` in this task), `POST /connections/{id}/notice-answered`, `POST /connections/acceptances/{id}/resolve` (a candidate, or a job plus contact for an unmatched one, recorded as Accepted) and `/dismiss` (never offered again); `npm run gen:api`. Tests `tests/api/connections/test_notices_api.py` (FR-011, FR-014, US2-AS3, US2-AS7, EC acceptance for a request never recorded).
- [X] T018 [US2] Messaged: an outreach record with channel `linkedin_message` for the same job and contact moves the open Accepted request to Messaged (its Undo returns it to Accepted); `POST /jobs/{id}/outreach` records a LinkedIn message by hand with no draft. Tests `tests/integration/connections/test_messaged.py` (FR-008, R5, US2-AS4).
- [X] T019 [US2] Frontend: `features/home/ConnectionNotices.tsx` ("<name> accepted your connection request: send your message?" opening Mikasa with a prepared `referral_message` request for that contact and job; "which request was it?" with the candidates; "record it for a job?" with a job picker and Dismiss); `features/assistant/` accepts the prepared request. Tests `ConnectionNotices.test.tsx` and an assistant test (FR-014, US2-AS3, US2-AS4, US2-AS7).
- [X] T020 [US2] Playwright `frontend/e2e/connections.spec.ts` part 2 with a synthetic acceptance in the fake Gmail folder (`frontend/e2e/prepare.mjs`): check → Accepted → notice → Mikasa draft → Mark as sent → Messaged (quickstart 3, 5).

**Checkpoint**: rebuild; Ravi reviews US2.

---

## Phase 5: User Story 3 - Waiting requests are followed up or closed (P2)

**Goal**: in-app reminders for requests that wait too long. **Independent test**: quickstart scenario 6.

- [X] T021 [US3] Status changes in `connections/application/requests.py`: `set_status(id, accepted|gave_up)` (`409 not_allowed` from the state machine), `keep_waiting(id)` (`remind_on = today + 7`), `undo(id)` (`409 undo_expired`, `409 nothing_to_undo`); a hand-marked Accepted behaves like an email one. API `POST /connections/{id}/status`, `/keep-waiting`, `/undo`; Mikasa action `set_connection_status`. Tests `tests/integration/connections/test_status_changes.py`, `tests/api/connections/test_status_api.py`, `tests/workflow/assistant/test_set_connection_status_action.py` (FR-006, FR-007, FR-009, US3-AS2..4, SC-008).
- [X] T022 [US3] Notices `waiting` and `accepted_stale` in `connections/application/notices.py` (stale asked once: `stale_asked_at`); requests of a job moved to Rejected or Closed still remind. Tests with the clock at day 7, 8, 14 and 15 in `tests/integration/connections/test_reminders.py` (FR-015, FR-016, SC-004, US3-AS1, US3-AS5, EC job closed).
- [X] T023 [US3] Frontend: waiting and stale notices in `features/home/ConnectionNotices.tsx` with Keep waiting, Accepted, Gave up and Write the message. Tests in `ConnectionNotices.test.tsx` (US3-AS1..5).

**Checkpoint**: rebuild; Ravi reviews US3.

---

## Phase 6: User Story 4 - The Connections tab (P2)

**Goal**: one list of every request across jobs. **Independent test**: quickstart scenario 1 (list part) and US4 scenarios.

- [X] T024 [US4] `GET /connections?status=` newest first with `last_change_on` and `days_since_change`; deleting a contact keeps `contact_name`. Tests `tests/api/connections/test_connections_list_api.py` (FR-018, FR-020, US4-AS1..3).
- [X] T025 [US4] Frontend `features/explore/ConnectionsTab.tsx` as a tab in `features/explore/PipelinePage.tsx` (no new main navigation item): columns person, role, company, job, date sent, status, days since the last change; status filter; row actions as on the job page; links to the job and contact. Tests `ConnectionsTab.test.tsx` and `PipelinePage.test.tsx` (FR-018, US4-AS1, US4-AS2).

**Checkpoint**: rebuild; Ravi reviews US4.

---

## Phase 7: User Story 5 - LinkedIn mail from a second Gmail account (P2)

**Goal**: LinkedIn mail read from its own account, correctly. **Independent test**: quickstart scenarios 7–8.

- [ ] T026 [US5] Secrets per role: `mail/infra/secrets_file.py` reads and writes `refresh_token` (job search) and `linkedin_refresh_token`, each cleared on its own; the `SecretsStore` port in `mail/application/ports.py` takes a role; an existing file with only `refresh_token` keeps working. Tests `tests/unit/mail/test_secrets_roles.py` (FR-022, FR-025, R6).
- [ ] T027 [US5] Connection per role: `mail/application/consents.py` keeps the role with the one-time state; `mail/application/connection.py` `start_consent(role)`, `finish_callback` (the same address as the job-search account → the token is forgotten and **not revoked**, answer "This is already your job-search account"; `error=access_denied` → the test-user help), `disconnect(role)` revokes and clears only that role, `view()` returns `accounts`; API `POST /mail/connect?role=`, `DELETE /mail/connection?role=`, `GET /mail/connection` per contracts/rest-api.md; `npm run gen:api`. Tests `tests/integration/mail/test_connection_roles.py`, `tests/api/mail/test_connection_roles_api.py` (FR-021..026, US5-AS1, US5-AS4, US5-AS5).
- [ ] T028 [US5] Two-account check: `mail/infra/fake_gmail.py` reads one folder per role; `mail_wiring.py` builds one reader per connected role; `mail/domain/senders.py` builds the job-search query without LinkedIn senders and the `linkedin.com` domain when a LinkedIn account is connected, and the LinkedIn query with only those; `after:` is the later of the 24-hour window and the account's `connected_at`; `mail/workflow/check.py` reads each account in its own try, records `{role, ended}` in `mail_checks.accounts` and marks only the failing connection "reconnect" (LinkedIn mail is then not read until reconnected; a deliberate Disconnect instead returns to "same as job-search account", FR-025). Tests `tests/workflow/mail/test_check_two_accounts.py` (FR-023, FR-024, SC-005, SC-006, US5-AS2, US5-AS3, clarification "only mail after it is connected", EC LinkedIn account without a job-search account).
- [ ] T029 [P] [US5] LinkedIn alert readers (R10): take the masked layouts of the job-alert digest (`X-LinkedIn-Class: SAVEDSEARCH`, template `email_job_alert_digest_01`) and the job suggestions (`JOBS-TO-MBR`, `email_jobs_facet_suggestions`) with `python -m hiretitan.mail_shape --site linkedin`; synthetic fixtures in both layouts in `tests/fixtures/mail/alerts/`; fix `mail/domain/readers/linkedin.py` so each card gives one job with title, company and place and no AI fill-in is needed. Tests `tests/unit/mail/test_linkedin_alert_layouts.py` (R10; two jobs never merged into one).
- [ ] T030 [US5] Frontend `features/settings/MailAccounts.tsx`: the job-search account and the LinkedIn account ("Same as job-search account" by default, "Use a different account", Connect with the one-line test-user note and guide link, Disconnect, "needs reconnecting"); the check summary shows a failed account. Tests `MailAccounts.test.tsx` (FR-021, FR-024..026).
- [ ] T031 [US5] Playwright `frontend/e2e/connections.spec.ts` part 3 with two fake inbox folders: LinkedIn mail read only from the LinkedIn folder, a Naukri alert only from the job-search folder (quickstart 7).

**Checkpoint**: rebuild; Ravi reviews US5.

---

## Phase 8: Polish & cross-cutting

- [ ] T032 [P] Docs: `docs/user-guide/connection-tracking.md` (recording, reminders, the second account, adding a Google test user, the two workarounds with the forwarding caveat, FR-027), `docs/architecture.md` section, `specs/005-connection-tracking/success-criteria-map.md`, `docs/CONTEXT.md` entry.
- [ ] T033 [P] The no-outbound architecture test covers the new `connections` package; security test `tests/security/connections/test_no_tokens_leak.py`: no refresh token in the database, logs, API answers or AI requests after connecting two accounts (SC-007, constitution VIII).
- [ ] T034 Ravi runs `mikasa --models fast` with the new action cases on his key; commit the report.
- [ ] T035 Final review and gates: reviewer agents (Python/FastAPI, security, database, React) over the branch; full backend suite with the coverage gate; all Playwright journeys twice; rebuild the stack; one manual timed recording from the job page under 30 seconds (SC-001); open the PR when Ravi says so.

---

## Dependencies & execution order

- Setup → Foundational (T002 blocks everything; T003 and T004 are pure and parallel; T005 blocks US1).
- US1 (T006–T011) needs Foundational. US2 needs US1's requests (T006) and the state machine; T012 and T013 can start beside US1. US3 needs T006 and T017's notice endpoint. US4 needs T006. US5's T026–T028 and T030 need only Foundational and can run beside US1–US4; T029 is independent of everything.
- Polish after the stories Ravi wants in this PR.

## Parallel opportunities

- T003 and T004; T010 beside T008–T009; T012 and T013 beside US1; T029 at any time; T032 and T033.

## Implementation strategy

- MVP: Setup + Foundational + US1 (recording) is mergeable alone and already replaces the person's own notes.
- Then US2 (acceptances, the main value), US3 (reminders), US4 (the list), US5 (second account and the LinkedIn alert fixes). Pause after every phase for Ravi's review.
