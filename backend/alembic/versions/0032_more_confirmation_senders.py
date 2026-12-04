"""Greenhouse and Ashby confirmation senders (004 FR-002, a fix found in 005 review).

Two more built-in sites for "thank you for applying" emails from career sites run on Greenhouse or
Ashby. Only the allowed site names change; the senders themselves come from the seed file.

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-04
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "app"
OLD_SITES = (
    "linkedin",
    "naukri",
    "indeed",
    "foundit",
    "instahyre",
    "cutshort",
    "wellfound",
    "workable",
    "other",
)
NEW_SITES = (*OLD_SITES[:-1], "greenhouse", "ashby", "other")


def _sites(values: tuple[str, ...]) -> None:
    condition = "site IN (" + ", ".join(f"'{v}'" for v in values) + ")"
    op.drop_constraint("ck_mail_senders_site_values", "mail_senders", type_="check", schema=S)
    op.create_check_constraint("ck_mail_senders_site_values", "mail_senders", condition, schema=S)


def upgrade() -> None:
    _sites(NEW_SITES)


def downgrade() -> None:
    op.execute("DELETE FROM app.mail_senders WHERE site IN ('greenhouse', 'ashby')")
    _sites(OLD_SITES)
