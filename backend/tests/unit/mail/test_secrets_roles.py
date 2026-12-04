"""005 T026: one refresh token per mail account role in the Google secrets file (FR-022, FR-025,
research R6). Synthetic values; nothing here is a real token."""

from __future__ import annotations

import json
from pathlib import Path

from hiretitan.mail.infra.secrets_file import SecretsFile

CLIENT_ID = "1234567890-abcdefghij.apps.googleusercontent.invalid"
CLIENT_SECRET = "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"
JOB_TOKEN = "1//0g-synthetic-job-search-token-0002"
LINKEDIN_TOKEN = "1//0g-synthetic-linkedin-token-0003"


def make(tmp_path: Path) -> SecretsFile:
    secrets = SecretsFile(tmp_path / "secrets" / "gmail.json", {})
    secrets.save_credentials(CLIENT_ID, CLIENT_SECRET)
    return secrets


def raw(tmp_path: Path) -> dict[str, str]:
    return json.loads((tmp_path / "secrets" / "gmail.json").read_text("utf-8"))  # type: ignore[no-any-return]


def test_FR022_each_role_keeps_its_own_token(tmp_path: Path) -> None:
    secrets = make(tmp_path)
    secrets.save_refresh_token(JOB_TOKEN)
    secrets.save_refresh_token(LINKEDIN_TOKEN, "linkedin")

    assert secrets.read().refresh_token == JOB_TOKEN  # the default role is the job search
    assert secrets.read("job_search").refresh_token == JOB_TOKEN
    assert secrets.read("linkedin").refresh_token == LINKEDIN_TOKEN
    assert secrets.read("linkedin").client_id == CLIENT_ID  # one Google app for both


def test_FR025_clearing_one_role_leaves_the_other(tmp_path: Path) -> None:
    secrets = make(tmp_path)
    secrets.save_refresh_token(JOB_TOKEN)
    secrets.save_refresh_token(LINKEDIN_TOKEN, "linkedin")

    secrets.clear_token("linkedin")
    assert secrets.read("linkedin").refresh_token is None
    assert secrets.read("job_search").refresh_token == JOB_TOKEN

    secrets.save_refresh_token(LINKEDIN_TOKEN, "linkedin")
    secrets.clear_token()
    assert secrets.read("job_search").refresh_token is None
    assert secrets.read("linkedin").refresh_token == LINKEDIN_TOKEN


def test_R6_a_file_with_only_the_job_search_token_keeps_working(tmp_path: Path) -> None:
    secrets = make(tmp_path)
    secrets.save_refresh_token(JOB_TOKEN)

    assert set(raw(tmp_path)) == {"client_id", "client_secret", "refresh_token"}
    assert secrets.read("linkedin").refresh_token is None
    assert secrets.read().refresh_token == JOB_TOKEN


def test_R6_the_linkedin_token_is_stored_under_its_own_key(tmp_path: Path) -> None:
    secrets = make(tmp_path)
    secrets.save_refresh_token(LINKEDIN_TOKEN, "linkedin")

    assert raw(tmp_path)["linkedin_refresh_token"] == LINKEDIN_TOKEN
    assert "refresh_token" not in raw(tmp_path)


def test_FR022_a_new_client_id_drops_both_tokens(tmp_path: Path) -> None:
    """A token belongs to the Google client that issued it, for either account."""
    secrets = make(tmp_path)
    secrets.save_refresh_token(JOB_TOKEN)
    secrets.save_refresh_token(LINKEDIN_TOKEN, "linkedin")

    secrets.save_credentials("9876543210-other.apps.googleusercontent.invalid", CLIENT_SECRET)

    assert secrets.read("job_search").refresh_token is None
    assert secrets.read("linkedin").refresh_token is None
