# Success criteria map (004-application-tracking)

| SC | What proves it |
|---|---|
| SC-001 | `tests/unit/mail/test_confirmation_readers.py` (LinkedIn, Wellfound, Workable fixtures); `tests/workflow/mail/test_check_confirmations.py` (applied with title, company, date and source, no AI call); `frontend/e2e/gmail-alerts.spec.ts` step 4b |
| SC-002 | `tests/unit/mail/test_confirmation_classify.py` (alerts and recommendations, including from confirmation senders); `test_check_confirmations.py`; eval `confirmations` (10 non-confirmations) |
| SC-003 | `tests/security/mail/test_confirmation_private.py` (no personal value in any stored row or AI request); `tests/unit/mail/test_confirmation_cut.py` |
| SC-004 | Eval `confirmations` on `fast` (Ravi's run, T033); harness tested in `tests/unit/evals/test_confirmations_eval.py`; `tests/workflow/mail/test_confirmation_ai.py` (`unsure` never marks applied) |
| SC-005 | `tests/integration/search/test_applications.py` (link, platform id, then company and title; two matches left to the person) |
| SC-006 | Eval `mikasa` recording cases (`backend/evals/mikasa/cases.py`, Ravi's run, T033); `tests/integration/actions/test_outreach_action.py` |
| SC-007 | `tests/api/mail/test_applications_api.py` (7-day Undo, changed since); `tests/integration/drafts/test_record_sent.py`, `tests/api/drafts/test_sent_api.py::test_FR025_undo_over_the_api`; `OutreachHistory.test.tsx` |
| SC-008 | `tests/integration/search/test_link_job.py::test_SC008_a_forbidden_site_is_never_requested`; `tests/api/search/test_from_link_api.py`; every unreadable case ends with the paste sentence |
| SC-009 | `tests/security/search/test_link_attacks.py` (local and private addresses, names that resolve inside, `file:`/`javascript:`/`ftp:`, credentials, redirects to private or forbidden hosts, long redirect chains, oversized pages), each asserting no request reaches the target |

Nothing in this feature sends anything: `tests/architecture/test_no_send.py` covers the new
modules. The confirmation fixtures are synthetic.
