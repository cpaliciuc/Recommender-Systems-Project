"""Aggregate API routes."""

from fastapi import APIRouter

from .routes import artists, health, media, profiles, recommendations, sessions, tracks

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(artists.router)
api_router.include_router(tracks.router)
api_router.include_router(media.router)
api_router.include_router(sessions.router)
api_router.include_router(recommendations.router)
api_router.include_router(profiles.router)
