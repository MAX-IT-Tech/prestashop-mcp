import json
import os
import sqlite3
from pathlib import Path

import pytest

os.environ.setdefault(
    "PRESTASHOP_DB_PATH", str(Path(__file__).parent / "bootstrap-config.db")
)


def _seed_database(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE prestashop_docs (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            subcategory TEXT,
            doc_type TEXT NOT NULL,
            path TEXT NOT NULL,
            origin TEXT,
            location TEXT,
            content TEXT NOT NULL,
            metadata TEXT,
            version TEXT
        )
    """)

    cursor.execute("""
        CREATE VIRTUAL TABLE prestashop_docs_fts USING fts5(
            name, title, category, subcategory, doc_type, origin, location, content,
            content='prestashop_docs',
            content_rowid='id',
            tokenize='porter unicode61'
        )
    """)

    cursor.execute("""
        CREATE TABLE hooks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            type TEXT NOT NULL,
            origin TEXT NOT NULL,
            locations TEXT NOT NULL,
            description TEXT,
            aliases TEXT,
            github_refs TEXT,
            code_examples TEXT,
            doc_id INTEGER
        )
    """)

    docs = [
        (
            1,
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
        ),
        (
            2,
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
        ),
    ]
    cursor.executemany(
        """
        INSERT INTO prestashop_docs (
            id, name, title, category, subcategory, doc_type, path, origin, location, content, metadata, version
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
            name, type, origin, locations, description, aliases, github_refs, code_examples, doc_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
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
