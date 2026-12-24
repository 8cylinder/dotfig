"""Pull updates into a clean git-backed dotfig store."""

from __future__ import annotations

import os
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import]
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Mapping

PullStatus = Literal["skipped", "unchanged", "updated", "failed"]

_OPERATION_MARKERS = (
    "MERGE_HEAD",
    "CHERRY_PICK_HEAD",
    "REVERT_HEAD",
    "REBASE_HEAD",
    "BISECT_LOG",
    "rebase-merge",
    "rebase-apply",
    "sequencer",
)


@dataclass(frozen=True)
class PullResult:
    """The outcome of an automatic store pull."""

    status: PullStatus
    message: str = ""


def _git(
    root: Path,
    *args: str,
    env: Mapping[str, str] | None = None,
    start_new_session: bool = False,
) -> subprocess.CompletedProcess[str]:
    git = shutil.which("git") or "git"
    return subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
        [git, "-C", str(root), *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        env=env,
        start_new_session=start_new_session,
    )


def _is_store_repository(root: Path) -> bool:
    if not root.is_dir() or shutil.which("git") is None:
        return False
    completed = _git(root, "rev-parse", "--show-toplevel")
    if completed.returncode != 0:
        return False
    return Path(completed.stdout.strip()).resolve() == root.resolve()


def _has_upstream(root: Path) -> bool:
    completed = _git(
        root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"
    )
    return completed.returncode == 0


def _operation_in_progress(root: Path) -> bool:
    completed = _git(root, "rev-parse", "--absolute-git-dir")
    if completed.returncode != 0:
        return True
    git_dir = Path(completed.stdout.strip())
    return any((git_dir / marker).exists() for marker in _OPERATION_MARKERS)


def _is_clean(root: Path) -> bool:
    completed = _git(root, "status", "--porcelain", "--untracked-files=normal")
    if completed.returncode != 0 or completed.stdout.strip():
        return False
    return not _operation_in_progress(root)


def _head(root: Path) -> str:
    completed = _git(root, "rev-parse", "HEAD")
    if completed.returncode != 0:
        return ""
    return completed.stdout.strip()


def _failure_message(completed: subprocess.CompletedProcess[str]) -> str:
    output = (completed.stderr or completed.stdout).strip()
    if not output:
        return f"git pull exited with status {completed.returncode}"
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    for line in lines:
        if line.startswith(("fatal:", "error:")):
            return line
    return lines[-1]


def pull_if_clean(root: Path) -> PullResult:
    """Pull into ROOT when it is a clean git checkout with an upstream branch.

    Returns:
        The outcome: skipped for non-repositories, missing upstreams, and
        dirty or busy checkouts; updated when HEAD moved; unchanged when
        already up to date; or failed with a one-line message.

    """
    if not _is_store_repository(root) or not _has_upstream(root):
        return PullResult("skipped")
    if not _is_clean(root):
        return PullResult("skipped")
    before = _head(root)
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_MERGE_AUTOEDIT": "no",
    }
    completed = _git(root, "pull", env=env, start_new_session=True)
    if completed.returncode != 0:
        return PullResult("failed", _failure_message(completed))
    after = _head(root)
    if after and after != before:
        return PullResult("updated")
    return PullResult("unchanged")
