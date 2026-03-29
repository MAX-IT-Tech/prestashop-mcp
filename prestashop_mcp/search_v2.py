"""Search functions for PrestaShop documentation (v2 - all doc types)."""

import json
import logging
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional

from .config import DB_PATH
from .query_safety import build_fallback_fts_query, normalize_fts_query
from .version_resolver import resolve_source_id

logger = logging.getLogger(__name__)


def search_documentation(
    query: str,
    doc_type: Optional[str] = None,
    category: Optional[str] = None,
    limit: int = 10,
    version: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> List[Dict]:
    """Search all PrestaShop documentation using FTS5.

    Args:
        query: Search query
        doc_type: Filter by document type (hook, guide, tutorial, api, etc.)
        category: Filter by category (basics, development, modules, etc.)
        limit: Maximum number of results
        version: Upstream docs branch (e.g. ``9.x``, ``8.x``); None uses indexed default
        db_path: Optional SQLite path (defaults to configured DB_PATH)

    Returns:
        List of matching documents with metadata
    """
    normalized_query = normalize_fts_query(query)
    fallback_query = build_fallback_fts_query(query)
    if not normalized_query and not fallback_query:
        return []

    path = db_path or DB_PATH
    source_id = resolve_source_id(version, db_path=path)

    conn = sqlite3.connect(path)
    cursor = conn.cursor()

    # Build WHERE clause for filters
    filters = ["d.source_id = ?"]
    params: List = [source_id]

    if doc_type:
        filters.append("d.doc_type = ?")
        params.append(doc_type)

    if category:
        filters.append("d.category = ?")
        params.append(category)

    where_clause = ""
    if filters:
        where_clause = f" AND {' AND '.join(filters)}"

    # Search query
    query_sql = f"""
        SELECT
            d.name,
            d.title,
            d.category,
            d.subcategory,
            d.doc_type,
            d.path,
            d.origin,
            d.location,
            d.content,
            d.metadata,
            d.version,
            snippet(prestashop_docs_fts, -1, '<mark>', '</mark>', '...', 32) as snippet
        FROM prestashop_docs d
        JOIN prestashop_docs_fts fts ON d.id = fts.rowid
        WHERE prestashop_docs_fts MATCH ?{where_clause}
        ORDER BY rank
        LIMIT ?
    """

    def _run_search(fts_query: str) -> List[Dict]:
        local_params = [fts_query, *params, limit]
        cursor.execute(query_sql, local_params)
        rows = cursor.fetchall()
        results: List[Dict] = []
        for row in rows:
            results.append(
                {
                    "name": row[0],
                    "title": row[1],
                    "category": row[2],
                    "subcategory": row[3],
                    "doc_type": row[4],
                    "path": row[5],
                    "origin": row[6],
                    "location": row[7],
                    "content": row[8],
                    "metadata": json.loads(row[9]) if row[9] else {},
                    "version": row[10],
                    "snippet": row[11],
                }
            )
        return results

    try:
        if normalized_query:
            try:
                return _run_search(normalized_query)
            except sqlite3.OperationalError as err:
                logger.warning("FTS query failed, trying fallback query: %s", err)

        if fallback_query:
            try:
                return _run_search(fallback_query)
            except sqlite3.OperationalError as err:
                logger.warning("Fallback FTS query also failed: %s", err)

        return []

    finally:
        conn.close()


def get_document(
    path: str,
    version: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Optional[Dict]:
    """Get a specific document by path.

    Args:
        path: Document path (e.g., 'basics/installation/system-requirements.md')
        version: Upstream branch label; None uses default indexed branch
        db_path: Optional SQLite path

    Returns:
        Document data or None if not found
    """
    path_db = db_path or DB_PATH
    source_id = resolve_source_id(version, db_path=path_db)
    conn = sqlite3.connect(path_db)
    cursor = conn.cursor()

    try:
        cursor.execute(
            """
            SELECT
                name, title, category, subcategory, doc_type, path,
                origin, location, content, metadata, version
            FROM prestashop_docs
            WHERE path = ? AND source_id = ?
        """,
            (path, source_id),
        )

        row = cursor.fetchone()
        if not row:
            return None

        return {
            "name": row[0],
            "title": row[1],
            "category": row[2],
            "subcategory": row[3],
            "doc_type": row[4],
            "path": row[5],
            "origin": row[6],
            "location": row[7],
            "content": row[8],
            "metadata": json.loads(row[9]) if row[9] else {},
            "version": row[10],
        }

    finally:
        conn.close()


def list_documents(
    doc_type: Optional[str] = None,
    category: Optional[str] = None,
    limit: int = 50,
    version: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> List[Dict]:
    """List documents with optional filters.

    Args:
        doc_type: Filter by document type
        category: Filter by category
        limit: Maximum number of results
        version: Upstream branch label; None uses default indexed branch
        db_path: Optional SQLite path

    Returns:
        List of documents (summary only)
    """
    path_db = db_path or DB_PATH
    source_id = resolve_source_id(version, db_path=path_db)
    conn = sqlite3.connect(path_db)
    cursor = conn.cursor()

    # Build WHERE clause
    filters = ["source_id = ?"]
    params: List = [source_id]

    if doc_type:
        filters.append("doc_type = ?")
        params.append(doc_type)

    if category:
        filters.append("category = ?")
        params.append(category)

    where_clause = f"WHERE {' AND '.join(filters)}"

    query_sql = f"""
        SELECT
            name, title, category, subcategory, doc_type, path
        FROM prestashop_docs
        {where_clause}
        ORDER BY category, subcategory, title
        LIMIT ?
    """

    params.append(limit)

    try:
        cursor.execute(query_sql, params)
        results = []

        for row in cursor.fetchall():
            results.append(
                {
                    "name": row[0],
                    "title": row[1],
                    "category": row[2],
                    "subcategory": row[3],
                    "doc_type": row[4],
                    "path": row[5],
                }
            )

        return results

    finally:
        conn.close()


def get_stats(
    version: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Dict:
    """Get documentation statistics.

    Args:
        version: Scope stats to one upstream branch; None aggregates all sources
        db_path: Optional SQLite path

    Returns:
        Statistics about indexed documentation
    """
    path_db = db_path or DB_PATH
    conn = sqlite3.connect(path_db)
    cursor = conn.cursor()

    try:
        source_filter = ""
        params: List = []
        if version is not None:
            sid = resolve_source_id(version, db_path=path_db)
            source_filter = "WHERE source_id = ?"
            params = [sid]

        cursor.execute(
            f"SELECT COUNT(*) FROM prestashop_docs {source_filter}",
            params,
        )
        total_docs = cursor.fetchone()[0]

        cursor.execute(
            f"""
            SELECT doc_type, COUNT(*) as count
            FROM prestashop_docs
            {source_filter}
            GROUP BY doc_type
            ORDER BY count DESC
            """,
            params,
        )
        by_type = {row[0]: row[1] for row in cursor.fetchall()}

        cursor.execute(
            f"""
            SELECT category, COUNT(*) as count
            FROM prestashop_docs
            {source_filter}
            GROUP BY category
            ORDER BY count DESC
            """,
            params,
        )
        by_category = {row[0]: row[1] for row in cursor.fetchall()}

        dr_filter = ""
        dr_params: List = list(params)
        if version is not None:
            dr_filter = """
            WHERE EXISTS (
              SELECT 1 FROM prestashop_docs d
              WHERE d.id = domain_references.doc_id AND d.source_id = ?
            )
            """
        cursor.execute(
            f"SELECT COUNT(*) FROM domain_references {dr_filter}",
            dr_params,
        )
        domain_refs = cursor.fetchone()[0]

        comp_filter = ""
        comp_params: List = list(params)
        if version is not None:
            comp_filter = """
            WHERE EXISTS (
              SELECT 1 FROM prestashop_docs d
              WHERE d.id = components.doc_id AND d.source_id = ?
            )
            """
        cursor.execute(
            f"SELECT COUNT(*) FROM components {comp_filter}",
            comp_params,
        )
        components = cursor.fetchone()[0]

        cursor.execute(
            """
            SELECT ds.version, COUNT(d.id) AS c
            FROM doc_sources ds
            LEFT JOIN prestashop_docs d ON d.source_id = ds.id
            GROUP BY ds.id
            ORDER BY ds.version
            """
        )
        per_source = {row[0]: row[1] for row in cursor.fetchall()}

        return {
            "total_documents": total_docs,
            "by_type": by_type,
            "by_category": by_category,
            "domain_references": domain_refs,
            "components": components,
            "per_source_documents": per_source,
        }

    finally:
        conn.close()


def list_available_doc_sources(db_path: Optional[Path] = None) -> List[Dict]:
    """Rows from doc_sources with document counts (for MCP meta tool)."""
    path_db = db_path or DB_PATH
    conn = sqlite3.connect(path_db)
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT ds.version, ds.label, ds.is_default, ds.head_sha,
                   COUNT(d.id) AS doc_count
            FROM doc_sources ds
            LEFT JOIN prestashop_docs d ON d.source_id = ds.id
            GROUP BY ds.id
            ORDER BY ds.version
            """
        )
        return [
            {
                "version": row[0],
                "label": row[1],
                "is_default": bool(row[2]),
                "head_sha": row[3],
                "doc_count": row[4],
            }
            for row in cursor.fetchall()
        ]
    finally:
        conn.close()
