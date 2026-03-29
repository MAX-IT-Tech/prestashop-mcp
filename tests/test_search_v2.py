def test_search_documentation_handles_filename_query(seeded_db):
    from prestashop_mcp.search_v2 import search_documentation

    results = search_documentation("theme.yml", category="themes")
    assert results
    assert any("theme-yml" in doc["path"] for doc in results)


def test_search_documentation_handles_operator_only_query(seeded_db):
    from prestashop_mcp.search_v2 import search_documentation

    results = search_documentation("OR", category="themes")
    assert isinstance(results, list)


def test_search_documentation_respects_filters_with_safe_query(seeded_db):
    from prestashop_mcp.search_v2 import search_documentation

    results = search_documentation('"theme.yml"', doc_type="guide", category="themes")
    assert results
    assert all(doc["category"] == "themes" for doc in results)
    assert all(doc["doc_type"] == "guide" for doc in results)
