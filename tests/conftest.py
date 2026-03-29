import json
import os
import sqlite3
from pathlib import Path

import pytest

os.environ.setdefault(
    "PRESTASHOP_DB_PATH", str(Path(__file__).parent / "bootstrap-config.db")
)


def _seed_database(db_path: Path) -> None:
    """Create a migrated DB with an indexed ``8.x`` source (default) for tool queries."""
    from prestashop_mcp import config, ingest_v2
    from prestashop_mcp.migrations import apply_migrations

    prev_cfg = config.DB_PATH
    prev_v2 = ingest_v2.DB_PATH
    config.DB_PATH = db_path
    ingest_v2.DB_PATH = db_path
    try:
        ingest_v2.create_database_v2()
        ingest_v2.migrate_database()
        conn = sqlite3.connect(db_path)
        apply_migrations(conn)
        conn.commit()
        conn.close()
    finally:
        config.DB_PATH = prev_cfg
        ingest_v2.DB_PATH = prev_v2

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("UPDATE doc_sources SET is_default = 0")
    cursor.execute(
        """
        INSERT INTO doc_sources (version, label, is_default, head_sha)
        VALUES ('8.x', '8.x', 1, 'testsha')
        """
    )
    source_8 = cursor.lastrowid

    docs = [
        (
            "theme-yml-guide",
            "Theme configuration",
            "themes",
            "configuration",
            "guide",
            "themes/configuration/theme-yml.md",
            "core",
            "front office",
            "Configure theme.yml for parent child theme setup.",
            json.dumps({"tags": ["theme", "yml"]}),
            "8",
            source_8,
        ),
        (
            "display-header-hook",
            "displayHeader hook",
            "hooks",
            "display",
            "hook",
            "modules/concepts/hooks/displayheader.md",
            "core",
            "front office",
            "Hook displayHeader is called to render front office assets.",
            json.dumps({}),
            "8",
            source_8,
        ),
    ]
    cursor.executemany(
        """
        INSERT INTO prestashop_docs (
            name, title, category, subcategory, doc_type, path, origin, location,
            content, metadata, version, source_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        docs,
    )

    cursor.execute("""
        INSERT INTO prestashop_docs_fts (
            rowid, name, title, category, subcategory, doc_type, origin, location, content
        )
        SELECT id, name, title, category, subcategory, doc_type, origin, location, content
        FROM prestashop_docs
    """)

    cursor.execute(
        """
        INSERT INTO hooks (
            source_id, name, type, origin, locations, description, aliases, github_refs,
            code_examples, doc_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            source_8,
            "displayHeader",
            "display",
            "core",
            "front office",
            "Display header hook.",
            json.dumps(["displayHeaderAlias"]),
            json.dumps(["src/Hook/DisplayHeader.php"]),
            json.dumps(["<?php // sample"]),
            2,
        ),
    )

    conn.commit()
    conn.close()


@pytest.fixture()
def seeded_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    _seed_database(db_path)

    from prestashop_mcp import config, ingest, search_v2

    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(search_v2, "DB_PATH", db_path)
    monkeypatch.setattr(ingest, "DB_PATH", db_path)

    return db_path
