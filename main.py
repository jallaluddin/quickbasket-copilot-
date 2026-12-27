"""Vercel ASGI entrypoint for the QuickBasket FastAPI backend."""

from copilot.api import create_app

app = create_app()
