Visualisation
=============

Gitconductor can print the saved GitLab hierarchy and access information in
several Rich-powered terminal views.

The names, paths, and email addresses in the examples below are fictional.

Tree
----

Print the group and project hierarchy as a tree:

.. code-block:: bash

   gitconductor viz tree

Example output:

.. code-block:: text

   northstar
   ├── api
   └── services
       ├── reports
       └── worker

Table
-----

Print projects and groups in a table:

.. code-block:: bash

   gitconductor viz table

Example output (trimmed to three projects):

.. code-block:: text

   ┏━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
   ┃ Name    ┃ Tree                       ┃ Branch ┃ Path                       ┃ Remote                                                ┃
   ┡━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
   │ api     │ northstar/api              │ main   │ northstar/api              │ git@gitlab.example.com:northstar/api.git              │
   │ reports │ northstar/services/reports │ main   │ northstar/services/reports │ git@gitlab.example.com:northstar/services/reports.git │
   │ worker  │ northstar/services/worker  │ main   │ northstar/services/worker  │ git@gitlab.example.com:northstar/services/worker.git  │
   └─────────┴────────────────────────────┴────────┴────────────────────────────┴───────────────────────────────────────────────────────┘

Limit traversal depth:

.. code-block:: bash

   gitconductor viz table --maxdepth 1

Access
------

Show who has access to a hierarchy:

.. code-block:: bash

   gitconductor viz access

Example output (users are listed at the first group or project where they
appear):

.. code-block:: text

   ┏━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━┓
   ┃ Group/Project      ┃ User       ┃ Access Level ┃ Public Email          ┃ Expiry     ┃
   ┡━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━┩
   │ northstar          │ Alex Doe   │ Owner        │ alex@example.invalid  │            │
   │                    │ Sam Lee    │ Maintainer   │ sam@example.invalid   │            │
   │ northstar/api      │ Riley Chen │ Developer    │ riley@example.invalid │ 2027-06-30 │
   │ northstar/services │ Casey Noor │ Reporter     │ casey@example.invalid │            │
   └────────────────────┴────────────┴──────────────┴───────────────────────┴────────────┘

Show each individual user for each subgroup and project:

.. code-block:: bash

   gitconductor viz access --explicit

Example output (the same user can appear at several levels):

.. code-block:: text

   ┏━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━┓
   ┃ Group/Project      ┃ User       ┃ Access Level ┃ Public Email          ┃ Expiry ┃
   ┡━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━┩
   │ northstar          │ Alex Doe   │ Owner        │ alex@example.invalid  │        │
   │ northstar/api      │ Alex Doe   │ Owner        │ alex@example.invalid  │        │
   │                    │ Riley Chen │ Developer    │ riley@example.invalid │        │
   │ northstar/services │ Alex Doe   │ Owner        │ alex@example.invalid  │        │
   └────────────────────┴────────────┴──────────────┴───────────────────────┴────────┘

Show access as a matrix of users against groups and projects:

.. code-block:: bash

   gitconductor viz access --matrix

Filter by GitLab username, display name, or user ID, and limit the hierarchy to a
GitLab group path:

.. code-block:: bash

   gitconductor viz access --user alex
   gitconductor viz access --group northstar/services
   gitconductor viz access --user alex --group services --matrix

For example, replace ``alex`` and ``services`` with a real username and group
path. The matrix shows users as columns and uses cell colours for access levels;
its legend is printed below the matrix.

``--group`` accepts a full GitLab path or a path relative to the current group.
Both filters also work with ``--explicit`` and ``--matrix``.

Limit access traversal depth:

.. code-block:: bash

   gitconductor viz access --maxdepth 1
