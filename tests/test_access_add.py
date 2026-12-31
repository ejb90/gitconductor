"""Tests for recursive GitLab access grants."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import gitlab as python_gitlab
import pytest
from click.testing import CliRunner

from gitconductor import gitlab
from gitconductor.cli import cli


class FakeMembers:
    """Track direct user memberships on one GitLab resource."""

    def __init__(self) -> None:
        """Start with no direct members."""
        self.direct: set[int] = set()
        self.created: list[dict] = []

    def get(self, user_id: int) -> SimpleNamespace:
        """Return a direct member or a GitLab 404.

        Args:
            user_id (int): GitLab user ID.

        Returns:
            SimpleNamespace: Existing member.
        """
        if user_id not in self.direct:
            raise python_gitlab.exceptions.GitlabGetError("Not found", response_code=404)
        return SimpleNamespace(id=user_id)

    def create(self, data: dict) -> None:
        """Record a direct membership grant.

        Args:
            data (dict): GitLab membership payload.
        """
        self.direct.add(data["user_id"])
        self.created.append(data)


class FakeResource:
    """Track one GitLab group or project access target."""

    def __init__(self, identifier: int) -> None:
        """Create an empty GitLab resource.

        Args:
            identifier (int): GitLab resource ID.
        """
        self.id = identifier
        self.members = FakeMembers()
        self.shared_with_groups: list[dict] = []
        self.shares: list[tuple[int, int, str | None]] = []
        self.ldap_group_links = FakeLdapLinks()

    def share(self, group_id: int, group_access: int, expires_at: str | None = None) -> None:
        """Record a GitLab group invitation.

        Args:
            group_id (int): Invited GitLab group ID.
            group_access (int): Maximum role granted.
            expires_at (str | None): Expiry date.
        """
        self.shares.append((group_id, group_access, expires_at))
        self.shared_with_groups.append({"group_id": group_id})


class FakeLdapLinks:
    """Track LDAP group links on a GitLab group."""

    def __init__(self) -> None:
        """Start with no LDAP links."""
        self.links: list[SimpleNamespace] = []
        self.created: list[dict] = []

    def list(self, get_all: bool = False) -> list[SimpleNamespace]:
        """Return existing LDAP links.

        Args:
            get_all (bool): Pagination flag.

        Returns:
            list[SimpleNamespace]: Existing links.
        """
        return self.links[:] if get_all else self.links[:20]

    def create(self, data: dict) -> None:
        """Record an LDAP link creation.

        Args:
            data (dict): LDAP group link payload.
        """
        self.created.append(data)
        self.links.append(SimpleNamespace(cn=data["cn"], provider=data["provider"]))


class FakeResources:
    """Resolve group and project resources by ID or path."""

    def __init__(self, resources: dict[int, FakeResource]) -> None:
        """Store resources indexed by ID.

        Args:
            resources (dict[int, FakeResource]): GitLab API resources.
        """
        self.resources = resources

    def get(self, identifier: int | str) -> FakeResource:
        """Return a resource by ID or the external group path.

        Args:
            identifier (int | str): GitLab ID or path.

        Returns:
            FakeResource: Requested resource.
        """
        if identifier == "external":
            identifier = 99
        return self.resources[identifier]


class FakeUsers:
    """Resolve one user by username or ID."""

    def get(self, identifier: int) -> SimpleNamespace:
        """Return the fixture user by ID.

        Args:
            identifier (int): GitLab user ID.

        Returns:
            SimpleNamespace: GitLab user.
        """
        if identifier != 42:
            raise python_gitlab.exceptions.GitlabGetError("Not found", response_code=404)
        return SimpleNamespace(id=42, username="person")

    def list(self, username: str, get_all: bool = False) -> list[SimpleNamespace]:
        """Return the fixture user on exact username match.

        Args:
            username (str): GitLab username to find.
            get_all (bool): Pagination flag.

        Returns:
            list[SimpleNamespace]: Matching users.
        """
        if get_all and username == "person":
            return [SimpleNamespace(id=42, username="person")]
        return []


@pytest.fixture
def access_hierarchy(tmp_path: Path) -> tuple[gitlab.GitlabGroup, dict[int, FakeResource]]:
    """Build a saved hierarchy backed by fake GitLab access endpoints."""
    resources = {identifier: FakeResource(identifier) for identifier in (1, 2, 3, 4, 99)}
    server = SimpleNamespace(
        users=FakeUsers(),
        groups=FakeResources({identifier: resources[identifier] for identifier in (1, 3, 99)}),
        projects=FakeResources({identifier: resources[identifier] for identifier in (2, 4)}),
    )
    project = gitlab.GitlabProject.model_construct(
        gitlab_key="", server=server, root=tmp_path, project=SimpleNamespace(id=2), fullname="root/project"
    )
    nested_project = gitlab.GitlabProject.model_construct(
        gitlab_key="", server=server, root=tmp_path, project=SimpleNamespace(id=4), fullname="root/nested/project"
    )
    nested_group = gitlab.GitlabGroup.model_construct(
        gitlab_key="",
        server=server,
        root=tmp_path,
        name="nested",
        fullname="root/nested",
        group=SimpleNamespace(id=3),
        projects=[nested_project],
        subgroups=[],
        restored=True,
    )
    root = gitlab.GitlabGroup.model_construct(
        gitlab_key="",
        server=server,
        root=tmp_path,
        name="root",
        fullname="root",
        group=SimpleNamespace(id=1),
        projects=[project],
        subgroups=[nested_group],
        restored=True,
    )
    return root, resources


def test_grant_user_recursively(access_hierarchy: tuple[gitlab.GitlabGroup, dict[int, FakeResource]]) -> None:
    """Grant direct membership to every group and project once."""
    root, resources = access_hierarchy
    rows = root.grant_access("user", "person", 30, expires_at="2027-12-31")

    assert [row[0] for row in rows] == ["root", "root/project", "root/nested", "root/nested/project"]
    assert all(row[2] == "Added" for row in rows)
    assert all(
        resource.members.created == [{"user_id": 42, "access_level": 30, "expires_at": "2027-12-31"}]
        for identifier, resource in resources.items()
        if identifier != 99
    )
    assert all(row[2] == "Already direct member" for row in root.grant_access("user", "42", 30))


def test_grant_group_recursively(access_hierarchy: tuple[gitlab.GitlabGroup, dict[int, FakeResource]]) -> None:
    """Invite a GitLab group to every group and project once."""
    root, resources = access_hierarchy
    rows = root.grant_access("group", "external", 20)

    assert all(row[2] == "Added" for row in rows)
    assert all(resource.shares == [(99, 20, None)] for identifier, resource in resources.items() if identifier != 99)
    assert all(row[2] == "Already shared" for row in root.grant_access("group", "99", 20))


def test_grant_group_rejects_self_invitation(
    access_hierarchy: tuple[gitlab.GitlabGroup, dict[int, FakeResource]],
) -> None:
    """Reject a self invitation before any access changes are written."""
    root, resources = access_hierarchy

    with pytest.raises(ValueError, match="own hierarchy"):
        root.grant_access("group", "3", 20)

    assert all(not resource.shares for resource in resources.values())


def test_grant_access_dry_run(access_hierarchy: tuple[gitlab.GitlabGroup, dict[int, FakeResource]]) -> None:
    """Preview every grant without writing any access changes."""
    root, resources = access_hierarchy
    rows = root.grant_access("user", "person", 40, dry_run=True)

    assert all(row[2] == "Would add" for row in rows)
    assert all(not resource.members.created for resource in resources.values())


def test_grant_ldap_group_recursively(access_hierarchy: tuple[gitlab.GitlabGroup, dict[int, FakeResource]]) -> None:
    """Link LDAP groups at each GitLab group and inherit access into projects."""
    root, resources = access_hierarchy
    rows = root.grant_ldap_group("unix-team", "ldapmain", 30)

    assert [row[2] for row in rows] == ["Linked", "Inherited from group", "Linked", "Inherited from group"]
    assert resources[1].ldap_group_links.created == [{"cn": "unix-team", "provider": "ldapmain", "group_access": 30}]
    assert resources[3].ldap_group_links.created == [{"cn": "unix-team", "provider": "ldapmain", "group_access": 30}]
    assert not resources[2].ldap_group_links.created
    assert all(
        row[2] in {"Already linked", "Inherited from group"}
        for row in root.grant_ldap_group("unix-team", "ldapmain", 30)
    )


def test_grant_ldap_group_dry_run(access_hierarchy: tuple[gitlab.GitlabGroup, dict[int, FakeResource]]) -> None:
    """Preview LDAP links without creating them."""
    root, resources = access_hierarchy
    rows = root.grant_ldap_group("unix-team", "ldapmain", 30, dry_run=True)

    assert [row[2] for row in rows] == ["Would link", "Inherited from group", "Would link", "Inherited from group"]
    assert all(not resource.ldap_group_links.created for resource in resources.values())


def test_grant_access_from_project(access_hierarchy: tuple[gitlab.GitlabGroup, dict[int, FakeResource]]) -> None:
    """A project scope only changes that project."""
    root, resources = access_hierarchy
    rows = root.projects[0].grant_access("user", "person", 10)

    assert rows == [("root/project", "Project", "Added")]
    assert resources[2].members.created
    assert not resources[1].members.created


@pytest.mark.parametrize(
    "args",
    [
        ["access-add", "--role", "developer"],
        ["access-add", "--user", "person", "--group", "external", "--role", "developer"],
        ["access-add", "--ldap-group", "unix-team", "--role", "developer"],
        ["access-add", "--ldap-provider", "ldapmain", "--user", "person", "--role", "developer"],
        [
            "access-add",
            "--ldap-group",
            "unix-team",
            "--ldap-provider",
            "ldapmain",
            "--role",
            "developer",
            "--expires-at",
            "2027-12-31",
        ],
        ["access-add", "--user", "person", "--role", "developer", "--expires-at", "tomorrow"],
    ],
)
def test_access_add_rejects_invalid_options(args: list[str]) -> None:
    """Reject ambiguous subjects and invalid expiry dates before API writes."""
    result = CliRunner().invoke(cli, args)
    assert result.exit_code != 0


def test_access_add_cli_dry_run(
    monkeypatch: pytest.MonkeyPatch, access_hierarchy: tuple[gitlab.GitlabGroup, dict[int, FakeResource]]
) -> None:
    """Print the recursive plan for a CLI dry run."""
    root, resources = access_hierarchy
    monkeypatch.setattr("gitconductor.cli.misc.load_cfg", Mock(return_value=root))
    result = CliRunner().invoke(cli, ["access-add", "--user", "person", "--role", "developer", "--dry-run"])

    assert result.exit_code == 0
    assert "root/nested/project" in result.output
    assert "Would add" in result.output
    assert all(not resource.members.created for resource in resources.values())


def test_access_add_cli_ldap_group(
    monkeypatch: pytest.MonkeyPatch, access_hierarchy: tuple[gitlab.GitlabGroup, dict[int, FakeResource]]
) -> None:
    """Expose LDAP links through the CLI without changing projects directly."""
    root, resources = access_hierarchy
    monkeypatch.setattr("gitconductor.cli.misc.load_cfg", Mock(return_value=root))
    result = CliRunner().invoke(
        cli, ["access-add", "--ldap-group", "unix-team", "--ldap-provider", "ldapmain", "--role", "developer"]
    )

    assert result.exit_code == 0
    assert "Inherited from group" in result.output
    assert resources[1].ldap_group_links.created
    assert resources[3].ldap_group_links.created
    assert not resources[2].ldap_group_links.created
