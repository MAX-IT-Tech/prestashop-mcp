# PrestaShop MCP: git pull official docs → rebuild SQLite index (env from mise.toml).
# Requires: `mise` on PATH, `prestashop-mcp` installed for the pinned Python (e.g. pip install prestashop-mcp).

default:
	@just --list

# Ensure PrestaShop/docs clone (shallow if missing), pull, then ingest_v2 --force with PRESTASHOP_* from mise.toml.
prestashop-docs-reindex:
	#!/usr/bin/env bash
	set -euo pipefail
	root="{{ justfile_directory() }}"
	docs="$root/prestashop-docs"
	if [[ ! -d "$docs/.git" ]]; then
		echo "Cloning PrestaShop/docs → $docs (shallow, first run)..." >&2
		git clone --depth 1 https://github.com/PrestaShop/docs.git "$docs"
	fi
	branch="$(git -C "$docs" rev-parse --abbrev-ref HEAD)"
	git -C "$docs" fetch --all && git -C "$docs" reset --hard "origin/${branch}"
	mkdir -p "$root/.mcp-cache/prestashop-docs"
	mise exec -- python -m prestashop_mcp.ingest_v2 --force
	echo ""
	echo "Index updated. Restart the PrestaShop MCP server in Cursor (MCP: Restart Servers) or Reload Window."

alias ps-docs-reindex := prestashop-docs-reindex
