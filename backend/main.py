"""Compatibility entry point for ``uvicorn main:app`` from backend/."""

if __package__:
    from .app.main import app
else:
    from app.main import app

__all__ = ["app"]
