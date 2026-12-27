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

import re

import xbmcvfs

_VIDEO_EXTENSIONS = (
    '.mkv', '.mk3d', '.mp4', '.m4v', '.avi', '.divx', '.mov', '.qt', '.wmv', '.asf', '.mpg', '.mpeg', '.m2v',
    '.ts', '.m2ts', '.mts', '.m2t', '.tp', '.vob', '.iso', '.img', '.webm', '.flv', '.f4v', '.ogm', '.ogv',
    '.rm', '.rmvb', '.3gp', '.3g2', '.wtv', '.dvr-ms', '.strm',
)

# What may follow the movie's base name for a video that belongs to it: an
# extra ("-trailer", ".sample"...) or a part, written the way Kodi recognizes
# it when stacking ("-cd1", "-part2", "-disc a"...).
_COMPANION_VIDEO_SUFFIX = re.compile(
    r'[-.](?:(?:trailer|sample|behindthescenes|deleted(?:scene)?|featurette|interview)s?[-_. ]?\d*'
    r'|(?:cd|dvd|part|pt|dis[ck])[-_. ]*(?:\d+|[a-d]))',
    re.IGNORECASE)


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


def _is_named_after(filename, base):
    return filename.startswith((base + '.', base + '-'))


def find_related_files(main_path, other_movie_filenames=()):
    """Returns the list of files in the same folder that belong to the movie
    (e.g. Film.mkv, Film.nfo, Film.fr.srt, Film-poster.jpg), main file first.

    Sharing the beginning of the name isn't enough: "Alien-3.mkv" also starts
    with "Alien-" but is another movie, and "Alien-3.srt" or
    "Alien-3-poster.jpg" belong to it. So a video only follows if it is an
    extra or a part of this movie (see _COMPANION_VIDEO_SUFFIX); any other
    video stays, along with everything named after it.

    `other_movie_filenames` holds the files of this folder that have their own
    library entry (see videodb.get_other_movie_filenames). They always stay,
    even if named like a part ("Dune-part2.mkv"): only the entry of the chosen
    movie is updated, theirs would keep the old path."""
    directory, filename = _split(main_path)
    base = _basename_without_ext(filename)
    other_movies = {name.lower() for name in other_movie_filenames}

    _dirs, files = xbmcvfs.listdir(directory)
    related = [f for f in files if f != filename and _is_named_after(f, base)]

    # Compared in lowercase: "ALIEN-3.mkv" and "Alien-3.srt" go together, the
    # SMB share itself ignores case.
    lower_base = base.lower()
    for video in (f.lower() for f in files if f != filename):
        if not video.endswith(_VIDEO_EXTENSIONS) or not _is_named_after(video, lower_base):
            continue
        video_base = _basename_without_ext(video)
        suffix = video_base[len(lower_base):]  # empty if only the extension differs (Film.mp4)
        if video not in other_movies and (not suffix or _COMPANION_VIDEO_SUFFIX.fullmatch(suffix)):
            continue
        related = [f for f in related
                   if f.lower() != video and not (suffix and _is_named_after(f.lower(), video_base))]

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
        restore_files(moved)
        raise


def restore_files(moved):
    """Undoes a move: puts each file of `moved`, a list of (src, dest), back
    where it came from. Returns those that could not be put back (normally
    none), in the same format."""
    return [(src, dest) for src, dest in reversed(moved) if not xbmcvfs.rename(dest, src)]
