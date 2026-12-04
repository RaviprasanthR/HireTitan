"""005 T017: Home notices for accepted requests and acceptance emails, and their resolution
(FR-011, FR-014; US2 AS3, AS7; EC an acceptance for a request never recorded). Synthetic data."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from tests.api.connections.conftest import NOW, Env


async def test_FR014_an_accepted_request_asks_to_send_the_message_until_answered(env: Env) -> None:
    request_id = await env.record(env.job_id, f"contact:{env.contact_id}")
    await env.send_acceptance("Dana Fernandes", "m-1")

    [notice] = await env.notices()
    assert notice["kind"] == "accepted"
    assert notice["acceptance"] is None
    assert notice["connection"]["id"] == str(request_id)
    assert notice["connection"]["status"] == "accepted"
    assert notice["connection"]["accepted_on"] == "2026-12-02"

    answered = await env.client.post(
        f"/api/v1/connections/{request_id}/notice-answered", json={"kind": "accepted"}
    )
    assert answered.status_code == 204
    assert await env.notices() == []


async def test_FR014_a_pending_request_gives_no_notice(env: Env) -> None:
    await env.record(env.job_id, f"contact:{env.contact_id}")
    assert await env.notices() == []


async def test_US2_AS3_an_ambiguous_acceptance_lists_its_candidates(env: Env) -> None:
    one = await env.record(env.job_id, f"contact:{env.contact_id}")
    two = await env.record(env.other_job_id, f"contact:{env.contact_id}")
    await env.send_acceptance("Dana Fernandes", "m-1")

    [notice] = await env.notices()
    assert notice["kind"] == "acceptance"
    assert notice["connection"] is None
    assert notice["acceptance"]["outcome"] == "ambiguous"
    assert notice["acceptance"]["name"] == "Dana Fernandes"
    assert {c["id"] for c in notice["acceptance"]["candidates"]} == {str(one), str(two)}


async def test_US2_AS3_resolving_with_a_candidate_accepts_it_on_the_email_date(env: Env) -> None:
    one = await env.record(env.job_id, f"contact:{env.contact_id}")
    two = await env.record(env.other_job_id, f"contact:{env.contact_id}")
    await env.send_acceptance("Dana Fernandes", "m-1")
    [notice] = await env.notices()
    acceptance_id = notice["acceptance"]["id"]

    response = await env.client.post(
        f"/api/v1/connections/acceptances/{acceptance_id}/resolve", json={"connection_id": str(two)}
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["id"], body["status"], body["accepted_on"]) == (str(two), "accepted", "2026-12-02")
    again = await env.client.post(
        f"/api/v1/connections/acceptances/{acceptance_id}/resolve", json={"connection_id": str(one)}
    )
    assert (again.status_code, again.json()["reason"]) == (409, "already_resolved")
    kinds = [(n["kind"], (n["connection"] or {}).get("id")) for n in await env.notices()]
    assert kinds == [("accepted", str(two))]  # the acceptance is settled; the message is asked


async def test_US2_AS3_a_request_that_is_not_a_candidate_is_refused(env: Env) -> None:
    await env.record(env.job_id, f"contact:{env.contact_id}")
    await env.record(env.other_job_id, f"contact:{env.contact_id}")
    await env.send_acceptance("Dana Fernandes", "m-1")
    [notice] = await env.notices()

    response = await env.client.post(
        f"/api/v1/connections/acceptances/{notice['acceptance']['id']}/resolve",
        json={"connection_id": str(UUID(int=1))},
    )

    assert (response.status_code, response.json()["reason"]) == (409, "not_a_candidate")


async def test_US2_AS7_an_unmatched_acceptance_is_recorded_for_a_job_as_accepted(env: Env) -> None:
    await env.send_acceptance(
        "Priya Rao", "m-2", "https://in.linkedin.com/comm/in/priya-rao-7a6b5c?trk=x"
    )
    [notice] = await env.notices()
    assert notice["kind"] == "acceptance"
    assert notice["acceptance"]["outcome"] == "unmatched"
    assert notice["acceptance"]["candidates"] == []

    response = await env.client.post(
        f"/api/v1/connections/acceptances/{notice['acceptance']['id']}/resolve",
        json={"job_ref": f"job:{env.job_id}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["accepted_on"], body["sent_on"]) == (
        "accepted",
        "2026-12-02",
        "2026-12-02",
    )
    assert body["job"]["ref"] == f"job:{env.job_id}"
    assert body["contact"]["name"] == "Priya Rao"  # a new contact made from the email
    assert body["contact"]["linkedin_url"] == "https://www.linkedin.com/in/priya-rao-7a6b5c"


async def test_US2_AS7_an_unmatched_acceptance_can_use_an_existing_contact(env: Env) -> None:
    await env.send_acceptance("Dana F.", "m-3")
    [notice] = await env.notices()

    response = await env.client.post(
        f"/api/v1/connections/acceptances/{notice['acceptance']['id']}/resolve",
        json={"job_ref": f"job:{env.job_id}", "contact_ref": f"contact:{env.contact_id}"},
    )

    assert response.status_code == 200
    assert response.json()["contact"]["name"] == "Dana Fernandes"


async def test_US2_AS7_a_dismissed_acceptance_is_never_offered_again(env: Env) -> None:
    await env.send_acceptance("Priya Rao", "m-2")
    [notice] = await env.notices()
    acceptance_id = notice["acceptance"]["id"]

    dismissed = await env.client.post(f"/api/v1/connections/acceptances/{acceptance_id}/dismiss")

    assert dismissed.status_code == 204
    assert await env.notices() == []
    again = await env.client.post(
        f"/api/v1/connections/acceptances/{acceptance_id}/resolve",
        json={"job_ref": f"job:{env.job_id}"},
    )
    assert (again.status_code, again.json()["reason"]) == (409, "already_resolved")


async def test_FR011_an_acceptance_that_matched_gives_no_acceptance_notice(env: Env) -> None:
    await env.record(env.job_id, f"contact:{env.contact_id}")
    await env.send_acceptance("Dana Fernandes", "m-1")
    assert [n["kind"] for n in await env.notices()] == ["accepted"]


async def test_unknown_acceptance_is_404(env: Env) -> None:
    response = await env.client.post(f"/api/v1/connections/acceptances/{UUID(int=5)}/dismiss")
    assert response.status_code == 404


async def test_the_accepted_date_is_the_email_date_not_today(env: Env) -> None:
    await env.record(env.job_id, f"contact:{env.contact_id}")
    await env.send_acceptance("Dana Fernandes", "m-1")
    [notice] = await env.notices()
    assert date.fromisoformat(notice["connection"]["accepted_on"]) < NOW.date()
