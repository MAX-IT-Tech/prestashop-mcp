import subprocess

import pytest

from prestashop_mcp.source_manager import remote_branches, resolve_latest_version


def test_resolve_latest_version_orders_known_branches():
    assert resolve_latest_version(["8.x", "9.x", "1.7.x"]) == "9.x"


def test_resolve_latest_version_empty_raises():
    with pytest.raises(ValueError):
        resolve_latest_version([])


def test_remote_branches_parses_ls_remote(monkeypatch):
    def fake_run(args, timeout):
        out = """\
abc123\trefs/heads/8.x
def456\trefs/heads/9.x
"""
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

    found = remote_branches(run_git=fake_run)
    assert set(found) == {"8.x", "9.x"}
