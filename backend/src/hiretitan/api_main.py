"""API composition root: ``uvicorn hiretitan.api_main:create_app --factory``.

Builds the FastAPI app: the ``/api/v1`` router, RFC 9457 problem+json errors, security
headers and the built SPA. There is no authentication: the app is single-user and
listens on localhost only (FR-036).
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from functools import partial
from http import HTTPStatus
from pathlib import Path
from typing import Any, Final

import uvicorn
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Lifespan, Message, Receive, Scope, Send

from hiretitan.assistant_wiring import action_services, assistant_routers
from hiretitan.connections.api.connections import ConnectionsApiDeps, create_connections_router
from hiretitan.connections_wiring import SqlNoticeStore, SqlRequestStore
from hiretitan.drafts.api.drafts import DraftsApiDeps, create_drafts_router
from hiretitan.drafts.api.resumes import create_resumes_router as create_tailored_router
from hiretitan.drafts_wiring import (
    SqlContacts,
    SqlJobs,
    SqlProfileFacts,
    SqlSentStore,
    clear_drafts_for_job,
    tech_terms,
)
from hiretitan.mail.api.applications import ApplicationsApiDeps, create_applications_router
from hiretitan.mail.api.checks import MailChecksApiDeps, create_checks_router
from hiretitan.mail.api.connection import MailApiDeps, create_connection_router
from hiretitan.mail.api.senders import MailSendersApiDeps, create_senders_router
from hiretitan.mail_wiring import (
    SqlApplications,
    SqlCheckRuns,
    build_connection_service,
    mail_run_details,
    seed_mail_senders,
)
from hiretitan.platform.clock import SystemClock
from hiretitan.platform.config.settings import Settings, get_settings
from hiretitan.platform.db import create_engine, session_factory
from hiretitan.platform.llm.key_store import key_store_for
from hiretitan.platform.runtime.api import create_events_router, create_runs_router
from hiretitan.platform.runtime.events import EventPublisher
from hiretitan.platform.runtime.procrastinate import CHECK_PROVIDER_KEY_TASK, create_runtime
from hiretitan.platform.security.logging import configure_logging
from hiretitan.platform.storage.local import LocalFileStorage
from hiretitan.platform.web.cross_site import CrossSiteGuardMiddleware
from hiretitan.platform.web.limits import BodyLimitMiddleware
from hiretitan.platform.web.problems import ProblemError, problem
from hiretitan.preferences.api.router import PreferencesApiDeps, create_preferences_router
from hiretitan.profile.api.profile import create_profile_router
from hiretitan.profile.api.resumes import ProfileApiDeps, create_resumes_router
from hiretitan.profile.api.reviews import create_reviews_router
from hiretitan.profile.infra.parsing.sniff import MAX_BYTES
from hiretitan.profile.infra.repos import VersionsRepo
from hiretitan.search.api.companies import SearchCompaniesApiDeps, create_companies_router
from hiretitan.search.api.contacts import SearchContactsApiDeps, create_contacts_router
from hiretitan.search.api.duplicates import SearchDuplicatesApiDeps, create_duplicates_router
from hiretitan.search.api.interviews import SearchInterviewsApiDeps, create_interviews_router
from hiretitan.search.api.jobs import SearchJobsApiDeps, create_search_jobs_router
from hiretitan.search.api.pipeline import PipelineApiDeps, create_pipeline_router
from hiretitan.search.api.rules import SearchRulesApiDeps, create_search_rules_router
from hiretitan.search.api.runs import SearchRunsApiDeps, create_search_runs_router
from hiretitan.search.application.synonyms_seed import load_title_synonyms
from hiretitan.search.application.tables_seed import load_seed_tables
from hiretitan.search_wiring import (
    ProfileAndPreferencesSource,
    SetupFinishedGate,
    SqlResumeLookup,
    approve_first_rules_at_start,
    build_career_ops,
    build_link_reader,
    first_rules_callback,
    seed_companies,
)
from hiretitan.seed_dir import resolve_seed_dir
from hiretitan.setup.api.ai_key import AiKeyApiDeps, create_ai_key_router
from hiretitan.setup.api.data import DataApiDeps, create_data_router
from hiretitan.setup.api.onboarding import OnboardingApiDeps, create_onboarding_router
from hiretitan.setup.api.review_items import ReviewItemsApiDeps, create_review_items_router
from hiretitan.setup.api.status import StatusApiDeps, create_status_router
from hiretitan.setup_wiring import RepoFacts, SqlDeleteAllStore, secrets_forgetter

API_PREFIX: Final = "/api/v1"
MULTIPART_OVERHEAD: Final = 64 * 1024  # boundaries and headers around the file
DEFAULT_DIST: Final = Path(__file__).resolve().parents[3] / "frontend" / "dist"
SEED_DIR: Final = resolve_seed_dir()

CSP: Final = "; ".join(
    [
        "default-src 'self'",
        "img-src 'self' data:",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)
SECURITY_HEADERS: Final = (
    (b"content-security-policy", CSP.encode()),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
)


class SecurityHeadersMiddleware:
    """Adds the security headers to every HTTP response (pure ASGI, so SSE still streams)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), *SECURITY_HEADERS]
            await send(message)

        await self.app(scope, receive, send_with_headers)


def _field_path(loc: Sequence[Any]) -> str:
    parts = [str(part) for part in loc if part not in ("body", "query", "path")]
    return ".".join(parts)


async def _validation_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, RequestValidationError)
    errors = [
        {"field": _field_path(error["loc"]), "message": str(error["msg"])}
        for error in jsonable_encoder(exc.errors())
    ]
    return problem(422, "Some fields are not valid.", errors=errors)


async def _problem_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, ProblemError)
    return problem(exc.status, exc.detail, extra=exc.extra)


async def _http_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, StarletteHTTPException)
    detail = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
    return problem(exc.status_code, detail)


def _add_spa(app: FastAPI, dist: Path) -> None:
    root = dist.resolve()
    index = root / "index.html"

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "No such API endpoint.")
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(index)


def create_app(
    settings: Settings | None = None,
    *,
    frontend_dist: Path | None = None,
    routers: Sequence[APIRouter] = (),
    lifespan: Lifespan[FastAPI] | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="HireTitan", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.add_middleware(
        BodyLimitMiddleware, path=f"{API_PREFIX}/resumes", limit=MAX_BYTES + MULTIPART_OVERHEAD
    )
    app.add_middleware(SecurityHeadersMiddleware)
    # a change sent by another site's page is refused (002c final review, cross-site requests)
    app.add_middleware(CrossSiteGuardMiddleware)
    # outermost: a request for any other name never reaches a route (002c US6 review)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[h.strip() for h in settings.allowed_hosts.split(",") if h.strip()],
    )
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler)
    app.add_exception_handler(ProblemError, _problem_handler)

    api = APIRouter()

    @api.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    api.include_router(create_events_router(settings.database_url))
    for router in routers:
        api.include_router(router)
    app.include_router(api, prefix=API_PREFIX)

    dist = frontend_dist or settings.frontend_dist or DEFAULT_DIST
    if (dist / "index.html").is_file():
        _add_spa(app, dist)
    return app


def server_loop_factory() -> Callable[[], asyncio.AbstractEventLoop]:
    """psycopg's async mode can't run on Windows' default Proactor loop."""
    return asyncio.SelectorEventLoop if sys.platform == "win32" else asyncio.new_event_loop


def build_app(settings: Settings | None = None) -> FastAPI:
    """The real application: database, file storage and job queue wired to the routers."""
    settings = settings or get_settings()
    engine = create_engine(settings.database_url)
    runtime = create_runtime(settings.database_url)
    deps = ProfileApiDeps(
        sessions=session_factory(engine),
        storage=LocalFileStorage(settings.data_dir),
        queue=runtime.queue,
    )

    provider = "fake" if settings.llm == "fake" else "openai"
    # the AI key saved from Settings (002c US6); the fake AI has none to set
    keys = (
        None
        if settings.llm == "fake"
        else key_store_for(settings.data_dir, settings.openai_api_key)
    )
    clock = SystemClock()

    async def enqueue_key_check() -> None:
        await runtime.app.configure_task(CHECK_PROVIDER_KEY_TASK).defer_async()

    mail_connection = build_connection_service(
        settings, deps.sessions, clock, EventPublisher(engine).publish
    )
    synonyms = load_title_synonyms(SEED_DIR / "title_synonyms.yaml")
    seed_tables = load_seed_tables(SEED_DIR)  # area and technology tables; a bad file stops start
    link_reader = build_link_reader(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await seed_companies(deps.sessions, SEED_DIR / "companies.yaml")
        await seed_mail_senders(deps.sessions, SEED_DIR / "mail_senders.yaml")
        # an install that finished setup before 002i, or whose approval failed, gets its rules
        await approve_first_rules_at_start(deps.sessions, synonyms, seed_tables.work_areas)
        async with runtime.app.open_async():  # the job queue connection, to defer jobs
            yield
        await engine.dispose()

    routers = [
        create_resumes_router(deps),
        create_reviews_router(deps),
        create_profile_router(deps),
        create_preferences_router(
            PreferencesApiDeps(
                sessions=deps.sessions, clock=SystemClock(), profile_reader=VersionsRepo
            )
        ),
        create_search_rules_router(
            SearchRulesApiDeps(
                sessions=deps.sessions,
                source=ProfileAndPreferencesSource,
                synonyms=synonyms,
                work_areas=seed_tables.work_areas,
            )
        ),
        create_search_runs_router(
            SearchRunsApiDeps(
                sessions=deps.sessions,
                queue=deps.queue,
                clock=clock,
                source=ProfileAndPreferencesSource,
                synonyms=synonyms,
                setup_gate=SetupFinishedGate,
                mail_details=mail_run_details,
            )
        ),
        create_checks_router(
            MailChecksApiDeps(
                runs=SqlCheckRuns(deps.sessions, lambda run_id: deps.queue.enqueue(run_id)),
                clock=clock,
            )
        ),
        create_senders_router(MailSendersApiDeps(sessions=deps.sessions)),
        create_applications_router(
            ApplicationsApiDeps(deps.sessions, SqlApplications(deps.sessions), clock)
        ),
        create_duplicates_router(SearchDuplicatesApiDeps(sessions=deps.sessions, clock=clock)),
        create_companies_router(
            SearchCompaniesApiDeps(
                sessions=deps.sessions, clock=clock, careers=build_career_ops(settings)
            )
        ),
        create_contacts_router(SearchContactsApiDeps(sessions=deps.sessions)),
        create_interviews_router(
            SearchInterviewsApiDeps(sessions=deps.sessions, resume_lookup=SqlResumeLookup)
        ),
        create_search_jobs_router(
            SearchJobsApiDeps(
                sessions=deps.sessions,
                queue=deps.queue,
                clock=clock,
                resume_lookup=SqlResumeLookup,
                job_cleanups=(clear_drafts_for_job,),
                read_link=link_reader.read,
            )
        ),
        create_drafts_router(
            DraftsApiDeps(
                sessions=deps.sessions,
                queue=deps.queue,
                jobs=SqlJobs(deps.sessions),
                profile=SqlProfileFacts(deps.sessions),
                contacts=SqlContacts(deps.sessions),
                provider=provider,
                sent=SqlSentStore,
                clock=clock,
            )
        ),
        create_connections_router(
            ConnectionsApiDeps(
                sessions=deps.sessions,
                sent=SqlSentStore,
                store=SqlRequestStore,
                notices=SqlNoticeStore,
                clock=clock,
            )
        ),
        create_tailored_router(
            DraftsApiDeps(
                sessions=deps.sessions,
                queue=deps.queue,
                jobs=SqlJobs(deps.sessions),
                profile=SqlProfileFacts(deps.sessions),
                contacts=SqlContacts(deps.sessions),
                provider=provider,
            )
        ),
        create_pipeline_router(PipelineApiDeps(sessions=deps.sessions)),
        create_runs_router(deps.sessions, deps.queue),
        create_status_router(
            StatusApiDeps(
                sessions=deps.sessions,
                clock=clock,
                provider=provider,
                facts=RepoFacts,
                enqueue_key_check=enqueue_key_check,
                key_source=(lambda: keys.current()[1]) if keys else (lambda: "env"),
            )
        ),
        create_ai_key_router(AiKeyApiDeps(keys=keys, enqueue_key_check=enqueue_key_check)),
        create_onboarding_router(
            OnboardingApiDeps(
                sessions=deps.sessions,
                clock=clock,
                facts=RepoFacts,
                on_completed=first_rules_callback(
                    deps.sessions, synonyms, work_areas=seed_tables.work_areas
                ),
            )
        ),
        create_review_items_router(ReviewItemsApiDeps(sessions=deps.sessions, facts=RepoFacts)),
        create_connection_router(MailApiDeps(mail_connection)),
        *assistant_routers(
            settings,
            deps.sessions,
            EventPublisher(engine).publish,
            tech_terms(seed_tables.tech_names),
            action_services(
                deps.sessions,
                queue=deps.queue,
                clock=clock,
                synonyms=synonyms,
                work_areas=seed_tables.work_areas,
                careers=build_career_ops(settings),
                provider=provider,
                read_link=link_reader.read,
            ),
        ),
        create_data_router(
            DataApiDeps(
                sessions=deps.sessions,
                storage=deps.storage,
                store=partial(
                    SqlDeleteAllStore,
                    company_seed=SEED_DIR / "companies.yaml",
                    mail_seed=SEED_DIR / "mail_senders.yaml",
                ),
                enqueue_key_check=enqueue_key_check,
                disconnect_mail=mail_connection.disconnect,
                forget_secrets=secrets_forgetter(
                    settings.data_dir, keys.forget if keys else (lambda: None)
                ),
            )
        ),
    ]
    return create_app(settings, routers=routers, lifespan=lifespan)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.secrets())  # secrets and one-time codes never reach a log line
    config = uvicorn.Config(
        build_app(settings),
        host=settings.host,
        port=settings.port,
        loop="none",
        log_config=None,  # keep the redacting handler instead of uvicorn's own
    )
    asyncio.run(uvicorn.Server(config).serve(), loop_factory=server_loop_factory())


if __name__ == "__main__":
    main()
