"""Apply ordered migrations idempotently."""

from __future__ import annotations

import logging
import sqlite3

from . import migration_002_multi_version

logger = logging.getLogger(__name__)

_SCHEMA_META_KEY = "schema_migrations_applied"


def _ensure_schema_meta(cursor: sqlite3.Cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )


def _applied_ids(cursor: sqlite3.Cursor) -> set[str]:
    cursor.execute(
        "SELECT value FROM schema_meta WHERE key = ?",
        (_SCHEMA_META_KEY,),
    )
    row = cursor.fetchone()
    if not row or not row[0]:
        return set()
    return set(row[0].split(","))


def _mark_applied(cursor: sqlite3.Cursor, migration_id: str) -> None:
    ids = _applied_ids(cursor)
    ids.add(migration_id)
    cursor.execute(
        """
        INSERT INTO schema_meta (key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (_SCHEMA_META_KEY, ",".join(sorted(ids))),
    )


def apply_migrations(conn: sqlite3.Connection) -> None:
    """Run pending migrations on an open connection (caller commits)."""
    cursor = conn.cursor()
    _ensure_schema_meta(cursor)
    applied = _applied_ids(cursor)

    if "002_multi_version" not in applied:
        logger.info("Applying migration 002_multi_version...")
        migration_002_multi_version.upgrade(conn)
        _mark_applied(cursor, "002_multi_version")
        logger.info("Migration 002_multi_version applied.")
