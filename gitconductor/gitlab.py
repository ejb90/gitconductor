"""GitLab-related constructs."""

from __future__ import annotations

import os
import pathlib
import pickle
import re
import shlex
import subprocess
import tempfile
import typing
import urllib.parse
from types import SimpleNamespace

import git
import gitlab
import rich
import rich.console
import rich.text
import tomllib
from pydantic import BaseModel, Field

from gitconductor import output, settings

GROUP_FNAME = pathlib.Path(".gitconductor.pkl")
STATE_VERSION = 1
SCP_URL_PATTERN = re.compile(r"^(?:(?P<user>[^@/:]+)@)?(?P<host>[^:/]+):(?P<path>.+)$")
ACCESS_LEVELS = {"guest": 10, "reporter": 20, "developer": 30, "maintainer": 40, "owner": 50}


def _grant_resource(
    resource: gitlab.v4.objects.Group | gitlab.v4.objects.Project,
    subject_type: str,
    subject_id: int,
    access_level: int,
    expires_at: str | None,
    dry_run: bool,
) -> str:
    """Add direct access to one GitLab group or project resource.

    Args:
        resource (gitlab.v4.objects.Group | gitlab.v4.objects.Project): Fetched group or project.
        subject_type (str): ``user`` or ``group``.
        subject_id (int): GitLab user or group ID.
        access_level (int): GitLab role level.
        expires_at (str | None): Optional membership expiry date.
        dry_run (bool): Report intended changes without sending writes.

    Returns:
        str: Whether access already exists or would be added.
    """
    if subject_type == "user":
        try:
            resource.members.get(subject_id)
        except gitlab.exceptions.GitlabGetError as exc:
            if exc.response_code != 404:
                raise
        else:
            return "Already direct member"

        if not dry_run:
            data = {"user_id": subject_id, "access_level": access_level}
            if expires_at:
                data["expires_at"] = expires_at
            resource.members.create(data)
    else:
        shared = getattr(resource, "shared_with_groups", []) or []
        if any(int(group["group_id"]) == subject_id for group in shared):
            return "Already shared"
        if not dry_run:
            resource.share(subject_id, access_level, expires_at=expires_at)

    return "Would add" if dry_run else "Added"


def parse_gitlab_remote(remote: str) -> tuple[str, str]:
    """Parse a GitLab group or project URL into API URL and full path.

    Args:
        remote (str): HTTPS, HTTP, SSH, or scp-style GitLab URL.

    Returns:
        tuple[str, str]: GitLab API base URL and group or project full path.
    """
    parsed = urllib.parse.urlparse(remote)
    if parsed.scheme in {"http", "https"}:
        api_url = f"{parsed.scheme}://{parsed.netloc}"
        full_path = parsed.path
    elif parsed.scheme == "ssh":
        if not parsed.hostname:
            raise ValueError(f'Cannot determine GitLab host from "{remote}".')
        api_url = f"https://{parsed.hostname}"
        full_path = parsed.path
    else:
        match = SCP_URL_PATTERN.match(remote)
        if not match:
            raise ValueError(f'Clone target must be a full GitLab URL, got "{remote}".')
        api_url = f"https://{match.group('host')}"
        full_path = match.group("path")

    full_path = full_path.strip("/")
    if full_path.endswith(".git"):
        full_path = full_path.removesuffix(".git")

    if not full_path:
        raise ValueError(f'Cannot determine GitLab group or project path from "{remote}".')
    return api_url, full_path


def clone_target_path(remote: str, directory: pathlib.Path, flat: bool) -> pathlib.Path:
    """Determine the path a clone command will manage.

    Args:
        remote (str): HTTPS, HTTP, SSH, or scp-style GitLab URL.
        directory (pathlib.Path): Directory passed to ``gitconductor clone``.
        flat (bool): Whether clone output will use a flat layout.

    Returns:
        pathlib.Path: Path to check before cloning.
    """
    _, full_path = parse_gitlab_remote(remote)
    root = directory.resolve()
    if flat:
        return root / GROUP_FNAME
    return root / pathlib.PurePosixPath(full_path).parts[0]


class GitlabInstance(BaseModel):
    """A GitLab generic instance convenience class.

    Attributes:
        ...
    """

    gitlab_key: str
    server: typing.Any | None = None
    root: pathlib.Path = pathlib.Path().resolve()
    flat: bool = False
    cfg: settings.Settings | None = None

    def resolve_access_subject(self, subject_type: str, subject: str) -> int:
        """Resolve a GitLab username, user ID, group path, or group ID.

        Args:
            subject_type (str): ``user`` or ``group``.
            subject (str): User or group identifier.

        Returns:
            int: GitLab subject ID.
        """
        if subject_type not in {"group", "user"}:
            raise ValueError(f'Unsupported access subject type "{subject_type}".')
        if subject_type == "group":
            group = self.server.groups.get(int(subject) if subject.isdecimal() else subject)
            return group.id
        if subject.isdecimal():
            return self.server.users.get(int(subject)).id

        matches = self.server.users.list(username=subject, get_all=True)
        exact = [user for user in matches if user.username.casefold() == subject.casefold()]
        if len(exact) != 1:
            raise ValueError(f'GitLab user "{subject}" was not found.')
        return exact[0].id

    @property
    def toplevel_dir(self) -> pathlib.Path:
        """What is the top level work directory?

        Returns:
            pathlib.Path:       Directory name.
        """
        if self.flat:
            return self.root
        else:
            return self.root / self.path.relative_to(self.root).parts[0]


class GitlabGroup(GitlabInstance):
    """A GitLab group convenience class.

    Attributes:
        ...
    """

    name: str
    gitlab_key: str
    fullname: str = ""
    source: str | None = None
    group: typing.Any | None = None
    projects: list[str] = Field(default_factory=list)
    subgroups: list[str] = Field(default_factory=list)
    subgroup: bool = False
    restored: bool = Field(default=False, exclude=True)
    cfg: settings.Settings | None = None

    def grant_ldap_group(
        self,
        cn: str,
        provider: str,
        access_level: int,
        dry_run: bool = False,
    ) -> list[tuple[str, str, str]]:
        """Link an LDAP group to this group and each descendant group.

        Projects inherit access from their containing GitLab group.

        Args:
            cn (str): LDAP group common name.
            provider (str): GitLab LDAP provider ID.
            access_level (int): GitLab role level.
            dry_run (bool): Report intended links without sending writes.

        Returns:
            list[tuple[str, str, str]]: Results for groups and inherited project access.
        """
        resource = self.server.groups.get(self.group.id)
        links = resource.ldap_group_links.list(get_all=True)
        if any(link.cn == cn and link.provider == provider for link in links):
            status = "Already linked"
        elif dry_run:
            status = "Would link"
        else:
            resource.ldap_group_links.create({"cn": cn, "provider": provider, "group_access": access_level})
            status = "Linked"

        rows = [(self.fullname, "Group", status)]
        rows.extend((project.fullname, "Project", "Inherited from group") for project in self.projects)
        for subgroup in self.subgroups:
            rows.extend(subgroup.grant_ldap_group(cn, provider, access_level, dry_run))
        return rows

    def grant_access(
        self,
        subject_type: str,
        subject: str,
        access_level: int,
        expires_at: str | None = None,
        dry_run: bool = False,
    ) -> list[tuple[str, str, str]]:
        """Add a user or invited group to this group and every descendant.

        Args:
            subject_type (str): ``user`` or ``group``.
            subject (str): GitLab username, user ID, group path, or group ID.
            access_level (int): GitLab role level.
            expires_at (str | None): Optional expiry date.
            dry_run (bool): Report intended changes without sending writes.

        Returns:
            list[tuple[str, str, str]]: Target path, target type, and result for each item.
        """
        subject_id = self.resolve_access_subject(subject_type, subject)
        if subject_type == "group" and self._contains_group(subject_id):
            raise ValueError("A group cannot be invited into its own hierarchy.")
        return self._grant_access(subject_type, subject_id, access_level, expires_at, dry_run)

    def _contains_group(self, group_id: int) -> bool:
        """Check whether a group ID belongs to this hierarchy.

        Args:
            group_id (int): GitLab group ID to check.

        Returns:
            bool: Whether the group is this group or a descendant.
        """
        return self.group.id == group_id or any(subgroup._contains_group(group_id) for subgroup in self.subgroups)

    def _grant_access(
        self,
        subject_type: str,
        subject_id: int,
        access_level: int,
        expires_at: str | None,
        dry_run: bool,
    ) -> list[tuple[str, str, str]]:
        """Walk the saved hierarchy using an already resolved subject ID.

        Args:
            subject_type (str): ``user`` or ``group``.
            subject_id (int): GitLab user or group ID.
            access_level (int): GitLab role level.
            expires_at (str | None): Optional expiry date.
            dry_run (bool): Report intended changes without sending writes.

        Returns:
            list[tuple[str, str, str]]: Access results for this group and descendants.
        """
        resource = self.server.groups.get(self.group.id)
        status = _grant_resource(resource, subject_type, subject_id, access_level, expires_at, dry_run)
        rows = [(self.fullname, "Group", status)]
        for project in self.projects:
            rows.append(project._grant_access(subject_type, subject_id, access_level, expires_at, dry_run))
        for subgroup in self.subgroups:
            rows.extend(subgroup._grant_access(subject_type, subject_id, access_level, expires_at, dry_run))
        return rows

    def find_group(self, path: str) -> GitlabGroup | None:
        """Find this group or a descendant by full or relative GitLab path.

        Args:
            path (str): Full GitLab path or path relative to this group.

        Returns:
            GitlabGroup | None: Matching group, if present in the saved hierarchy.
        """
        wanted = path.strip("/")
        if wanted == self.name:
            wanted = self.fullname
        elif wanted != self.fullname and not wanted.startswith(f"{self.fullname}/"):
            wanted = f"{self.fullname}/{wanted}"

        if wanted == self.fullname:
            return self
        for subgroup in self.subgroups:
            if wanted == subgroup.fullname or wanted.startswith(f"{subgroup.fullname}/"):
                return subgroup.find_group(wanted)
        return None

    def model_post_init(self, __context: str | None = None) -> None:
        """Post-init function calls."""
        if self.restored:
            return
        kwargs = self.cfg.gitlab if self.cfg else {}
        if self.server is None:
            if not self.source:
                raise ValueError("A GitLab server or clone source URL is required.")
            api_url, self.fullname = parse_gitlab_remote(self.source)
            self.server = gitlab.Gitlab(api_url, private_token=self.gitlab_key, **kwargs)
        if not self.name:
            self.name = pathlib.PurePosixPath(self.fullname).name
        self.root = self.root.resolve()

        self.group = self.server.groups.get(self.fullname)
        self.build()

    @property
    def path(self) -> pathlib.Path:
        """Auto-generated path.

        Returns:
            pathlib.Path:       Project path.
        """
        return self.root / self.fullname.replace(os.sep, "-") if self.flat else self.root / self.fullname

    @property
    def visibility(self) -> str:
        """Project visibility.

        Returns:
            str:        Project visibility (private, internal, public).
        """
        return self.group.attributes["visibility"]

    @property
    def members(self) -> list:
        """Get members.

        Returns:
            int:        Number of members.
        """
        self.group = self.server.groups.get(self.group.id)
        return self.group.members_all.list(all=True)

    def build(self) -> None:
        """Build each project object.

        Returns:
            None
        """
        # Loop through projects in the group, set up GitlabProject instance for the project.
        for project in sorted(self.group.projects.list(all=True), key=lambda x: x.path):
            proj = GitlabProject(
                gitlab_key=self.gitlab_key,
                server=self.server,
                project=project,
                root=self.root,
                flat=self.flat,
                cfg=self.cfg,
            )
            fullname = self.path.parent / f"{self.path.name}-{project.path}" if self.flat else self.path / project.path
            fullname = str(fullname.relative_to(self.root))
            proj.fullname = fullname
            self.projects.append(proj)

        # Loop through subgroups in the group, set up GitlabGroup instance for each subgroup.
        for group in self.group.subgroups.list(all=True):
            grp = GitlabGroup(
                gitlab_key=self.gitlab_key,
                server=self.server,
                fullname=group.full_path,
                name=pathlib.Path(group.full_path).name,
                root=self.root,
                flat=self.flat,
                subgroup=True,
                cfg=self.cfg,
            )
            self.subgroups.append(grp)

    def rebuild(self, cfg: pathlib.Path) -> None:
        """Rebuild the objects when reloaded (new directories, etc.).

        Arguments:
            cfg (pathlib.Path):         Serialised .pkl file.

        Returns:
            None
        """
        self.root = cfg.resolve().parent.parent
        for project in self.projects:
            project.root = self.root
            project.git = git.Repo(project.path)

        for group in self.subgroups:
            group.root = self.root
            group.rebuild(cfg)

    @property
    def count(self) -> int:
        """How many repositories are in the full group structure?

        Returns:
            int:        Total number of projects in all recursive subgeoups.
        """
        count = len(self.projects)
        for subgroup in self.subgroups:
            count += subgroup.count
        return count

    def recursive_command(self, command: str, **kwargs: dict) -> list[str | None]:
        """Recursively walk down group tree, finding projects and executing commands.

        Arguments:
            command (str):      Command to execute.
            kwargs (*):         Keyword args to each recursive command.

        Returns:
            list:               List of returns from each command execution.
        """
        returns = []
        if not self.subgroup:
            output.PROGRESS_TOTAL.update(output.TASK_TOTAL, description=self.name, total=self.count)
        else:
            output.PROGRESS_TOTAL.update(output.TASK_TOTAL, description=self.name)
        for project in self.projects:
            project.rows = []
            if hasattr(project, command):
                returns.append(getattr(project, command)(**kwargs))
                for row in project.rows:
                    output.TABLE.add_row(*row)
                output.PROGRESS_TOTAL.update(output.TASK_TOTAL, description=project.name)
                output.PROGRESS_TOTAL.advance(output.TASK_TOTAL)
                if command == "clone":
                    output.LIVE.update(
                        rich.console.Group(output.TABLE, output.PROGRESS_PROJECT, output.PROGRESS_TOTAL),
                        refresh=True,
                    )
                else:
                    output.LIVE.update(
                        rich.console.Group(output.TABLE),
                        refresh=True,
                    )
            else:
                raise Exception(f'Command "{command}" not recognised.')

        for subgroup in self.subgroups:
            returns.extend(subgroup.recursive_command(command, **kwargs))

        if not self.subgroup:
            output.LIVE.update(rich.console.Group(output.TABLE), refresh=True)
        self.dump()
        return returns

    def dump(self, path: pathlib.Path | None = None) -> None:
        """Save hierarchy metadata without credentials or live API objects.

        Args:
            path (pathlib.Path | None): State file to replace; defaults to the clone root.
        """
        path = path or self.toplevel_dir / GROUP_FNAME
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f"{path.name}.", delete=False) as fobj:
                temporary = pathlib.Path(fobj.name)
                pickle.dump({"version": STATE_VERSION, "api_url": self.server.url, "group": group_state(self)}, fobj)
                fobj.flush()
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def group_state(group: GitlabGroup) -> dict:
    """Extract safe metadata from a group and its descendants.

    Args:
        group (GitlabGroup): Group to serialize.

    Returns:
        dict: Credential-free group metadata.
    """
    return {
        "name": group.name,
        "fullname": group.fullname,
        "source": group.source,
        "flat": group.flat,
        "subgroup": group.subgroup,
        "id": group.group.id,
        "visibility": group.visibility,
        "projects": [
            {
                "name": project.name,
                "fullname": project.fullname,
                "id": project.project.id,
                "visibility": project.visibility,
                "ssh_url_to_repo": project.project.ssh_url_to_repo,
                "http_url_to_repo": getattr(project.project, "http_url_to_repo", None),
                "rows": project.rows,
            }
            for project in group.projects
        ],
        "subgroups": [group_state(subgroup) for subgroup in group.subgroups],
    }


def group_from_state(state: dict, server: gitlab.Gitlab, root: pathlib.Path, key: str) -> GitlabGroup:
    """Restore a hierarchy without fetching it from GitLab.

    Args:
        state (dict): Saved group metadata.
        server (gitlab.Gitlab): Client configured with the current credential.
        root (pathlib.Path): Local clone root.
        key (str): Current GitLab credential.

    Returns:
        GitlabGroup: Restored group hierarchy.
    """
    group = GitlabGroup.model_construct(
        gitlab_key=key,
        server=server,
        root=root,
        flat=state["flat"],
        name=state["name"],
        fullname=state["fullname"],
        source=state["source"],
        subgroup=state["subgroup"],
        restored=True,
        group=SimpleNamespace(id=state["id"], attributes={"visibility": state["visibility"]}),
        projects=[],
        subgroups=[],
    )
    for saved in state["projects"]:
        project = GitlabProject.model_construct(
            gitlab_key=key,
            server=server,
            root=root,
            flat=state["flat"],
            name=saved["name"],
            fullname=saved["fullname"],
            project=SimpleNamespace(
                id=saved["id"],
                attributes={"visibility": saved["visibility"]},
                ssh_url_to_repo=saved["ssh_url_to_repo"],
                http_url_to_repo=saved["http_url_to_repo"],
            ),
            rows=saved["rows"],
        )
        group.projects.append(project)
    group.subgroups = [group_from_state(saved, server, root, key) for saved in state["subgroups"]]
    for project in group.projects:
        project.git = git.Repo(project.path)
    return group


class GitlabProject(GitlabInstance):
    """A GitLab project convenience class."""

    project: typing.Any
    gitlab_key: str
    name: str = ""
    git: typing.Any | None = None
    rows: list = Field(default_factory=list)
    _path: pathlib.Path = pathlib.Path()
    fullname: str = ""

    def grant_access(
        self,
        subject_type: str,
        subject: str,
        access_level: int,
        expires_at: str | None = None,
        dry_run: bool = False,
    ) -> list[tuple[str, str, str]]:
        """Add a user or invited group directly to this project.

        Args:
            subject_type (str): ``user`` or ``group``.
            subject (str): GitLab username, user ID, group path, or group ID.
            access_level (int): GitLab role level.
            expires_at (str | None): Optional expiry date.
            dry_run (bool): Report intended changes without sending writes.

        Returns:
            list[tuple[str, str, str]]: One access result for this project.
        """
        subject_id = self.resolve_access_subject(subject_type, subject)
        return [self._grant_access(subject_type, subject_id, access_level, expires_at, dry_run)]

    def _grant_access(
        self,
        subject_type: str,
        subject_id: int,
        access_level: int,
        expires_at: str | None,
        dry_run: bool,
    ) -> tuple[str, str, str]:
        """Grant access to this project using a resolved subject ID.

        Args:
            subject_type (str): ``user`` or ``group``.
            subject_id (int): GitLab user or group ID.
            access_level (int): GitLab role level.
            expires_at (str | None): Optional expiry date.
            dry_run (bool): Report intended changes without sending writes.

        Returns:
            tuple[str, str, str]: Target path, target type, and result.
        """
        resource = self.server.projects.get(self.project.id)
        status = _grant_resource(resource, subject_type, subject_id, access_level, expires_at, dry_run)
        return self.fullname, "Project", status

    def model_post_init(self, __context: str | None = None) -> None:
        """Post-init function calls."""
        if self.server is None:
            raise ValueError("A GitLab server is required.")
        if self.path is None:
            self.path = pathlib.Path() / self.project.path

    @property
    def path(self) -> pathlib.Path:
        """Auto-generated path.

        Returns:
            pathlib.Path:       Project path.
        """
        return self.root / self.fullname

    @property
    def visibility(self) -> str:
        """Project visibility.

        Returns:
            str:        Project visibility (private, internal, public).
        """
        return self.project.attributes["visibility"]

    @property
    def members(self) -> list:
        """Get members.

        Returns:
            int:        Number of members.
        """
        self.project = self.server.projects.get(self.project.id)
        return self.project.members_all.list(all=True)

    @property
    def is_python_package(self) -> bool:
        """Is this project a Python package?

        Returns:
            bool:       Is this project a Python package?
        """
        return (self.path / "setup.py").exists() or (self.path / "pyproject.toml").exists()

    @property
    def python_package_name(self) -> str:
        """What is the name of the Python package?

        Returns:
            str:        Name of the Python package.
        """
        if (self.path / "setup.py").exists():
            with open(self.path / "setup.py") as fobj:
                for line in fobj:
                    if line.strip().startswith("name="):
                        return line.strip().split("name=")[1].split(",")[0].strip().strip('"').strip("'")
        elif (self.path / "pyproject.toml").exists():
            with open(self.path / "pyproject.toml", "rb") as fobj:
                pyproject = tomllib.load(fobj)
                return pyproject.get("project", {}).get("name", "")
        else:
            raise Exception(f'Cannot determine Python package name for project "{self.name}".')

    def recursive_command(self, command: str, **kwargs: dict) -> str | None:
        """Execute a command and display its rows from a project directory.

        Args:
            command (str): Command to execute.
            **kwargs (dict): Keyword arguments for the command.

        Returns:
            str | None: Command result.
        """
        if hasattr(self, command):
            self.rows = []
            result = getattr(self, command)(**kwargs)
            for row in self.rows:
                output.TABLE.add_row(*row)
            output.LIVE.update(rich.console.Group(output.TABLE), refresh=True)
            return result
        else:
            raise Exception(f'Command "{command}" not recognised.')

    def clone(self, resume: bool = False, recurse_submodules: bool = False) -> None:
        """Clone a repository.

        Args:
            resume (bool): Reuse an existing matching repository when present.
            recurse_submodules (bool): Initialize and update nested submodules.

        Returns:
            None
        """
        if resume and self.path.exists():
            self.git = self.validate_existing_clone()
        else:
            self.git = git.Repo.clone_from(self.project.ssh_url_to_repo, self.path, progress=output.CloneProgress())
        if recurse_submodules:
            self.git.git.submodule("update", "--init", "--recursive")
        self.name = pathlib.Path(self.git.working_tree_dir).name

        self.rows.append(
            [
                self.name,
                # str(self.path.relative_to(self.root)),
                str(self.fullname),
                self.git.git.rev_parse("--abbrev-ref", "HEAD"),
                str(self.path.relative_to(self.root)),
                self.git.remote(name="origin").url,
            ]
        )

    def validate_existing_clone(self) -> git.Repo:
        """Validate an existing clone can be reused.

        Returns:
            git.Repo: Existing repository.
        """
        try:
            repo = git.Repo(self.path)
        except git.InvalidGitRepositoryError as exc:
            message = f'Cannot resume clone because "{self.path}" exists but is not a git repository.'
            raise FileExistsError(message) from exc

        origin = repo.remote(name="origin").url
        expected_urls = {self.project.ssh_url_to_repo}
        http_url = getattr(self.project, "http_url_to_repo", None)
        if http_url:
            expected_urls.add(http_url)

        if origin not in expected_urls:
            expected = '" or "'.join(sorted(expected_urls))
            raise ValueError(
                f'Cannot resume clone at "{self.path}" because origin is "{origin}", expected "{expected}".'
            )
        return repo

    def branch(self, name: str | None = None) -> None:
        """Make branch in a repository.

        Returns:
            None
        """
        if not self.path:
            raise Exception(f'Cannot find repository @ "{self.path}"')
        self.git = git.Repo(self.path)

        self.rows.append(
            [
                self.name,
                str(self.path.relative_to(self.root)),
                self.git.git.rev_parse("--abbrev-ref", "HEAD"),
                name,
            ]
        )
        self.git.create_head(name)

    def checkout(self, name: str | None = None) -> None:
        """Checkout a branch in a repository.

        Returns:
            None
        """
        if not self.path:
            raise Exception(f'Cannot find repository @ "{self.path}"')
        self.git = git.Repo(self.path)

        self.rows.append(
            [
                self.name,
                str(self.path.relative_to(self.root)),
                self.git.git.rev_parse("--abbrev-ref", "HEAD"),
                name,
            ]
        )
        self.git.heads[name].checkout()

    def add(self, fnames: tuple, all_: bool) -> None:
        """Add files to staging area.

        Returns:
            None
        """
        if all_:
            untracked = [self.path / fname for fname in self.git.untracked_files]
            modified = [self.path / d.a_path for d in self.git.index.diff(None)]
            fnames = untracked + modified

        for fname in fnames:
            fname = pathlib.Path(fname).resolve()
            if fname.is_relative_to(self.path):
                rel_path = str(fname.relative_to(self.path))
                if rel_path in self.git.untracked_files or rel_path in [d.a_path for d in self.git.index.diff(None)]:
                    self.git.index.add(
                        [
                            fname.relative_to(self.path),
                        ]
                    )

                    self.rows.append(
                        [
                            self.name,
                            self.git.git.rev_parse("--abbrev-ref", "HEAD"),
                            str(fname),
                        ]
                    )

    def commit(self, message: str) -> None:
        """Add files to staging area.

        Returns:
            None
        """
        staged = self.git.index.diff("HEAD")
        fnames = [d.a_path for d in staged]
        if fnames:
            self.git.index.commit(message)

            for fname in fnames:
                self.rows.append(
                    [
                        self.name,
                        self.git.git.rev_parse("--abbrev-ref", "HEAD"),
                        str(fname),
                        message,
                    ]
                )

    def status(self) -> None:
        """Return git status.

        Returns:
            None
        """
        untracked = self.git.untracked_files
        modified = [d.a_path for d in self.git.index.diff(None)]
        added = [d.a_path for d in self.git.index.diff("HEAD")]

        for fname in sorted(added):
            entry = [self.fullname, fname, "Changes to be committed"]
            entry = [f"[green]{string}[/]" for string in entry]
            self.rows.append(entry)
        for fname in sorted(modified):
            entry = [self.fullname, fname, "Changes not staged for commit"]
            entry = [f"[red]{string}[/]" for string in entry]
            self.rows.append(entry)
        for fname in sorted(untracked):
            entry = [self.fullname, fname, "Untracked files"]
            entry = [f"[magenta]{string}[/]" for string in entry]
            self.rows.append(entry)

    def push(self) -> None:
        """Push recursively.

        Returns:
            None
        """
        self.git.remotes.origin.push()
        self.rows.append(
            [self.name, self.git.git.rev_parse("--abbrev-ref", "HEAD"), self.git.remote(name="origin").url]
        )

    def fetch(self) -> None:
        """Fetch origin without changing the working tree."""
        remote = self.git.remote(name="origin")
        remote.fetch()
        self.rows.append([self.fullname, remote.url, "Fetched"])

    def pull(self) -> str | None:
        """Fast-forward the current branch and report a failure without stopping traversal.

        Returns:
            str | None: Project name if its pull failed, otherwise None.
        """
        branch = self.git.git.rev_parse("--abbrev-ref", "HEAD")
        try:
            result = self.git.git.pull("--ff-only")
        except git.GitCommandError as exc:
            self.rows.append([self.fullname, branch, f"Failed: {exc}"])
            return self.fullname
        self.rows.append([self.fullname, branch, result])
        return None

    def diff(self, cached: bool = False) -> None:
        """Show staged or unstaged changes in this repository.

        Args:
            cached (bool): Show staged changes when true.
        """
        changes = self.git.git.diff("--cached") if cached else self.git.git.diff()
        self.rows.append([self.fullname, rich.text.Text(changes or "No changes")])

    def log(self, max_count: int = 5) -> None:
        """Show recent commits in this repository.

        Args:
            max_count (int): Maximum commits to show.
        """
        commits = self.git.git.log(f"--max-count={max_count}", "--format=%h %s")
        self.rows.append([self.fullname, rich.text.Text(commits)])

    def pyinstall(self, pm: str = "uv pip", editable: bool = False, index: str | None = None) -> None:
        """Install Python package.

        Returns:
            None
        """
        if self.is_python_package:
            cmd = [*shlex.split(pm), "install"]
            if editable:
                cmd.append("--editable")
            if index:
                cmd.extend(["--index", index])
            cmd.append(str(self.path))

            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode:
                raise Exception(f'Failed to install Python package at "{self.path}". Command: {" ".join(cmd)}')
            self.rows.append([self.python_package_name, str(self.path.relative_to(self.root))])

    def pyreqs(self) -> None:
        """Generate requirements.txt file for Python package.

        Returns:
            None
        """
        if self.is_python_package:
            self.rows.append(
                [
                    self.name,
                    str(self.path.relative_to(self.root)),
                    self.python_package_name,
                ]
            )
            return f"{self.python_package_name} @ {self.git.remotes.origin.url}@{self.git.head.commit.hexsha}"

        else:
            return ""

    def pywheel(self) -> None:
        """Generate wheel file for Python package.

        Returns:
            None
        """
        if self.is_python_package:
            cmd = [*shlex.split("uv build"), str(self.path), "--wheel", "--out-dir", str(self.path / "dist")]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode:
                print(result.stdout)
                print(result.stderr)
                raise Exception(f'Failed to build Python package at "{self.path}". Command: {" ".join(cmd)}')
            self.rows.append([self.python_package_name, str(self.path.relative_to(self.root))])
