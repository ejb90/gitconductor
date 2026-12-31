"""Offline tests for optional Git submodule checkout."""

import subprocess
from pathlib import Path
from types import SimpleNamespace

import git
import pytest

from gitconductor.gitlab import GitlabProject


@pytest.fixture
def project_with_submodule(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GitlabProject:
    """Build a local project whose Git history contains a submodule."""
    submodule_source = tmp_path / "submodule-source"
    child = git.Repo.init(submodule_source, initial_branch="main")
    child.git.config("user.name", "Fixture")
    child.git.config("user.email", "fixture@example.invalid")
    (submodule_source / "child.txt").write_text("nested content\n")
    child.index.add(["child.txt"])
    child.index.commit("Add child content")

    project_source = tmp_path / "project-source"
    parent = git.Repo.init(project_source, initial_branch="main")
    parent.git.config("user.name", "Fixture")
    parent.git.config("user.email", "fixture@example.invalid")
    (project_source / "README.md").write_text("Parent project\n")
    parent.index.add(["README.md"])
    parent.index.commit("Initial parent")
    subprocess.run(
        ["git", "-c", "protocol.file.allow=always", "submodule", "add", str(submodule_source), "deps/child"],
        cwd=project_source,
        capture_output=True,
        text=True,
        check=True,
    )
    parent.index.commit("Add child submodule")

    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    root = tmp_path / "clones"
    root.mkdir()
    return GitlabProject.model_construct(
        gitlab_key="",
        server=SimpleNamespace(url="https://gitlab.example.com"),
        root=root,
        fullname="project",
        project=SimpleNamespace(ssh_url_to_repo=str(project_source), http_url_to_repo=None),
    )


def test_clone_recurse_submodules(project_with_submodule: GitlabProject) -> None:
    """Populate a submodule when recursive checkout is requested."""
    project_with_submodule.clone(recurse_submodules=True)

    assert (project_with_submodule.path / "deps/child/child.txt").read_text() == "nested content\n"


def test_clone_resume_initializes_submodules(project_with_submodule: GitlabProject) -> None:
    """A resumed clone can initialize previously skipped submodules."""
    project_with_submodule.clone()
    assert not (project_with_submodule.path / "deps/child/child.txt").exists()

    project_with_submodule.clone(resume=True, recurse_submodules=True)

    assert (project_with_submodule.path / "deps/child/child.txt").read_text() == "nested content\n"


def test_clone_resume_leaves_submodules_untouched_by_default(project_with_submodule: GitlabProject) -> None:
    """Leave submodule checkout optional for existing clones."""
    project_with_submodule.clone()
    project_with_submodule.clone(resume=True)

    assert not (project_with_submodule.path / "deps/child/child.txt").exists()
