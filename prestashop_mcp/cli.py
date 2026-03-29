"""Operator CLI: index, status, set-default (separate from MCP server entrypoint)."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from typing import List, Optional, Sequence

from .config import DB_PATH, KNOWN_BRANCHES
from .ingest_v3 import apply_default_version_from_env, run_ingestion_v3
from .search_v2 import list_available_doc_sources


def _cmd_index(args: argparse.Namespace) -> int:
    branches: Optional[Sequence[str]] = args.branches
    run_ingestion_v3(
        branches=list(branches) if branches else None,
        force=args.force,
        latest_only=args.latest_only,
    )
    apply_default_version_from_env()
    print(json.dumps({"ok": True, "db": str(DB_PATH)}))
    return 0


def _cmd_status(_args: argparse.Namespace) -> int:
    rows = list_available_doc_sources()
    print(json.dumps(rows, indent=2))
    return 0


def _cmd_set_default(args: argparse.Namespace) -> int:
    ver = args.version
    if ver not in KNOWN_BRANCHES:
        print(
            f"Unknown branch {ver!r}; expected one of {list(KNOWN_BRANCHES)}",
            file=sys.stderr,
        )
        return 2
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM doc_sources WHERE version = ?", (ver,))
        row = cur.fetchone()
        if not row:
            print(
                f"Branch {ver!r} is not present in doc_sources. Run index first.",
                file=sys.stderr,
            )
            return 3
        cur.execute("UPDATE doc_sources SET is_default = 0")
        cur.execute(
            "UPDATE doc_sources SET is_default = 1 WHERE version = ?",
            (ver,),
        )
        conn.commit()
    finally:
        conn.close()
    print(json.dumps({"ok": True, "default": ver}))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="prestashop-mcp-manage")
    sub = parser.add_subparsers(dest="command", required=True)

    p_index = sub.add_parser(
        "index", help="Clone/index upstream documentation branches"
    )
    p_index.add_argument(
        "--branches",
        nargs="+",
        help="Subset of branches to index (default: all available on remote)",
    )
    p_index.add_argument(
        "--force",
        action="store_true",
        help="Re-parse all files even if unchanged",
    )
    p_index.add_argument(
        "--latest-only",
        action="store_true",
        help="Index only the newest branch that exists on the remote",
    )
    p_index.set_defaults(func=_cmd_index)

    p_status = sub.add_parser("status", help="Show indexed doc_sources and counts")
    p_status.set_defaults(func=_cmd_status)

    p_def = sub.add_parser(
        "set-default",
        help="Set default branch for MCP tools (no reindex)",
    )
    p_def.add_argument(
        "version",
        help=f"Branch label, one of {list(KNOWN_BRANCHES)}",
    )
    p_def.set_defaults(func=_cmd_set_default)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
