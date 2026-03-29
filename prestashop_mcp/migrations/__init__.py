"""SQLite schema migrations for prestashop-mcp."""

from .runner import apply_migrations

__all__ = ["apply_migrations"]
