from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.platform.ratelimit import LimiterUnavailable, RateLimited
from src.platform.services.errors import ConflictError, ForbiddenError, NotFoundError


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(NotFoundError)
    async def _not_found(request: Request, exc: NotFoundError):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(ForbiddenError)
    async def _forbidden(request: Request, exc: ForbiddenError):
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(RateLimited)
    async def _rate_limited(request: Request, exc: RateLimited):
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(exc.retry_after)},
            content={"code": "rate_limited", "detail": f"Too many requests ({exc.key_kind}); retry later."},
        )

    @app.exception_handler(LimiterUnavailable)
    async def _limiter_unavailable(request: Request, exc: LimiterUnavailable):
        return JSONResponse(status_code=503, content={"code": "rate_limiter_unavailable", "detail": "Try again shortly."})

    @app.exception_handler(ConflictError)
    async def _conflict(request: Request, exc: ConflictError):
        return JSONResponse(status_code=409, content={"detail": str(exc)})
