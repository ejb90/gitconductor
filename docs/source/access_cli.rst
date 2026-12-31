Access CLI
==========

Use ``access-add`` from a cloned top-level group, subgroup, or project directory.
The command applies to the current group or project and all groups and projects
below it. It adds direct GitLab memberships and group invitations, even where
access might already be inherited from a parent group.

Add a GitLab user by username or numeric user ID:

.. code-block:: bash

   gitconductor access-add --user ellis --role developer

Users synchronized from a Unix or LDAP directory can use their GitLab username
or user ID with ``--user``.

Invite a GitLab group by full path or numeric group ID:

.. code-block:: bash

   gitconductor access-add --group other-team --role reporter

Link a Unix or LDAP group by common name to every GitLab group in the current
hierarchy. Projects inherit access from their containing group; GitLab does not
provide a direct LDAP link for projects:

.. code-block:: bash

   gitconductor access-add --ldap-group unix-team --ldap-provider ldapmain --role developer

LDAP group links require a GitLab instance with LDAP configured. They cannot be
added from an individual project directory, and they do not support an expiry
date. This command changes GitLab access, not local filesystem permissions.

Use ``--dry-run`` to preview the targets and ``--expires-at YYYY-MM-DD`` to set
an expiry date for a user or GitLab group. Roles are ``guest``, ``reporter``, ``developer``, ``maintainer``,
and ``owner``. Existing direct memberships and group invitations are reported
and left as they are. If GitLab rejects a target, the command stops; earlier
grants remain in place.
