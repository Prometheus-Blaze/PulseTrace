"""Vercel Services FastAPI entrypoint exporting `app` from repo root."""

from backend.app.main import app

__all__ = ["app"]
