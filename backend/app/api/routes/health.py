"""Health check endpoint."""

from fastapi import APIRouter

router = APIRouter()


@router.get("/api/health")
def health():
    return {"status": "ok"}


@router.get("/health")
def health_alias():
    """Convenience alias so `curl localhost:8000/health` works."""
    return {"status": "ok"}
