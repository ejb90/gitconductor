"""Miscellaneous."""

import os
import pathlib
import pickle
import re
from importlib.resources import files

import gitlab as python_gitlab

from gitconductor import gitlab

HELP_INCLUDE_PATTERN = re.compile(r"<!--\s*include:\s*(?P<path>[^>]+?)\s*-->")


def load_cfg(
    cfg: pathlib.Path | None,
    gitlab_key: str | None = None,
    gitlab_options: dict | None = None,
) -> gitlab.GitlabGroup | gitlab.GitlabProject:
    """Load Group/Project instance.

    Arguments:
        cfg (pathlib.Path, None): Path to saved state, or None.
        gitlab_key (str | None): Current credential; defaults to the environment variable.
        gitlab_options (dict | None): GitLab client settings.

    Returns:
        gitlab.GitlabGroup, gitlab.GitlabProject:   Returned GitLab instance.
    """
    if cfg is None:
        cfg = gitlab.GROUP_FNAME
        if not cfg.is_file():
            for parent in pathlib.Path().resolve().parents:
                cfg = parent / gitlab.GROUP_FNAME
                if cfg.is_file():
                    break
            else:
                raise FileNotFoundError(f'No gitconductor configuration file "{gitlab.GROUP_FNAME}" found up to root.')
    elif isinstance(cfg, pathlib.Path):
        if not cfg.is_file():
            raise FileNotFoundError(f'The provided gitconductor configuration file "{cfg}" does not exist.')
    else:
        raise TypeError("Expected pathlib.Path or None for `cfg`.")

    with open(cfg, "rb") as fobj:
        saved = pickle.load(fobj)
    legacy = isinstance(saved, gitlab.GitlabGroup)
    if legacy:
        saved = {"version": gitlab.STATE_VERSION, "api_url": saved.server.url, "group": gitlab.group_state(saved)}
    if not isinstance(saved, dict) or saved.get("version") != gitlab.STATE_VERSION:
        raise ValueError("Unsupported gitconductor state format.")

    key = gitlab_key if gitlab_key is not None else os.environ.get("GITCONDUCTOR_GITLAB_API_KEY", "")
    server = python_gitlab.Gitlab(saved["api_url"], private_token=key or None, **(gitlab_options or {}))
    root = cfg.resolve().parent if saved["group"]["flat"] else cfg.resolve().parent.parent
    group = gitlab.group_from_state(saved["group"], server, root, key)
    if legacy:
        group.dump(path=cfg)

    # Now down-select to the subgroup/project in the pwd
    grp = find_subgroup(group)
    return grp


def find_subgroup(group: gitlab.GitlabGroup | gitlab.GitlabProject) -> gitlab.GitlabGroup | gitlab.GitlabProject:
    """Find subgroup in pwd of Group structure.

    Arguments:
        group (gitlab.GitlabGroup):     GitLab group instance.

    Returns:
        gitlab.GitlabGroup, None:       GitLab group instance.

    """
    pwd = pathlib.Path().resolve()
    if group.path.resolve() == pwd:
        return group
    for project in group.projects:
        if project.path.resolve() == pwd:
            return project

    for grp in group.subgroups:
        if grp.path.resolve() == pwd:
            return grp
        return find_subgroup(grp)
    else:
        return group


def readme_header() -> str:
    """Read packaged intro snippet for CLI help string.

    Returns:
        str:    Introductory CLI help contents.
    """
    return data_text("snippets/intro.md")


def data_text(path: str) -> str:
    """Read a packaged data file.

    Args:
        path (str): Path relative to ``gitconductor/_data``.

    Returns:
        str: File contents.
    """
    resource = files("gitconductor").joinpath("_data")
    for part in pathlib.PurePosixPath(path).parts:
        resource = resource.joinpath(part)
    return resource.read_text(encoding="utf-8")


def expand_help_includes(text: str) -> str:
    """Expand help-file include markers.

    Args:
        text (str): Markdown text that may contain include markers.

    Returns:
        str: Markdown text with include markers expanded.
    """

    def replace(match: re.Match[str]) -> str:
        include_path = match.group("path").strip()
        return expand_help_includes(data_text(include_path))

    return HELP_INCLUDE_PATTERN.sub(replace, text)


def help_text() -> str:
    """Read packaged CLI help text.

    Returns:
        str: Markdown help text.
    """
    return expand_help_includes(data_text("help.md"))


def readme() -> dict[str, str]:
    """Read README.md for CLI help string.

    Returns:
        str:    README.md contents.
    """
    help_str = files("gitconductor").joinpath("_data/README.md").read_text(encoding="utf-8")
    # readme_path = pathlib.Path(__file__).parent.parent / "README.md"
    # with open(readme_path, "r", encoding="utf-8") as fobj:
    # help_str = fobj.read()

    chunks = re.split(r"(?<!#)#\s+", help_str)
    chunks = {chunk.splitlines()[0]: "\n".join(chunk.splitlines()[1:]) for chunk in chunks if chunk}
    return chunks
