# REST API changes: Application Tracking (004)

All under `/api/v1`. Errors use the existing problem format (`reason` codes below). Nothing here sends anything.

## Mail senders (changed, 002c)

- `GET /mail/senders`: each sender gains `kind` (`alert` | `confirmation`) and `platform`.
- `POST /mail/senders` body gains optional `kind` (default `alert`).

## Application readings (new)

- `GET /mail/applications?unseen=true|false` → `200 [{id, platform, company, title, applied_on, change, job: {ref, title, company} | null, undo_until, undone, received_at}]`, newest first.
- `GET /mail/applications/notice` → `200 {count}`: unseen readings with a change (Home notice, FR-016a).
- `POST /mail/applications/seen` → `204`: marks all as seen.
- `POST /mail/applications/{id}/undo` → `200 {job_ref | null}`; `409 undo_expired` after 7 days; `409 changed_since` when the job changed after; `404 not_found`.
- `POST /mail/applications/{id}/resolve` body `{job_ref}` or `{add_as_new: true}` → `200` for a `left_for_person` reading; `409 already_resolved`.

## Drafts (changed, 002k)

- `GET /jobs/{id}/drafts` items gain `sent_on` and `ask_sent` (true when the app should show the "Did you send it?" card: unmarked and never asked).
- `POST /drafts/{id}/sent` body `{purpose?: "application"|"question", contact_ref?: "contact:<id>", new_contact?: {name, role?, linkedin_url?}, add_company?: true, sent_on?: date}` → `201 {record_id, job_state, undo_until}`.
  - `422 purpose_needed` for an email draft without `purpose`.
  - `422 contact_or_new_contact` when both are given; `409 company_not_listed` when a new contact's company is not on the list and `add_company` is not true.
- `POST /drafts/{id}/sent/ask-dismissed` → `204`: "Not yet" on the card (sets `sent_asked_at`).
- `POST /outreach/{record_id}/undo` → `200`; `409 undo_expired`, `409 changed_since`.
- `GET /jobs/{id}/outreach` → `200 [{id, channel, purpose, sent_on, contact: {ref, name} | null, draft_ref | null, undone}]`.

## Jobs (changed)

- Job cards and the job detail gain `applied_via`, `inquired_via` and `source_tag` (one of `linkedin`, `wellfound`, `indeed`, `naukri`, `other_site`, `company_site`, `email_alert`, `email`, `pasted`, `search`).
- `POST /jobs/from-link` body `{url}` → `200 {status: "read", job: {title, company, place, description, url, signals}}` for the person to add with the existing add endpoint; or `200 {status: "paste_needed", reason, message}` with `reason` one of `forbidden_site`, `not_web_link`, `private_address`, `has_credentials`, `too_many_redirects`, `refused_by_site`, `sign_in_needed`, `no_job_found`, `too_large`, `timed_out`, `no_ai_key`, and `message` a plain sentence for the person. Never `5xx` for an unreadable page.
