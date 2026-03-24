from prestashop_mcp.query_safety import build_fallback_fts_query, normalize_fts_query


def test_normalize_wraps_filename_like_tokens():
    assert normalize_fts_query("theme.yml") == '"theme.yml"'
    assert normalize_fts_query("foo.bar") == '"foo.bar"'


def test_normalize_preserves_basic_operators():
    assert normalize_fts_query("displayHeader AND assets") == "displayHeader AND assets"


def test_fallback_splits_problematic_token():
    assert build_fallback_fts_query("theme.yml") == "theme yml"


def test_fallback_avoids_operator_only_query():
    assert build_fallback_fts_query("OR") == '"or"'
