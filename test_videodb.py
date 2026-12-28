#!/usr/bin/env python3
"""Test sandbox for resources/lib/videodb.py, outside a real Kodi
environment (stubs for xbmc/xbmcvfs). Rewritten and rerun whenever a test is
needed, rather than pasting a different inline script each time - a single
stable command to allow."""
import sys
import types
import json
import sqlite3

sys.path.insert(0, 'context.movemovie/resources/lib')


class NoCloseConn:
    def __init__(self, conn):
        self._conn = conn

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def close(self):
        pass


def make_xbmcvfs_stub(exists_map=None, listdir_map=None):
    stub = types.ModuleType('xbmcvfs')
    stub.translatePath = lambda p: p
    stub.exists = lambda p: (exists_map or {}).get(p, False)
    stub.listdir = lambda d: ([], sorted((listdir_map or {}).get(d, set())))
    return stub


def make_xbmc_stub(rpc_handler):
    stub = types.ModuleType('xbmc')
    # Deliberate indirection: once `import xbmc` has run in videodb.py, that
    # module stays the SAME object for the whole test — reassigning
    # sys.modules['xbmc'] afterwards has no effect on videodb.xbmc. Mutating
    # rpc_handler_holder[0] instead always works, since executeJSONRPC is an
    # indirect call through this list.
    rpc_handler_holder = [rpc_handler]
    stub.executeJSONRPC = lambda payload: rpc_handler_holder[0](payload)
    stub.set_rpc_handler = lambda handler: rpc_handler_holder.__setitem__(0, handler)
    stub.LOGINFO = 0
    stub.LOGERROR = 1
    stub.LOGWARNING = 2
    stub.LOGDEBUG = 3
    stub.log = lambda *a, **k: None
    return stub


def main():
    sys.modules['xbmcvfs'] = make_xbmcvfs_stub()
    sys.modules['xbmc'] = make_xbmc_stub(lambda payload: json.dumps({}))

    import videodb  # noqa: E402

    # --- Test 1: _split_special_prefix ---
    assert videodb._split_special_prefix('video@smb://host/Share/Film.mkv') == ('video@', 'smb://host/Share/Film.mkv')
    assert videodb._split_special_prefix('smb://user:pass@host/Share/Film.mkv') == \
        ('', 'smb://user:pass@host/Share/Film.mkv')
    assert videodb._split_special_prefix('smb://host/Share/Film.mkv') == ('', 'smb://host/Share/Film.mkv')
    print('_split_special_prefix: OK')

    # --- Test 2: _rewrite_art_url preserves the video@ prefix on rewrap ---
    old_thumb = 'image://' + __import__('urllib.parse', fromlist=['quote']).quote(
        'video@smb://192.0.2.10:445/Share/Films/Animes/200 Wolf 2024.mkv', safe='') + '/'
    path_map = {
        'smb://192.0.2.10:445/Share/Films/Animes/A voir/200 Wolf 2024.mkv':
            'smb://192.0.2.10:445/Share/Films/Animes/200 Wolf 2024.mkv',
    }
    new_url, matched = videodb._rewrite_art_url(old_thumb, path_map)
    print('rewritten thumb url:', new_url)
    assert new_url == ('image://video@smb%3a%2f%2f192.0.2.10%3a445%2fShare%2fFilms%2fAnimes%2f'
                       '200%20Wolf%202024.mkv/'), 'same writing as Kodi, video@ outside the encoding'
    print('_rewrite_art_url prefix preservation: OK')

    # --- Test 3: find_local_video_thumbs / delete_local_video_thumbs ---
    conn = sqlite3.connect(':memory:')
    conn.executescript('''
        CREATE TABLE path (idPath INTEGER PRIMARY KEY, strPath TEXT, idParentPath INTEGER);
        CREATE TABLE files (idFile INTEGER PRIMARY KEY, idPath INTEGER, strFilename TEXT);
        CREATE TABLE movie (idMovie INTEGER PRIMARY KEY, idFile INTEGER);
        CREATE TABLE art (art_id INTEGER PRIMARY KEY, media_id INTEGER, media_type TEXT, type TEXT, url TEXT);
    ''')
    # A malformed thumb (no video@ prefix) AND an already well-formed one:
    # BOTH must be found and deleted (regardless of the prefix).
    conn.execute("INSERT INTO art (media_id, media_type, type, url) VALUES "
                 "(100, 'movie', 'thumb', 'image://smb%3A%2F%2FNAS%2FAnimes%2F200%20Wolf.mkv/')")
    conn.execute("INSERT INTO art (media_id, media_type, type, url) VALUES "
                 "(101, 'movie', 'thumb', 'image://video%40smb%3A%2F%2FNAS%2FAnimes%2FBugs.mkv/')")
    conn.execute("INSERT INTO art (media_id, media_type, type, url) VALUES "
                 "(100, 'movie', 'poster', 'https://image.tmdb.org/t/p/original/x.jpg')")
    conn.commit()

    FAKE_MOVIES = {'result': {'movies': [
        {'movieid': 100, 'label': '200 Wolf', 'file': 'smb://NAS/Animes/200 Wolf.mkv'},
        {'movieid': 101, 'label': 'Bugs', 'file': 'smb://NAS/Animes/Bugs.mkv'},
    ]}}
    sys.modules['xbmc'].set_rpc_handler(lambda payload: json.dumps(FAKE_MOVIES))
    videodb._connect = lambda retries=5, delay=0.5: NoCloseConn(conn)

    found = videodb.find_local_video_thumbs()
    print('local video thumbs found:', found)
    assert len(found) == 2, 'both the malformed thumb AND the already-video@ thumb must be found'

    deleted = videodb.delete_local_video_thumbs(found)
    print('deleted count:', deleted)
    assert deleted == 2

    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM art WHERE type = 'thumb'")
    assert cur.fetchone()[0] == 0, 'both thumb rows must be gone'
    cur.execute("SELECT COUNT(*) FROM art WHERE type = 'poster'")
    assert cur.fetchone()[0] == 1, 'the poster must never be touched'

    # Re-running the scan should now find nothing left.
    assert videodb.find_local_video_thumbs() == []
    print('find_local_video_thumbs / delete_local_video_thumbs: OK')

    # --- Test 4: find_movies_needing_refresh combines both signals, deduped ---
    conn2 = sqlite3.connect(':memory:')
    conn2.executescript('''
        CREATE TABLE art (art_id INTEGER PRIMARY KEY, media_id INTEGER, media_type TEXT, type TEXT, url TEXT);
    ''')
    # 200: no poster at all (missing-poster case).
    conn2.execute("INSERT INTO art (media_id, media_type, type, url) VALUES "
                  "(200, 'movie', 'fanart', 'https://assets.fanart.tv/x.jpg')")
    # 201: has a poster, but its local video-thumb was never cached (broken case).
    conn2.execute("INSERT INTO art (media_id, media_type, type, url) VALUES "
                  "(201, 'movie', 'poster', 'https://image.tmdb.org/t/p/original/ok.jpg')")
    conn2.execute("INSERT INTO art (media_id, media_type, type, url) VALUES "
                  "(201, 'movie', 'thumb', 'image://video%40smb%3A%2F%2FNAS%2Fbroken.mkv/')")
    # 202: has a poster AND its video-thumb IS cached (genuinely fine, must not appear).
    conn2.execute("INSERT INTO art (media_id, media_type, type, url) VALUES "
                  "(202, 'movie', 'poster', 'https://image.tmdb.org/t/p/original/fine.jpg')")
    conn2.execute("INSERT INTO art (media_id, media_type, type, url) VALUES "
                  "(202, 'movie', 'thumb', 'image://video%40smb%3A%2F%2FNAS%2Ffine.mkv/')")
    conn2.commit()

    FAKE_MOVIES_2 = {'result': {'movies': [
        {'movieid': 200, 'label': 'NoPoster', 'file': 'smb://NAS/nopos.mkv'},
        {'movieid': 201, 'label': 'BrokenThumb', 'file': 'smb://NAS/broken.mkv'},
        {'movieid': 202, 'label': 'AllFine', 'file': 'smb://NAS/fine.mkv'},
    ]}}

    def rpc2(payload):
        req = json.loads(payload)
        if req['method'] == 'VideoLibrary.GetMovies':
            return json.dumps(FAKE_MOVIES_2)
        if req['method'] == 'Textures.GetTextures':
            url = req['params']['filter']['value']
            if 'fine.mkv' in url:
                return json.dumps({'result': {'textures': [{'url': url, 'cachedurl': 'x.jpg'}]}})
            return json.dumps({'result': {'textures': []}})
        return json.dumps({})

    sys.modules['xbmc'].set_rpc_handler(rpc2)
    videodb._connect = lambda retries=5, delay=0.5: NoCloseConn(conn2)

    needing_refresh = videodb.find_movies_needing_refresh()
    print('needing refresh:', needing_refresh)
    ids = {m[0] for m in needing_refresh}
    assert ids == {200, 201}, 'only 200 (no poster) and 201 (thumb never cached) should come out'
    assert len(needing_refresh) == 2, 'no duplicate'
    print('find_movies_needing_refresh: OK')

    # --- Test 5: errors.localize() maps a VideoDbError's code to the
    # matching localized string and formats it with its params ---
    import errors
    import mover

    class FakeAddon:
        def getLocalizedString(self, string_id):
            return {30066: 'The destination folder does not exist: %s'}[string_id]

    err = mover.MoveError('dest_not_found', 'smb://NAS/Films/Cible/')
    localized = errors.localize(FakeAddon(), err)
    assert localized == 'The destination folder does not exist: smb://NAS/Films/Cible/'
    print('errors.localize: OK')

    # Unknown code falls back to str(error) instead of raising.
    unknown = videodb.VideoDbError('not_a_real_code', 42)
    assert errors.localize(FakeAddon(), unknown) == str(unknown)
    print('errors.localize unknown code fallback: OK')

    print('ALL TESTS PASSED')


if __name__ == '__main__':
    main()
