"""Tests for recursive fetch, pull, diff, and log commands."""

import io
from pathlib import Path

import git
import pytest
import rich.console
import rich.table
from click.testing import CliRunner

from gitconductor import cli, output


def _table_text() -> str:
    """Render the output table for assertions.

    Returns:
        str: Plain text table content.
    """
    stream = io.StringIO()
    rich.console.Console(file=stream, width=200).print(output.TABLE)
    return stream.getvalue()


def _remote_commit(repo: git.Repo, tmp_path: Path) -> str:
    """Create an upstream commit in an isolated local remote.

    Args:
        repo (git.Repo): Project clone under test.
        tmp_path (Path): Temporary directory for the remote and updater clone.

    Returns:
        str: New upstream commit hash.
    """
    tmp_path.mkdir(parents=True, exist_ok=True)
    bare_path = tmp_path / "origin.git"
    git.Repo.clone_from(repo.remotes.origin.url, bare_path, bare=True)
    repo.remotes.origin.set_url(str(bare_path))

    updater = git.Repo.clone_from(bare_path, tmp_path / "updater")
    updater.git.config("user.name", "Fixture")
    updater.git.config("user.email", "fixture@example.invalid")
    readme = Path(updater.working_tree_dir) / "README.md"
    readme.write_text("Updated upstream\n")
    updater.index.add(["README.md"])
    commit = updater.index.commit("Remote update")
    updater.remotes.origin.push("main")
    return commit.hexsha


@pytest.mark.fresh_repo_path
def test_fetch_updates_remote_refs_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Fetch should update tracking refs without touching the local branch or files."""
    monkeypatch.chdir("ejb90-project")
    repo = git.Repo(Path.cwd())
    old_head = repo.head.commit.hexsha
    new_head = _remote_commit(repo, tmp_path)
    monkeypatch.setattr(output, "TABLE", rich.table.Table())

    result = CliRunner().invoke(cli.cli, ["fetch"])

    assert result.exit_code == 0, result.exception
    assert repo.head.commit.hexsha == old_head
    assert repo.commit("origin/main").hexsha == new_head
    assert (Path.cwd() / "README.md").read_text() != "Updated upstream\n"
    assert "ejb90-project" in _table_text()


@pytest.mark.fresh_repo_path
def test_pull_fast_forwards_tracking_branch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Pull should update the current branch from its configured upstream."""
    monkeypatch.chdir("ejb90-project")
    repo = git.Repo(Path.cwd())
    repo.git.checkout("main")
    new_head = _remote_commit(repo, tmp_path)
    monkeypatch.setattr(output, "TABLE", rich.table.Table())

    result = CliRunner().invoke(cli.cli, ["pull"])

    assert result.exit_code == 0, result.exception
    assert repo.head.commit.hexsha == new_head
    assert (Path.cwd() / "README.md").read_text() == "Updated upstream\n"
    assert "ejb90-project" in _table_text()


@pytest.mark.fresh_repo_path
def test_pull_rejects_diverged_branch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Pull should preserve local commits when the remote has diverged."""
    monkeypatch.chdir("ejb90-project")
    repo = git.Repo(Path.cwd())
    repo.git.checkout("main")
    remote_head = _remote_commit(repo, tmp_path)
    repo.git.config("user.name", "Fixture")
    repo.git.config("user.email", "fixture@example.invalid")
    (Path.cwd() / "local.txt").write_text("Local work\n")
    repo.index.add(["local.txt"])
    local_head = repo.index.commit("Local update").hexsha
    monkeypatch.setattr(output, "TABLE", rich.table.Table())

    result = CliRunner().invoke(cli.cli, ["pull"])

    assert result.exit_code != 0
    assert repo.head.commit.hexsha == local_head
    assert repo.commit("origin/main").hexsha == remote_head
    assert (Path.cwd() / "local.txt").read_text() == "Local work\n"
    assert "Failed:" in _table_text()


@pytest.mark.fresh_repo_path
def test_pull_continues_after_one_project_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A failed pull should be reported while other projects still update."""
    root = Path.cwd()
    first = git.Repo(root / "ejb90-project")
    second = git.Repo(root / "models/model-a")
    first.git.checkout("main")
    second.git.checkout("main")
    _remote_commit(first, tmp_path / "first")
    expected_second = _remote_commit(second, tmp_path / "second")
    first.git.config("user.name", "Fixture")
    first.git.config("user.email", "fixture@example.invalid")
    (root / "ejb90-project/local.txt").write_text("Local work\n")
    first.index.add(["local.txt"])
    first.index.commit("Local update")
    monkeypatch.setattr(output, "TABLE", rich.table.Table())

    result = CliRunner().invoke(cli.cli, ["pull"])

    assert result.exit_code == 1
    assert "ejb90-project" in result.output
    assert second.head.commit.hexsha == expected_second
    assert "model-a" in _table_text()


@pytest.mark.fresh_repo_path
@pytest.mark.parametrize("cached", [False, True])
def test_diff_selects_staged_or_unstaged_changes(monkeypatch: pytest.MonkeyPatch, cached: bool) -> None:
    """Diff should show only the requested index or working-tree changes."""
    monkeypatch.chdir("ejb90-project")
    repo = git.Repo(Path.cwd())
    readme = Path.cwd() / "README.md"
    readme.write_text("Staged marker\n")
    repo.index.add(["README.md"])
    readme.write_text("Unstaged marker\n")
    monkeypatch.setattr(output, "TABLE", rich.table.Table())

    args = ["diff", "--cached"] if cached else ["diff"]
    result = CliRunner().invoke(cli.cli, args)

    assert result.exit_code == 0, result.exception
    table = _table_text()
    assert "ejb90-project" in table
    assert ("+Staged marker" if cached else "+Unstaged marker") in table
    assert ("+Unstaged marker" if cached else "+Staged marker") not in table


@pytest.mark.fresh_repo_path
def test_log_limits_commits_in_selected_project(monkeypatch: pytest.MonkeyPatch) -> None:
    """Log should respect the per-project commit limit."""
    monkeypatch.chdir("ejb90-project")
    repo = git.Repo(Path.cwd())
    repo.git.config("user.name", "Fixture")
    repo.git.config("user.email", "fixture@example.invalid")
    (Path.cwd() / "new.txt").write_text("A new file\n")
    repo.index.add(["new.txt"])
    repo.index.commit("Second commit")
    monkeypatch.setattr(output, "TABLE", rich.table.Table())

    result = CliRunner().invoke(cli.cli, ["log", "-n", "1"])

    assert result.exit_code == 0, result.exception
    table = _table_text()
    assert "ejb90-project" in table
    assert "Second commit" in table
    assert "Initial fixture" not in table


@pytest.mark.fresh_repo_path
def test_log_from_group_lists_multiple_projects(monkeypatch: pytest.MonkeyPatch) -> None:
    """Log should recurse across projects in the selected hierarchy."""
    monkeypatch.setattr(output, "TABLE", rich.table.Table())

    result = CliRunner().invoke(cli.cli, ["log", "-n", "1"])

    assert result.exit_code == 0, result.exception
    table = _table_text()
    assert "ejb90-project" in table
    assert "model-a" in table
    assert "model-e" in table
