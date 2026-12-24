from __future__ import annotations

import importlib
import os
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import]
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from dotfig import core
from dotfig.config import Config
from dotfig.gitstore import PullResult, _failure_message, pull_if_clean

GIT = shutil.which("git") or "git"
GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_TERMINAL_PROMPT": "0",
}


def run_git(directory: Path, *args: str) -> str:
    completed = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
        [GIT, "-C", str(directory), *args],
        env=GIT_ENV,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout


def make_git_store(tmp_path: Path) -> tuple[Path, Path]:
    """Create a cloned store and a separate checkout for pushing updates.

    Returns:
        The store root and the checkout that pushes to its remote.

    """
    remote = tmp_path / "remote.git"
    run_git(tmp_path, "init", "--bare", "--initial-branch=main", str(remote))
    seed = tmp_path / "seed"
    run_git(tmp_path, "clone", str(remote), str(seed))
    run_git(seed, "config", "user.name", "Test")
    run_git(seed, "config", "user.email", "test@example.com")
    platform_file = seed / core.platform_name() / "base.txt"
    platform_file.parent.mkdir()
    platform_file.write_text("base\n")
    run_git(seed, "add", str(platform_file.relative_to(seed)))
    run_git(seed, "commit", "-m", "initial")
    run_git(seed, "push", "-u", "origin", "main")

    root = tmp_path / "root"
    run_git(tmp_path, "clone", str(remote), str(root))
    run_git(root, "config", "user.name", "Test")
    run_git(root, "config", "user.email", "test@example.com")
    return root, seed


def push_update(seed: Path, name: str = "from-remote.txt") -> None:
    path = seed / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{path.name}\n")
    run_git(seed, "add", name)
    run_git(seed, "commit", "-m", f"add {name}")
    run_git(seed, "push")


def cli_run(args: list[str]) -> Result:
    module = importlib.import_module("dotfig.cli")
    return CliRunner().invoke(
        module.cli, args, prog_name="dotfig", catch_exceptions=False
    )


@pytest.fixture
def git_store(tmp_path: Path) -> tuple[Path, Path]:
    return make_git_store(tmp_path)


@pytest.fixture
def configured_store(
    home: Path, git_store: tuple[Path, Path]
) -> tuple[Path, Path]:
    root, seed = git_store
    Config(root=root).save()
    return root, seed


def test_pull_fast_forwards_clean_store(
    git_store: tuple[Path, Path],
) -> None:
    root, seed = git_store
    push_update(seed)

    result = pull_if_clean(root)

    assert result.status == "updated"
    assert (root / "from-remote.txt").is_file()


def test_pull_is_unchanged_when_up_to_date(
    git_store: tuple[Path, Path],
) -> None:
    root, _seed = git_store

    assert pull_if_clean(root) == PullResult("unchanged")


@pytest.mark.parametrize("dirty", ["modified", "staged", "untracked"])
def test_dirty_store_skips_pull(
    git_store: tuple[Path, Path], dirty: str
) -> None:
    root, seed = git_store
    push_update(seed)
    base = root / core.platform_name() / "base.txt"
    if dirty == "modified":
        base.write_text("changed\n")
    elif dirty == "staged":
        base.write_text("changed\n")
        run_git(root, "add", str(base.relative_to(root)))
    else:
        (root / "local.txt").write_text("untracked\n")

    result = pull_if_clean(root)

    assert result.status == "skipped"
    assert not (root / "from-remote.txt").exists()


@pytest.mark.parametrize(
    ("marker", "is_directory"),
    [
        ("MERGE_HEAD", False),
        ("CHERRY_PICK_HEAD", False),
        ("REVERT_HEAD", False),
        ("REBASE_HEAD", False),
        ("BISECT_LOG", False),
        ("rebase-merge", True),
        ("rebase-apply", True),
        ("sequencer", True),
    ],
)
def test_in_progress_operation_skips_pull(
    git_store: tuple[Path, Path],
    marker: str,
    *,
    is_directory: bool,
) -> None:
    root, seed = git_store
    push_update(seed)
    path = root / ".git" / marker
    if is_directory:
        path.mkdir()
    else:
        path.touch()

    result = pull_if_clean(root)

    assert result.status == "skipped"
    assert not (root / "from-remote.txt").exists()


def test_non_repository_skips_pull(tmp_path: Path) -> None:
    assert pull_if_clean(tmp_path).status == "skipped"


def test_nested_repository_skips_pull(
    git_store: tuple[Path, Path],
) -> None:
    root, seed = git_store
    push_update(seed)
    nested = root / "nested"
    nested.mkdir()

    result = pull_if_clean(nested)

    assert result.status == "skipped"
    assert not (root / "from-remote.txt").exists()


def test_repository_without_upstream_skips_pull(tmp_path: Path) -> None:
    root = tmp_path / "solo"
    root.mkdir()
    run_git(root, "init", "--initial-branch=main")
    run_git(root, "config", "user.name", "Test")
    run_git(root, "config", "user.email", "test@example.com")
    (root / "file.txt").write_text("content\n")
    run_git(root, "add", "file.txt")
    run_git(root, "commit", "-m", "initial")

    assert pull_if_clean(root).status == "skipped"


def test_missing_git_skips_pull(
    git_store: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    root, _seed = git_store
    module = importlib.import_module("dotfig.gitstore")
    monkeypatch.setattr(module.shutil, "which", lambda _name: None)

    assert pull_if_clean(root).status == "skipped"


def test_pull_failure_returns_message(
    git_store: tuple[Path, Path], tmp_path: Path
) -> None:
    root, _seed = git_store
    run_git(root, "remote", "set-url", "origin", str(tmp_path / "missing"))

    result = pull_if_clean(root)

    assert result.status == "failed"
    assert result.message.startswith("fatal:")


def test_failure_message_without_output() -> None:
    completed = subprocess.CompletedProcess([], 7, "", "")

    assert _failure_message(completed) == "git pull exited with status 7"


def test_normal_pull_merges_diverged_store(
    git_store: tuple[Path, Path],
) -> None:
    root, seed = git_store
    run_git(root, "config", "pull.rebase", "false")
    (root / "local.txt").write_text("local\n")
    run_git(root, "add", "local.txt")
    run_git(root, "commit", "-m", "local")
    push_update(seed)

    result = pull_if_clean(root)

    assert result.status == "updated"
    assert (root / "local.txt").is_file()
    assert (root / "from-remote.txt").is_file()
    assert " " in run_git(root, "show", "-s", "--format=%P", "HEAD").strip()


def test_pull_respects_rebase_configuration(
    git_store: tuple[Path, Path],
) -> None:
    root, seed = git_store
    run_git(root, "config", "pull.rebase", "true")
    (root / "local.txt").write_text("local\n")
    run_git(root, "add", "local.txt")
    run_git(root, "commit", "-m", "local")
    push_update(seed)

    result = pull_if_clean(root)

    assert result.status == "updated"
    assert (root / "local.txt").is_file()
    assert (root / "from-remote.txt").is_file()
    assert " " not in run_git(root, "show", "-s", "--format=%P", "HEAD").strip()


def test_cli_pulls_before_resolving_ids(
    configured_store: tuple[Path, Path],
) -> None:
    root, seed = configured_store
    push_update(seed, f"{core.platform_name()}/.bashrc")

    result = cli_run(["restore", "a"])

    assert result.exit_code == 0, result.stderr
    assert (root / core.platform_name() / ".bashrc").is_file()
    assert (
        Path(os.environ["HOME"], ".bashrc").read_text(encoding="utf-8")
        == ".bashrc\n"
    )
    assert "pulled" in result.stderr
    assert "pulled" not in result.stdout


def test_cli_pull_failure_warns_and_continues(
    configured_store: tuple[Path, Path], tmp_path: Path
) -> None:
    root, _seed = configured_store
    run_git(root, "remote", "set-url", "origin", str(tmp_path / "missing"))

    result = cli_run(["list"])

    assert result.exit_code == 0, result.stderr
    assert "warning:" in result.stderr
    assert "could not pull updates" in result.stderr
    assert "base.txt" in result.stdout


def test_cli_skips_pull_for_metadata_and_init(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = importlib.import_module("dotfig.cli")
    calls: list[Path] = []

    def fake_pull(root: Path) -> PullResult:
        calls.append(root)
        return PullResult("skipped")

    monkeypatch.setattr(module, "pull_if_clean", fake_pull)
    assert cli_run(["init", str(home / "tree")]).exit_code == 0
    for args in (["--config"], ["--version"], ["--help"]):
        result = cli_run(args)
        assert result.exit_code == 0, result.stderr

    assert calls == []


def test_cli_pulls_once_for_bare_and_list_invocations(
    configured_store: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, _seed = configured_store
    module = importlib.import_module("dotfig.cli")
    calls: list[Path] = []

    def fake_pull(store_root: Path) -> PullResult:
        calls.append(store_root)
        return PullResult("skipped")

    monkeypatch.setattr(module, "pull_if_clean", fake_pull)
    assert cli_run([]).exit_code == 0
    assert cli_run(["list"]).exit_code == 0

    assert calls == [root, root]
