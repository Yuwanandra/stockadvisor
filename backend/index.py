"""Vercel entry point: it looks for a module-level `app` here. Locally, run `uvicorn app.main:app` instead."""
from app.main import app  # noqa: F401
