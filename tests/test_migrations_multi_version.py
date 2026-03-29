import sqlite3

from prestashop_mcp.ingest_v2 import create_database_v2, migrate_database
from prestashop_mcp.migrations import apply_migrations


def test_migration_fresh_db_has_doc_sources_and_hooks_constraint(tmp_path):
    db_path = tmp_path / "m.db"
    from prestashop_mcp import config, ingest_v2

    config.DB_PATH = db_path
    ingest_v2.DB_PATH = db_path
    create_database_v2()
    migrate_database()
    conn = sqlite3.connect(db_path)
    apply_migrations(conn)
    conn.commit()
    conn.close()

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("SELECT version FROM doc_sources WHERE version = 'legacy'")
    assert cur.fetchone()
    cur.execute("PRAGMA table_info(hooks)")
    cols = [r[1] for r in cur.fetchall()]
    assert "source_id" in cols
    conn.close()


def test_migration_idempotent(tmp_path):
    db_path = tmp_path / "m.db"
    from prestashop_mcp import config, ingest_v2

    config.DB_PATH = db_path
    ingest_v2.DB_PATH = db_path
    create_database_v2()
    migrate_database()
    conn = sqlite3.connect(db_path)
    apply_migrations(conn)
    apply_migrations(conn)
    conn.commit()
    conn.close()

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM schema_meta")
    assert cur.fetchone()[0] >= 1
    conn.close()
