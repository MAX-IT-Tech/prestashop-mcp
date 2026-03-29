"""Multi-branch incremental documentation ingestion (git-backed)."""

from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
from pathlib import Path
from typing import Dict, Optional, Sequence, Set

from .config import CATEGORIES, DB_PATH, KNOWN_BRANCHES, OFFICIAL_DOCS_REPO
from .ingest_v2 import (
    _apply_schema_migrations,
    create_database_v2,
    delete_document_bundle,
    insert_parsed_document,
    migrate_database,
    should_skip_file,
)
from .parsers.base_parser import ParserRegistry
from .source_manager import (
    head_sha,
    needs_reindex,
    remote_branches,
    resolve_latest_version,
    sync_branch,
)
from .version_resolver import list_indexed_known_versions

logger = logging.getLogger(__name__)


def _fingerprint(path: Path) -> tuple[float, str]:
    data = path.read_bytes()[:65536]
    st = path.stat()
    return st.st_mtime, hashlib.sha256(data).hexdigest()


def _build_parser_registry() -> ParserRegistry:
    from .parsers.component_parser import ComponentParser
    from .parsers.domain_reference_parser import DomainReferenceParser
    from .parsers.general_parser import GeneralParser
    from .parsers.guide_parser import GuideParser
    from .parsers.hooks import HookParser

    parser_registry = ParserRegistry()
    parser_registry.register(HookParser())
    parser_registry.register(DomainReferenceParser())
    parser_registry.register(ComponentParser())
    parser_registry.register(GuideParser())
    parser_registry.register(GeneralParser())
    return parser_registry


def _ensure_doc_source(
    cursor: sqlite3.Cursor,
    version: str,
    remote_url: str,
    sha: str,
) -> int:
    cursor.execute(
        "SELECT id FROM doc_sources WHERE version = ?",
        (version,),
    )
    row = cursor.fetchone()
    if row:
        sid = int(row[0])
        cursor.execute(
            """
            UPDATE doc_sources
            SET remote_url = ?, head_sha = ?
            WHERE id = ?
            """,
            (remote_url, sha, sid),
        )
        return sid
    cursor.execute(
        """
        INSERT INTO doc_sources (version, label, remote_url, head_sha, is_default)
        VALUES (?, ?, ?, ?, 0)
        """,
        (version, version, remote_url, sha),
    )
    rid = cursor.lastrowid
    if rid is None:
        raise RuntimeError("INSERT into doc_sources did not set lastrowid")
    return int(rid)


def set_default_source(conn: sqlite3.Connection) -> None:
    """
    After ingestion, mark exactly one KNOWN_BRANCHES row as default: newest indexed branch
    that has documents. Legacy and unindexed branches stay is_default=0.
    """
    cursor = conn.cursor()
    cursor.execute("UPDATE doc_sources SET is_default = 0")
    indexed = list_indexed_known_versions(conn)
    if not indexed:
        return
    default_version = indexed[0]
    cursor.execute(
        "UPDATE doc_sources SET is_default = 1 WHERE version = ?",
        (default_version,),
    )


def index_branch_tree(
    conn: sqlite3.Connection,
    parser_registry: ParserRegistry,
    docs_root: Path,
    source_id: int,
    *,
    force: bool,
) -> int:
    """Walk category folders under docs_root; incremental skip via mtime + partial hash."""
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id, path, file_mtime, file_hash
        FROM prestashop_docs
        WHERE source_id = ?
        """,
        (source_id,),
    )
    existing: Dict[str, tuple[int, Optional[float], Optional[str]]] = {
        row[1]: (int(row[0]), row[2], row[3]) for row in cursor.fetchall()
    }
    seen_paths: Set[str] = set()
    indexed = 0
    total_errors = 0

    for category_name, category_path in CATEGORIES.items():
        full_path = docs_root / category_path
        if not full_path.exists():
            continue
        md_files = list(full_path.rglob("*.md"))
        for md_file in md_files:
            if should_skip_file(md_file):
                continue
            try:
                parsed_data = parser_registry.parse_file(md_file)
                if not parsed_data:
                    continue
                path_key = parsed_data.get("path") or ""
                if not path_key:
                    rel = md_file.relative_to(docs_root)
                    path_key = str(rel).replace("\\", "/")

                fp = _fingerprint(md_file)
                prev = existing.get(path_key)
                if prev and not force and prev[1] == fp[0] and prev[2] == fp[1]:
                    seen_paths.add(path_key)
                    continue

                if prev:
                    delete_document_bundle(cursor, prev[0])

                insert_parsed_document(
                    cursor,
                    parsed_data,
                    parsed_data.get("category", category_name),
                    source_id,
                    file_mtime=fp[0],
                    file_hash=fp[1],
                )
                seen_paths.add(path_key)
                indexed += 1
            except Exception as e:
                logger.error("Error indexing %s: %s", md_file, e)
                total_errors += 1
                continue

    stale = [p for p in existing if p not in seen_paths]
    for path_key in stale:
        delete_document_bundle(cursor, existing[path_key][0])

    conn.commit()
    if total_errors:
        logger.warning("Branch indexing finished with %s errors", total_errors)
    return indexed


def run_ingestion_v3(
    branches: Optional[Sequence[str]] = None,
    *,
    force: bool = False,
    latest_only: bool = False,
    repo_url: str = OFFICIAL_DOCS_REPO,
) -> Dict[str, int]:
    """
    Index official branches into SQLite with per-source isolation.

    Returns per-branch counts of documents touched (approximate reindex count).
    """
    create_database_v2()
    migrate_database()
    _apply_schema_migrations()

    on_remote = remote_branches(repo_url=repo_url)
    if not on_remote:
        raise RuntimeError(
            "No upstream documentation branches found; check network and "
            f"KNOWN_BRANCHES ({list(KNOWN_BRANCHES)})."
        )

    if latest_only:
        target = [resolve_latest_version(on_remote)]
    elif branches:
        target = []
        for b in branches:
            if b not in KNOWN_BRANCHES:
                raise ValueError(
                    f"Unknown branch {b!r}; expected one of {list(KNOWN_BRANCHES)}"
                )
            if b not in on_remote:
                logger.warning("Branch %s not on remote; skipping", b)
                continue
            target.append(b)
        if not target:
            raise RuntimeError("No requested branches exist on the remote.")
    else:
        target = list(on_remote)

    conn = sqlite3.connect(DB_PATH)
    counts: Dict[str, int] = {}
    parser_registry = _build_parser_registry()

    try:
        for branch in target:
            repo = sync_branch(branch, repo_url=repo_url)
            sha = head_sha(repo)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT head_sha FROM doc_sources WHERE version = ?",
                (branch,),
            )
            row = cursor.fetchone()
            stored_sha = row[0] if row else None
            source_id = _ensure_doc_source(cursor, branch, repo_url, sha)
            conn.commit()

            if not force and stored_sha and not needs_reindex(branch, stored_sha, repo):
                logger.info(
                    "Branch %s unchanged at %s; still reconciling paths", branch, sha
                )
            n = index_branch_tree(
                conn,
                parser_registry,
                repo,
                source_id,
                force=force,
            )
            counts[branch] = n

        set_default_source(conn)
        conn.commit()
    finally:
        conn.close()

    return counts


def apply_default_version_from_env() -> None:
    """If PS_DEFAULT_VERSION is set, mark that branch default without reindexing."""
    ver = os.getenv("PS_DEFAULT_VERSION", "").strip()
    if not ver:
        return
    if ver not in KNOWN_BRANCHES:
        logger.warning("PS_DEFAULT_VERSION=%r is not a known branch; ignoring", ver)
        return
    conn = sqlite3.connect(DB_PATH)
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM doc_sources WHERE version = ?",
            (ver,),
        )
        if not cursor.fetchone():
            logger.warning("PS_DEFAULT_VERSION=%s: source row missing; ignoring", ver)
            return
        cursor.execute("UPDATE doc_sources SET is_default = 0")
        cursor.execute(
            "UPDATE doc_sources SET is_default = 1 WHERE version = ?",
            (ver,),
        )
        conn.commit()
    finally:
        conn.close()
