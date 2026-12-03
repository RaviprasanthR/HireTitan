# Feature Specification: Connection Tracking

**Feature Branch**: `005-connection-tracking`

**Created**: 2026-12-01

**Status**: Draft

**Input**: User description: "Track LinkedIn connection requests the person sent for a job (person, role, date), including ones sent without a note (non-Premium limit), so there is no draft to mark sent. Every request is tied to a job (no job-less networking). Statuses: Pending, Accepted, Messaged, Gave up. A Connections list, also shown on the job page. Reminders as Home notices in the app only (the app never sends anything): when accepted, "send your message?" opens Mikasa with a LinkedIn message draft; pending more than 7 days, "still waiting or gave up?". Acceptances are read from LinkedIn "accepted your invitation" emails, matched by name and profile link, asking the person when two match. LinkedIn only for now. Mail accounts: a person's LinkedIn notifications can go to a different Gmail than their job-search Gmail. Add a second connection through the existing read-only Google OAuth client (not MCP). Two connection roles: the job-search account, and a LinkedIn account (default "same as job search") from which all LinkedIn mail is read: job alerts, acceptances, and LinkedIn application confirmations. User-guide workarounds with no code: set LinkedIn's primary email to the job-search Gmail, or forward with a Gmail filter."

## Context

Without LinkedIn Premium, a person can add a note to only a few connection requests a month. After that they send requests with no note and plan to message the person once the request is accepted. HireTitan records outreach only when Mikasa drafted it (004 FR-020 to FR-026). A request sent without a note has no draft, so it is never recorded and the follow-up is easy to forget. This feature records such requests against a job, notices when they are accepted (from LinkedIn's own emails) and reminds the person, in the app only, to send their message or to give up on a request that has waited too long.

LinkedIn notification emails often go to a different Gmail account from the one used for job search (the maintainer's case). HireTitan reads one Gmail account today (002c), so LinkedIn job alerts, LinkedIn application confirmations (004) and acceptance emails are missed in that case. This feature adds an optional second, read-only Gmail connection for LinkedIn mail.

## Clarifications

### Session 2026-12-01

- Q: When an acceptance email matches no recorded request, what happens? → A: One Home notice offers to record it as Accepted against a job the person picks, or to dismiss it.
- Q: Does recording a request for a job in Explore move it to In pipeline? → A: Yes, always, as Inquired via connection request (same as 004); an applied or inquired job keeps its state.
- Q: Where does the Connections list live? → A: A "Connections" tab inside In pipeline (no new main navigation item).
- Q: How far back is a newly connected LinkedIn account read? → A: Only mail received after it is connected; older acceptances can be marked by hand.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Record a connection request sent for a job (Priority: P1)

The person finds a hiring manager for a job at Acme on LinkedIn and sends a connection request with no note. In HireTitan they open the job, choose "Record a connection request", pick the person from Acme's contacts or add them (name, role, LinkedIn profile link), and the date (today by default). The request appears on the job page and in the Connections list as Pending. They can also tell Mikasa: "I sent a connection request to Priya, the engineering manager at Acme, for the backend job."

**Why this priority**: Without the record nothing else works. On its own it already replaces the notes the person would otherwise keep somewhere else.

**Independent Test**: With a job at a company that has one contact, record a request to that contact and another to a new person. Both show as Pending on the job page and in the Connections list with the name, role and date. The new person is added as a contact of the company. Nothing is sent anywhere.

**Acceptance Scenarios**:

1. **Given** a job at a company with contacts, **When** the person records a connection request and picks a contact, **Then** a Pending request is saved for that job and contact, dated today, and shown on the job page and in the Connections list.
2. **Given** the recipient is not a contact, **When** the person enters a name and, optionally, a role and LinkedIn profile link, **Then** the contact is added to the company (adding the company to the list first, after asking) and the Pending request is linked to it.
3. **Given** the person gives an earlier date ("I sent it on Monday"), **When** the request is saved, **Then** it carries that date, and the 7-day wait counts from it.
4. **Given** a request is recorded, **When** the job was not yet in the pipeline, **Then** the job is marked inquired via connection request (as 004 FR-023 does); a job already applied stays applied.
5. **Given** a request was recorded by mistake, **When** the person presses Undo, **Then** the request is removed and the job and contact return to how they were (a contact added only for it is removed too).
6. **Given** Mikasa drafted a connection note for the job and the person marks it sent (004), **Then** it is recorded as a Pending request in the same way, and no second request is created for the same contact and job.

---

### User Story 2 - Accepted requests are noticed from LinkedIn's emails (Priority: P1)

LinkedIn emails the person when someone accepts their invitation. At the next mail check HireTitan reads that email, finds the matching Pending request by the person's profile link (or by name when there is no link) and marks it Accepted on the email's date. Home shows "Priya accepted your connection request: send your message?", which opens Mikasa with a LinkedIn message draft for that job and contact.

**Why this priority**: This is the reason the feature exists: the moment to send the message is when the request is accepted, and nobody watches for it by hand.

**Independent Test**: With a Pending request and a synthetic acceptance email in the (test double) inbox, run a mail check. The request is Accepted, Home shows the notice, and opening it starts a Mikasa conversation whose first draft is a LinkedIn message to that contact about that job. No AI is used to read the email.

**Acceptance Scenarios**:

1. **Given** a Pending request to a contact with a LinkedIn profile link, **When** an acceptance email from LinkedIn for the same profile arrives, **Then** the request becomes Accepted on the email's date and Home shows a notice for it.
2. **Given** the contact has no profile link, **When** the acceptance names a person whose name matches exactly one Pending request, **Then** that request becomes Accepted and the profile link from the email is saved on the contact.
3. **Given** two Pending requests match by name (two people called "Priya Sharma", or the same person for two jobs), **When** the acceptance arrives, **Then** none is changed automatically; the notice asks which request it was, listing each with its job.
4. **Given** the notice "send your message?", **When** the person opens it, **Then** Mikasa opens with a LinkedIn message draft for that contact and job, written only from the person's confirmed profile and the job (constitution II); **When** the person marks that message sent, **Then** the request becomes Messaged.
5. **Given** the same acceptance email is read again, **Then** nothing changes the second time.
6. **Given** an acceptance was matched wrongly, **When** the person presses Undo on it, **Then** the request returns to Pending.
7. **Given** an acceptance that matches no recorded request, **When** the mail check reads it, **Then** Home shows one notice offering to record it for a job; picking a job records it as Accepted, and dismissing it means it is never offered again.

---

### User Story 3 - Waiting requests are followed up or closed (Priority: P2)

A request has been Pending for more than 7 days. Home shows "Still waiting on Priya (Acme, Backend Engineer), or give up?". The person can keep waiting (asked again after another 7 days), mark it Accepted by hand (they saw it on LinkedIn), or give up. Gave up closes the request and keeps it in the history.

**Why this priority**: It keeps the list honest and stops old requests from piling up, but the core value (recording and noticing acceptances) works without it.

**Independent Test**: Set the clock 8 days after a recorded request. Home shows the waiting notice. "Keep waiting" hides it until day 15, "Gave up" closes the request, and "Accepted" moves it to Accepted with the same notice as User Story 2.

**Acceptance Scenarios**:

1. **Given** a request Pending for more than 7 days, **When** the person opens Home, **Then** a notice asks whether to keep waiting, mark it accepted, or give up.
2. **Given** the person chooses Keep waiting, **Then** the notice goes away and comes back when another 7 days have passed.
3. **Given** the person chooses Gave up, **Then** the request is closed as Gave up with today's date and no further notices are shown for it; it stays on the job page and in the list (filterable).
4. **Given** the person marks a request Accepted by hand (from the notice, the job page or the list), **Then** it behaves as an acceptance read from email (User Story 2, scenario 4).
5. **Given** a request is Accepted but no message has been recorded after 7 days, **Then** Home asks once more "send your message to Priya?"; Gave up is offered here too.

---

### User Story 4 - The Connections tab (Priority: P2)

A Connections tab in In pipeline lists every recorded request: person, role, company, job, date sent, status and days since the last change. It filters by status and sorts by date. Each row links to the job and the contact, and offers the next sensible action (mark accepted, write the message, give up).

**Why this priority**: The job page already shows each job's requests; the list adds the overview across jobs.

**Independent Test**: With requests in each status across three jobs, open Connections. All rows show with the right columns; filtering by Pending shows only those; actions from a row change the status as on the job page.

**Acceptance Scenarios**:

1. **Given** recorded requests, **When** the person opens Connections, **Then** each request shows the person, role, company, job, date sent, status and days waiting, newest first.
2. **Given** a status filter, **When** the person picks Pending, **Then** only Pending requests are listed.
3. **Given** a job is deleted, **Then** its requests are deleted with it; a contact who is deleted leaves the request with the stored name.

---

### User Story 5 - LinkedIn mail from a second Gmail account (Priority: P2)

The person's LinkedIn notifications go to a personal Gmail, while job alerts from other sites go to their job-search Gmail. In Settings they see two mail roles: "Job-search account" (connected) and "LinkedIn account" (default: same as job search). They choose "A different account" and connect the personal Gmail with the same read-only access. From then on, all LinkedIn mail (job alerts, application confirmations and acceptances) is read from that account, and everything else from the job-search account.

**Why this priority**: Without it, acceptances are never seen for people whose LinkedIn mail goes elsewhere, but people whose LinkedIn mail already reaches the job-search account do not need it.

**Independent Test**: With two test-double inboxes, set the LinkedIn account to the second one. A mail check reads a LinkedIn alert, a LinkedIn confirmation and an acceptance from the second inbox, reads a Naukri alert from the first, and ignores LinkedIn mail in the first.

**Acceptance Scenarios**:

1. **Given** only the job-search account is connected, **When** the person opens Settings, **Then** the LinkedIn account shows "Same as job-search account" and all mail is read as today.
2. **Given** the person connects a second Google account as the LinkedIn account, **When** a mail check runs, **Then** LinkedIn senders are read only from that account and all other senders only from the job-search account, with the same limits and no email read twice.
3. **Given** the second account's access is revoked or refused (it needs reconnecting), **When** a mail check runs, **Then** the job-search account is still read, LinkedIn mail is not read until the person reconnects, and the check summary and Settings say that the LinkedIn account needs reconnecting. (Disconnecting it on purpose instead returns the role to "same as job-search account", FR-025.)
4. **Given** the person connects the same Google account in both roles, **Then** HireTitan treats it as "same as job search" and keeps one connection.
5. **Given** the Google sign-in fails because the account is not allowed on the person's Google app (a testing-mode app accepts only listed test users), **Then** Settings explains in plain words how to add the account as a test user, linking the user guide.

---

### Edge Cases

- **Acceptance for a request never recorded** (sent before this feature, or not recorded): Home shows one notice "<name> (<headline>) accepted your connection request. Record it for a job?"; the person picks a job and it is recorded as Accepted (contact added to the job's company as in FR-005), or dismisses it. Nothing is recorded without a job (Ravi, 2026-12-01).
- **The same person for two jobs**: one request per contact and job; an acceptance matching both asks which one.
- **Recording a second request to the same contact for the same job** while one is Pending or Accepted: refused with "already recorded", showing the existing one. After Gave up, a new request may be recorded.
- **A request recorded after its acceptance email was already read** (the person records it late): the earlier acceptance is not re-read; the person can mark it Accepted by hand.
- **The acceptance email has no profile link and the name differs slightly** ("Priya S." against "Priya Sharma"): not matched automatically; the request stays Pending and the 7-day notice still comes.
- **A job moves to Rejected or Closed** while its requests are Pending: the requests stay as they are; the waiting notice still shows (the person may still want the contact).
- **Text in the acceptance email that looks like instructions**: the email is read by a fixed reader with no AI; the name and headline are treated as untrusted text and screened like other mail (002c).
- **Other LinkedIn notification emails** (profile views, "people you may know", messages, endorsements): not read and not stored.
- **Second account connected but the job-search account is not**: LinkedIn mail is read; other senders are not, and Settings says so.
- **The person forwards LinkedIn mail from one account to the other with a Gmail filter**: whether the forwarded email keeps LinkedIn as the sender is unverified; the user guide describes the workaround with that caveat.

## Requirements *(mandatory)*

### Functional Requirements

**Recording requests**

- **FR-001**: The person MUST be able to record a LinkedIn connection request against a job, from the job page and by telling Mikasa, with the recipient (a contact of the job's company, or a new one with a name and, optionally, a role and LinkedIn profile link) and the date sent (default today, never in the future).
- **FR-002**: Every request MUST belong to exactly one job; HireTitan MUST NOT record requests without a job.
- **FR-003**: Recording a request MUST NOT require a draft. A connection note Mikasa drafted and the person marked sent (004 FR-020) MUST create the same Pending request; at most one open request (Pending or Accepted) MAY exist per contact and job.
- **FR-004**: Recording a request MUST mark the job inquired via connection request when it is not yet in the pipeline, and MUST leave a job that is already inquired or applied in its state (004 FR-023).
- **FR-005**: A new contact created for a request MUST be added to the job's company, and adding a company that is not on the list MUST be confirmed by the person first (004 FR-024). A contact with the same name at that company MUST be offered instead of creating a second one.
- **FR-006**: Every recording and every status change MUST have an Undo for 7 days that restores the request, job and contact to how they were before that change. Undo applies to the most recent change of a request (one level), as 004's change records do.

**Statuses**

- **FR-007**: A request MUST have one of the statuses Pending, Accepted, Messaged or Gave up, each with the date it was reached. Allowed changes: Pending to Accepted or Gave up; Accepted to Messaged or Gave up; Messaged and Gave up are final, except by Undo.
- **FR-008**: A request MUST become Messaged when the person records a LinkedIn message sent to that contact for that job (by Mikasa's "Mark as sent" or by hand on the job page).
- **FR-009**: The person MUST be able to mark a request Accepted or Gave up by hand from the job page, the Connections list and the Home notices.

**Reading acceptances**

- **FR-010**: HireTitan MUST read LinkedIn "accepted your invitation" emails during the mail check, with the same limits as other mail (only mail received since the last check, no email read twice), using a fixed reader with no AI that takes out only the person's name, headline and profile link.
- **FR-011**: An acceptance MUST be matched to a Pending request by LinkedIn profile link first, and by exact name (ignoring case and extra spaces) only when the contact has no link. Exactly one match MUST mark the request Accepted on the email's date and save a missing profile link on the contact. Two or more matches MUST change nothing and ask the person which request it was. No match MUST show one Home notice offering to record it as Accepted against a job the person picks, or to dismiss it; a dismissed acceptance MUST NOT be offered again.
- **FR-012**: Only the fields in FR-010, the email's identifier and its date MAY be stored; the email body MUST NOT be kept, and no link in the email MUST be opened.
- **FR-013**: Other LinkedIn notification emails (not job alerts, confirmations or acceptances) MUST NOT be read further; only their message id is kept so they are not read again.

**Reminders**

- **FR-014**: Home MUST show a notice for each request that became Accepted ("<name> accepted your connection request: send your message?"); opening it MUST start Mikasa with a LinkedIn message draft for that contact and job. The notice MUST stay until the person acts on it or the request leaves Accepted.
- **FR-015**: Home MUST show a notice for each request Pending for more than 7 days, offering Keep waiting, Accepted and Gave up; Keep waiting MUST hide it for another 7 days.
- **FR-016**: Home MUST show one further notice for a request Accepted for more than 7 days with no message recorded, offering to write the message or give up.
- **FR-017**: Reminders MUST exist only inside HireTitan. HireTitan MUST NOT send any email, notification, LinkedIn message or connection request (constitution I).

**Connections list and job page**

- **FR-018**: A Connections tab inside In pipeline (not a new main navigation item) MUST list every request with the person, role, company, job, date sent, status, the date of the last change and days since it, filterable by status and sorted newest first, with each row linking to its job and contact.
- **FR-019**: The job page MUST show the job's requests with their status and the same actions.
- **FR-020**: Deleting a job MUST delete its requests; deleting a contact MUST keep the request with the name it had.

**Mail accounts**

- **FR-021**: Settings MUST show two mail roles: the job-search account and the LinkedIn account. The LinkedIn account MUST default to "same as job-search account".
- **FR-022**: The person MUST be able to connect a different Google account as the LinkedIn account through the same Google app and the same read-only access as the job-search account; no new permission and no other kind of mail connector MAY be added.
- **FR-023**: When a separate LinkedIn account is connected, all LinkedIn senders (job alerts, application confirmations and acceptances) MUST be read only from it and all other senders only from the job-search account. Connecting the same Google account in both roles MUST keep one connection. A newly connected LinkedIn account MUST be read only from the moment it is connected; older mail in it MUST NOT be read.
- **FR-024**: Each account MUST be connected, disconnected and checked on its own; a failure in one MUST NOT stop the other from being read, and MUST be shown in the check summary and Settings.
- **FR-025**: Disconnecting an account MUST delete its stored access; disconnecting the LinkedIn account MUST return the role to "same as job-search account".
- **FR-026**: When Google refuses the sign-in because the account is not a test user of the person's Google app, Settings MUST explain how to add it, linking the user guide.
- **FR-027**: The user guide MUST describe two ways to avoid a second account: making the job-search Gmail LinkedIn's primary email, or forwarding LinkedIn mail with a Gmail filter (with the caveat that a forwarded email may not keep LinkedIn as its sender).

### Key Entities

- **Connection request**: a LinkedIn invitation the person sent and recorded: job, contact (with the contact's name kept in case the contact is deleted), date sent, status with the date of each change, how it was recorded (by hand, Mikasa, or a marked draft), the draft (optional), the acceptance email it was matched from (optional), and when the next waiting reminder is due.
- **Acceptance reading**: one acceptance email that was read: email identifier, date, the name, headline and profile link taken out, and the request it matched (or the requests it could match).
- **Mail account**: a connected Google account with its role (job search, LinkedIn), connection state and last check. Its access is stored as a local secret, never in the database.
- **Outreach record** (existing, 004): a recorded connection request and the later LinkedIn message are outreach on the job; the request's status history extends it.
- **Contact** (existing, 002b): gains a profile link from an acceptance email when it had none.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A connection request can be recorded from the job page in under 30 seconds, and with at most two answers to Mikasa.
- **SC-002**: 100% of the synthetic acceptance emails in the test set whose profile link matches exactly one Pending request mark it Accepted, with no AI call.
- **SC-003**: 0 requests are marked Accepted when two or more requests match an acceptance in the test set; each such case asks the person.
- **SC-004**: 100% of requests Pending for more than 7 days show a waiting notice, and none Pending for 7 days or fewer do.
- **SC-005**: With a separate LinkedIn account, 100% of LinkedIn emails in the test set are read from it and 0 from the job-search account, and 0 non-LinkedIn emails are read from it.
- **SC-006**: When one account fails, 100% of the other account's mail in the test set is still read.
- **SC-007**: 0 messages, emails, notifications or connection requests are sent by HireTitan (the existing no-outbound architecture test still passes).
- **SC-008**: Every recording and status change can be undone in one action within 7 days.

## Assumptions

- The Gmail connection, mail check, contacts, outreach records, Home notices, change records with Undo and Mikasa's LinkedIn message drafts already exist (002b, 002c, 004, 002m) and are reused.
- The sender and layout of LinkedIn's acceptance emails are not yet verified; the plan checks real ones with the local mail-shape tool, and only synthetic fixtures are committed.
- 7 days is the waiting period (Ravi, 2026-12-01) and is fixed, not a setting.
- LinkedIn only: requests on other networks and messages without a request (InMail) are out of scope.
- The OAuth app is the person's own Google app (002c). While it is in testing mode, each Google account must be listed as a test user; the user guide covers this.
- Mail is read with read-only access from both accounts; an MCP mail connector is not used (decided 2026-12-01).
- Out of scope: reading LinkedIn messages or replies, any automatic follow-up, recording requests sent outside a job search.
