"""Main CLI arguments."""

import os
import pathlib
from datetime import date

import gitlab as python_gitlab
import rich.console
import rich.markdown
import rich.table
import rich.tree
import rich_click as click

from gitconductor import gitlab, misc, output, settings, visualise

click.rich_click.TEXT_MARKUP = "markdown"
click.rich_click.MARKDOWN_SYNTAX = "commonmark"


class CursorRestoringGroup(click.RichGroup):
    """Click group that restores Rich terminal cursor state after each invocation."""

    def main(self, *args: object, **kwargs: object) -> object:
        """Run the command and restore the cursor before returning."""
        try:
            return super().main(*args, **kwargs)
        finally:
            output.restore_cursor()


@click.group(cls=CursorRestoringGroup, help=misc.readme_header())
@click.option(
    "--gitlab-key",
    type=str,
    default=os.environ.get("GITCONDUCTOR_GITLAB_API_KEY", None),
    required=False,
)
@click.option(
    "--cfg",
    type=click.Path(path_type=pathlib.Path),
    default=os.environ.get("GITCONDUCTOR_CONFIG", pathlib.Path().home() / ".config/gitconductor/gitconductor.toml"),
    required=False,
)
@click.option(
    "--state",
    type=click.Path(path_type=pathlib.Path),
    default=None,
    required=False,
)
@click.pass_context
def cli(ctx: click.Context, gitlab_key: str, cfg: pathlib.Path, state: pathlib.Path) -> None:
    """Manage nested GitLab groups and projects."""
    ctx.ensure_object(dict)
    cfg = settings.Settings(cfg=cfg)
    ctx.obj["key"] = gitlab_key if gitlab_key else cfg.gitconductor_gitlab_api_key
    ctx.obj["cfg"] = cfg
    ctx.obj["state"] = state


# Hack to add submodules to the CLI without circular imports.
# This is required because the submodules need to import the main CLI group to add their own subcommands, but the main
# CLI group also needs to import the submodules to add them as subcommands.
from . import cli_git, cli_python  # noqa: F401,E402


# =====================================================================================================================
@cli.command("access-add")
@click.option("--user", type=str, help="GitLab username or user ID to add.")
@click.option("--group", "invited_group", type=str, help="GitLab group path or ID to invite.")
@click.option("--ldap-group", type=str, help="LDAP group CN to link to groups in the hierarchy.")
@click.option("--ldap-provider", type=str, help="GitLab LDAP provider ID for --ldap-group.")
@click.option("--role", type=click.Choice(list(gitlab.ACCESS_LEVELS)), required=True, help="Access role to grant.")
@click.option("--expires-at", type=str, help="Optional expiry date in YYYY-MM-DD format.")
@click.option("--dry-run", is_flag=True, help="Show which access grants would be added.")
@click.pass_context
def access_add(
    ctx: click.Context,
    user: str | None,
    invited_group: str | None,
    ldap_group: str | None,
    ldap_provider: str | None,
    role: str,
    expires_at: str | None,
    dry_run: bool,
) -> None:
    """Add a GitLab user, invited group, or LDAP group recursively."""
    if sum(value is not None for value in (user, invited_group, ldap_group)) != 1:
        raise click.UsageError("Provide exactly one of --user, --group, or --ldap-group.")
    if ldap_group and not ldap_provider:
        raise click.UsageError("--ldap-group requires --ldap-provider.")
    if ldap_provider and not ldap_group:
        raise click.UsageError("--ldap-provider requires --ldap-group.")
    if ldap_group and expires_at:
        raise click.UsageError("LDAP group links do not support --expires-at.")
    if expires_at:
        try:
            if date.fromisoformat(expires_at).isoformat() != expires_at:
                raise ValueError("Date must use YYYY-MM-DD format.")
        except ValueError as exc:
            raise click.BadParameter("Use YYYY-MM-DD format.", param_hint="--expires-at") from exc

    target = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)
    try:
        if ldap_group:
            if not isinstance(target, gitlab.GitlabGroup):
                raise ValueError("LDAP group links require a group directory.")
            rows = target.grant_ldap_group(ldap_group, ldap_provider, gitlab.ACCESS_LEVELS[role], dry_run)
        else:
            subject_type = "user" if user is not None else "group"
            subject = user if user is not None else invited_group
            rows = target.grant_access(subject_type, subject, gitlab.ACCESS_LEVELS[role], expires_at, dry_run)
    except (ValueError, python_gitlab.exceptions.GitlabError) as exc:
        raise click.ClickException(str(exc)) from exc

    table = rich.table.Table()
    for column in ("Target", "Type", "Result"):
        table.add_column(column)
    for row in rows:
        table.add_row(*row)
    rich.console.Console().print(table)


# =====================================================================================================================
@cli.group()
@click.pass_context
def viz(ctx: click.Context) -> None:
    """Visualise the hierarchy recursively in different ways."""
    pass


@viz.command()
@click.pass_context
def tree(ctx: click.Context) -> None:
    """Visualise the hierarchy as a tree."""
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)
    visualise.tree(group)


@viz.command()
@click.pass_context
@click.option("--maxdepth", type=int, default=None, help="Maximum recursion depth to traverse for output.")
def table(ctx: click.Context, maxdepth: int | None) -> None:
    """Visualise the hierarchy as a table."""
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)
    visualise.table(group, maxdepth=maxdepth)


@viz.command()
@click.pass_context
@click.option(
    "--explicit",
    is_flag=True,
    default=False,
    help="Explicitly show each individual user for each subgroup and project in the full tree. "
    "Else abbreviate to show only the highest level of access for each group and each user.",
)
@click.option(
    "--matrix",
    is_flag=True,
    default=False,
    help="Show a 2D matrix of each user and each group.",
)
@click.option("--maxdepth", type=int, default=None, help="Maximum recursion depth to traverse for output.")
@click.option("--user", type=str, default=None, help="Show access for a GitLab username, display name, or user ID.")
@click.option("--group", "group_path", type=str, default=None, help="Limit output to a GitLab group path.")
def access(
    ctx: click.Context,
    explicit: bool,
    maxdepth: int | None,
    matrix: bool = False,
    user: str | None = None,
    group_path: str | None = None,
) -> None:
    """Visualise access recursively."""
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)
    if group_path:
        if not isinstance(group, gitlab.GitlabGroup):
            raise click.ClickException("--group requires a group directory.")
        selected = group.find_group(group_path)
        if selected is None:
            raise click.ClickException(f'Group "{group_path}" is not in this hierarchy.')
        group = selected

    if matrix:
        visualise.access_matrix(group, maxdepth=maxdepth, user=user)
    else:
        visualise.access(group, explicit=explicit, maxdepth=maxdepth, user=user)


# =====================================================================================================================
@cli.command()
def help() -> None:
    """Print setup help."""
    console = rich.console.Console()
    console.print(rich.markdown.Markdown(misc.help_text()))
