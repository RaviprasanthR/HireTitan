"""The newest resume is the default resume used (Ravi, 2026-12-04; amends 002f FR-002).

A job that enters the pipeline (Applied or Inquired) with no resume recorded gets the newest stored
file that can be chosen (not one read as "not a resume"). It is a trigger because jobs enter the
pipeline by many paths (a mark, a confirmation email, Mikasa, a recorded message or connection
request) and every one must behave the same. A choice made with the mark is written after it and
wins, "None" included; a job that already has a resume, or its removed-file note, keeps it.

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-04
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = """
CREATE FUNCTION app.jobs_default_resume() RETURNS trigger AS $$
DECLARE
    newest app.resume_files%ROWTYPE;
BEGIN
    IF NEW.state NOT IN ('applied', 'inquired')
       OR (TG_OP = 'UPDATE' AND OLD.state IN ('applied', 'inquired')) THEN
        RETURN NULL;
    END IF;
    SELECT * INTO newest FROM app.resume_files
     WHERE parse_status <> 'not_resume'
     ORDER BY created_at DESC, id DESC
     LIMIT 1
     FOR KEY SHARE;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    INSERT INTO app.job_pipeline_details (job_id, resume_file_id, resume_name, resume_added_on)
    VALUES (NEW.id, newest.id, left(newest.original_name, 255),
            (newest.created_at AT TIME ZONE 'UTC')::date)
    ON CONFLICT (job_id) DO UPDATE
       SET resume_file_id = EXCLUDED.resume_file_id,
           resume_name = EXCLUDED.resume_name,
           resume_added_on = EXCLUDED.resume_added_on
     WHERE app.job_pipeline_details.resume_name IS NULL;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql
"""


def upgrade() -> None:
    op.execute(FUNCTION)
    op.execute(
        "CREATE TRIGGER jobs_default_resume AFTER INSERT OR UPDATE OF state ON app.jobs "
        "FOR EACH ROW EXECUTE FUNCTION app.jobs_default_resume()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER jobs_default_resume ON app.jobs")
    op.execute("DROP FUNCTION app.jobs_default_resume()")
