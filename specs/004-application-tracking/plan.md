# Implementation Plan: Application Tracking

**Branch**: `004-application-tracking` | **Date**: 2026-11-28 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/004-application-tracking/spec.md`

## Summary

HireTitan learns about every application wherever it happened. (1) The daily mail check (002c) also reads **application confirmation emails**: built-in senders (LinkedIn, Wellfound, Workable) have fixed readers with no AI; other confirmation senders go to a quarantined AI reader that classifies confirmation / alert / unsure. A confirmation matches a known job (platform id or link, else company and title) or creates one straight in In pipeline as applied, records how the person applied, and keeps a 7-day Undo; Home shows a notice. The person's own application data in a confirmation is cut before anything is stored or sent to an AI. (2) **Outreach the person sent** is recorded: a "Mark as sent" button under every draft, an app-made "Did you send it?" card asked once later, and a Mikasa action; email drafts become applied or inquired via email, LinkedIn messages and connection requests become inquired with that channel and the contact it went to (picked or added). (3) A **pasted job link** is read when permitted (public ATS board without AI, a company careers page with AI when a key is set), with the existing SSRF-safe fetcher; forbidden or unreadable links ask for a paste. (4) **Source tags** get one theme colour per source in Explore, In pipeline and the job page.

Nothing is ever sent. Most of the machinery exists and is reused: Gmail reading and the check workflow (002c), the polite careers-page fetcher with private-address blocking (002), the public-API description reader (002i), pipeline marks (002d), contacts (002b), drafts (002k), Mikasa actions with change records (002m).

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript 5 with React 19 (frontend)

**Primary Dependencies**: FastAPI, SQLAlchemy 2 (async) and Alembic, the LangGraph workflow runner, httpx with protego (robots.txt), Pydantic v2; React with TanStack Query, Tailwind theme tokens, Vitest and Testing Library, Playwright

**Storage**: PostgreSQL 16 (one schema); new migration `0030_application_tracking`

**Testing**: pytest (unit, integration with Testcontainers PostgreSQL, workflow, contract, security), the fake Gmail and fake LLM, Vitest, a Playwright journey on the e2e compose; evals `confirmations` (new, AI reader) and `mikasa` (extended)

**Target Platform**: self-hosted Docker Compose (API and worker) on the person's machine

**Project Type**: web application (backend + frontend)

**Performance Goals**: no AI call for a confirmation a fixed reader knows; marking a draft sent answers in under 300 ms; a pasted link is read or refused within 10 seconds

**Constraints**: read-only Gmail; no sending of any kind (no-send scanner); no request to forbidden job sites; private values never in an AI request; links fetched only through the SSRF-safe fetcher; an email body never stored

**Scale/Scope**: one person; at most 200 emails a check; tens of confirmations a week; 3 built-in confirmation readers

## Constitution Check

*GATE: passed before Phase 0; re-checked after Phase 1 (no change).*

| Principle | How this plan complies |
|---|---|
| I. Human in the loop, no outbound actions | Nothing is sent. "Mark as sent" and the Mikasa action only record what the person did. Confirmation changes apply automatically but each has a 7-day Undo and a Home notice (clarified); creating a company from Mikasa is confirmed first. |
| II. Truthful profile | Untouched: no profile facts are written; drafts are unchanged. |
| III. Untrusted input is data | Email text and pasted pages are sanitised, delimited and screened (existing pipeline); the AI reader returns a strict, length-bounded schema and only values found in the email; signals are stored on the job. Links are checked before and at every redirect (R7). |
| IV. Validated, versioned, provider-agnostic AI | New prompt `read_application_email` v1 with schema, checks and an eval (`confirmations`, SC-004) on `fast`; the existing `extract_jobs_from_page` prompt for careers pages. No key: emails wait, links ask for a paste. |
| V. Test-first | Each task starts with tests named after FR/SC ids; synthetic fixtures per reader; security tests for private values and link safety. |
| VI. Lean architecture | No new process, service or dependency; code in the existing `mail`, `search`, `drafts`, `actions`, `assistant` modules; two tables and a few columns. |
| VII. Permitted sources only | Confirmations come from the person's inbox, read-only. Pasted links: public ATS APIs already on the allowlist, company careers pages through the robots-honouring fetcher; LinkedIn, Naukri, Indeed, Wellfound, Cutshort, Instahyre, foundit and Glassdoor are refused before any request. |
| VIII. Self-hosted privacy | Application data in confirmations (name, email, phone, file names, screening answers) is cut before storage and AI; the private-value security test covers confirmations. |

No violations.

## Project Structure

### Documentation (this feature)

```text
specs/004-application-tracking/
├── plan.md              # this file
├── research.md          # Phase 0 decisions (R1-R10)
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
├── mail/
│   ├── domain/confirmations/        # NEW: classify, cut personal data, fixed readers
│   │   ├── classify.py              #   confirmation vs alert wording (FR-006)
│   │   ├── cut.py                   #   keep the job heading lines only (FR-011)
│   │   └── linkedin.py, wellfound.py, workable.py
│   ├── domain/senders.py            # sender kind; confirmation senders built in (FR-002)
│   ├── workflow/check.py            # routes confirmations to the new readers
│   ├── workflow/ai_read.py          # AI fallback for confirmations (FR-007)
│   └── infra/seed.py, models.py     # sender kind; application readings table
├── search/
│   ├── application/applications.py  # NEW: match or create, mark applied, undo (FR-013..016)
│   ├── application/pipeline.py      # marks carry the channel
│   ├── application/link_job.py      # NEW: read a pasted link (FR-027..029)
│   └── infra/models.py              # jobs.applied_via / inquired_via, source kinds, outreach
├── drafts/
│   ├── application/sent.py          # NEW: record sent outreach (FR-020..026)
│   └── api/drafts.py                # POST /drafts/{id}/sent
├── actions/outreach.py              # NEW: Mikasa actions (contracts/actions.md)
├── assistant/                       # the app-made "Did you send it?" card (R9)
└── prompts/read_application_email/v1/
backend/evals/confirmations/         # NEW eval (SC-004)
backend/alembic/versions/0030_application_tracking.py

frontend/src/
├── components/SourceTag.tsx         # NEW: one colour per source (FR-017a)
├── features/explore/, features/jobs/   # SourceTag; job page outreach history
├── features/drafts/DraftPanel.tsx   # Mark as sent and the contact picker (FR-024, FR-026)
├── features/home/                   # "N applications added from email" (FR-016a)
├── features/jobs/PasteJobDialog.tsx # link reading (US5)
└── features/assistant/              # the sent card in Mikasa
```

**Structure Decision**: the existing web-application layout and module boundaries; `mail` reaches `search` only through its application ports, as alerts already do, so the import-linter contracts stay as they are.

## Complexity Tracking

None.
