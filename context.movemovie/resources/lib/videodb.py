# -*- coding: utf-8 -*-
"""Direct update of the Kodi video database (MyVideosNNN.db) to reflect a
movie's new path WITHOUT triggering a new scrape.

There is no official JSON-RPC method to change a movie's file path
(VideoLibrary.SetMovieDetails has no 'file' parameter): this is the
approach documented by the Kodi wiki itself ("HOW-TO:Update SQL databases
when files move") and used by well-known addons like Database Cleaner. It
directly modifies the 'files' table (joined to 'path' by idPath), the two
path columns of 'movie' (c22 and c23), and 'art' for local artwork.

WARNING: this direct write is not backed up anywhere by this script. Back
up your database before first use (see README). On a SQLite lock (Kodi
writing at the same time), a few retries are attempted before giving up
cleanly.
"""

import glob
import json
import os
import re
import sqlite3
import time
from urllib.parse import unquote, urlparse

import xbmc
import xbmcvfs


# How long to wait for Kodi to release the database before giving up.
_BUSY_TIMEOUT_MS = 5000

# Lists kept on disk by Kodi: "vdb-" library, "sp-" smart playlists, "10025-"
# folders browsed in the video window (10025 is the id of that window).
_LISTING_CACHE_DIR = 'special://temp/archive_cache/'
_VIDEO_LISTING_PREFIXES = ('vdb-', 'sp-', '10025-')


class VideoDbError(Exception):
    """`code` is a stable identifier the caller maps to a localized string
    (see resources/lib/errors.py); `params` holds the values to format it
    with."""

    def __init__(self, code, *params):
        super().__init__(code, *params)
        self.code = code
        self.params = params

    def __str__(self):
        return ' '.join([self.code] + [str(p) for p in self.params])


class PathNotLibraryKnown(VideoDbError):
    """The destination folder has no row yet in the 'path' table."""

    def __init__(self, path):
        Exception.__init__(self, path)
        self.path = path


def _db_path():
    local_dir = xbmcvfs.translatePath('special://database/')
    candidates = glob.glob(os.path.join(local_dir, 'MyVideos*.db'))
    if not candidates:
        raise VideoDbError('db_not_found', local_dir)

    def version(path):
        m = re.search(r'MyVideos(\d+)\.db$', path)
        return int(m.group(1)) if m else -1

    return max(candidates, key=version)


def _connect(retries=5, delay=0.5):
    last_err = None
    for _ in range(retries):
        try:
            conn = sqlite3.connect(_db_path(), timeout=10)
            conn.execute('PRAGMA busy_timeout = %d' % _BUSY_TIMEOUT_MS)
            return conn
        except sqlite3.OperationalError as e:
            last_err = e
            time.sleep(delay)
    raise VideoDbError('db_locked', str(last_err))


def get_movie_file_info(dbid):
    """Returns (idFile, idPath, current_dir, filename) for this dbid, or raises VideoDbError."""
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute('SELECT idFile FROM movie WHERE idMovie = ?', (dbid,))
        row = cur.fetchone()
        if not row:
            raise VideoDbError('movie_not_found', dbid)
        id_file = row[0]

        cur.execute('SELECT idPath, strFilename FROM files WHERE idFile = ?', (id_file,))
        row = cur.fetchone()
        if not row:
            raise VideoDbError('file_row_not_found', id_file)
        id_path, filename = row

        cur.execute('SELECT strPath FROM path WHERE idPath = ?', (id_path,))
        row = cur.fetchone()
        if not row:
            raise VideoDbError('path_row_not_found', id_path)

        return id_file, id_path, row[0], filename
    finally:
        conn.close()


def get_other_movie_filenames(dbid):
    """Returns the set of filenames, in the folder of this movie, that belong
    to OTHER movies of the library. They have their own entry, which a move of
    this movie doesn't update: their files must stay where they are.

    Raises VideoDbError if the database can't be read."""
    conn = _connect()
    try:
        id_file, id_path, _current_dir, _filename = get_movie_file_info(dbid)
        rows = conn.execute(
            'SELECT files.strFilename FROM movie JOIN files ON files.idFile = movie.idFile '
            'WHERE files.idPath = ? AND files.idFile != ?', (id_path, id_file)).fetchall()
    except sqlite3.Error as e:
        raise VideoDbError('db_locked', str(e)) from e
    finally:
        conn.close()

    filenames = set()
    for (name,) in rows:
        if name.startswith('stack://'):
            # Movie in several parts: "stack://<path 1> , <path 2>", with the
            # commas of the paths themselves doubled.
            parts = name[len('stack://'):].split(' , ')
            filenames.update(part.rsplit('/', 1)[-1].replace(',,', ',') for part in parts)
        else:
            filenames.add(name)
    return filenames


def get_texture_cache_info(url):
    """Returns the raw Kodi texture cache dict (Textures13.db, via JSON-RPC
    Textures.GetTextures) for `url`, or None if there's no entry."""
    request = {
        'jsonrpc': '2.0', 'id': 1,
        'method': 'Textures.GetTextures',
        'params': {
            'filter': {'field': 'url', 'operator': 'is', 'value': url},
            'properties': ['url', 'cachedurl', 'lasthashcheck', 'imagehash'],
        },
    }
    response = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    textures = response.get('result', {}).get('textures', [])
    return textures[0] if textures else None


def _find_path_id(cur, current_id_path, new_dir):
    """Looks up the idPath of the destination folder `new_dir`, by finding
    it as a SIBLING of the movie's current folder (same `idParentPath` as
    `current_id_path`) in the 'path' table, by folder name only — never by
    comparing full paths.

    Kodi can register the same SMB share under several host representations
    (hostname vs IP:port) depending on when it was scanned; comparing full
    paths would also risk matching an orphaned duplicate of the same folder
    under a different representation, pointing the movie at that orphaned
    row (losing its recognition as a library movie). Looking only among the
    SIBLINGS of the current folder (same idParentPath, already consistent
    since it's managed by Kodi itself) avoids that risk."""
    cur.execute('SELECT idParentPath FROM path WHERE idPath = ?', (current_id_path,))
    row = cur.fetchone()
    if not row or row[0] is None:
        return None
    parent_id = row[0]

    segments = [s for s in urlparse(new_dir).path.split('/') if s]
    if not segments:
        return None
    target_name = segments[-1].lower()

    cur.execute('SELECT idPath, strPath FROM path WHERE idParentPath = ?', (parent_id,))
    for candidate_id, str_path in cur.fetchall():
        candidate_segments = [s for s in urlparse(str_path).path.split('/') if s]
        if candidate_segments and candidate_segments[-1].lower() == target_name:
            return candidate_id
    return None


_IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.tbn', '.gif')
_LOCAL_SCHEMES = ('smb://', 'nfs://', 'afp://', 'file://')
_UNENCODED = frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.!()')


def _decode_art_url(url):
    """Returns the decoded path referenced by an `art.url` value, whether
    it's the `image://<encoded path>/` format (used by Kodi for almost
    everything, even a local file) or a raw path."""
    if url.startswith('image://'):
        inner = url[len('image://'):]
        if inner.endswith('/'):
            inner = inner[:-1]
        return unquote(inner)
    return url


def _kodi_encode(text):
    """Encodes `text` exactly like Kodi's own CURL::Encode (lowercase
    hexadecimal, "-_.!()" kept as is): Kodi looks images up in its cache by
    comparing these strings."""
    return ''.join(chr(b) if chr(b) in _UNENCODED else '%%%02x' % b for b in text.encode('utf-8'))


def _rewrap_art_url(old_url, prefix, new_path):
    """Rebuilds an `art.url` value pointing to `new_path`, in the same
    format (encoded `image://` or raw path) as `old_url`.

    `prefix` (e.g. 'video@', see _split_special_prefix) must stay outside the
    encoding: with 'video%40' Kodi no longer sees a request to extract a
    thumbnail, and tries to open an address of type "video@smb", which fails."""
    if old_url.startswith('image://'):
        wrapped = 'image://' + prefix + _kodi_encode(new_path)
        return wrapped + '/' if old_url.endswith('/') else wrapped
    return prefix + new_path


def _split_special_prefix(decoded):
    """Splits off any Kodi special prefix (e.g. 'video@', which tells Kodi
    "extract a thumbnail from this video file" instead of "load this file as
    an image") from the real path that follows. Returns (prefix, real_path)
    — prefix is '' if there isn't one.

    Important distinction from a credential in an SMB URL
    (smb://user:pass@host/...): there, the '@' appears AFTER the scheme
    (which already contains '://'), whereas a Kodi special prefix appears
    BEFORE any scheme."""
    if '@' in decoded:
        maybe_prefix, rest = decoded.split('@', 1)
        if '://' not in maybe_prefix and rest:
            return maybe_prefix + '@', rest
    return '', decoded


def _is_local_path(path):
    """True if `path` looks like a local/network file path (smb://, nfs://,
    drive letter, absolute path...) rather than a remote web URL
    (http(s)://, online scraper) — a remote artwork entry is never
    'repaired', only local files whose reference a move may have broken."""
    return path.startswith(_LOCAL_SCHEMES) or path.startswith('/') or (len(path) > 1 and path[1] == ':')


def _rewrite_art_url(url, path_map):
    """Returns (new_url, matched_old_path) if `url` references a moved file
    (present in `path_map`), otherwise (None, None).

    The comparison is done by FILENAME only (last path segment), not full
    path: the 'art' table can record a local artwork entry under an SMB host
    representation different from the one used for the video file itself.
    Since the 'art' entries handled here are already filtered to this one
    movie (`media_id = dbid`), a filename match among the moved batch's
    files is reliable and won't confuse one file with another.

    IMPORTANT: a 'thumb' can be stored in the `video@<path>` format (asks
    Kodi to extract a thumbnail from the video, rather than loading `<path>`
    as an image — which would fail since it's a video file). This prefix is
    preserved when rebuilding the URL."""
    if url in path_map:
        return path_map[url], url

    basename_map = {old.rsplit('/', 1)[-1]: (old, new) for old, new in path_map.items()}

    decoded = _decode_art_url(url)
    prefix, _real_path = _split_special_prefix(decoded)
    basename = decoded.rsplit('/', 1)[-1]
    if basename in basename_map:
        old_path, new_path = basename_map[basename]
        return _rewrap_art_url(url, prefix, new_path), old_path

    return None, None


def _get_all_movies():
    """Returns [(idMovie, title, current_file_path), ...] for every movie in
    the library, via JSON-RPC rather than a direct SQL read of the generic
    c00..c23 columns of the 'movie' table (whose exact mapping depends on
    the Kodi schema version) — safer and more future-proof."""
    request = {
        'jsonrpc': '2.0', 'id': 1,
        'method': 'VideoLibrary.GetMovies',
        # Explicit limits: never rely on the JSON-RPC's default pagination
        # to be sure the whole library is covered.
        'params': {'properties': ['file'], 'limits': {'start': 0, 'end': 100000}},
    }
    response = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    movies = response.get('result', {}).get('movies', [])
    return [(m['movieid'], m.get('label', ''), m['file']) for m in movies]


def find_broken_local_art():
    """Scans every movie in the library and finds local 'art' entries
    (poster/fanart/etc.) whose referenced file no longer exists — typically
    when an associated file (poster/fanart) couldn't be moved along with the
    video.

    Modifies NOTHING. Returns a dict:
    {
        'movies_scanned': int,      # number of movies seen via JSON-RPC
        'total_art_rows': int,      # all 'art' entries (local + remote)
        'local_art_checked': int,   # local 'art' entries examined (remote excluded)
        'skipped_samples': [str, ...],  # sample of URLs classified as "not local"
        'broken': [ {'movie_title', 'art_id', 'art_type', 'old_url',
                     'candidate_path'}, ... ],
    }
    `candidate_path` is None if no file with the same name was found in the
    movie's current folder (needs manual handling). The counters and sample
    let you check what the scan actually saw (instead of wrongly assuming
    everything is fine if the local/remote detection doesn't recognize the
    real URL format)."""
    conn = _connect()
    try:
        cur = conn.cursor()
        movies_scanned = 0
        total_art_rows = 0
        local_art_checked = 0
        skipped_samples = []
        broken = []
        for movie_id, title, current_file in _get_all_movies():
            movies_scanned += 1
            current_dir = current_file[:current_file.rfind('/') + 1]

            cur.execute(
                "SELECT art_id, type, url FROM art WHERE media_id = ? AND media_type = 'movie'",
                (movie_id,)
            )
            for art_id, art_type, url in cur.fetchall():
                total_art_rows += 1
                decoded = _decode_art_url(url)
                _prefix, real_path = _split_special_prefix(decoded)
                if not _is_local_path(real_path):
                    if len(skipped_samples) < 10:
                        skipped_samples.append(url)
                    continue  # remote artwork (online scraper), not concerned

                local_art_checked += 1
                if xbmcvfs.exists(real_path):
                    continue  # file is still there, nothing to do

                basename = real_path.rsplit('/', 1)[-1]
                candidate = None
                _dirs, files = xbmcvfs.listdir(current_dir)
                if basename in files:
                    candidate = current_dir + basename

                broken.append({
                    'movie_title': title,
                    'art_id': art_id,
                    'art_type': art_type,
                    'old_url': url,
                    'candidate_path': candidate,
                })

        xbmc.log(
            ('[context.movemovie] repair scan: %d film(s), %d entree(s) art au total, '
             '%d locale(s) examinee(s), %d cassee(s)')
            % (movies_scanned, total_art_rows, local_art_checked, len(broken)), xbmc.LOGINFO)
        for sample in skipped_samples:
            xbmc.log('[context.movemovie] repair scan: url non reconnue comme locale : %s' % sample,
                      xbmc.LOGINFO)

        return {
            'movies_scanned': movies_scanned,
            'total_art_rows': total_art_rows,
            'local_art_checked': local_art_checked,
            'skipped_samples': skipped_samples,
            'broken': broken,
        }
    finally:
        conn.close()


def apply_art_repair(fixes):
    """Applies the repairs computed by find_broken_local_art() that have a
    `candidate_path` set (silently ignores the others). Returns the number
    of rows actually fixed.

    Preserves any Kodi special prefix (e.g. 'video@', see
    _split_special_prefix) present in the original URL — losing it would
    turn a valid 'thumb' into a broken reference."""
    applicable = [f for f in fixes if f['candidate_path']]
    if not applicable:
        return 0

    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute('BEGIN IMMEDIATE')
        for f in applicable:
            prefix, _real = _split_special_prefix(_decode_art_url(f['old_url']))
            new_url = _rewrap_art_url(f['old_url'], prefix, f['candidate_path'])
            cur.execute('UPDATE art SET url = ? WHERE art_id = ?', (new_url, f['art_id']))
        conn.commit()
        return len(applicable)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


_VIDEO_EXTENSIONS = ('.mkv', '.mp4', '.avi', '.mov', '.m4v', '.ts', '.wmv', '.mpg', '.mpeg', '.webm')


def find_local_video_thumbs():
    """Returns [(idMovie, title, art_id, raw_url), ...] for 'thumb' entries
    that reference the LOCAL video file itself directly (thumbnail
    extraction from the video, prefixed `video@...` or not).

    This kind of 'thumb' always takes priority over an otherwise valid
    'poster' when displaying, but the extraction itself isn't always
    successfully cached by Kodi — in that case Kodi shows neither the
    thumbnail (never cached) nor falls back to the poster. Removing them
    (see delete_local_video_thumbs) removes that ambiguity.

    Pure diagnostic, modifies nothing."""
    conn = _connect()
    try:
        cur = conn.cursor()
        results = []
        for movie_id, title, _current_file in _get_all_movies():
            cur.execute(
                "SELECT art_id, url FROM art WHERE media_id = ? AND media_type = 'movie' AND type = 'thumb'",
                (movie_id,)
            )
            for art_id, url in cur.fetchall():
                decoded = _decode_art_url(url)
                _prefix, real_path = _split_special_prefix(decoded)
                if _is_local_path(real_path) and real_path.lower().endswith(_VIDEO_EXTENSIONS):
                    results.append((movie_id, title, art_id, url))
        return results
    finally:
        conn.close()


def delete_local_video_thumbs(entries):
    """Deletes the 'art' rows returned by find_local_video_thumbs().
    Returns the number of rows deleted."""
    if not entries:
        return 0
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute('BEGIN IMMEDIATE')
        for _movie_id, _title, art_id, _url in entries:
            cur.execute('DELETE FROM art WHERE art_id = ?', (art_id,))
        conn.commit()
        return len(entries)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def find_movies_missing_poster():
    """Returns [(idMovie, title), ...] for movies that have NO 'poster' row
    at all in the 'art' table — not a broken reference, a complete absence.
    Pure diagnostic, modifies nothing.

    This typically happens when Kodi silently re-adds a movie (new idMovie):
    the new entry picks up title/plot/cast from the local NFO (fast, no
    network) but not the poster, which requires an online lookup — hence
    "everything except the poster" until an explicit refresh."""
    conn = _connect()
    try:
        cur = conn.cursor()
        results = []
        for movie_id, title, _current_file in _get_all_movies():
            cur.execute(
                "SELECT 1 FROM art WHERE media_id = ? AND media_type = 'movie' AND type = 'poster' LIMIT 1",
                (movie_id,)
            )
            if cur.fetchone() is None:
                results.append((movie_id, title))
        return results
    finally:
        conn.close()


def find_movies_needing_refresh():
    """Returns [(idMovie, title), ...] (deduplicated) for movies that
    probably need an online refresh for their poster to display correctly:
    - those with NO 'poster' row at all (see find_movies_missing_poster);
    - those whose local 'thumb' (video extraction) has NEVER been cached by
      Kodi (Textures13.db): this 'thumb' takes priority over an otherwise
      valid 'poster', so as long as it isn't cached, Kodi displays neither.
      Only a genuine online refresh (RefreshMovie) reliably fixes this case.

    Pure diagnostic, modifies nothing."""
    missing_poster = find_movies_missing_poster()
    seen_ids = {movie_id for movie_id, _title in missing_poster}

    uncached_thumb_movies = []
    for movie_id, title, _art_id, url in find_local_video_thumbs():
        if movie_id in seen_ids:
            continue
        if get_texture_cache_info(url) is None:
            uncached_thumb_movies.append((movie_id, title))
            seen_ids.add(movie_id)

    return missing_poster + uncached_thumb_movies


def refresh_movies(movie_ids, progress_callback=None):
    """Triggers an online refresh (JSON-RPC VideoLibrary.RefreshMovie, the
    equivalent of "Refresh" in the UI) for each idMovie in `movie_ids`.
    Requires an internet connection and can take a while (one network call
    per movie).

    `progress_callback(index, total, title)`, if given, is called before
    each movie so the caller can show progress / offer cancellation.

    Returns (success_count, [(title, error_message), ...])."""
    successes = 0
    failures = []
    total = len(movie_ids)
    for index, (movie_id, title) in enumerate(movie_ids):
        if progress_callback is not None and progress_callback(index, total, title):
            break  # caller requested cancellation

        request = {
            'jsonrpc': '2.0', 'id': 1,
            'method': 'VideoLibrary.RefreshMovie',
            'params': {'movieid': movie_id, 'ignorenfo': False},
        }
        response = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
        if 'error' in response:
            failures.append((title, response['error'].get('message', 'erreur inconnue')))
        else:
            successes += 1
    return successes, failures


def _update_movie_columns(cur, dbid, old_dir, old_filename, new_id_path, new_filename, art_path_map):
    """Updates the paths stored in the 'movie' row itself: c22 (path of the
    movie), c23 (idPath of the folder containing it) and c19 (trailer, when it
    is a local file that followed the movie).

    c22 and c23 are what Kodi uses to recognize a file as a library movie when
    browsing a folder (CVideoDatabase::GetItemsForPath). Left on the old
    folder, the movie shows there without its poster nor its information."""
    cur.execute('SELECT c19, c22 FROM movie WHERE idMovie = ?', (dbid,))
    trailer, base_path = (value or '' for value in cur.fetchone())
    cur.execute('SELECT strPath, idParentPath FROM path WHERE idPath = ?', (new_id_path,))
    new_dir, new_parent_id = cur.fetchone()

    # Compared by filename: a previous move by an older version of this addon
    # may have left c22 on yet another folder.
    if base_path.rsplit('/', 1)[-1] == old_filename:
        cur.execute('UPDATE movie SET c22 = ?, c23 = ? WHERE idMovie = ?',
                    (new_dir + new_filename, str(new_id_path), dbid))
    elif base_path == old_dir:
        # Source configured with "movies are in separate folders".
        cur.execute('UPDATE movie SET c22 = ?, c23 = ? WHERE idMovie = ?', (new_dir, str(new_parent_id), dbid))

    if _is_local_path(trailer):
        new_trailer, _matched = _rewrite_art_url(trailer, art_path_map)
        if new_trailer is not None:
            cur.execute('UPDATE movie SET c19 = ? WHERE idMovie = ?', (new_trailer, dbid))


def _clear_listing_cache():
    """Deletes the video lists Kodi keeps on disk (library lists, smart
    playlists, folders of the video window): they still hold the old path.
    Kodi does the same itself (CUtil::DeleteVideoDatabaseDirectoryCache)."""
    _dirs, files = xbmcvfs.listdir(_LISTING_CACHE_DIR)
    for name in files:
        if name.startswith(_VIDEO_LISTING_PREFIXES) and name.endswith('.fi'):
            xbmcvfs.delete(_LISTING_CACHE_DIR + name)


def _set_last_played(dbid, value):
    """Returns True if Kodi accepted the change."""
    request = {
        'jsonrpc': '2.0', 'id': 1,
        'method': 'VideoLibrary.SetMovieDetails',
        'params': {'movieid': dbid, 'lastplayed': value},
    }
    return 'error' not in json.loads(xbmc.executeJSONRPC(json.dumps(request)))


def notify_kodi(dbid):
    """Makes Kodi reread the entry of this movie, entirely locally: nothing is
    looked up online and the entry isn't recreated.

    Kodi can't know that its database was modified by SQL: its home screen
    would keep offering the old path. It only rereads its lists after an
    OnUpdate announcement, which SetMovieDetails sends if the play count or the
    date of last play changes. So that date is changed, then put back."""
    _clear_listing_cache()

    conn = _connect()
    try:
        query = 'SELECT files.idFile, playCount, lastPlayed FROM movie JOIN files USING (idFile) WHERE idMovie = ?'
        # fetchall: an unfinished read would keep Kodi from writing.
        state = conn.execute(query, (dbid,)).fetchall()
        id_file, play_count, last_played = state[0]
        if play_count and not last_played:
            # Kodi would replace the missing date with today's.
            return

        temporary = '2000-01-01 00:00:00' if last_played != '2000-01-01 00:00:00' else '2000-01-01 00:00:01'
        try:
            if _set_last_played(dbid, temporary):
                _set_last_played(dbid, last_played or '')
        finally:
            if conn.execute(query, (dbid,)).fetchall() != state:
                conn.execute('UPDATE files SET playCount = ?, lastPlayed = ? WHERE idFile = ?',
                             (play_count, last_played, id_file))
                conn.commit()
    except sqlite3.Error as e:
        raise VideoDbError('db_locked', str(e)) from e
    finally:
        conn.close()


def update_movie_path(dbid, old_dir, old_filename, new_dir, new_filename, art_path_map):
    """Applies the move from old_dir to new_dir to the database for this
    movie, along with any rename (old_filename -> new_filename, when the
    name had to be incremented to avoid a conflict at the destination).

    art_path_map maps each file of the batch (video + .nfo + poster +
    fanart...)'s full path BEFORE the move to its full path AFTER the move;
    it's used to fix 'art.url' entries that point to a local file exactly
    (exact comparison, no prefix), so that image://, thumb:// references
    coming from Kodi's own cache are never touched.

    Only works if new_dir already has a row in the 'path' table (i.e. Kodi
    has already scanned that folder at least once, even empty, since it's a
    subfolder of the already-configured video source). If not, raises
    PathNotLibraryKnown rather than blindly creating a row: 'path''s other
    columns (parent, content, scraper) are managed by Kodi and a malformed
    row could disrupt the next scan.

    Whatever the exception raised, the database is left unchanged: the
    caller can then put the files back.
    """
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute('BEGIN IMMEDIATE')

        id_file, id_path, current_dir, current_filename = get_movie_file_info(dbid)
        if current_dir != old_dir or current_filename != old_filename:
            # The movie's path changed in the meantime (another move, a scan...).
            raise VideoDbError('path_mismatch', current_dir, current_filename, old_dir, old_filename)

        new_id_path = _find_path_id(cur, id_path, new_dir)
        if new_id_path is None:
            raise PathNotLibraryKnown(new_dir)

        cur.execute(
            'UPDATE files SET idPath = ?, strFilename = ? WHERE idFile = ?',
            (new_id_path, new_filename, id_file)
        )
        _update_movie_columns(cur, dbid, old_dir, old_filename, new_id_path, new_filename, art_path_map)

        cur.execute(
            "SELECT art_id, url FROM art WHERE media_id = ? AND media_type = 'movie'",
            (dbid,)
        )
        matched_old_paths = set()
        for art_id, url in cur.fetchall():
            new_url, matched_old = _rewrite_art_url(url, art_path_map)
            if new_url is not None:
                cur.execute('UPDATE art SET url = ? WHERE art_id = ?', (new_url, art_id))
                matched_old_paths.add(matched_old)

        # Image files in the moved batch (poster/fanart...) for which no
        # 'art' row could be fixed: the movie's entry will still point to
        # the old location for these specific images, without the overall
        # update (considered successful) reporting it otherwise. The caller
        # informs the user with source/destination.
        unmatched_art = [
            (old, new) for old, new in art_path_map.items()
            if old.lower().endswith(_IMAGE_EXTENSIONS) and old not in matched_old_paths
        ]

        conn.commit()
        return unmatched_art
    except sqlite3.Error as e:
        conn.rollback()
        raise VideoDbError('db_locked', str(e)) from e
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
