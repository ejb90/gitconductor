"""Git-specific CLI arguments."""

import pathlib

import click

from gitconductor import gitlab, misc, output

from .cli import cli


@cli.command(help="Clone a GitLab group or project from its full HTTPS or SSH URL.")
@click.argument("name")
@click.argument(
    "directory",
    type=click.Path(path_type=pathlib.Path),
    default=pathlib.Path(),
    required=False,
)
@click.option("--flat", type=bool, is_flag=True, default=False)
@click.option(
    "--resume",
    type=bool,
    is_flag=True,
    default=False,
    help="Reuse existing matching repositories and clone only missing projects.",
)
@click.option(
    "--recurse-submodules",
    is_flag=True,
    help="Initialize and update nested Git submodules in each cloned project.",
)
@click.pass_context
def clone(
    ctx: click.Context, name: str, directory: pathlib.Path, flat: bool, resume: bool, recurse_submodules: bool
) -> None:
    """Clone GitLab group, subgroup, or project repositories recursively.

    Arguments:
        ctx (click.Context):                Top level CLI flags.
        name (str):                         Full HTTPS or SSH URL of the GitLab group to recursively clone.
        directory (pathlib.Path, None):     Directory in which to clone repositories.
        flat (bool):                        Flat directory structure?
        resume (bool):                      Resume into existing matching repositories?
        recurse_submodules (bool):          Initialize nested Git submodules?

    Returns:
        None
    """
    [output.TABLE.add_column(c) for c in ["Name", "Tree", "Branch", "Path", "Remote"]]
    target = gitlab.clone_target_path(name, directory, flat=flat)
    if target.exists() and not resume:
        raise click.ClickException(f'Clone target "{target}" already exists. Use --resume to reuse it.')

    group = gitlab.GitlabGroup(
        gitlab_key=ctx.obj["key"],
        source=name,
        name="",
        flat=flat,
        root=directory,
        cfg=ctx.obj["cfg"],
    )
    group.recursive_command("clone", resume=resume, recurse_submodules=recurse_submodules)


@cli.command()
@click.argument(
    "name",
    type=str,
    default=None,
    required=True,
)
@click.pass_context
def branch(ctx: click.Context, name: str) -> None:
    """Add a branch in each Project repository in the hierarchy recursively.

    Arguments:
        ctx (click.Context):                Top level CLI flags.
        name (str):                         Name of the branch to checkout.

    Returns:
        None
    """
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)

    [output.TABLE.add_column(c) for c in ["Name", "Tree", "Old Branch", "New Branch"]]
    group.recursive_command("branch", name=name)


@cli.command()
@click.argument(
    "name",
    type=str,
    default=None,
    required=True,
)
@click.pass_context
def checkout(ctx: click.Context, name: str) -> None:
    """Checkout a branch in each Project repository in the hierarchy recursively.

    Arguments:
        ctx (click.Context):                Top level CLI flags.
        name (str):                         Name of the branch to checkout.

    Returns:
        None
    """
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)

    [output.TABLE.add_column(c) for c in ["Name", "Tree", "Old Branch", "New Branch"]]
    group.recursive_command("checkout", name=name)


@cli.command()
@click.argument(
    "fnames",
    nargs=-1,
    type=str,
)
@click.option(
    "--all",
    "-A",
    "all_",
    type=bool,
    is_flag=True,
    default=False,
    help="Operate on all unstaged files in all repositories.",
)
@click.pass_context
def add(ctx: click.Context, fnames: tuple, all_: bool) -> None:
    """Add files to staging area in each Project repository in the hierarchy recursively.

    Arguments:
        ctx (click.Context):                Top level CLI flags.
        fnames (tuple):                     Files to add.
        all_ (bool):                        Add all unstaged files in all repositories?

    Returns:
        None
    """
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)

    [output.TABLE.add_column(c) for c in ["Name", "Branch", "Files"]]
    group.recursive_command("add", fnames=fnames, all_=all_)


@cli.command()
@click.option(
    "-m",
    "--message",
    type=str,
)
@click.pass_context
def commit(ctx: click.Context, message: str) -> None:
    """Commit staged changes in each Project repository in the hierarchy recursively.

    Arguments:
        ctx (click.Context):                Top level CLI flags.
        message (str):                      Commit message.

    Returns:
        None
    """
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)

    [output.TABLE.add_column(c) for c in ["Name", "Branch", "Files", "Message"]]
    group.recursive_command("commit", message=message)


@cli.command()
@click.pass_context
def status(ctx: click.Context) -> None:
    """Show status of each Project repository in the hierarchy recursively.

    Arguments:
        ctx (click.Context):                Top level CLI flags.
        message (str):                      Commit message.

    Returns:
        None
    """
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)

    [output.TABLE.add_column(c) for c in ["Repository", "File", "Status"]]
    group.recursive_command("status")


@cli.command()
@click.pass_context
def push(ctx: click.Context) -> None:
    """Push each Project repository in the hierarchy recursively.

    Arguments:
        ctx (click.Context):                Top level CLI flags.
        message (str):                      Commit message.

    Returns:
        None
    """
    [output.TABLE.add_column(c) for c in ["Repository", "Branch", "Remote"]]
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)
    group.recursive_command("push")


@cli.command()
@click.pass_context
def fetch(ctx: click.Context) -> None:
    """Fetch origin for each project in the selected hierarchy."""
    [output.TABLE.add_column(c) for c in ["Repository", "Remote", "Result"]]
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)
    group.recursive_command("fetch")


@cli.command()
@click.pass_context
def pull(ctx: click.Context) -> None:
    """Fast-forward each project from its configured upstream branch."""
    [output.TABLE.add_column(c) for c in ["Repository", "Branch", "Result"]]
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)
    results = group.recursive_command("pull")
    failures = results if isinstance(results, list) else [results]
    failed_projects = [name for name in failures if name]
    if failed_projects:
        raise click.ClickException(f"Pull failed for: {', '.join(failed_projects)}")


@cli.command()
@click.option("--cached", is_flag=True, help="Show staged changes instead of unstaged changes.")
@click.pass_context
def diff(ctx: click.Context, cached: bool) -> None:
    """Show staged or unstaged diffs for each project in the selected hierarchy.

    Args:
        ctx (click.Context): Top level CLI flags.
        cached (bool): Show staged changes when true.
    """
    [output.TABLE.add_column(c) for c in ["Repository", "Diff"]]
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)
    group.recursive_command("diff", cached=cached)


@cli.command()
@click.option("-n", "--max-count", type=click.IntRange(min=1), default=5, show_default=True)
@click.pass_context
def log(ctx: click.Context, max_count: int) -> None:
    """Show recent commits for each project in the selected hierarchy.

    Args:
        ctx (click.Context): Top level CLI flags.
        max_count (int): Maximum commits to show per project.
    """
    [output.TABLE.add_column(c) for c in ["Repository", "Recent commits"]]
    group = misc.load_cfg(ctx.obj["state"], gitlab_key=ctx.obj["key"], gitlab_options=ctx.obj["cfg"].gitlab)
    group.recursive_command("log", max_count=max_count)
