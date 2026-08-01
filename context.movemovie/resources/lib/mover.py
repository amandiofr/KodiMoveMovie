# -*- coding: utf-8 -*-
"""Physical move of a movie's files (video file + associated files).

The move is done exclusively via xbmcvfs.rename(): source and destination
are always on the same SMB share (same root folder, deduced from the
current movie by context.py), so it's a server-side metadata operation — no
data goes through the Kodi device, so it's near-instant even for a large
file.

If rename() fails, NO fallback to a copy is attempted (deliberate choice: a
multi-GB copy is much slower and isn't what the user wants) — the operation
stops and the exact error is passed back to the caller to display to the
user.
"""

import xbmcvfs


class MoveError(Exception):
    """`code` is a stable identifier the caller maps to a localized string
    (see resources/lib/errors.py); `params` holds the values to format it
    with."""

    def __init__(self, code, *params):
        super().__init__(code, *params)
        self.code = code
        self.params = params

    def __str__(self):
        return ' '.join([self.code] + [str(p) for p in self.params])


def _split(path):
    """Splits a Kodi path (always using '/') into (directory, filename)."""
    idx = path.rfind('/')
    return path[:idx + 1], path[idx + 1:]


def _basename_without_ext(filename):
    idx = filename.rfind('.')
    return filename if idx == -1 else filename[:idx]


def find_related_files(main_path):
    """Returns the list of files in the same folder sharing the same base
    name (e.g. Film.mkv, Film.nfo, Film-poster.jpg, Film-fanart.jpg)."""
    directory, filename = _split(main_path)
    base = _basename_without_ext(filename)

    dirs, files = xbmcvfs.listdir(directory)
    related = [f for f in files if f == filename or f.startswith(base + '.') or f.startswith(base + '-')]

    # The main file must come first and appear only once.
    if filename in related:
        related.remove(filename)
    return [directory + filename] + [directory + f for f in related]


def _resolve_conflict_free_names(file_paths, dest_dir):
    """Computes, for the whole batch, a set of destination names that don't
    conflict with anything in dest_dir. The main file's base name is
    incremented ("Film (1).mkv", "Film (2).mkv"...) until ALL files of the
    batch (video + .nfo + poster + fanart...) are free under that new base
    name — otherwise .nfo/poster could end up associated with a different
    base name than the video."""
    main_path = file_paths[0]
    _, main_filename = _split(main_path)
    original_base = _basename_without_ext(main_filename)

    # Suffix specific to each file: '.mkv', '.nfo', '-poster.jpg'...
    suffixes = []
    for path in file_paths:
        _, filename = _split(path)
        suffixes.append(filename[len(original_base):])

    candidate_base = original_base
    attempt = 0
    while True:
        candidate_names = [candidate_base + suffix for suffix in suffixes]
        if not any(xbmcvfs.exists(dest_dir + name) for name in candidate_names):
            return candidate_names
        attempt += 1
        candidate_base = '%s (%d)' % (original_base, attempt)


def move_files(file_paths, dest_dir):
    """Renames (xbmcvfs.rename) each file in file_paths to dest_dir. If a
    name already exists at the destination, the base name is incremented
    ("Film (1).mkv", ...) for the whole batch rather than giving up. If a
    rename() fails, NO copy is attempted: it rolls back (putting back the
    files already moved in this same batch) and raises MoveError with the
    exact reason.

    Returns the list of new paths (in the same order, names possibly
    incremented)."""
    if not dest_dir.endswith('/'):
        dest_dir += '/'

    if not xbmcvfs.exists(dest_dir):
        raise MoveError('dest_not_found', dest_dir)

    dest_names = _resolve_conflict_free_names(file_paths, dest_dir)

    moved = []  # (src, dest) already renamed successfully, for rollback if needed
    new_paths = []

    try:
        for src, dest_name in zip(file_paths, dest_names):
            dest = dest_dir + dest_name

            # Safety net: another process could have created this file
            # between the name resolution above and this rename.
            if xbmcvfs.exists(dest):
                raise MoveError('dest_conflict', dest)

            if not xbmcvfs.rename(src, dest):
                raise MoveError('rename_failed', src, dest)

            moved.append((src, dest))
            new_paths.append(dest)

        return new_paths

    except MoveError:
        for src, dest in reversed(moved):
            xbmcvfs.rename(dest, src)
        raise
