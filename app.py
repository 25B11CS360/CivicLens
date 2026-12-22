"""ASGI entry point: `uvicorn app:app --reload`."""

from civiclens.api import app, create_app

__all__ = ["app", "create_app"]
