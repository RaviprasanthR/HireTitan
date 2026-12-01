# Data Model: Application Tracking (004)

Migration `0030_application_tracking`. Existing tables are changed only by adding columns or allowed values.

## Changed: `mail_senders` (002c)

| Column | Change | Notes |
|---|---|---|
| `purpose` | existing column (002c, only `job_alert` until now) gains `application_update`; used instead of a new `kind` column (as built, T002) | Built-in confirmation senders seeded: `jobs-noreply@linkedin.com` (LinkedIn), `team@hi.wellfound.com` (Wellfound), `noreply@candidates.workablemail.com` (Workable). The person can switch each off and add their own (FR-002). |

Whether a sender has a fixed reader is derived from the reader registry in code, not stored. The site list (`SITES`) gains `wellfound` and `workable` (platform names shown to the person).

## Changed: `jobs` (002)

| Column | Change | Notes |
|---|---|---|
| `applied_via` | NEW text, nullable | Set when `state='applied'`: `linkedin`, `wellfound`, `indeed`, `naukri`, `other_site`, `company_site`, `email`. Shown in the In pipeline source column (FR-017). |
| `inquired_via` | NEW text, nullable | Set when `state='inquired'`: `email`, `linkedin_message`, `connection_request`, or null for a mark made by hand. |
| `pay_text` | existing | Holds salary text from a confirmation (FR-018); never parsed. |

Rule: `applied_via` may be set only when `applied_on` is; `inquired_via` only when `inquired_on` is.

## Changed: `job_sources` (002)

`kind` gains `email_confirmation` (a job created or matched from a confirmation) and `pasted_link` (a job added from a pasted link). The source tag of a job is derived from its first source and `applied_via`.

## Changed: `outreach_drafts` (002k)

| Column | Change | Notes |
|---|---|---|
| `sent_on` | NEW date, nullable | Set when the person records the draft as sent. |
| `sent_asked_at` | NEW timestamp, nullable | Set when the app's "Did you send it?" card was answered or dismissed; never asked again (R9). |

## NEW: `application_readings`

One confirmation email that was read (Key entity "Confirmation reading"). Never the body or the person's data.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid7 PK | |
| `mail_check_id` | FK `mail_checks`, SET NULL | the check that read it |
| `message_id` | text, unique | Gmail message id; reading it again changes nothing |
| `sender` | text | |
| `received_at` | timestamptz | |
| `platform` | text | `linkedin`, `wellfound`, `workable`, other site names, `other` |
| `read_by` | text | `fixed` or `ai` |
| `kind` | text | `confirmation`, `alert`, `unsure` |
| `company`, `title`, `place` | text, bounded (120 / 200 / 200) | job fields only |
| `applied_on` | date, nullable | |
| `job_id` | FK `jobs`, SET NULL | the job matched or created |
| `change` | text | `created`, `moved`, `matched`, `left_for_person`, `none` (an `unsure` or `alert` kind has change `none`) |
| `before` | jsonb | the job's state, dates and channel before the change (empty for `created`) |
| `undo_until` | timestamptz | `received or read time + 7 days` (FR-016) |
| `undone_at` | timestamptz, nullable | |
| `seen_at` | timestamptz, nullable | set when the person opens the summary; the Home notice counts unseen rows with a change (FR-016a) |

State: `created|moved` → (Undo within 7 days, unchanged since) → `undone_at` set, job restored or deleted. `left_for_person` → the person picks a job or "add as new" → `matched` or `created`.

## NEW: `outreach_records`

A sent message the person recorded (Key entity "Outreach record").

| Column | Type | Notes |
|---|---|---|
| `id` | uuid7 PK | |
| `job_id` | FK `jobs`, CASCADE | |
| `draft_id` | FK `outreach_drafts`, SET NULL, nullable | |
| `contact_id` | FK `company_contacts`, SET NULL, nullable | |
| `channel` | text | `email`, `linkedin_message`, `connection_request` |
| `purpose` | text | `application` or `question` (only for email; FR-022) |
| `sent_on` | date | today or the date the person gave |
| `recorded_by` | text | `mikasa`, `draft_page`, `sent_card` |
| `before` | jsonb | the job's state, dates and channel before |
| `undo_until` | timestamptz | `created_at + 7 days` |
| `undone_at` | timestamptz, nullable | |
| `created_at` | timestamptz | |

Effect on the job (FR-022, FR-023): email + application → `applied`, `applied_via='email'`; email + question, LinkedIn message, connection request → `inquired` with `inquired_via`, unless the job is already applied (state kept, record still added).

## Reused unchanged

- `company_contacts` (002b): new contacts from Mikasa or the contact picker use `source='mikasa'` (a new allowed value) with name, role and `linkedin_url`.
- `possible_duplicates` (002c FR-023): weak confirmation matches.
- `mail_checks` (002c): the summary counts gain `confirmations` and `applications_changed`.
