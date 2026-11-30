# Research: Application Tracking (004)

No open questions remained in the Technical Context; these are the design decisions, each checked against the existing code.

## R1. Where confirmations are read

- **Decision**: In the existing mail check (`mail/workflow/check.py`), not a new workflow. Each sender in the list gets a `kind` (`alert` or `confirmation`); the Gmail query covers both; `_read_one` sends an email to the confirmation path when the classifier (R2) says it is a confirmation, whatever list its sender is on.
- **Rationale**: one Gmail query, one 200-email limit, one "already read" record (FR-003); 002c FR-006 built the connection to be shared.
- **Alternatives**: a second daily workflow (two queries, limits and summaries: rejected); reading all mail (breaks 002c FR-009 and privacy).

## R2. Confirmation or alert

- **Decision**: A pure classifier on the subject and the first lines: confirmation phrases ("your application was sent", "application … submitted", "thanks for applying", "we received your application", "you applied") versus invitation phrases ("could be a match", "apply now", "recommended", "jobs you may be interested in"). Invitation wording wins when both appear. Fixed readers run only on a confirmation; a confirmation-sender email no fixed reader can read goes to the AI (R4).
- **Rationale**: FR-006; a false application is the worst failure, so the classifier is conservative and tested with at least 20 alert emails (SC-002).
- **Alternatives**: sender alone (LinkedIn and Indeed send both kinds: rejected).

## R3. Fixed readers and the personal-data cut

- **Decision**: `mail/domain/confirmations/{linkedin,wellfound,workable}.py`, each a pure function from the flattened email (existing `mime.Flat`) to `ConfirmationJob(company, title, place, applied_on, platform, link, pay_text)`. LinkedIn: company from the subject "…was sent to <company>", the title and "company · place" lines, "Applied on <date>". Wellfound: company from the subject, the title kept whole (it may contain a dash), "company · place · Remote", an optional pay line (`₹…K`), "You applied today" means the received date. Workable: company from "Thanks for applying to <company>", title from "for the <title> job". `cut.py` keeps only the lines up to the job heading block and drops everything after known markers ("Personal information", "Here's a copy of your application", "Answers", "Resume", "Name", "Email", "Phone"); readers and the AI see only the cut text.
- **Rationale**: no AI for known formats (cost, SC-001); FR-011 needs the cut before storage and AI, in one place.
- **Alternatives**: AI for everything (cost and privacy: rejected).

## R4. The AI reader for unknown confirmation formats

- **Decision**: New prompt `read_application_email` v1 (`fast`) through the quarantined path `read_job_alert` already uses (sanitised, delimited, length-bounded). Input: the cut text. Output: `{kind: confirmation|alert|unsure, company, title, place, applied_on}`; `accept` keeps only values that are words of the email and an `applied_on` that is a date in the email or empty. Unsure or failed never marks applied (FR-008); no key or an unavailable AI leaves the email `needs_ai`, as 002c does (FR-009). New eval `confirmations`: synthetic confirmations from unknown platforms and recommendations (SC-004).
- **Rationale**: reuses 002c's AI path and quarantine; one small prompt.

## R5. Undo for confirmation changes, and the Home notice

- **Decision**: A table `application_readings`, one row per confirmation read: the job, the change (`created`, `moved`, `matched`, `left_for_person`, `unsure`), the job's state before, `undo_until = read_at + 7 days`, and `seen_at`. Undo restores the state before, or deletes a job it created if the person has not changed it since (the "changed since" check of 002m EC-16). Mikasa's `assistant_changes` is not reused: it belongs to a conversation. Home shows "N applications added from email" while unseen readings with a change exist; opening the summary sets `seen_at`.
- **Rationale**: FR-016, FR-016a and the clarifications (7 days; Home notice).

## R6. Matching

- **Decision**: In order: (1) the posting link after the existing tracking-parameter cleanup (`canonical_url`), or the platform's job id (LinkedIn `jobs/view/<id>` stored as `ats_vendor='linkedin'`, `requisition_id=<id>`); (2) the same company (the existing company-name normalisation) and a very similar title (002c's duplicate similarity) among jobs not deleted: one match is used; two equal matches or a weak one become `left_for_person` with a possible-duplicate entry (002c FR-023); (3) otherwise a new job in state `applied`, source kind `email_confirmation`, skipping rules and relevance (FR-019).
- **Rationale**: FR-013, SC-005.

## R7. Reading a pasted link safely

- **Decision**: `search/application/link_job.py`:
  1. Refuse non-`http(s)` schemes and addresses with a user name or password.
  2. Refuse forbidden hosts (`linkedin.com`, `naukri.com`, `indeed.*`, `wellfound.com`, `angel.co`, `cutshort.io`, `instahyre.com`, `foundit.in`, `glassdoor.*`, and their sub-domains) with no request.
  3. A link the existing vendor detection knows (Greenhouse, Lever, Ashby, Workday, Recruitee; Workable is not on the public-API allowlist, so its links take step 4) is read through the public-API allowlist of the description reader (002i), with no AI.
  4. Any other host goes through the existing careers-page fetcher, which already blocks private, loopback and link-local addresses (including names that resolve to them), follows at most 3 redirects checking each, honours robots.txt, caps 2 MB and identifies itself; the redirect check also applies the forbidden list, and this interactive path uses a 10 s timeout.
  5. The page becomes a job from JSON-LD `JobPosting` when present, else through the `extract_jobs_from_page` prompt when a key is set, else the person is asked to paste the description.
  The job is shown to the person to add, never added silently (FR-029).
- **Rationale**: FR-027..029, FR-028a/b, clarification Q5; reuses the SSRF-safe fetcher instead of a new client.
- **Alternatives**: a new fetcher (duplicates safety code: rejected); a reputation service for malicious sites (an outside call: left out).

## R8. Recording sent outreach

- **Decision**: One use case `record_sent` in `drafts/application/sent.py`, used by the draft page button, the "Did you send it?" card and the Mikasa action. `email` drafts need the person to say "application" or "question" (the email prompt writes a general job email, so its kind is unknown); `referral_message` and `connection_request` are inquiries with channel `linkedin_message` or `connection_request`. Applied jobs keep their state (FR-023). Each record is an `outreach_records` row with its own 7-day Undo. Contacts are picked by ref from the company's contacts, or created (name required; role and LinkedIn link optional) through the existing contacts repo; a missing company is created only after the person confirms (a card in Mikasa, a dialog on the page).
- **Rationale**: FR-020..026 and clarifications Q1 and Q4.

## R9. "Did you send it?" without relying on the model

- **Decision**: The app asks, not the AI. When the person opens a new Mikasa conversation or a job page and a draft for it is unmarked and not yet asked about, the app shows a card "Did you send the email to Acme?" with Yes and Not yet; any answer sets `outreach_drafts.sent_asked_at`, so it is asked at most once. The Mikasa action `record_sent_draft` covers the person saying it in their own words.
- **Rationale**: a prompt rule would be flaky and cost tokens; a fixed card is free and testable (FR-020, Q4).

## R10. Source tags

- **Decision**: A `SourceTag` component maps a source key to a theme token pair (background, text) in `theme.css` for light and dark: LinkedIn, Wellfound, Indeed, Naukri, other job sites, company site or tracking system, email alert, email, pasted, HireTitan search. The label is always text; the existing contrast test covers the new tokens.
- **Rationale**: FR-017a; one component replaces the grey `Pill` in Explore, In pipeline and the job page.
