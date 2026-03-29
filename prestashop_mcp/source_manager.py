"""Shallow git clones per upstream branch for documentation indexing."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from .config import KNOWN_BRANCHES, OFFICIAL_DOCS_REPO, REPOS_BASE_DIR

logger = logging.getLogger(__name__)

GitRun = Callable[[List[str], Optional[float]], subprocess.CompletedProcess[str]]


def _default_run_git(
    args: List[str], timeout: Optional[float]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def branch_sort_key(version: str) -> tuple:
    try:
        return (KNOWN_BRANCHES.index(version), version)
    except ValueError:
        return (len(KNOWN_BRANCHES) + 1, version)


def resolve_latest_version(available: Sequence[str]) -> str:
    """Pick newest branch label among ``available`` using KNOWN_BRANCHES order."""
    if not available:
        raise ValueError("No branches available to resolve.")
    known = [b for b in KNOWN_BRANCHES if b in available]
    if not known:
        raise ValueError(
            f"No known upstream branches in {list(available)}; "
            f"expected one of {list(KNOWN_BRANCHES)}"
        )
    return sorted(known, key=branch_sort_key)[0]


def remote_branches(
    repo_url: str = OFFICIAL_DOCS_REPO,
    *,
    timeout: float = 60.0,
    run_git: Optional[GitRun] = None,
) -> List[str]:
    """Return remote branch names (refs/heads/X) filtered to KNOWN_BRANCHES present on remote."""
    run = run_git or _default_run_git
    proc = run(
        ["git", "ls-remote", "--heads", repo_url, *KNOWN_BRANCHES],
        timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"git ls-remote failed ({proc.returncode}): {proc.stderr.strip() or proc.stdout}"
        )
    found: List[str] = []
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        ref = parts[1]
        prefix = "refs/heads/"
        if ref.startswith(prefix):
            name = ref[len(prefix) :]
            if name in KNOWN_BRANCHES:
                found.append(name)
    return sorted(set(found), key=branch_sort_key)


def sync_branch(
    branch: str,
    *,
    repo_url: str = OFFICIAL_DOCS_REPO,
    base_dir: Path = REPOS_BASE_DIR,
    timeout: float = 120.0,
    run_git: Optional[GitRun] = None,
) -> Path:
    """
    Ensure a shallow clone of ``branch`` exists at ``base_dir/<branch>`` and fetch updates.
    Returns path to repo root.
    """
    if branch not in KNOWN_BRANCHES:
        raise ValueError(f"Branch {branch!r} is not in KNOWN_BRANCHES.")
    run = run_git or _default_run_git
    dest = base_dir / branch
    dest.parent.mkdir(parents=True, exist_ok=True)

    if not (dest / ".git").is_dir():
        proc = run(
            [
                "git",
                "clone",
                "--depth",
                "1",
                "--branch",
                branch,
                repo_url,
                str(dest),
            ],
            timeout,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"git clone failed for {branch}: {proc.stderr.strip() or proc.stdout}"
            )
        return dest

    proc = run(
        ["git", "-C", str(dest), "fetch", "origin", branch, "--depth", "1"],
        timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"git fetch failed for {branch}: {proc.stderr.strip() or proc.stdout}"
        )
    proc = run(
        ["git", "-C", str(dest), "reset", "--hard", f"origin/{branch}"],
        timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"git reset failed for {branch}: {proc.stderr.strip() or proc.stdout}"
        )
    return dest


def head_sha(
    repo: Path,
    *,
    timeout: float = 30.0,
    run_git: Optional[GitRun] = None,
) -> str:
    run = run_git or _default_run_git
    proc = run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git rev-parse failed: {proc.stderr}")
    return proc.stdout.strip()


def needs_reindex(
    branch: str,
    stored_sha: Optional[str],
    repo: Path,
    *,
    run_git: Optional[GitRun] = None,
) -> bool:
    """True if ``stored_sha`` is missing or differs from current ``HEAD``."""
    current = head_sha(repo, run_git=run_git)
    if not stored_sha:
        return True
    return stored_sha != current
