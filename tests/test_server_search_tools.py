def test_search_prestashop_docs_smoke_contract(seeded_db):
    from prestashop_mcp import server

    output = server.search_prestashop_docs("theme.yml", category="themes")
    assert isinstance(output, str)
    assert "Traceback" not in output
    assert "OperationalError" not in output


def test_search_prestashop_hooks_smoke_contract(seeded_db):
    from prestashop_mcp import server

    output = server.search_prestashop_hooks(["hook.displayHeader"], origin="core")
    assert isinstance(output, str)
    assert "Traceback" not in output
    assert "OperationalError" not in output
