"""Resolve branch label (tool `version`) to doc_sources.id for scoped queries."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import List, Optional, Tuple

from .config import DB_PATH, KNOWN_BRANCHES


def _branch_rank(version: str) -> Tuple[int, str]:
    try:
        return (KNOWN_BRANCHES.index(version), version)
    except ValueError:
        return (len(KNOWN_BRANCHES) + 1, version)


def list_indexed_known_versions(conn: sqlite3.Connection) -> List[str]:
    """Branch keys in doc_sources that have at least one document (known branches only)."""
    if not KNOWN_BRANCHES:
        return []
    cursor = conn.cursor()
    placeholders = ",".join("?" * len(KNOWN_BRANCHES))
    cursor.execute(
        f"""
        SELECT DISTINCT ds.version
        FROM doc_sources ds
        INNER JOIN prestashop_docs d ON d.source_id = ds.id
        WHERE ds.version IN ({placeholders})
        """,
        tuple(KNOWN_BRANCHES),
    )
    versions = [row[0] for row in cursor.fetchall()]
    return sorted(versions, key=_branch_rank)


def get_default_source_id(conn: sqlite3.Connection) -> Optional[int]:
    """Default source among indexed known branches (is_default flag), or newest indexed."""
    cursor = conn.cursor()
    placeholders = ",".join("?" * len(KNOWN_BRANCHES))
    cursor.execute(
        f"""
        SELECT ds.id
        FROM doc_sources ds
        WHERE ds.is_default = 1
          AND ds.version IN ({placeholders})
          AND EXISTS (
            SELECT 1 FROM prestashop_docs d WHERE d.source_id = ds.id
          )
        """,
        tuple(KNOWN_BRANCHES),
    )
    row = cursor.fetchone()
    if row:
        return int(row[0])

    indexed = list_indexed_known_versions(conn)
    if not indexed:
        return None
    indexed.sort(key=_branch_rank)
    newest = indexed[0]
    cursor.execute(
        "SELECT id FROM doc_sources WHERE version = ?",
        (newest,),
    )
    r2 = cursor.fetchone()
    return int(r2[0]) if r2 else None


def resolve_source_id(
    version: Optional[str],
    *,
    db_path: Optional[Path] = None,
) -> int:
    """
    Map optional branch label to doc_sources.id.

    ``version`` None uses default among indexed KNOWN_BRANCHES only (never legacy).

    Raises:
        ValueError: no indexed known branch, unknown version, or branch not indexed.
    """
    path = db_path or DB_PATH
    conn = sqlite3.connect(path)
    try:
        if version is None:
            sid = get_default_source_id(conn)
            if sid is None:
                indexed = list_indexed_known_versions(conn)
                msg = (
                    "No default PrestaShop documentation branch is indexed yet. "
                    "Run: prestashop-mcp-manage index"
                )
                if indexed:
                    msg += f" (indexed branches: {', '.join(indexed)})"
                raise ValueError(msg)
            return sid

        if version not in KNOWN_BRANCHES:
            indexed = list_indexed_known_versions(conn)
            raise ValueError(
                f"Unknown documentation branch {version!r}. "
                f"Known upstream branches: {', '.join(KNOWN_BRANCHES)}. "
                f"Currently indexed: {', '.join(indexed) or '(none)'}"
            )

        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT ds.id
            FROM doc_sources ds
            WHERE ds.version = ?
              AND EXISTS (SELECT 1 FROM prestashop_docs d WHERE d.source_id = ds.id)
            """,
            (version,),
        )
        row = cursor.fetchone()
        if not row:
            indexed = list_indexed_known_versions(conn)
            raise ValueError(
                f"Branch {version!r} is not indexed in this database. "
                f"Run: prestashop-mcp-manage index --branches {version}. "
                f"Indexed now: {', '.join(indexed) or '(none)'}"
            )
        return int(row[0])
    finally:
        conn.close()
