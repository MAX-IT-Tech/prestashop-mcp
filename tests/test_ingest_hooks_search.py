def test_search_hooks_handles_dot_query(seeded_db):
    from prestashop_mcp.ingest import search_hooks

    results = search_hooks(["hook.displayHeader"], origin="core")
    assert isinstance(results, list)


def test_search_hooks_handles_operator_noise(seeded_db):
    from prestashop_mcp.ingest import search_hooks

    results = search_hooks(["OR", "displayHeader"], origin="core")
    assert results
    assert results[0]["name"] == "displayHeader"
