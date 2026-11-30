"""004 T013 (SC-003, FR-010, FR-011): the person's own application data in a confirmation is never
stored. The synthetic Workable email carries a name, an address, a phone, a resume file name and
screening answers; after a check none of them is anywhere in the database."""

from __future__ import annotations

from sqlalchemy import text
from tests.workflow.mail.test_check import Env, env  # noqa: F401 (the mail check fixture)
from tests.workflow.mail.test_check_confirmations import add_confirmations, no_http  # noqa: F401

PRIVATE = (
    "Jane Doe",
    "jane.doe.private@example.invalid",
    "90000 11111",
    "jane_doe_private_resume.pdf",
    "SECRET-SALARY-4242",
    "SECRET-NOTICE-77",
    "workable.com/withdraw",
)


async def test_SC003_no_private_value_is_stored(env: Env) -> None:  # noqa: F811
    add_confirmations(env)

    await env.check()

    async with env.sessions() as session:
        tables = list(
            await session.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'app'"))
        )
        dump = ""
        for table in tables:
            rows = await session.execute(text(f'SELECT * FROM app."{table}"'))
            dump += "\n".join(str(tuple(row)) for row in rows)
    found = [value for value in PRIVATE if value in dump]
    assert found == []
