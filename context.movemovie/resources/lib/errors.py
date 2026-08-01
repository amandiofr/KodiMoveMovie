# -*- coding: utf-8 -*-
"""Maps the error codes raised by videodb.py/mover.py to localized string
ids, so those library modules never need to know about addon.xml string
ids or the current Kodi language."""

_STRING_IDS = {
    'db_not_found': 30060,
    'db_locked': 30061,
    'movie_not_found': 30062,
    'file_row_not_found': 30063,
    'path_row_not_found': 30064,
    'path_mismatch': 30065,
    'dest_not_found': 30066,
    'dest_conflict': 30067,
    'rename_failed': 30068,
}


def localize(addon, error):
    """Returns the localized detail message for `error` (a VideoDbError or
    MoveError carrying `.code`/`.params`), or str(error) if the code isn't
    recognized."""
    string_id = _STRING_IDS.get(getattr(error, 'code', None))
    if string_id is None:
        return str(error)
    text = addon.getLocalizedString(string_id)
    return text % error.params if error.params else text
