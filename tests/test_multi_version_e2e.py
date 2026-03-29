"""Isolation: two branches can define the same hook name without clobbering."""

import json
import sqlite3

from prestashop_mcp.ingest import get_hook, list_hooks


def test_two_sources_same_hook_name_isolated(tmp_path, monkeypatch):
    from prestashop_mcp import config, ingest, ingest_v2

    db_path = tmp_path / "e2e.db"
    for mod in (config, ingest, ingest_v2):
        monkeypatch.setattr(mod, "DB_PATH", db_path)

    ingest_v2.create_database_v2()
    ingest_v2.migrate_database()
    conn = sqlite3.connect(db_path)
    from prestashop_mcp.migrations import apply_migrations

    apply_migrations(conn)
    conn.commit()

    cur = conn.cursor()
    cur.executemany(
        """
        INSERT INTO doc_sources (version, label, is_default, head_sha)
        VALUES (?, ?, ?, ?)
        """,
        [
            ("8.x", "8.x", 1, "s8"),
            ("9.x", "9.x", 0, "s9"),
        ],
    )
    cur.execute("SELECT id, version FROM doc_sources")
    ids = {row[1]: row[0] for row in cur.fetchall()}

    def insert_doc(sid: int, path: str, content: str, hook_desc: str):
        cur.execute(
            """
            INSERT INTO prestashop_docs (
                name, title, category, subcategory, doc_type, path,
                origin, location, content, metadata, version, source_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "sameHook",
                "sameHook",
                "hooks",
                "display",
                "hook",
                path,
                "core",
                "front office",
                content,
                json.dumps({"description": hook_desc, "type": "display"}),
                "",
                sid,
            ),
        )
        did = cur.lastrowid
        cur.execute(
            """
            INSERT INTO prestashop_docs_fts (
                rowid, name, title, category, subcategory, doc_type, origin, location, content
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                did,
                "sameHook",
                "sameHook",
                "hooks",
                "display",
                "hook",
                "core",
                "front office",
                content,
            ),
        )
        cur.execute(
            """
            INSERT INTO hooks (
                source_id, name, type, origin, locations, description,
                aliases, github_refs, code_examples, doc_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                "sameHook",
                "display",
                "core",
                "front office",
                hook_desc,
                json.dumps([]),
                json.dumps([]),
                json.dumps([]),
                did,
            ),
        )

    insert_doc(ids["8.x"], "h8.md", "eight", "from 8.x")
    insert_doc(ids["9.x"], "h9.md", "nine", "from 9.x")
    conn.commit()
    conn.close()

    h8 = get_hook("sameHook", version="8.x")
    h9 = get_hook("sameHook", version="9.x")
    assert h8 and h9
    assert "eight" in h8["content"]
    assert "nine" in h9["content"]

    names_8 = [h["name"] for h in list_hooks(version="8.x")]
    assert names_8.count("sameHook") == 1
