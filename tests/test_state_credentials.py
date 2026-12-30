"""Regression tests for credential-free saved hierarchy state."""

import pickle
from pathlib import Path
from types import SimpleNamespace

import git
import pytest
from click.testing import CliRunner

from gitconductor import cli, gitlab, misc, visualise


@pytest.fixture
def local_group(tmp_path: Path) -> gitlab.GitlabGroup:
    """Create a hierarchy with a local project and a fake credential-bearing client."""
    root = tmp_path / "clones"
    project_path = root / "team" / "demo"
    project_path.mkdir(parents=True)
    git.Repo.init(project_path)
    server = SimpleNamespace(url="https://gitlab.example.com", private_token="old-secret")
    project = gitlab.GitlabProject.model_construct(
        gitlab_key="old-secret",
        server=server,
        root=root,
        name="demo",
        fullname="team/demo",
        project=SimpleNamespace(
            id=42,
            attributes={"visibility": "private"},
            ssh_url_to_repo="git@gitlab.example.com:team/demo.git",
            http_url_to_repo="https://gitlab.example.com/team/demo.git",
        ),
        rows=[["demo", "team/demo", "main", "team/demo", "git@gitlab.example.com:team/demo.git"]],
    )
    group = gitlab.GitlabGroup.model_construct(
        gitlab_key="old-secret",
        server=server,
        root=root,
        name="team",
        fullname="team",
        source="https://gitlab.example.com/team",
        restored=True,
        group=SimpleNamespace(id=7, attributes={"visibility": "private"}),
        projects=[project],
        subgroups=[],
    )
    object.__setattr__(group, "__pydantic_private__", None)
    return group


def test_saved_state_omits_credentials_and_uses_current_key(
    local_group: gitlab.GitlabGroup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Save only metadata and load it using the current credential."""
    local_group.dump()
    path = local_group.toplevel_dir / gitlab.GROUP_FNAME
    content = path.read_bytes()
    assert b"old-secret" not in content
    assert isinstance(pickle.loads(content), dict)
    monkeypatch.chdir(local_group.path)

    restored = misc.load_cfg(path, gitlab_key="new-secret")

    assert restored.gitlab_key == "new-secret"
    assert restored.server.private_token == "new-secret"
    assert restored.projects[0].server is restored.server
    assert restored.projects[0].gitlab_key == "new-secret"
    assert restored.projects[0].git.working_tree_dir == str(local_group.projects[0].path)
    assert b"new-secret" not in path.read_bytes()


def test_legacy_state_is_migrated_without_reusing_embedded_key(
    local_group: gitlab.GitlabGroup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Opening an old object pickle removes its credential from disk."""
    path = local_group.toplevel_dir / gitlab.GROUP_FNAME
    path.write_bytes(pickle.dumps(local_group))
    assert b"old-secret" in path.read_bytes()
    monkeypatch.chdir(local_group.path)

    restored = misc.load_cfg(path, gitlab_key="new-secret")

    assert restored.server.private_token == "new-secret"
    assert restored.projects[0].project.id == 42
    assert b"old-secret" not in path.read_bytes()
    assert b"new-secret" not in path.read_bytes()
    assert isinstance(pickle.loads(path.read_bytes()), dict)


def test_cli_uses_supplied_key_for_saved_state(
    local_group: gitlab.GitlabGroup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pass the CLI credential to the restored GitLab client."""
    local_group.dump()
    path = local_group.toplevel_dir / gitlab.GROUP_FNAME
    monkeypatch.chdir(local_group.path)
    seen: list[str] = []

    def capture_tree(group: gitlab.GitlabGroup) -> None:
        """Record the token available to a command after loading state."""
        seen.append(group.server.private_token)

    monkeypatch.setattr(visualise, "tree", capture_tree)
    result = CliRunner().invoke(cli.cli, ["--gitlab-key", "cli-secret", "--state", str(path), "viz", "tree"])

    assert result.exit_code == 0
    assert seen == ["cli-secret"]
    assert b"cli-secret" not in path.read_bytes()


def test_state_file_is_ignored() -> None:
    """Git ignores saved state in nested clone directories."""
    repository = Path(__file__).resolve().parents[1]
    ignored = git.Repo(repository).git.check_ignore(str(repository / "nested" / gitlab.GROUP_FNAME))
    assert ignored.endswith(".gitconductor.pkl")
