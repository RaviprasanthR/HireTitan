# Implementation Plan: Connection Tracking

**Branch**: `005-connection-tracking` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/005-connection-tracking/spec.md`

## Summary

HireTitan records LinkedIn connection requests the person sent for a job, including requests with no note and so no draft, and follows them up in the app. (1) **Recording**: from the job page or Mikasa, with a contact picked or added. It reuses the 004 outreach recording (`sent.py`, now with an optional draft), so the job becomes inquired via connection request and Undo works as it does today. A new `connection_requests` row carries the status (Pending, Accepted, Messaged, Gave up) and its dates. (2) **Acceptances**: the mail check reads LinkedIn "accepted your invitation" emails with a fixed reader and no AI, and matches them by profile slug, then by exact name. One match marks the request Accepted. Several matches, or none, become a Home notice that asks the person. (3) **Reminders**: Home notices computed by query: "send your message?" (opens Mikasa with a LinkedIn message draft), "still waiting or give up?" after 7 days, and one stale-accepted reminder. (4) **Connections tab** in In pipeline and a section on the job page. (5) **Second Gmail account** for LinkedIn mail: `mail_connection` gains a role, the secrets file a second token, and the check reads both accounts in turn, with each one's failures kept separate.

(6) **LinkedIn alert reader fixes** (R10): the real digest and job-suggestion layouts left company and place empty or merged two jobs into one, so both are fixed before all LinkedIn mail is read from the LinkedIn account.

Nothing is ever sent. No new prompt, no new process, no new dependency.

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript 5 with React 19 (frontend)

**Primary Dependencies**: FastAPI, SQLAlchemy 2 (async) and Alembic, the LangGraph workflow runner, httpx, Pydantic v2; React with TanStack Query, Tailwind theme tokens, Vitest and Testing Library, Playwright

**Storage**: PostgreSQL 16 (one schema); new migration `0031_connection_tracking`; the local secrets file `secrets/gmail.json` gains one key

**Testing**: pytest (unit, integration with Testcontainers PostgreSQL, workflow, contract, security), the fake Gmail (now with one folder per account) and the fake LLM, Vitest, a Playwright journey on the e2e compose; the `mikasa` eval gains cases for the two new actions

**Target Platform**: self-hosted Docker Compose (API and worker) on the person's machine

**Project Type**: web application (backend + frontend)

**Performance Goals**: recording a request answers in under 300 ms; Home notices load in one request; no AI call to read an acceptance

**Constraints**: read-only Gmail for both accounts; no sending of any kind (no-send scanner); an email body never stored; a failing account never stops the other; tokens only in the secrets file, never in the database, logs or AI requests

**Scale/Scope**: one person; tens of requests a month; at most 200 emails per account per check; two Gmail accounts at most

## Constitution Check

*GATE: passed before Phase 0; re-checked after Phase 1 (no change).*

| Principle | How this plan complies |
|---|---|
| I. Human in the loop, no outbound actions | Nothing is sent. Recording and status changes only state what the person did. Acceptances apply automatically only on one exact match, with a 7-day Undo; ambiguous and unmatched ones ask. Reminders exist only as Home notices. |
| II. Truthful profile | The follow-up message uses the existing `referral_message` draft and its checks; no profile facts are written. |
| III. Untrusted input is data | Acceptance emails go through the existing sanitise, delimit and screen pipeline. The fixed reader keeps only the name, headline and profile slug, bounded in length. No link in the email is opened. |
| IV. Validated, versioned, provider-agnostic AI | No new prompt and no AI in reading. The two new Mikasa actions are typed and validated like the 004 actions, and the `mikasa` eval gains cases. |
| V. Test-first | Each task starts with tests named after FR/SC ids. The state machine is pure and unit-tested; the matching and both-account checks have real-database integration tests; acceptance fixtures are synthetic, built from the masked layout (R1). |
| VI. Lean architecture | No new process, service, port or dependency. The new code sits in a `connections` module beside `drafts`, plus changes to `mail`. Two tables and a few columns. |
| VII. Permitted sources only | Both mailboxes are the person's own, read-only, through their own Google app. Nothing is fetched from LinkedIn. |
| VIII. Self-hosted privacy | Contact names and headlines stay in the local database, as 002b contacts do. Fixtures are synthetic. Deleting a job deletes its requests, and disconnecting an account deletes its token. |

No violations.

## Project Structure

### Documentation (this feature)

```text
specs/005-connection-tracking/
├── plan.md              # this file
├── research.md          # Phase 0 decisions (R1-R9)
├── data-model.md        # Phase 1 tables and columns
├── quickstart.md        # Phase 1 validation guide
├── contracts/
│   ├── rest-api.md      # new and changed endpoints
│   └── actions.md       # new Mikasa actions
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks (not created here)
```

### Source Code (repository root)

```text
backend/src/hiretitan/
├── connections/                       # NEW module
│   ├── domain/status.py               #   state machine, reminder dates (FR-007, FR-015, FR-016)
│   ├── domain/profiles.py             #   profile-link slug and name normalisation (R2)
│   ├── application/requests.py        #   record, change status, keep waiting, undo (FR-001..009)
│   ├── application/acceptances.py     #   match an acceptance, resolve, dismiss (FR-011)
│   ├── application/notices.py         #   Home notices by query (FR-014..016, R8)
│   ├── infra/models.py, repos.py      #   connection_requests, connection_acceptances
│   └── api/connections.py             #   contracts/rest-api.md
├── drafts/application/sent.py         # add_record with no draft; Messaged hook (R3, R5)
├── drafts/api/drafts.py               # POST /jobs/{id}/outreach (a LinkedIn message by hand)
├── mail/
│   ├── domain/acceptances.py          # NEW: fixed reader for acceptance emails (FR-010, R1)
│   ├── domain/mime.py                 # exposes the X-LinkedIn-Class header (R1)
│   ├── domain/readers/linkedin.py     # fix the digest and suggestions layouts (R10)
│   ├── domain/senders.py              # queries per account role (R6)
│   ├── application/connection.py      # role-aware connect, callback, disconnect (FR-021..026)
│   ├── application/consents.py        # role in the one-time state
│   ├── infra/secrets_file.py          # token per role
│   ├── infra/models.py                # mail_connection.role, mail_checks.accounts
│   ├── infra/fake_gmail.py            # one folder per account
│   └── workflow/check.py              # read each account in turn, separately
├── actions/connections.py             # NEW: Mikasa actions (contracts/actions.md)
└── mail_wiring.py, connections_wiring.py
backend/alembic/versions/0031_connection_tracking.py
backend/seed/mail_senders.yaml         # invitations@linkedin.com, purpose connection_update (R1)

frontend/src/
├── features/explore/PipelinePage.tsx, ConnectionsTab.tsx   # Connections tab in In pipeline (FR-018)
├── features/jobs/ConnectionsSection.tsx, RecordConnectionDialog.tsx   # job page (FR-019, US1)
├── features/home/ConnectionNotices.tsx                                 # FR-014..016
├── features/settings/MailAccounts.tsx                                  # two roles (FR-021..026)
└── features/assistant/                # open Mikasa from the notice with a prepared request
docs/user-guide/connection-tracking.md # second account, test users, the two workarounds (FR-027)
```

**Structure Decision**: a new `connections` module with the same layering as `drafts` and `mail` (domain, application, infra, api). It depends on `drafts` (recording) and `search` (jobs, contacts) through their application functions. `mail` reaches it only through a port for storing acceptance readings, as alerts reach `search` today. The import-linter contracts gain `connections.domain` as a pure layer.

## Complexity Tracking

None.
