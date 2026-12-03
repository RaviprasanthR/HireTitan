# Research: Connection Tracking (005)

## R1. LinkedIn acceptance emails: sender and layout

- **Checked 2026-12-01** against one real acceptance email Ravi shared locally (not committed; nothing from it is copied into fixtures except the layout):
  - Sender `invitations@linkedin.com` (display name "<Full Name> via LinkedIn"); subject "<First name> accepted your invitation, explore their network".
  - Headers `X-LinkedIn-Class: INVITE-ACCEPT` and `X-LinkedIn-Template: email_accept_invite_single_01`.
  - The **plain-text part has no name and no profile link** (only "Accepted invitation" and footer links). The reader must use the HTML part.
  - HTML order: header icons (feed, messaging, network, notifications) → "<First name> has accepted your invitation" → profile picture linked to `https://<cc>.linkedin.com/comm/in/<slug>?<tracking>` → the same link around the full name → one headline line → a "Message" button (`/comm/messaging/compose/<id>`) → **"Suggestions from <First name>'s network"**: other people's profile links (`/comm/in/<slug>`), names, headlines, "N mutual connections" and `send-invite` links.
- **Decision**: an email is an acceptance when the sender is `invitations@linkedin.com` **and** `X-LinkedIn-Class` is `INVITE-ACCEPT` (the subject wording "accepted your invitation" is the fallback when the header is missing). The reader takes the **first** `/comm/in/<slug>` link in the HTML, the full name from that link's text (checked against the From display name without " via LinkedIn"), and the next text line as the headline. It stops at the "Message" button and **never reads the "Suggestions" block**, so the other people in it are not stored or matched. Seed `invitations@linkedin.com` as a built-in sender, site `linkedin`, purpose `connection_update`. Other `invitations@linkedin.com` mail (invitations received) is ignored (FR-013).
- **Headers**: `flatten_message` (`mail/domain/mime.py`) does not expose headers today; it gains the `X-LinkedIn-Class` value (one bounded string, no other header).
- **Fixtures**: synthetic HTML in this layout, with invented names and slugs, including a suggestions block whose names match a Pending request (it must not be matched).
- **Rationale**: a real layout beats a guess (002c and 004 found guesses wrong). Taking only the first profile link keeps the suggested strangers out.
- **Alternatives**: an AI reader. Rejected: the format is fixed, and SC-002 asks for no AI call.

## R2. Profile link matching

- **Decision**: Normalise a LinkedIn profile link to its public slug: any host `linkedin.com` or `<cc>.linkedin.com` (emails use country hosts such as `in.`, `ca.`, `fr.`), path `/in/<slug>` (the `/comm/in/<slug>` form in emails included), lower-cased, percent-decoded, tracking parameters and trailing slashes dropped. Matching compares slugs. A name match (FR-011) uses the existing contact-name normalisation (case-fold, collapse spaces, Unicode NFKC) and must be exact.
- **Rationale**: email links carry tracking parameters and the `/comm/` prefix; the slug is the stable part.
- **Alternatives**: fuzzy name matching. Rejected by the spec edge case ("Priya S." is not matched).

## R3. Where a connection request lives

- **Decision**: A new table `connection_requests`, one row per request, linked to the `outreach_records` row (004) that recording creates (`channel='connection_request'`). Recording reuses `drafts/application/sent.py`: `add_record` takes an optional draft, so a request without a note goes through the same job-status effect (FR-004), contact creation (FR-005) and Undo as a marked draft.
- **Rationale**: the job status, contact and Undo logic already exists and is tested; the request adds only its life after sending (status, dates, reminders, acceptance).
- **Alternatives**: status columns on `outreach_records` (as first suggested in CONTEXT). Rejected: most outreach records (emails, messages) have no status, so the columns and checks would be null for them, and the reminder queries would scan every record.

## R4. Undo of status changes

- **Decision**: Each status change stores the previous status and its date in `previous` (jsonb) with `undo_until = now + 7 days`. Undo restores it once. Recording itself is undone through the linked outreach record (004), which also deletes the request.
- **Rationale**: one level of Undo is what the person needs ("matched wrongly", "pressed Gave up by mistake"); a full history table adds nothing the spec asks for.

## R5. Messaged

- **Decision**: When an outreach record with `channel='linkedin_message'` (a marked `referral_message` draft, or one recorded by hand on the job page) is added for the same job and contact, the open request for that pair becomes Messaged. Undo of that record returns the request to Accepted.
- **Rationale**: FR-008; the draft kind `referral_message` already maps to `linkedin_message` (`sent.py`), so no new draft kind or prompt is needed. The "send your message?" notice opens Mikasa asking for a `referral_message` draft for that contact and job.

## R6. Two Gmail accounts

- **Decision**: `mail_connection` gains a `role` (`job_search`, `linkedin`); the unique key becomes `(provider, role)`. No `linkedin` row means "same as job-search account". The secrets file `secrets/gmail.json` keeps one client id and secret and gains a second token key, `linkedin_refresh_token`; `SecretsFile` reads and writes the token for a given role (the existing `refresh_token` key stays the job-search token, so existing installs need no change). The consent flow carries the role in the one-time `state` entry (`PendingConsents.start(verifier, role)`).
- **Reading**: one mail check reads both accounts in turn, each with its own `GmailClient`. With a separate LinkedIn account, the job-search query leaves out LinkedIn senders and the `linkedin.com` domain, and the LinkedIn query has only those. Each account is read in its own `try`; a refused or unavailable account is recorded on the check (`mail_checks.accounts` jsonb: role, ended) and marks only that connection "reconnect" (FR-024).
- **Window**: the query's `after:` is the later of the usual 24-hour window and the account's `connected_at` (clarification: only mail after it is connected).
- **Same account twice**: after the LinkedIn sign-in, the address is read with the existing `GmailProfile`; when it equals the job-search address, the new token is forgotten and **not revoked** (revoking a token for the same Google user and client can end the job-search grant too), and the role stays "same as job-search account".
- **Disconnect**: revokes and clears only that role's token.
- **Message ids**: Gmail message ids are per mailbox; `mail_read_messages` keeps one unique id space. A clash between two mailboxes is not realistic (64-bit ids), so no `role` column is added there.
- **Rationale**: the same Google app and read-only scope, no new process (Constitution VI, the 2026-12-01 decision against MCP).
- **Alternatives**: a second secrets file per account (more file locking and paths for no gain); a list of N accounts (not asked for).

## R7. Google testing-mode refusal

- **Finding**: when the Google app is in testing mode and the account is not a listed test user, Google shows its own "access blocked" page and may not redirect back. HireTitan cannot always detect it.
- **Decision**: the LinkedIn account's Connect button shows, before sign-in, one line: "If Google blocks the sign-in, add this account as a test user of your Google app", linking the user guide section. A callback that does come back with `error=access_denied` shows the same help (FR-026).

## R8. Home notices

- **Decision**: one endpoint `GET /connections/notices` returns the notice kinds, computed by query (no stored notice rows): `accepted` (status Accepted, `message_asked_at` null), `waiting` (status Pending and `remind_on <= today`), `accepted_stale` (status Accepted for more than 7 days, no message, `stale_asked_at` null), and `acceptance` (readings that are ambiguous or unmatched and not dismissed). Home renders them like the 004 notice (`ApplicationsNotice`). Keep waiting sets `remind_on = today + 7`.
- **Rationale**: derived notices cannot get out of step with the data.

## R10. LinkedIn job-alert layouts (found 2026-12-01)

Ravi's LinkedIn mail goes to another account, so the 002c LinkedIn alert reader had never been run on his real LinkedIn alerts. Two real emails he shared locally were run through the current readers (not committed):

- **Job alert digest** (`jobalerts-noreply@linkedin.com`, `X-LinkedIn-Class: SAVEDSEARCH`, template `email_job_alert_digest_01`): 6 jobs found with the right titles and links, but **company and place empty for every job**, so each one is passed to the AI to fill them in.
- **Job suggestions** (`jobs-noreply@linkedin.com`, `X-LinkedIn-Class: JOBS-TO-MBR`, template `email_jobs_facet_suggestions`): correctly treated as an alert, not a confirmation (004 FR-006 holds), but the cards are **merged wrongly**: 3 "jobs" each holding two jobs' title, company and place run together (for example a title "<Title A> <Company> · <Place> <Title B> <Company> · <Place>" with company "<Title B>").
- **Decision**: fix both readers in this feature, because reading all LinkedIn mail from the LinkedIn account (FR-023) is only useful if those emails are read correctly. Take the layouts with `mail_shape` (masked), add synthetic fixtures for both templates, and make the fixed reader return one job per card with title, company and place, so no AI call is needed for them.
- **Rationale**: wrong jobs in Explore (merged titles) are worse than none, and the AI fill-in costs a call per job.

## R9. Mikasa

- **Decision**: one new action `record_connection_request` (job ref, contact ref or new contact name/role/link, date), staged and confirmed like `record_sent_draft`, with a change record for Undo. Status changes from chat use `set_connection_status` (request ref, `accepted` or `gave_up`). The notice "send your message?" opens Mikasa with a prepared request for a `referral_message` draft (the existing draft flow, unchanged prompts).
- **Rationale**: no new prompt, so no new prompt eval gate; the `mikasa` eval gains cases for the two actions (SC-001's "at most two answers").
