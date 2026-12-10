"""FastAPI application factory and process configuration."""

from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.router import api_router
from .config import ENV_FILE, settings
from .services.data import cache_available, load_data
from .services.db import close_pool

load_dotenv(ENV_FILE, override=False)


def ensure_dataset_cache() -> None:
    """Build the vectorized dataset cache if it is missing.

    Without it the recommender re-does the artist grouping on every request,
    which costs ~50 seconds. The build takes a few seconds, so doing it at
    startup is cheaper than the alternative.
    """
    if cache_available():
        return
    print("Dataset cache missing — building it (one-off, a few seconds)…")
    try:
        from scripts.build_cache import build
    except ImportError:
        import importlib.util

        script = Path(__file__).resolve().parents[2] / "scripts" / "build_cache.py"
        spec = importlib.util.spec_from_file_location("build_cache", script)
        if spec is None or spec.loader is None:
            print("Could not locate scripts/build_cache.py; skipping.")
            return
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.build()
        return
    build()


@asynccontextmanager
async def lifespan(_: FastAPI):
    load_data()
    print("Dataset loaded.")
    ensure_dataset_cache()
    if settings.database_configured:
        print("Database configured.")
    else:
        print(
            "WARNING: no database connection configured — listener features "
            "will fail. Set DATABASE_URL (or host/port/database/user/password) "
            "in backend/.env."
        )
    yield
    close_pool()


app = FastAPI(title="Music Recommender API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api_router)
