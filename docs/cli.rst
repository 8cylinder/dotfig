Command reference
=================

SYNOPSIS
--------

``dotfig [OPTIONS] COMMAND [ARGS]...``

Run ``dotfig`` without a command to list the stored files.

DESCRIPTION
-----------

``dotfig`` keeps copies of individual files in per-platform directories under a
root directory. The directory named after ``sys.platform`` (``linux`` or
``darwin``) mirrors ``$HOME``: ``<root>/linux/.bashrc`` corresponds to
``~/.bashrc``. Store a file to copy it into the current platform directory;
restore an entry to copy it back, or sync either direction from a diff. Other
platform directories and root-level files are ignored. The root can be a git
repository, so the stored copies travel between machines.

Before commands that use the store, dotfig runs ``git pull`` when the root is a
clean git checkout with an upstream branch. The pull only updates the store;
host files change only through ``restore`` and ``sync``. Pull failures produce
a warning on stderr and the command continues with the local store. ``init``
and the global metadata options do not pull.

COMMANDS
--------

.. click:: dotfig.cli:cli
   :prog: dotfig
   :nested: full

FILES
-----

``$XDG_CONFIG_HOME/dotfig/config.toml``
    The configuration file. It contains the absolute ``root`` path and the
    optional ``diff_tool`` executable name. Run ``dotfig --config`` to print
    the effective path. On macOS the path is
    ``~/Library/Application Support/dotfig/config.toml``; on Windows it is
    ``%LOCALAPPDATA%\dotfig\config.toml``.

``$XDG_DATA_HOME/bash-completion/completions/dotfig.bash``
    The generated bash completion script, unless ``BASH_COMPLETION_USER_DIR``
    is set. When it is set, the script goes in the first non-empty entry's
    ``completions`` subdirectory. Run ``make install-completions`` to write it.

ENVIRONMENT
-----------

``XDG_CONFIG_HOME``
    Base directory for the config file.

``XDG_DATA_HOME``
    Base directory for the completion script. Falls back to
    ``~/.local/share``.

``BASH_COMPLETION_USER_DIR``
    Colon-separated bash-completion base directories. The first non-empty entry
    takes precedence over ``XDG_DATA_HOME``; scripts go in its ``completions``
    subdirectory.

``NO_COLOR``, ``FORCE_COLOR``, ``TERM``
    Control color in ``--color=auto`` mode. ``--color=always`` and
    ``--color=never`` override them.

NOTES
-----

Bash completions need bash 4.4 or newer. Automatic loading needs
bash-completion 2.18 or newer. macOS ships bash 3.2 as ``/bin/bash``; install
a newer bash, for example with ``brew install bash``. Zsh is not supported.

SEE ALSO
--------

The project home page: https://github.com/8cylinder/dotfig
