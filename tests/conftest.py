"""Fixtures."""

import shutil
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import git
import pytest
from _pytest.fixtures import FixtureRequest

from gitconductor import gitlab
from gitconductor.gitlab import GitlabGroup

NAME = "ejb90-group"
REMOTE = f"https://gitlab.com/{NAME}"
PROJECTS = (
    "ejb90-project",
    "models/model-a",
    "models/model-b",
    "models/model-c",
    "models/subgroup-1/model-d",
    "models/subgroup-1/model-e",
)


class FakeManager:
    """Provide the GitLab manager calls used by hierarchy traversal."""

    def __init__(self, objects: list[SimpleNamespace]) -> None:
        """Index objects by both GitLab ID and full path.

        Args:
            objects (list[SimpleNamespace]): API objects to return.
        """
        self.objects = objects

    def list(self, all: bool = False) -> list[SimpleNamespace]:
        """Return the local API objects.

        Args:
            all (bool): GitLab pagination flag.

        Returns:
            list[SimpleNamespace]: Local API objects.
        """
        return self.objects[:] if all else self.objects[:20]

    def get(self, identifier: int | str) -> SimpleNamespace:
        """Look up an object by ID or full path.

        Args:
            identifier (int | str): GitLab ID or full path.

        Returns:
            SimpleNamespace: Matching API object.
        """
        return next(
            obj for obj in self.objects if obj.id == identifier or getattr(obj, "full_path", None) == identifier
        )


@pytest.fixture(scope="session", autouse=True)
def local_gitlab(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Serve GitLab hierarchy data and Git remotes entirely from local fixtures."""
    source_root = tmp_path_factory.mktemp("gitlab-remotes")
    members = [
        SimpleNamespace(id=1, username="ellis", name="Ellis", access_level=50, public_email="", expires_at=None),
        SimpleNamespace(id=2, username="mobot", name="mobot", access_level=30, public_email="", expires_at=None),
    ]
    projects = []
    for identifier, full_path in enumerate((*PROJECTS, "access"), start=1):
        name = Path(full_path).name
        source = source_root / full_path
        source.mkdir(parents=True)
        repo = git.Repo.init(source, initial_branch="main")
        repo.git.config("user.name", "Fixture")
        repo.git.config("user.email", "fixture@example.invalid")
        (source / "README.md").write_text(f"# {name}\n")
        (source / "pyproject.toml").write_text(
            '[build-system]\nrequires = ["setuptools>=64", "wheel"]\n'
            'build-backend = "setuptools.build_meta"\n\n'
            f'[project]\nname = "{name}"\nversion = "0.1.0"\n'
        )
        repo.index.add(["README.md", "pyproject.toml"])
        repo.index.commit("Initial fixture")
        projects.append(
            SimpleNamespace(
                id=identifier,
                path=name,
                full_path=full_path,
                attributes={"visibility": "private"},
                ssh_url_to_repo=str(source),
                http_url_to_repo=str(source),
                members_all=FakeManager(members),
            )
        )

    project_by_path = {project.full_path: project for project in projects}
    group_paths = ("ejb90-group", "ejb90-group/models", "ejb90-group/models/subgroup-1", "mobot-group")
    groups = []
    for identifier, full_path in enumerate(group_paths, start=100):
        if full_path == "ejb90-group":
            children = [project_by_path["ejb90-project"]]
            subgroups = [SimpleNamespace(full_path="ejb90-group/models")]
        elif full_path == "ejb90-group/models":
            children = [project_by_path[f"models/model-{letter}"] for letter in "abc"]
            subgroups = [SimpleNamespace(full_path="ejb90-group/models/subgroup-1")]
        elif full_path == "ejb90-group/models/subgroup-1":
            children = [project_by_path[f"models/subgroup-1/model-{letter}"] for letter in "de"]
            subgroups = []
        else:
            children = [project_by_path["access"]]
            subgroups = []
        groups.append(
            SimpleNamespace(
                id=identifier,
                full_path=full_path,
                attributes={"visibility": "private"},
                projects=FakeManager(children),
                subgroups=FakeManager(subgroups),
                members_all=FakeManager(members),
            )
        )

    class LocalGitlab:
        """Minimal GitLab client backed by local objects and Git repositories."""

        def __init__(self, url: str, private_token: str | None = None, **kwargs: object) -> None:
            """Attach local managers to a GitLab API URL.

            Args:
                url (str): GitLab API URL.
                private_token (str | None): Unused API token.
                **kwargs (object): Unused client options.
            """
            self.url = url
            self.private_token = private_token
            self.options = kwargs
            self.groups = FakeManager(groups)
            self.projects = FakeManager(projects)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(gitlab.gitlab, "Gitlab", LocalGitlab)
        yield


@pytest.fixture(scope="session")
def group(tmp_path_factory: pytest.TempPathFactory) -> GitlabGroup:
    """GitlabGroup object."""
    tmp = tmp_path_factory.mktemp("repo")
    return GitlabGroup(gitlab_key="", name="", source=REMOTE, root=tmp)


@pytest.fixture(scope="session")
def testdir() -> Path:
    """Clone repo for testing."""
    return Path(__file__).parent.resolve()


@pytest.fixture(scope="session")
def repo(group: GitlabGroup) -> Path:
    """Clone repo for testing."""
    group.recursive_command("clone")
    return group.path


@pytest.fixture(autouse=True)
def chdir_tmp_when_marked(request: FixtureRequest, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Change to a temporary directory for tests marked with ``tmp_path``.

    Args:
        request (FixtureRequest): Active pytest fixture request.
        monkeypatch (pytest.MonkeyPatch): Pytest monkeypatch fixture.
        tmp_path (Path): Temporary directory for the current test.
    """
    if request.node.get_closest_marker("tmp_path") is not None:
        monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def chdir_repo_when_marked(request: FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Change to the cloned repository for tests marked with ``repo_path``.

    Args:
        request (FixtureRequest): Active pytest fixture request.
        monkeypatch (pytest.MonkeyPatch): Pytest monkeypatch fixture.
    """
    if request.node.get_closest_marker("repo_path") is not None:
        repo: Path = request.getfixturevalue("repo")
        monkeypatch.chdir(repo)


@pytest.fixture(autouse=True)
def chdir_repo_copy_when_marked(
    request: FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Change to a fresh repository copy for tests marked with ``fresh_repo_path``.

    Args:
        request (FixtureRequest): Active pytest fixture request.
        monkeypatch (pytest.MonkeyPatch): Pytest monkeypatch fixture.
        tmp_path (Path): Temporary directory for the current test.
    """
    if request.node.get_closest_marker("fresh_repo_path") is not None:
        repo: Path = request.getfixturevalue("repo")
        shutil.copytree(repo, tmp_path / repo.name)
        monkeypatch.chdir(tmp_path / repo.name)
