# Mikasa actions: Application Tracking (004)

Added to the catalogue (`hiretitan.actions.registry`). Kinds as in 002m: `small` = applied at once with Undo; `risky` = a confirm card first.

| Action | Kind | Arguments | Effect |
|---|---|---|---|
| `record_sent_draft` | small | `draft` (ref), `purpose?` (`application`/`question`, email only), `contact?` (ref), `sent_on?` (date) | Records that the person sent the draft (R8). For an email without `purpose` it returns a problem asking which; Mikasa asks the person. |
| `add_contact_and_record_sent` | small | `draft` (ref), `name`, `role?`, `linkedin_url?`, `sent_on?` | Adds a contact to the draft's company and records the sent outreach. Problem `company_not_listed` when the company is not on the list. |
| `add_company_for_job` | risky | `job` (ref) | Adds the job's company to the list (card: "Add Acme to your companies?"). Used before `add_contact_and_record_sent` when needed (FR-024). |
| `read_job_link` | read | `url` | Reads a pasted link (R7) and returns the job fields or the reason it could not be read; Mikasa then offers the existing `add_job` with those fields, or asks for a paste. |

Prompt rules added to `mikasa_chat` as **v2** (v1 shipped with 002m):
- When the person says they sent a draft, call `record_sent_draft`; for an email ask "an application or a question?" if they did not say.
- For a LinkedIn message or connection request, ask whom it went to, offering the company's contacts by ref; if it is someone new, ask for the name (role and profile link optional).
- When the person pastes a job link, call `read_job_link`; if it cannot be read, say why in one sentence and ask them to paste the description.

The `mikasa` eval gains cases for these (recording an email as application vs question, picking a contact, a forbidden link).
