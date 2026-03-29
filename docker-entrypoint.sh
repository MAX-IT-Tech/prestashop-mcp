#!/bin/bash
# PrestaShop MCP Server - Docker Entrypoint
# Incremental multi-branch index + optional default branch override

set -e

DB_PATH="${PRESTASHOP_DB_PATH:-/app/database.db}"

echo "PrestaShop MCP Server - Starting..." >&2
echo "Database path: $DB_PATH" >&2

if [ ! -f "$DB_PATH" ]; then
    echo "Database missing at $DB_PATH; running full index..." >&2
    python -c "from prestashop_mcp.ingest_v3 import run_ingestion_v3; run_ingestion_v3(force=True)" >&2
else
    echo "Running incremental documentation index..." >&2
    python -c "from prestashop_mcp.ingest_v3 import run_ingestion_v3, apply_default_version_from_env; run_ingestion_v3(force=False); apply_default_version_from_env()" >&2 \
        || echo "Warning: incremental index failed; continuing with existing database" >&2
fi

echo "Starting PrestaShop MCP Server..." >&2
exec python -m prestashop_mcp.server
