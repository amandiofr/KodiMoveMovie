#!/usr/bin/env python3
"""Tests for the choice of the files that follow a movie (mover.py), and for
the match between the files really moved and the Kodi database (context.py +
videodb.py).

Runs outside Kodi: xbmc/xbmcvfs/xbmcgui/xbmcaddon are stubs, 'smb://NAS/' is a
temporary folder filled with empty files, and the video database is a small
SQLite file in that same folder. No real movie is ever touched.

    python3 test_mover.py
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import types
import unittest
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON_DIR = os.path.join(HERE, 'context.movemovie')
sys.path.insert(0, os.path.join(ADDON_DIR, 'resources', 'lib'))
sys.path.insert(0, ADDON_DIR)

NAS = 'smb://NAS/'
SRC = NAS + 'Films/A voir/'
DEST = NAS + 'Films/Science-Fiction/'
CACHE = 'special://temp/archive_cache/'

ALIEN = ['Alien.mkv', 'Alien.srt', 'Alien.fr.srt', 'Alien.nfo', 'Alien-poster.jpg', 'Alien-fanart.jpg']
ALIEN_3 = ['Alien-3.mkv', 'Alien-3.srt', 'Alien-3.fr.srt', 'Alien-3.nfo', 'Alien-3-poster.jpg', 'Alien-3-fanart.jpg']


class FakeKodi:
    """State shared by the stubs, reset before each test."""
    root = None
    dialogs = []
    requests = []
    announced = []
    refuse_update = False
    renames = []
    refuse_rename = staticmethod(lambda src, dest: False)


def _real(path):
    if path == 'special://database/':
        return FakeKodi.root
    if path.startswith(CACHE):
        return os.path.join(FakeKodi.root, 'cache', path[len(CACHE):])
    assert path.startswith(NAS), path
    return os.path.join(FakeKodi.root, *[s for s in path[len(NAS):].split('/') if s])


def _listdir(path):
    names = sorted(os.listdir(_real(path)))
    is_dir = {n: os.path.isdir(os.path.join(_real(path), n)) for n in names}
    return [n for n in names if is_dir[n]], [n for n in names if not is_dir[n]]


def _rename(src, dest):
    if FakeKodi.refuse_rename(src, dest):
        return False
    FakeKodi.renames.append((src, dest))
    os.rename(_real(src), _real(dest))
    return True


class _Dialog:
    def select(self, _heading, labels):
        return next(i for i, label in enumerate(labels) if label.startswith('Science-Fiction'))

    def yesno(self, heading, message):
        return True

    def ok(self, _heading, message):
        FakeKodi.dialogs.append(message)

    def notification(self, *_args, **_kwargs):
        pass


class _Addon:
    def getAddonInfo(self, key):
        return ADDON_DIR if key == 'path' else 'KodiMoveMovie'

    def getLocalizedString(self, string_id):
        # Number of %s expected by each message used here.
        return '#%d%s' % (string_id, {30009: ' %s', 30010: ' %s %s', 30021: ' %s', 30023: ' %s', 30014: ' %s', 30015: ' %s',
                                      30016: ' %s', 30025: ' %s', 30061: ' %s',
                                      30065: ' %s%s %s%s'}.get(string_id, ''))


def _json_rpc(payload):
    """Behaves like Kodi 21 (CVideoLibrary::SetMovieDetails, then
    CVideoDatabase::SetPlayCount): OnUpdate is only announced if the play
    count or the date of last play changes."""
    request = json.loads(payload)
    FakeKodi.requests.append(request['method'])
    if FakeKodi.refuse_update or request['method'] != 'VideoLibrary.SetMovieDetails':
        return json.dumps({'error': {'message': 'refused'}})
    params = request['params']
    conn = sqlite3.connect(os.path.join(FakeKodi.root, 'MyVideos131.db'), timeout=0)
    try:
        id_file, count, date = conn.execute(
            'SELECT idFile, playCount, lastPlayed FROM movie JOIN files USING (idFile) WHERE idMovie = ?',
            (params['movieid'],)).fetchall()[0]
        if params['lastplayed'] != (date or ''):
            conn.execute('UPDATE files SET playCount = ?, lastPlayed = ? WHERE idFile = ?',
                         (count or None, params['lastplayed'] or ('today' if count else None), id_file))
            conn.commit()
            FakeKodi.announced.append(params['movieid'])
    finally:
        conn.close()
    return json.dumps({'result': 'OK'})


def _install_stubs():
    def module(name, **attrs):
        stub = types.ModuleType(name)
        stub.__dict__.update(attrs)
        sys.modules[name] = stub

    module('xbmc', LOGINFO=0, LOGERROR=1, LOGWARNING=2, LOGDEBUG=3, log=lambda *a: None,
           executeJSONRPC=_json_rpc, executebuiltin=lambda *a: None)
    module('xbmcvfs', listdir=_listdir, rename=_rename, translatePath=_real, delete=lambda path: os.remove(_real(path)),
           exists=lambda path: os.path.exists(_real(path)))
    module('xbmcgui', Dialog=_Dialog, NOTIFICATION_INFO='i', NOTIFICATION_WARNING='w', NOTIFICATION_ERROR='e')
    module('xbmcaddon', Addon=_Addon)


_install_stubs()
import context  # noqa: E402
import mover  # noqa: E402


class TempNasTest(unittest.TestCase):
    def setUp(self):
        FakeKodi.root = tempfile.mkdtemp(prefix='kodimovemovie-')
        self.addCleanup(shutil.rmtree, FakeKodi.root)
        FakeKodi.dialogs = []
        FakeKodi.requests = []
        FakeKodi.announced = []
        FakeKodi.refuse_update = False
        FakeKodi.renames = []
        FakeKodi.refuse_rename = lambda src, dest: False
        os.makedirs(_real(SRC))
        os.makedirs(_real(DEST))
        os.makedirs(_real(CACHE))

    def create(self, *names, folder=SRC):
        for name in names:
            open(os.path.join(_real(folder), name), 'w').close()

    def files(self, folder):
        return sorted(os.listdir(_real(folder)))


class RelatedFilesTest(TempNasTest):
    """Which files follow the movie, from their names alone."""

    def related(self, main, *library_files):
        paths = mover.find_related_files(SRC + main, *([set(library_files)] if library_files else []))
        self.assertEqual(paths[0], SRC + main, 'the movie itself must come first')
        self.assertEqual(len(paths), len(set(paths)), 'no duplicate')
        return sorted(p[len(SRC):] for p in paths)

    def test_own_files_follow(self):
        self.create(*ALIEN)
        self.assertEqual(self.related('Alien.mkv'), sorted(ALIEN))

    def test_other_movie_and_its_files_stay(self):
        self.create(*ALIEN, *ALIEN_3)
        self.assertEqual(self.related('Alien.mkv'), sorted(ALIEN))

    def test_longer_name_does_not_take_the_shorter_one(self):
        self.create(*ALIEN, *ALIEN_3)
        self.assertEqual(self.related('Alien-3.mkv'), sorted(ALIEN_3))

    def test_other_movie_after_a_dot_stays(self):
        self.create(*ALIEN, 'Alien.Resurrection.1997.mkv', 'Alien.Resurrection.1997.fr.srt',
                    'Alien.Resurrection.1997-poster.jpg')
        self.assertEqual(self.related('Alien.mkv'), sorted(ALIEN))

    def test_other_movie_with_another_extension_or_case_stays(self):
        self.create(*ALIEN, 'Alien-3.AVI', 'Alien-3.srt', 'ALIEN-4.m2ts', 'Alien-4.srt', 'Alien-5.iso', 'Alien-5.nfo')
        self.assertEqual(self.related('Alien.mkv'), sorted(ALIEN))

    def test_trailer_follows_its_own_movie_only(self):
        trailer = ['Alien-trailer.mkv', 'Alien-trailer.srt']
        self.create(*ALIEN, *trailer, *ALIEN_3, 'Alien-3-trailer.mkv', 'Alien-3-trailer.srt')
        self.assertEqual(self.related('Alien.mkv'), sorted(ALIEN + trailer))
        self.assertEqual(self.related('Alien-3.mkv'),
                         sorted(ALIEN_3 + ['Alien-3-trailer.mkv', 'Alien-3-trailer.srt']))

    def test_extras_follow(self):
        extras = ['Alien-sample.mkv', 'Alien.trailer.mp4', 'Alien-trailer2.mkv', 'Alien-featurette.mkv']
        self.create(*ALIEN, *extras)
        self.assertEqual(self.related('Alien.mkv'), sorted(ALIEN + extras))

    def test_parts_follow(self):
        parts = ['Alien-cd2.mkv', 'Alien-cd2.srt', 'Alien-part2.mkv', 'Alien-part3.mkv']
        self.create(*ALIEN, *parts, 'Alien-3-part2.mkv', 'Alien-3.mkv')
        self.assertEqual(self.related('Alien.mkv'), sorted(ALIEN + parts))

    def test_part_that_is_its_own_library_movie_stays(self):
        self.create('Dune.mkv', 'Dune.srt', 'Dune-part2.mkv', 'Dune-part2.srt', 'Dune-part2-poster.jpg')
        self.assertEqual(self.related('Dune.mkv', 'dune-part2.mkv'), ['Dune.mkv', 'Dune.srt'])

    def test_same_name_with_another_extension(self):
        self.create(*ALIEN, 'Alien.mp4')
        self.assertEqual(self.related('Alien.mkv'), sorted(ALIEN + ['Alien.mp4']))
        self.assertEqual(self.related('Alien.mkv', 'Alien.mp4'), sorted(ALIEN))

    def test_name_conflict_renames_only_the_movie_batch(self):
        self.create(*ALIEN, *ALIEN_3)
        self.create('Alien.mkv', folder=DEST)
        mover.move_files(mover.find_related_files(SRC + 'Alien.mkv'), DEST)
        self.assertEqual(self.files(SRC), sorted(ALIEN_3))
        self.assertEqual(self.files(DEST), sorted(['Alien.mkv'] + [n.replace('Alien', 'Alien (1)') for n in ALIEN]))


class DatabaseTest(TempNasTest):
    """Runs the whole "Move to..." action against a small video database."""

    def setUp(self):
        super().setUp()
        self.db_path = os.path.join(FakeKodi.root, 'MyVideos131.db')
        self.sql('CREATE TABLE path (idPath INTEGER PRIMARY KEY, strPath TEXT, idParentPath INTEGER)')
        self.sql('CREATE TABLE files (idFile INTEGER PRIMARY KEY, idPath INTEGER, strFilename TEXT, '
                 'playCount INTEGER, lastPlayed TEXT)')
        self.sql('CREATE TABLE movie (idMovie INTEGER PRIMARY KEY, idFile INTEGER, c19 TEXT, c22 TEXT, c23 TEXT)')
        self.sql('CREATE TABLE art (art_id INTEGER PRIMARY KEY, media_id INTEGER, media_type TEXT, type TEXT, url TEXT)')
        self.sql('INSERT INTO path VALUES (1, ?, NULL), (2, ?, 1), (3, ?, 1)', NAS + 'Films/', SRC, DEST)

    def sql(self, query, *params):
        conn = sqlite3.connect(self.db_path)
        try:
            rows = conn.execute(query, params).fetchall()
            conn.commit()
            return rows
        finally:
            conn.close()

    def add_movie(self, dbid, filename, art=()):
        self.sql('INSERT INTO files (idFile, idPath, strFilename) VALUES (?, 2, ?)', dbid + 1000, filename)
        self.sql("INSERT INTO movie VALUES (?, ?, '', ?, '2')", dbid, dbid + 1000, SRC + filename)
        for art_type, name in art:
            self.sql("INSERT INTO art (media_id, media_type, type, url) VALUES (?, 'movie', ?, ?)",
                     dbid, art_type, 'image://' + quote(SRC + name, safe='') + '/')

    def move(self, dbid, filename, item_path=None):
        """`item_path`: address of the selected item, when it isn't the file."""
        tag = types.SimpleNamespace(getDbId=lambda: dbid, getTitle=lambda: filename,
                                    getFilenameAndPath=lambda: self.movie_path(dbid))
        sys.listitem = types.SimpleNamespace(getVideoInfoTag=lambda: tag,
                                             getPath=lambda: item_path or SRC + filename)
        context.main()

    def movie_path(self, dbid):
        return self.sql('SELECT strPath || strFilename FROM movie JOIN files USING (idFile) JOIN path USING (idPath) '
                        'WHERE idMovie = ?', dbid)[0][0]

    def art_urls(self, dbid):
        return [url for (url,) in self.sql('SELECT url FROM art WHERE media_id = ? ORDER BY art_id', dbid)]

    def add_thumb(self, dbid, url):
        self.sql("INSERT INTO art (media_id, media_type, type, url) VALUES (?, 'movie', 'thumb', ?)", dbid, url)

    def recognized_in_folder(self, id_path):
        """Movies Kodi recognizes when browsing this folder, the way it does
        it itself (CVideoDatabase::GetItemsForPath, then LoadVideoInfo)."""
        folder = self.sql('SELECT strPath FROM path WHERE idPath = ?', id_path)[0][0]
        on_disk = {folder + name for name in self.files(folder)}
        rows = self.sql('SELECT idMovie, c22 FROM movie WHERE c23 = ?', str(id_path))
        return sorted(dbid for dbid, base_path in rows if base_path in on_disk)

    def assert_database_matches_disk(self):
        for (dbid,) in self.sql('SELECT idMovie FROM movie'):
            self.assertTrue(os.path.exists(_real(self.movie_path(dbid))), self.movie_path(dbid))
        for (url,) in self.sql('SELECT url FROM art'):
            path = context.videodb._decode_art_url(url)
            self.assertTrue(os.path.exists(_real(path)), path)


class DatabaseMatchesDiskTest(DatabaseTest):
    """The database must describe the files really moved."""

    def test_only_the_chosen_movie_changes(self):
        self.create(*ALIEN, *ALIEN_3)
        self.add_movie(1, 'Alien.mkv', [('poster', 'Alien-poster.jpg'), ('fanart', 'Alien-fanart.jpg')])
        self.add_movie(3, 'Alien-3.mkv', [('poster', 'Alien-3-poster.jpg'), ('fanart', 'Alien-3-fanart.jpg')])
        art_3 = self.art_urls(3)

        self.move(1, 'Alien.mkv')

        self.assertEqual(self.files(DEST), sorted(ALIEN))
        self.assertEqual(self.files(SRC), sorted(ALIEN_3))
        self.assertEqual(self.movie_path(1), DEST + 'Alien.mkv')
        self.assertEqual(self.movie_path(3), SRC + 'Alien-3.mkv')
        self.assertEqual(self.art_urls(3), art_3)
        self.assert_database_matches_disk()
        self.assertEqual(FakeKodi.dialogs, [], 'no warning about a poster of the other movie')
        self.assertEqual(self.recognized_in_folder(2), [3])
        self.assertEqual(self.recognized_in_folder(3), [1])
        self.assertEqual(set(FakeKodi.requests), {'VideoLibrary.SetMovieDetails'}, 'nothing looked up online')

    def test_renamed_batch(self):
        self.create(*ALIEN, *ALIEN_3)
        self.create('Alien.mkv', folder=DEST)
        self.add_movie(1, 'Alien.mkv', [('poster', 'Alien-poster.jpg'), ('fanart', 'Alien-fanart.jpg')])
        self.add_movie(3, 'Alien-3.mkv', [('poster', 'Alien-3-poster.jpg')])

        self.move(1, 'Alien.mkv')

        self.assertEqual(self.movie_path(1), DEST + 'Alien (1).mkv')
        self.assertEqual(self.recognized_in_folder(3), [1])
        self.assertEqual(self.files(SRC), sorted(ALIEN_3))
        self.assert_database_matches_disk()

    def test_part_known_as_a_movie_stays_with_its_entry(self):
        self.create('Dune.mkv', 'Dune-part2.mkv', 'Dune-part2-poster.jpg', 'Dune-trailer.mkv')
        self.add_movie(1, 'Dune.mkv')
        self.add_movie(2, 'Dune-part2.mkv', [('poster', 'Dune-part2-poster.jpg')])

        self.move(1, 'Dune.mkv')

        self.assertEqual(self.files(DEST), ['Dune-trailer.mkv', 'Dune.mkv'])
        self.assertEqual(self.files(SRC), ['Dune-part2-poster.jpg', 'Dune-part2.mkv'])
        self.assert_database_matches_disk()

    def test_stacked_parts_of_another_entry_stay(self):
        self.create('Alien.mkv', 'Alien-cd1.avi', 'Alien-cd2.avi')
        self.add_movie(1, 'Alien.mkv')
        self.add_movie(2, 'stack://%sAlien-cd1.avi , %sAlien-cd2.avi' % (SRC, SRC))

        self.move(1, 'Alien.mkv')

        self.assertEqual(self.files(DEST), ['Alien.mkv'])
        self.assertEqual(self.files(SRC), ['Alien-cd1.avi', 'Alien-cd2.avi'])


class LibraryListTest(DatabaseTest):
    """In the movie list and on the home screen, the selected item has a
    library address (videodb://), not the address of its file."""

    LIBRARY_ITEM = 'videodb://movies/titles/1?xsp=%7b%22type%22%3a%22movies%22%7d'

    def test_moved_from_the_movie_list(self):
        self.create(*ALIEN)
        self.add_movie(1, 'Alien.mkv', [('poster', 'Alien-poster.jpg'), ('fanart', 'Alien-fanart.jpg')])

        self.move(1, 'Alien.mkv', self.LIBRARY_ITEM)

        self.assertEqual(FakeKodi.dialogs, [])
        self.assertEqual(self.files(DEST), sorted(ALIEN))
        self.assertEqual(self.files(SRC), [])
        self.assertEqual(self.recognized_in_folder(3), [1])
        self.assert_database_matches_disk()

    def test_entry_left_on_an_older_folder_is_repaired(self):
        self.create(*ALIEN)
        self.add_movie(1, 'Alien.mkv')
        self.sql("UPDATE movie SET c22 = ?, c23 = '1'", NAS + 'Films/Alien.mkv')

        self.move(1, 'Alien.mkv', self.LIBRARY_ITEM)

        self.assertEqual(self.recognized_in_folder(3), [1])

    def test_disc_is_refused(self):
        """A DVD is a whole folder: moving only its VIDEO_TS.IFO would break it."""
        self.create('VIDEO_TS.IFO', 'VTS_01_1.VOB')
        self.add_movie(1, 'VIDEO_TS.IFO')

        for item_path in (self.LIBRARY_ITEM, SRC + 'VIDEO_TS.IFO', SRC):
            FakeKodi.dialogs.clear()
            self.move(1, 'VIDEO_TS.IFO', item_path)

            self.assertEqual(self.files(SRC), ['VIDEO_TS.IFO', 'VTS_01_1.VOB'], item_path)
            self.assertEqual(self.files(DEST), [], item_path)
            self.assertEqual(len(FakeKodi.dialogs), 1, item_path)


class EntryStaysCompleteTest(DatabaseTest):
    """After the move, the entry must be right without any online refresh."""

    THUMB = 'image://video@smb%3a%2f%2fNAS%2fFilms%2f'

    def setUp(self):
        super().setUp()
        self.create('Alien.mkv', 'Alien.srt', 'Alien.nfo')
        self.add_movie(1, 'Alien.mkv')

    def play_state(self):
        return self.sql('SELECT playCount, lastPlayed FROM files WHERE idFile = 1001')[0]

    def test_video_thumb_is_written_like_kodi_does(self):
        self.add_thumb(1, self.THUMB + 'A%20voir%2fAlien.mkv/')
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.art_urls(1), [self.THUMB + 'Science-Fiction%2fAlien.mkv/'])

    def test_thumb_broken_by_an_older_version_is_repaired(self):
        self.add_thumb(1, 'image://video%40smb%3A%2F%2FNAS%2FFilms%2FA%20voir%2FAlien.mkv/')
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.art_urls(1), [self.THUMB + 'Science-Fiction%2fAlien.mkv/'])

    def test_online_poster_is_untouched(self):
        poster = 'https://image.tmdb.org/t/p/original/x.jpg'
        self.sql("INSERT INTO art (media_id, media_type, type, url) VALUES (1, 'movie', 'poster', ?)", poster)
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.art_urls(1), [poster])

    def test_path_left_behind_by_an_older_version_is_repaired(self):
        self.sql("UPDATE movie SET c22 = ?, c23 = '9'", NAS + 'Films/Drame/Alien.mkv')
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.recognized_in_folder(3), [1])

    def test_movie_in_its_own_folder(self):
        self.sql("UPDATE movie SET c22 = ?, c23 = '1'", SRC)
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.sql('SELECT c22, c23 FROM movie'), [(DEST, '1')])

    def test_unrecognized_path_column_is_left_alone(self):
        self.sql("UPDATE movie SET c22 = 'something else', c23 = 'x'")
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.sql('SELECT c22, c23 FROM movie'), [('something else', 'x')])
        self.assertEqual(self.movie_path(1), DEST + 'Alien.mkv')

    def test_local_trailer_follows_but_online_one_is_untouched(self):
        self.create('Alien-trailer.mkv')
        self.sql('UPDATE movie SET c19 = ?', SRC + 'Alien-trailer.mkv')
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.sql('SELECT c19 FROM movie'), [(DEST + 'Alien-trailer.mkv',)])

    def test_online_trailer_is_untouched(self):
        trailer = 'plugin://plugin.video.youtube/play/?video_id=abc'
        self.sql('UPDATE movie SET c19 = ?', trailer)
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.sql('SELECT c19 FROM movie'), [(trailer,)])

    def test_kodi_is_told_and_the_play_state_is_kept(self):
        for state in ((None, None), (1, '2026-12-27 22:57:28'), (None, '2026-12-27 22:57:28'),
                      (2, '2000-01-01 00:00:00')):
            with self.subTest(state=state):
                self.sql('UPDATE files SET playCount = ?, lastPlayed = ?', *state)
                FakeKodi.announced = []
                context.videodb.notify_kodi(1)
                self.assertEqual(FakeKodi.announced, [1, 1])
                self.assertEqual(self.play_state(), state)

    def test_watched_without_a_date_is_not_given_one(self):
        self.sql('UPDATE files SET playCount = 1')
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.play_state(), (1, None))

    def test_play_state_is_restored_if_kodi_stops_answering(self):
        self.sql("UPDATE files SET playCount = 1, lastPlayed = '2026-12-27 22:57:28'")
        original = context.videodb._set_last_played

        def fails_the_second_time(dbid, value):
            context.videodb._set_last_played = lambda *_args: False
            return original(dbid, value)

        self.addCleanup(setattr, context.videodb, '_set_last_played', original)
        context.videodb._set_last_played = fails_the_second_time
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.play_state(), (1, '2026-12-27 22:57:28'))

    def test_move_is_valid_even_if_kodi_refuses_the_update(self):
        FakeKodi.refuse_update = True
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.recognized_in_folder(3), [1])
        self.assertEqual(self.play_state(), (None, None))
        self.assertEqual(FakeKodi.dialogs, [])

    def test_only_video_lists_are_removed_from_the_cache(self):
        self.create('vdb-1.fi', 'sp-1.fi', '10025-1.fi', 'mdb-1.fi', '10502-1.fi', 'vdb-notes.txt', folder=CACHE)
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.files(CACHE), ['10502-1.fi', 'mdb-1.fi', 'vdb-notes.txt'])


class DatabaseFailureTest(DatabaseTest):
    """The entry can't be updated: the files must not stay moved without it."""

    def setUp(self):
        super().setUp()
        self.set_busy_timeout(50)
        self.create(*ALIEN, *ALIEN_3)
        self.add_movie(1, 'Alien.mkv', [('poster', 'Alien-poster.jpg'), ('fanart', 'Alien-fanart.jpg')])
        self.add_movie(3, 'Alien-3.mkv', [('poster', 'Alien-3-poster.jpg')])

    def set_busy_timeout(self, milliseconds):
        videodb = context.videodb
        self.addCleanup(setattr, videodb, '_BUSY_TIMEOUT_MS', videodb._BUSY_TIMEOUT_MS)
        videodb._BUSY_TIMEOUT_MS = milliseconds

    def lock(self, statement):
        """Another connection (Kodi itself) holds the database."""
        conn = sqlite3.connect(self.db_path, isolation_level=None, check_same_thread=False)
        self.addCleanup(conn.close)
        return conn, conn.execute(statement)

    def assert_nothing_changed(self, dest=()):
        self.assertEqual(self.files(SRC), sorted(ALIEN + ALIEN_3))
        self.assertEqual(self.files(DEST), sorted(dest))
        self.assertEqual(self.movie_path(1), SRC + 'Alien.mkv')
        self.assert_database_matches_disk()
        self.assertEqual(self.recognized_in_folder(2), [1, 3])
        self.assertEqual(FakeKodi.requests, [])

    def assert_single_dialog(self, string_id, *contents):
        self.assertEqual(len(FakeKodi.dialogs), 1, FakeKodi.dialogs)
        for text in ('#%d' % string_id,) + contents:
            self.assertIn(text, FakeKodi.dialogs[0])

    def test_locked_for_writing(self):
        conn, _ = self.lock('BEGIN IMMEDIATE')
        self.move(1, 'Alien.mkv')
        conn.execute('ROLLBACK')
        self.assert_nothing_changed()
        self.assert_single_dialog(30025, 'locked')

    def test_locked_for_reading_too(self):
        conn, _ = self.lock('BEGIN EXCLUSIVE')
        self.move(1, 'Alien.mkv')
        conn.execute('ROLLBACK')
        self.assert_nothing_changed()
        self.assert_single_dialog(30025, 'locked')
        self.assertEqual(FakeKodi.renames, [], 'no file is touched if the database cannot even be read')

    def test_commit_refused(self):
        # An unfinished read lets the transaction start, but not commit.
        conn, _cursor = self.lock('SELECT * FROM art')
        self.move(1, 'Alien.mkv')
        self.assertGreater(len(FakeKodi.renames), 0)
        conn.close()
        self.assert_nothing_changed()
        self.assert_single_dialog(30025, 'locked')

    def test_short_lock_is_waited_for(self):
        self.set_busy_timeout(5000)
        conn, _ = self.lock('BEGIN IMMEDIATE')
        timer = threading.Timer(0.3, conn.execute, ['ROLLBACK'])
        timer.start()
        self.move(1, 'Alien.mkv')
        timer.join()
        self.assertEqual(self.files(DEST), sorted(ALIEN))
        self.assertEqual(FakeKodi.dialogs, [])
        self.assert_database_matches_disk()

    def test_incremented_names_are_restored(self):
        self.create('Alien.mkv', folder=DEST)
        conn, _ = self.lock('BEGIN IMMEDIATE')
        self.move(1, 'Alien.mkv')
        conn.execute('ROLLBACK')
        self.assert_nothing_changed(dest=['Alien.mkv'])

    def test_entry_changed_meanwhile(self):
        self.sql("UPDATE files SET strFilename = 'Other.mkv' WHERE idFile = 1001")
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.files(SRC), sorted(ALIEN + ALIEN_3))
        self.assertEqual(self.files(DEST), [])
        self.assert_single_dialog(30025, 'Other.mkv')

    def test_unexpected_error(self):
        def broken(*_args):
            raise ValueError('unexpected')

        self.addCleanup(setattr, context.videodb, '_rewrite_art_url', context.videodb._rewrite_art_url)
        context.videodb._rewrite_art_url = broken
        self.move(1, 'Alien.mkv')
        self.assert_nothing_changed()
        self.assert_single_dialog(30025, 'unexpected')

    def test_file_that_cannot_be_restored_is_reported(self):
        FakeKodi.refuse_rename = lambda src, dest: src == DEST + 'Alien.nfo'
        conn, _ = self.lock('BEGIN IMMEDIATE')
        self.move(1, 'Alien.mkv')
        conn.execute('ROLLBACK')
        self.assertEqual(self.files(DEST), ['Alien.nfo'])
        self.assertEqual(self.files(SRC), sorted(set(ALIEN + ALIEN_3) - {'Alien.nfo'}))
        self.assert_single_dialog(30015, 'locked', DEST + 'Alien.nfo')
        self.assertNotIn('Alien.mkv', FakeKodi.dialogs[0])

    def test_unknown_destination_folder_still_moves(self):
        # Documented choice: the file is moved, the user scans the folder.
        self.sql('DELETE FROM path WHERE idPath = 3')
        self.move(1, 'Alien.mkv')
        self.assertEqual(self.files(DEST), sorted(ALIEN))
        self.assertEqual(self.movie_path(1), SRC + 'Alien.mkv')
        self.assert_single_dialog(30016, DEST)


if __name__ == '__main__':
    unittest.main()
