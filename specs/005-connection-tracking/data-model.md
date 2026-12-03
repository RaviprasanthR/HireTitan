# Data Model: Connection Tracking (005)

Migration `0031_connection_tracking`. Existing tables change only by added columns or allowed values.

## NEW: `connection_requests`

One LinkedIn invitation the person sent and recorded (Key entity "Connection request").

| Column | Type | Notes |
|---|---|---|
| `id` | uuid7 PK | |
| `job_id` | FK `jobs`, CASCADE | every request has a job (FR-002, FR-020) |
| `contact_id` | FK `company_contacts`, SET NULL, nullable | |
| `contact_name` | text, 1-200 | copied at recording; kept when the contact is deleted (FR-020) |
| `outreach_record_id` | FK `outreach_records`, CASCADE, unique | the recording (004); undoing it removes the request |
| `sent_on` | date | not after today (FR-001) |
| `status` | text | `pending`, `accepted`, `messaged`, `gave_up` |
| `accepted_on`, `messaged_on`, `closed_on` | date, nullable | the date each status was reached |
| `acceptance_id` | FK `connection_acceptances`, SET NULL, nullable | the email it was matched from |
| `remind_on` | date | `sent_on + 7 days` at first; Keep waiting sets `today + 7` (FR-015) |
| `message_asked_at`, `stale_asked_at` | timestamptz, nullable | notices answered (R8) |
| `previous` | jsonb | the status and dates before the last change (R4) |
| `undo_until` | timestamptz, nullable | 7 days after the last change |
| `created_at`, `updated_at` | timestamptz | |

Rules: a partial unique index on `(job_id, contact_id) WHERE status IN ('pending','accepted')` (FR-003). Check constraints: each status has its date (`accepted` needs `accepted_on`, and so on).

State machine (FR-007), in the pure domain module `connections/domain/status.py`:

```text
pending ──accept──▶ accepted ──message──▶ messaged
   │                   │
   └──give_up──▶ gave_up ◀──give_up──┘
(undo restores `previous` within 7 days)
```

## NEW: `connection_acceptances`

One acceptance email that was read (Key entity "Acceptance reading"). Never the body.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid7 PK | |
| `mail_check_id` | FK `mail_checks`, SET NULL | |
| `provider_message_id` | text, unique | read again: no change (US2-5) |
| `received_at` | timestamptz | the Accepted date |
| `name` | text, 1-200 | screened untrusted text |
| `headline` | text, nullable, at most 300 | |
| `profile_slug` | text, nullable, at most 100 | normalised (R2) |
| `outcome` | text | `matched`, `ambiguous`, `unmatched`, `resolved`, `dismissed` |
| `candidate_ids` | uuid[] | requests it could match when ambiguous |

## Changed: `mail_connection` (002c)

| Column | Change | Notes |
|---|---|---|
| `role` | NEW text, default `job_search` | `job_search` or `linkedin`; unique `(provider, role)` replaces unique `provider` (R6) |

No `linkedin` row means the LinkedIn account is the job-search account.

## Changed: `mail_checks` (002c)

| Column | Change | Notes |
|---|---|---|
| `accounts` | NEW jsonb, default `[]` | per account: `{role, ended}` (`finished`, `access_ended`, `gmail_unavailable`, `not_connected`) (FR-024) |
| `acceptances` | NEW integer, default 0 | count for the summary |

## Changed: `mail_senders` (002c, 004)

`purpose` gains `connection_update`. `invitations@linkedin.com` (checked 2026-12-01, R1) is seeded as built-in, site `linkedin`, purpose `connection_update`.

## Changed: `outreach_records` (004)

No new columns. `add_record` accepts no draft (R3). `recorded_by` gains `job_page` (recorded by hand without a draft).

## Secrets file `secrets/gmail.json` (not in the database)

Gains `linkedin_refresh_token`. `refresh_token` stays the job-search token (R6).
