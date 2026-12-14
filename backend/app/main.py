from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import auth, chat, documents, escalations, health, settings as settings_api, traces, users
from .core.config import settings
from .db import SessionLocal, init_db
from .services.seed import seed_demo_data

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
)
logger = logging.getLogger("hr_copilot")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if settings.seed_demo_data:
        db = SessionLocal()
        try:
            summary = seed_demo_data(db)
            logger.info("Demo seed summary: %s", summary)
        finally:
            db.close()
    logger.info(
        "%s v%s started (llm=%s, embeddings=%s, web=%s)",
        settings.app_name,
        __version__,
        settings.llm_provider,
        settings.embedding_provider,
        settings.web_search_provider,
    )
    yield


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description=(
        "Agentic RAG HR assistant: hybrid retrieval, sufficiency gate, grounded answers with "
        "citations, controlled web fallback, HR escalation and persistent execution traces."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (
    health.router,
    auth.router,
    users.router,
    chat.router,
    traces.router,
    documents.router,
    escalations.router,
    settings_api.router,
):
    app.include_router(router, prefix="/api")

DIST = Path(settings.frontend_dist)
if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def serve_frontend(full_path: str):
    """Serve the built SPA when available; otherwise explain how to run the UI."""
    if full_path.startswith("api"):
        raise HTTPException(status_code=404, detail="Not found")

    if DIST.exists():
        candidate = (DIST / full_path).resolve()
        try:
            candidate.relative_to(DIST.resolve())
        except ValueError:
            raise HTTPException(status_code=404, detail="Not found")
        if candidate.is_file():
            return FileResponse(candidate)
        index = DIST / "index.html"
        if index.exists():
            return FileResponse(index)

    return JSONResponse(
        {
            "app": settings.app_name,
            "version": __version__,
            "message": "API is running. Build the frontend (cd frontend && npm install && npm run build) "
            "to serve the UI from this port, or run 'npm run dev' for the Vite dev server on :5173.",
            "docs": "/docs",
            "health": "/api/health",
        }
    )
