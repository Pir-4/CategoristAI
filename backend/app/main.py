from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

from app.api import v1_router
from app.api.errors import register_exception_handlers
from app.api.middleware import RequestContextMiddleware
from app.core import configure_third_party_loggers, settings, setup_logging

setup_logging()

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # uvicorn installs its own logging config after importing this module,
    # so re-tame third-party loggers once the server is actually up.
    configure_third_party_loggers()
    logger.info("app.startup", mode=str(settings.project.app_mode))
    yield
    logger.info("app.shutdown")


# The whole API lives under one prefix so a same-origin single-page app owns
# every other path (`/accounts` the page never collides with the endpoint).
# Its documentation too: FastAPI serves it at the root unless told otherwise,
# and the Swagger OAuth2 redirect does not follow `docs_url` by itself.
API_V1 = "/api/v1"

app = FastAPI(
    title="CategoristAI",
    lifespan=lifespan,
    openapi_url=f"{API_V1}/openapi.json",
    docs_url=f"{API_V1}/docs",
    redoc_url=f"{API_V1}/redoc",
    swagger_ui_oauth2_redirect_url=f"{API_V1}/docs/oauth2-redirect",
)

register_exception_handlers(app)
# Mounted once, here: there is no unprefixed alias.
app.include_router(v1_router, prefix=API_V1)

# Added last so it wraps everything, including the exception handlers.
app.add_middleware(RequestContextMiddleware)
