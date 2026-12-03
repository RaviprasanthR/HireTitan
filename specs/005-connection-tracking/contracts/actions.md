# Mikasa actions: Connection Tracking (005)

Staged and confirmed like the 004 actions; each confirmed action writes a change record with Undo. Nothing is sent.

## `record_connection_request` (new)

Args: `{job, contact? | new_contact_name?, new_contact_role?, new_contact_linkedin?, add_company?: bool, sent_on?: date}` (flat, as 004's `record_sent_draft`).

- Same rules and refusals as `POST /jobs/{id}/connections` (`already_recorded`, `company_not_listed`, `same_name_contact`, `date_in_future`).
- Mikasa resolves "the backend job at Acme" to a job ref from her read tools; she never guesses between two jobs, she asks.
- Undo: removes the request and its outreach record (004 undo).

## `set_connection_status` (new)

Args: `{connection_ref, status: "accepted" | "gave_up"}`. Refuses changes the state machine forbids (`not_allowed`). Undo restores the previous status.

## Read tool (changed)

- `get_job` gains `connections`: each request's contact ref, status and dates. Never the contact's name (002b FR-022); the app shows who it is.

## Prepared request from the notice

The "send your message?" notice opens Mikasa with a prepared first turn asking for a `referral_message` draft for `contact_ref` and `job_ref` (existing draft flow, existing prompts). Marking that draft sent makes the request Messaged (R5).
