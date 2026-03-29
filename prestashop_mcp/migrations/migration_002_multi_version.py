"""Multi-version schema: doc_sources, prestashop_docs.source_id, hooks (source_id, name) unique."""

from __future__ import annotations

import logging
import sqlite3

logger = logging.getLogger(__name__)

LEGACY_VERSION_KEY = "legacy"


def _column_names(cursor: sqlite3.Cursor, table: str) -> set[str]:
    cursor.execute(f"PRAGMA table_info({table})")
    return {row[1] for row in cursor.fetchall()}


def _table_exists(cursor: sqlite3.Cursor, name: str) -> bool:
    cursor.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    )
    return cursor.fetchone() is not None


def upgrade(conn: sqlite3.Connection) -> None:
    cursor = conn.cursor()
    conn.execute("PRAGMA foreign_keys=OFF")

    # --- doc_sources first (needed for FK and legacy row) ---
    if not _table_exists(cursor, "doc_sources"):
        cursor.execute(
            """
            CREATE TABLE doc_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                version TEXT NOT NULL UNIQUE,
                label TEXT,
                remote_url TEXT,
                head_sha TEXT,
                is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_doc_sources_default ON doc_sources(is_default)"
        )

    cursor.execute(
        "SELECT id FROM doc_sources WHERE version = ?",
        (LEGACY_VERSION_KEY,),
    )
    row = cursor.fetchone()
    if row:
        legacy_id = row[0]
    else:
        cursor.execute(
            """
            INSERT INTO doc_sources (version, label, is_default)
            VALUES (?, ?, 0)
            """,
            (LEGACY_VERSION_KEY, "Unversioned / pre-migration index"),
        )
        legacy_id = cursor.lastrowid

    # --- prestashop_docs: source_id, file tracking ---
    if _table_exists(cursor, "prestashop_docs"):
        cols = _column_names(cursor, "prestashop_docs")
        if "source_id" not in cols:
            cursor.execute("ALTER TABLE prestashop_docs ADD COLUMN source_id INTEGER")
        cols = _column_names(cursor, "prestashop_docs")
        if "file_mtime" not in cols:
            cursor.execute("ALTER TABLE prestashop_docs ADD COLUMN file_mtime REAL")
        if "file_hash" not in cols:
            cursor.execute("ALTER TABLE prestashop_docs ADD COLUMN file_hash TEXT")

        cursor.execute(
            "UPDATE prestashop_docs SET source_id = ? WHERE source_id IS NULL",
            (legacy_id,),
        )

    # --- Rebuild hooks: UNIQUE(source_id, name), NOT NULL source_id ---
    if not _table_exists(cursor, "hooks"):
        conn.execute("PRAGMA foreign_keys=ON")
        return

    hook_cols = _column_names(cursor, "hooks")
    if "source_id" in hook_cols:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_prestashop_docs_source ON prestashop_docs(source_id)"
        )
        conn.execute("PRAGMA foreign_keys=ON")
        return

    cursor.execute(
        """
        CREATE TABLE hooks_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id INTEGER NOT NULL REFERENCES doc_sources(id),
            name TEXT NOT NULL,
            type TEXT NOT NULL,
            origin TEXT NOT NULL,
            locations TEXT NOT NULL,
            description TEXT,
            aliases TEXT,
            github_refs TEXT,
            code_examples TEXT,
            doc_id INTEGER,
            FOREIGN KEY(doc_id) REFERENCES prestashop_docs(id),
            UNIQUE(source_id, name)
        )
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_hooks_new_type ON hooks_new(type)")
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_hooks_new_origin ON hooks_new(origin)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_hooks_new_source ON hooks_new(source_id)"
    )

    cursor.execute(
        """
        INSERT INTO hooks_new (
            source_id, name, type, origin, locations, description,
            aliases, github_refs, code_examples, doc_id
        )
        SELECT
            COALESCE(pd.source_id, ?),
            h.name, h.type, h.origin, h.locations, h.description,
            h.aliases, h.github_refs, h.code_examples, h.doc_id
        FROM hooks h
        LEFT JOIN prestashop_docs pd ON pd.id = h.doc_id
        """,
        (legacy_id,),
    )

    cursor.execute("DROP TABLE hooks")
    cursor.execute("ALTER TABLE hooks_new RENAME TO hooks")

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_hook_type ON hooks(type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_hook_origin ON hooks(origin)")

    if _table_exists(cursor, "prestashop_docs"):
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_prestashop_docs_source ON prestashop_docs(source_id)"
        )

    conn.execute("PRAGMA foreign_keys=ON")
