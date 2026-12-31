Git CLI
=======

The git commands operate recursively on the saved GitLab hierarchy. Run them
from the cloned top-level group, a subgroup, or an individual project directory
to narrow the scope.

Output examples on this page use fictional repositories.

Clone
-----

Clone a GitLab group or project and save its hierarchy state:

.. code-block:: bash

   gitconductor clone https://gitlab.com/ejb90-group

Clone into a specific directory:

.. code-block:: bash

   gitconductor clone https://gitlab.com/ejb90-group ./work

Clone projects into a flat directory layout:

.. code-block:: bash

   gitconductor clone --flat git@gitlab.com:ejb90-group

By default, clone fails before contacting GitLab if the target hierarchy already
exists. Resume into an existing hierarchy and clone only missing projects:

.. code-block:: bash

   gitconductor clone --resume https://gitlab.com/ejb90-group

Initialize and update nested Git submodules in each project, including when
resuming a clone:

.. code-block:: bash

   gitconductor clone --recurse-submodules https://gitlab.com/ejb90-group
   gitconductor clone --resume --recurse-submodules https://gitlab.com/ejb90-group

The flag affects submodule checkout only. Other recursive commands still act on
the GitLab projects in the saved hierarchy.

Branch
------

Create a branch in each project below the current hierarchy:

.. code-block:: bash

   gitconductor branch my-branch

Checkout
--------

Check out a branch in each project below the current hierarchy:

.. code-block:: bash

   gitconductor checkout my-branch

Add
---

Stage named files in matching projects:

.. code-block:: bash

   gitconductor add README.md pyproject.toml

Stage all unstaged files in all projects:

.. code-block:: bash

   gitconductor add --all

Commit
------

Commit staged changes in each project below the current hierarchy:

.. code-block:: bash

   gitconductor commit -m "Update project metadata"

Status
------

Show working tree status for each project below the current hierarchy:

.. code-block:: bash

   gitconductor status

Push
----

Push each project below the current hierarchy:

.. code-block:: bash

   gitconductor push

Fetch
-----

Fetch ``origin`` in each project without changing working trees:

.. code-block:: bash

   gitconductor fetch

Example output:

.. code-block:: text

   ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━┓
   ┃ Repository                ┃ Remote                                               ┃ Result  ┃
   ┡━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━┩
   │ northstar/api             │ git@gitlab.example.com:northstar/api.git             │ Fetched │
   │ northstar/services/worker │ git@gitlab.example.com:northstar/services/worker.git │ Fetched │
   └───────────────────────────┴──────────────────────────────────────────────────────┴─────────┘

Pull
----

Fast-forward each project's current branch from its configured upstream. A
repository with conflicting local changes, a diverged branch, or no upstream is
reported as failed without overwriting local work. Other projects still run;
the command exits with an error if any pull fails:

.. code-block:: bash

   gitconductor pull

Example output:

.. code-block:: text

   ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━┓
   ┃ Repository                ┃ Branch ┃ Result              ┃
   ┡━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━┩
   │ northstar/api             │ main   │ Already up to date. │
   │ northstar/services/worker │ main   │ Already up to date. │
   └───────────────────────────┴────────┴─────────────────────┘

Diff
----

Show unstaged changes, or use ``--cached`` for staged changes. Untracked files
are not included:

.. code-block:: bash

   gitconductor diff
   gitconductor diff --cached

Example output from ``gitconductor diff`` in a project directory:

.. code-block:: text

   ┏━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
   ┃ Repository    ┃ Diff                               ┃
   ┡━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
   │ northstar/api │ diff --git a/README.md b/README.md │
   │               │ --- a/README.md                    │
   │               │ +++ b/README.md                    │
   │               │ @@ -1 +1 @@                        │
   │               │ -Old description                   │
   │               │ +Updated description               │
   └───────────────┴────────────────────────────────────┘

Log
---

Show the five most recent commits per project by default. Use ``-n`` to set a
different limit:

.. code-block:: bash

   gitconductor log -n 10

Example output from ``gitconductor log -n 2``:

.. code-block:: text

   ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
   ┃ Repository                ┃ Recent commits              ┃
   ┡━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
   │ northstar/api             │ a1b2c3d Update API examples │
   │                           │ e4f5a6b Add health endpoint │
   │ northstar/services/worker │ 1a2b3c4 Tune worker retries │
   │                           │ 5d6e7f8 Add queue metrics   │
   └───────────────────────────┴─────────────────────────────┘
