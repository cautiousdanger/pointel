"""FastAPI application entrypoint for PO Intelligence."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import (
    agents,
    categories,
    chat,
    documents,
    drive,
    health,
    jobs,
    logs,
    pos,
    review,
    rfp,
    search,
)
from app.core.config import get_settings
from app.core.logging import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Application startup / shutdown hooks."""
    settings = get_settings()
    logger.info(
        "app_starting",
        version=__version__,
        env=settings.app_env,
        ollama_extraction_model=settings.ollama_extraction_model,
        ollama_chat_model=settings.ollama_chat_model,
        ollama_base_url=settings.ollama_base_url,
        ollama_num_ctx=settings.ollama_num_ctx,
    )
    yield
    logger.info("app_stopping")


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    application = FastAPI(
        title="PO Intelligence API",
        description=(
            "Internal Purchase Order intelligence and RFP capability assessment. "
            "All AI inference uses a local Ollama instance — never external LLM APIs."
        ),
        version=__version__,
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(health.router)
    application.include_router(pos.router, prefix="/api")
    application.include_router(documents.router, prefix="/api")
    application.include_router(drive.router, prefix="/api")
    application.include_router(categories.router, prefix="/api")
    application.include_router(review.router, prefix="/api")
    application.include_router(chat.router, prefix="/api")
    application.include_router(rfp.router, prefix="/api")
    application.include_router(search.router, prefix="/api")
    application.include_router(logs.router, prefix="/api")
    application.include_router(jobs.router, prefix="/api")
    application.include_router(agents.router, prefix="/api")
    return application


app = create_app()
