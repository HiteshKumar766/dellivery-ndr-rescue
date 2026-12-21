import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.console import router as console_router
from app.api.eval import router as eval_router
from app.config import settings
from app.db.connection import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

FRONTEND_FILE = Path(__file__).resolve().parent.parent / "frontend" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Dellivery NDR Rescue", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(eval_router)
app.include_router(console_router)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "eval_hooks_enabled": settings.enable_eval_hooks,
        "model": settings.gemini_model,
    }


@app.get("/", include_in_schema=False)
@app.get("/ops", include_in_schema=False)
@app.get("/chat", include_in_schema=False)
def serve_ui():
    return FileResponse(FRONTEND_FILE)
