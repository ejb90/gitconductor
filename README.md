# gitconductor

![tests](https://github.com/ejb90/gitconductor/actions/workflows/test.yml/badge.svg)
[![Coverage](https://codecov.io/gh/ejb90/gitconductor/branch/main/graph/badge.svg)](https://codecov.io/gh/ejb90/gitconductor)
[![License](https://img.shields.io/github/license/ejb90/gitconductor)](LICENCE.md)
![Ruff](https://img.shields.io/badge/code%20style-ruff-261230)
[![Documentation](https://readthedocs.org/projects/gitconductor/badge/?version=latest)](https://gitconductor.readthedocs.io/en/latest/?badge=latest)
[![PyPI](https://img.shields.io/pypi/v/gitconductor)](https://pypi.org/project/gitconductor/)
[![Python versions](https://img.shields.io/pypi/pyversions/gitconductor)](https://pypi.org/project/gitconductor/)

`gitconductor` is a command-line tool and Python library for managing git operations over *nested GitLab groups* using the official [GitLab Python API](https://python-gitlab.readthedocs.io/en/stable/). It traverses group and subgroup hierarchies, runs recursive git commands, and can work with Python packages inside a cloned hierarchy.

Full documentation: [gitconductor.readthedocs.io](https://gitconductor.readthedocs.io/en/latest/).

# Features

* Recursive group traversal across nested GitLab groups
* Git operations across many projects, such as clone, branch, checkout, add, commit, status, push, pull, fetch, diff, and log
* Hierarchy and access visualisation with Rich tables and trees
* Recursive GitLab user memberships and group invitations
* Python package helpers for requirements, installation, and wheel building
* CLI and Python API entry points

# Installation

```bash
pip install gitconductor
```

# Configuration

Gitconductor needs a GitLab Personal Access Token. The quickest setup is:

```bash
export GITCONDUCTOR_GITLAB_API_KEY=<my-private-key>
```

Pass the full GitLab group or project URL to `gitconductor clone`. Gitconductor derives the GitLab instance from that URL.

Gitconductor can also store settings in a TOML file. By default, this is:

```text
~/.config/gitconductor/gitconductor.toml
```

The location can be changed via `GITCONDUCTOR_CONFIG` or the top-level `--cfg` CLI option.

Cloned hierarchy state is saved in `.gitconductor.pkl`. New state files omit the GitLab API key and are ignored by Git. Commands that read state use the current `GITCONDUCTOR_GITLAB_API_KEY`, top-level `--gitlab-key`, or configured key when GitLab access is needed. Existing state files are migrated when opened; if one was committed or shared, remove it from Git history and rotate the exposed key.

# Quick Start

```bash
gitconductor clone https://gitlab.com/my-group
cd my-group
gitconductor status
gitconductor viz tree
```

Use `gitconductor viz access --user USERNAME` to show one person's access, or `gitconductor viz access --group GROUP/PATH` to limit the view to a nested group. The filters also work with `--matrix`.

Use `gitconductor access-add --user USERNAME --role developer` or `gitconductor access-add --group GROUP/PATH --role reporter` to grant access recursively. Add `--dry-run` to preview targets first.

For GitLab instances with LDAP, `gitconductor access-add --ldap-group UNIX_GROUP --ldap-provider PROVIDER --role developer` links a Unix/LDAP group to the current group and its subgroups. Projects inherit this access.

Run commands from a subgroup or project directory to narrow the recursive scope.
Use `gitconductor clone --resume <url>` to reuse an existing matching hierarchy.
Add `--recurse-submodules` when cloning or resuming to initialize nested Git submodules in each project.
Use `gitconductor fetch` to update remote refs, `gitconductor pull` to fast-forward tracked branches, `gitconductor diff --cached` to inspect staged changes, and `gitconductor log -n 10` to show recent commits.

# Documentation

See the full documentation for:

* [Configuration](https://gitconductor.readthedocs.io/en/latest/configuration.html)
* [Git CLI commands](https://gitconductor.readthedocs.io/en/latest/git_cli.html)
* [Access CLI commands](https://gitconductor.readthedocs.io/en/latest/access_cli.html)
* [Visualisation](https://gitconductor.readthedocs.io/en/latest/visualisation.html)
* [Python package commands](https://gitconductor.readthedocs.io/en/latest/python_cli.html)
* [Python API](https://gitconductor.readthedocs.io/en/latest/modules.html)

# Development & Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

Run the test suite with `uv run pytest`. Its GitLab hierarchy and Git repositories are local fixtures, so tests do not need a GitLab API key or network access to GitLab.

# License

MIT License. See [LICENCE.md](LICENCE.md).
