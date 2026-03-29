import sqlite3

import pytest

from prestashop_mcp.version_resolver import resolve_source_id


def test_resolve_default_requires_indexed_known_branch(tmp_path, monkeypatch):
    from prestashop_mcp import config

    db_path = tmp_path / "v.db"
    monkeypatch.setattr(config, "DB_PATH", db_path)

    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE doc_sources (
            id INTEGER PRIMARY KEY,
            version TEXT NOT NULL UNIQUE,
            label TEXT,
            remote_url TEXT,
            head_sha TEXT,
            is_default INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE prestashop_docs (
            id INTEGER PRIMARY KEY,
            name TEXT,
            source_id INTEGER,
            category TEXT,
            subcategory TEXT,
            doc_type TEXT,
            path TEXT,
            origin TEXT,
            location TEXT,
            content TEXT,
            metadata TEXT,
            version TEXT,
            file_mtime REAL,
            file_hash TEXT
        )
        """
    )
    conn.execute("INSERT INTO doc_sources (version, is_default) VALUES ('legacy', 0)")
    conn.execute(
        "INSERT INTO prestashop_docs (name, source_id, category, subcategory, doc_type, path, content) "
        "VALUES ('x', 1, 'c', '', 'general', 'p.md', 'c')"
    )
    conn.commit()
    conn.close()

    with pytest.raises(ValueError, match="prestashop-mcp-manage"):
        resolve_source_id(None, db_path=db_path)
