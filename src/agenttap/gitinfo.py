"""Snapshot of the working tree at the end of a session = the 'end result' of an episode."""

from __future__ import annotations

import datetime as dt
import subprocess


def _git(cwd: str, *args: str, timeout: float = 10) -> str | None:
    try:
        r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def snapshot(cwd: str | None, max_diff_chars: int = 500_000) -> dict | None:
    if not cwd or _git(cwd, "rev-parse", "--is-inside-work-tree") is None:
        return None
    head = (_git(cwd, "rev-parse", "HEAD") or "").strip() or None
    status = _git(cwd, "status", "--porcelain") or ""
    stat = _git(cwd, "diff", "HEAD", "--stat") or ""
    diff = _git(cwd, "diff", "HEAD", timeout=20) or ""
    if max_diff_chars and len(diff) > max_diff_chars:
        diff = diff[:max_diff_chars] + f"\n... [truncated {len(diff) - max_diff_chars} chars]"
    return {
        "end_git_head": head,
        "end_git_dirty_files": len([line for line in status.splitlines() if line.strip()]),
        "end_git_diff_stat": stat or None,
        "end_git_diff": diff or None,
        "outcome_captured_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "git_repo_url": (_git(cwd, "config", "--get", "remote.origin.url") or "").strip() or None,
        "git_branch": (_git(cwd, "rev-parse", "--abbrev-ref", "HEAD") or "").strip() or None,
    }
