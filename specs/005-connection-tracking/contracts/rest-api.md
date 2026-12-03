# REST API changes: Connection Tracking (005)

All under `/api/v1`. Errors use the existing problem format (`reason` codes below). Nothing here sends anything.

## Connection requests (new)

- `POST /jobs/{id}/connections` body `{contact_ref?: "contact:<id>", new_contact?: {name, role?, linkedin_url?}, add_company?: true, sent_on?: date}` → `201 {id, status: "pending", job_state, undo_until}`.
  - `422 contact_or_new_contact` when neither or both are given; `422 date_in_future`.
  - `409 company_not_listed` when the new contact's company is not on the list and `add_company` is not true (FR-005).
  - `409 same_name_contact {contact_ref}` when a contact with that name exists at the company (offer it instead).
  - `409 already_recorded {id}` when an open request exists for that contact and job (FR-003).
- `GET /jobs/{id}/connections` → `200 [ConnectionOut]` (FR-019).
- `GET /connections?status=pending|accepted|messaged|gave_up` → `200 [ConnectionOut]`, newest first (FR-018).
- `POST /connections/{id}/status` body `{status: "accepted" | "gave_up"}` → `200 ConnectionOut`; `409 not_allowed` for a change the state machine refuses (FR-007, FR-009).
- `POST /connections/{id}/keep-waiting` → `200 ConnectionOut` (`remind_on = today + 7`, FR-015).
- `POST /connections/{id}/undo` → `200 ConnectionOut`; `409 undo_expired`, `409 nothing_to_undo`. Undo of the recording itself is `POST /outreach/{record_id}/undo` (004), which removes the request.

`ConnectionOut`: `{id, job: {ref, title, company}, contact: {ref, name, role, linkedin_url} | null, contact_name, sent_on, status, accepted_on, messaged_on, closed_on, last_change_on, days_since_change, undo_until | null, outreach_record_id}`.

## Notices (new)

- `GET /connections/notices` → `200 [{kind: "accepted" | "waiting" | "accepted_stale" | "acceptance", connection: ConnectionOut | null, acceptance: {id, name, headline, outcome, candidates: [ConnectionOut]} | null}]` (R8).
- `POST /connections/{id}/notice-answered` body `{kind: "accepted" | "accepted_stale"}` → `204`.
- `POST /connections/acceptances/{id}/resolve` body `{connection_id}` (ambiguous) or `{job_ref, contact_ref? | new_contact?}` (unmatched) → `200 ConnectionOut` as Accepted; `409 already_resolved`.
- `POST /connections/acceptances/{id}/dismiss` → `204` (never offered again).

## Outreach (changed, 004)

- `POST /jobs/{id}/outreach` body `{channel: "linkedin_message", contact_ref, sent_on?}` → `201` records a LinkedIn message by hand with no draft; an open Accepted request for that contact and job becomes Messaged (R5).

## Mail connection (changed, 002c)

- `GET /mail/connection` gains `accounts: [{role: "job_search" | "linkedin", state, address, connected_at, last_error}]`; the LinkedIn entry is `{role: "linkedin", state: "same_as_job_search"}` when not separate. The existing top-level fields stay the job-search account's.
- `POST /mail/connect?role=job_search|linkedin` → `200 {url}` (default `job_search`).
- `GET /mail/google/callback`: the role comes from the one-time state. Same address as the job-search account: the token is forgotten, not revoked, and the page says "This is already your job-search account". `error=access_denied` shows the test-user help (FR-026).
- `DELETE /mail/connection?role=linkedin` → `204`; revokes and clears only that token, role back to "same as job-search account" (FR-025).

## Mail checks (changed, 002c)

- The check summary gains `accounts: [{role, ended}]` and `acceptances` (count).
