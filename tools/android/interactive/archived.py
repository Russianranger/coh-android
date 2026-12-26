"""Where the workflow files of the earlier development tracks are now.

Until 2026-12-25 they stood in .github/workflows. The release chain uses none
of them and 19 could start by themselves on a push to main, so they are kept,
inactive, in archive/workflows (archive/README.md).

The scripts and tests of those tracks still name a workflow by the path it had:
that name is part of what they pin, and of the record of each past run, so it
is not rewritten. Whoever opens the file asks here where it is now.
"""
from pathlib import Path

ARCHIVE = ('archive', 'workflows')


def located(path):
    """The file behind a repository path: the path itself, or the archived copy of a workflow that moved."""
    path = Path(path)
    if path.exists() or path.parent.name != 'workflows' or path.parent.parent.name != '.github':
        return path
    moved = path.parent.parent.parent.joinpath(*ARCHIVE, path.name)
    return moved if moved.exists() else path
