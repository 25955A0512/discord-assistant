import asyncio
import logging
import secrets
from contextlib import asynccontextmanager, suppress
from time import perf_counter
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select

from .config import Settings
from .db import ChatTurn, Database, FormSubmission
from .errors import ServiceError
from .logging_config import configure_logging
from .provider import make_provider
from .rate_limit import RateLimiter
from .schemas import (
    ChatReply,
    ChatRequest,
    Context,
    FeedbackRequest,
    FormList,
    FormRequest,
    PollCreate,
    PollResult,
    Receipt,
    RequestID,
    VoteRequest,
)
from .services import Services

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None):
    settings = settings or Settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app):
        db = Database(settings.database_url)
        provider = make_provider(settings)
        app.state.db = db
        app.state.services = Services(db, provider, settings)
        app.state.limiter = RateLimiter(settings.rate_limit_per_minute)

        async def cleanup_loop():
            while True:
                try:
                    await app.state.services.prune()
                except Exception:
                    log.exception("retention_cleanup_failed")
                await asyncio.sleep(3600)

        task = asyncio.create_task(cleanup_loop())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            await provider.close()
            await db.dispose()

    app = FastAPI(
        title="Discord Assistant API",
        version="2.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def request_logging(request, call_next):
        request_id = uuid4().hex
        start = perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            log.exception("unexpected_request_error", extra={"request_id": request_id})
            response = JSONResponse(
                status_code=500,
                content={
                    "error": {"code": "internal_error", "message": "Unexpected server error."}
                },
            )
        response.headers["X-Request-ID"] = request_id
        log.info(
            "http_request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.scope.get("route").path
                if request.scope.get("route")
                else "unmatched",
                "status": response.status_code,
                "elapsed_ms": int((perf_counter() - start) * 1000),
            },
        )
        return response

    @app.exception_handler(ServiceError)
    async def service_error(_, exc):
        return JSONResponse(
            status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}}
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_, exc):
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "invalid_request",
                    "message": "Invalid or missing request fields.",
                }
            },
        )

    async def auth(authorization: str = Header(default="")):
        expected = f"Bearer {settings.bot_api_key.get_secret_value()}"
        if not secrets.compare_digest(authorization.encode(), expected.encode()):
            raise ServiceError(401, "unauthorized", "Valid service authentication required.")

    async def limit(request: Request, ctx: Context):
        await request.app.state.limiter.check(ctx.user_id)

    @app.get("/health/live")
    async def live():
        return {"status": "alive"}

    @app.get("/health/ready")
    async def ready(request: Request):
        try:
            async with request.app.state.db.session() as session:
                await session.execute(select(ChatTurn.id).limit(1))
                await session.execute(select(FormSubmission.id).limit(1))
        except Exception:  # noqa: BLE001 - readiness is never an exception detail
            return JSONResponse(status_code=503, content={"status": "not_ready"})
        return {"status": "ready"}

    @app.get("/api/v1/status", dependencies=[Depends(auth)])
    async def status():
        return {"version": "2.0.0", "chat_mode": settings.chat_mode}

    @app.post("/api/v1/chat", response_model=ChatReply, dependencies=[Depends(auth)])
    async def chat(req: ChatRequest, request: Request):
        await limit(request, req)
        return await request.app.state.services.chat(req)

    @app.post("/api/v1/chat/reset", dependencies=[Depends(auth)])
    async def reset(req: Context, request: Request):
        await limit(request, req)
        return await request.app.state.services.reset(req)

    @app.post("/api/v1/feedback", response_model=Receipt, dependencies=[Depends(auth)])
    async def feedback(req: FeedbackRequest, request: Request):
        await limit(request, req)
        return await request.app.state.services.feedback(req)

    @app.post("/api/v1/polls", response_model=PollResult, dependencies=[Depends(auth)])
    async def poll(req: PollCreate, request: Request):
        await limit(request, req)
        return await request.app.state.services.create_poll(req)

    @app.post(
        "/api/v1/polls/{poll_id}/vote", response_model=PollResult, dependencies=[Depends(auth)]
    )
    async def vote(poll_id: RequestID, req: VoteRequest, request: Request):
        await limit(request, req)
        return await request.app.state.services.vote(poll_id, req)

    @app.post(
        "/api/v1/polls/{poll_id}/close", response_model=PollResult, dependencies=[Depends(auth)]
    )
    async def close(poll_id: RequestID, req: Context, request: Request):
        await limit(request, req)
        return await request.app.state.services.close_poll(poll_id, req)

    @app.post("/api/v1/forms", response_model=Receipt, dependencies=[Depends(auth)])
    async def save_form(req: FormRequest, request: Request):
        await limit(request, req)
        return await request.app.state.services.save_form(req)

    @app.post("/api/v1/forms/list", response_model=FormList, dependencies=[Depends(auth)])
    async def list_forms(req: Context, request: Request):
        await limit(request, req)
        return await request.app.state.services.list_forms(req)

    @app.post("/api/v1/forms/{form_id}/delete", dependencies=[Depends(auth)])
    async def delete_form(form_id: RequestID, req: Context, request: Request):
        await limit(request, req)
        return await request.app.state.services.delete_form(form_id, req)

    return app
