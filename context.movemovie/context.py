# -*- coding: utf-8 -*-
"""Entry point for the "Move to..." context menu action.

Launched by Kodi with sys.listitem pointing at the selected movie (see the
kodi.context.item extension in addon.xml).
"""

import os
import sys
from urllib.parse import urlparse, urlunparse

import xbmc
import xbmcaddon
import xbmcgui

ADDON = xbmcaddon.Addon()
ADDON_PATH = ADDON.getAddonInfo('path')
sys.path.insert(0, os.path.join(ADDON_PATH, 'resources', 'lib'))

import errors  # noqa: E402
import mover  # noqa: E402
import settings as addon_settings  # noqa: E402
import videodb  # noqa: E402

DIALOG = xbmcgui.Dialog()


def _(string_id, *args):
    text = ADDON.getLocalizedString(string_id)
    return text % args if args else text


def _root_and_category(current_dir):
    """Deduces (root_folder, current_subfolder_name) from the current
    movie — no setting to provide: the root is simply the parent folder of
    the category subfolder the movie is already in.
    E.g.: smb://NAS/Films/A voir/ -> (smb://NAS/Films/, 'A voir')

    Since the root is always derived from `current_dir` itself, it
    necessarily shares the same scheme/host — no risk of comparing or
    combining two different representations of the same SMB share (hostname
    vs IP:port), unlike when the root came from a separate setting.

    Returns (None, None) if `current_dir` has no usable parent folder (the
    movie would be directly at the share's root, with no category folder
    above it)."""
    parsed = urlparse(current_dir)
    segments = [s for s in parsed.path.split('/') if s]
    if len(segments) < 2:
        return None, None
    root_path = '/' + '/'.join(segments[:-1]) + '/'
    root = urlunparse((parsed.scheme, parsed.netloc, root_path, '', '', ''))
    return root, segments[-1]


def _movie_path(listitem, tag):
    """Address of the movie's file.

    When browsing folders, the selected item is the file itself. In the movie
    list and on the home screen, it's a library address
    (videodb://movies/titles/12), with no folder to deduce anything from:
    Kodi then gives the real file in the movie's info."""
    path = listitem.getPath()
    if path.startswith('videodb://'):
        path = tag.getFilenameAndPath()
    return path


def _is_disc(path):
    """True for a DVD or Blu-ray: the movie is a whole folder, whereas this
    addon only moves files named after the movie."""
    filename = path[path.rfind('/') + 1:].lower()
    return filename in ('', 'video_ts.ifo', 'index.bdmv', 'movieobject.bdmv')


def _choose_destination(title, current_relative, folders):
    if not folders:
        DIALOG.notification(ADDON.getAddonInfo('name'), _(30020), icon=xbmcgui.NOTIFICATION_WARNING)
        return None

    labels = [f + _(30022) if f == current_relative else f for f in folders]
    index = DIALOG.select(_(30009, title), labels)
    if index == -1:
        return None
    return folders[index]


def main():
    listitem = sys.listitem
    tag = listitem.getVideoInfoTag()

    dbid = tag.getDbId()
    current_path = _movie_path(listitem, tag)
    title = tag.getTitle() or current_path

    if dbid is None or dbid <= 0 or not current_path:
        DIALOG.notification(ADDON.getAddonInfo('name'), _(30013), icon=xbmcgui.NOTIFICATION_ERROR)
        return

    if _is_disc(current_path):
        DIALOG.ok(ADDON.getAddonInfo('name'), _(30026))
        return

    current_dir = current_path[:current_path.rfind('/') + 1]
    root, current_relative = _root_and_category(current_dir)

    if root is None:
        # The movie is directly at the share's root, with no category
        # folder above it: nothing to deduce a root from, so nothing to offer.
        xbmc.log('[context.movemovie] %s : pas de dossier de catégorie au-dessus, action ignorée' % current_dir,
                  xbmc.LOGINFO)
        DIALOG.ok(ADDON.getAddonInfo('name'), _(30021, current_dir))
        return

    folders = addon_settings.get_folders(root)

    chosen_folder = _choose_destination(title, current_relative, folders)
    if not chosen_folder:
        return

    dest_dir = root + chosen_folder + '/'

    if dest_dir == current_dir:
        DIALOG.notification(ADDON.getAddonInfo('name'), _(30012), icon=xbmcgui.NOTIFICATION_INFO)
        return

    if not DIALOG.yesno(heading=title, message=_(30010, title, chosen_folder)):
        return

    try:
        other_movie_filenames = videodb.get_other_movie_filenames(dbid)
    except videodb.VideoDbError as e:
        # If the database can't even be read, the movie's entry couldn't be
        # updated afterwards: stop before touching any file.
        xbmc.log('[context.movemovie] %s' % e, xbmc.LOGERROR)
        DIALOG.ok(ADDON.getAddonInfo('name'), _(30025, errors.localize(ADDON, e)))
        return

    related_files = mover.find_related_files(current_path, other_movie_filenames)

    try:
        new_paths = mover.move_files(related_files, dest_dir)
    except mover.MoveError as e:
        xbmc.log('[context.movemovie] %s' % e, xbmc.LOGERROR)
        # Persistent dialog (not a notification that disappears) to make
        # sure the failure and its exact reason are actually seen.
        DIALOG.ok(ADDON.getAddonInfo('name'), _(30014, errors.localize(ADDON, e)))
        return

    new_main_path = new_paths[0]
    old_filename = current_path[current_path.rfind('/') + 1:]
    new_filename = new_main_path[new_main_path.rfind('/') + 1:]
    art_path_map = dict(zip(related_files, new_paths))

    try:
        unmatched_art = videodb.update_movie_path(
            dbid, current_dir, old_filename, dest_dir, new_filename, art_path_map)
    except videodb.PathNotLibraryKnown:
        # The file is moved on disk, but this destination folder isn't yet
        # known to the Kodi library: no scan or scrape is triggered
        # automatically (deliberate choice). The movie's DB entry therefore
        # still has the old path; a manual scan of that folder, done by the
        # user whenever they want, is required. A dialog (not a plain
        # notification) so this case isn't missed: it's precisely the one
        # that looks like it happens silently.
        xbmc.log('[context.movemovie] %s : dossier de destination (%s) inconnu de la bibliothèque, DB non mise à jour'
                  % (current_path, dest_dir), xbmc.LOGWARNING)
        DIALOG.ok(ADDON.getAddonInfo('name'), _(30016, dest_dir))
    except Exception as e:
        # The database is unchanged (typically locked by Kodi): put the files
        # back, so that the entry still points to an existing file. Any
        # exception, not only VideoDbError: stopping here would leave the
        # files moved without their entry, and without any message.
        xbmc.log('[context.movemovie] fiche non mise à jour, fichiers remis en place : %s' % e, xbmc.LOGERROR)
        not_restored = mover.restore_files(list(zip(related_files, new_paths)))
        if not_restored:
            details = '[CR]'.join([errors.localize(ADDON, e), ''] + [dest for _src, dest in not_restored])
            xbmc.log('[context.movemovie] fichier(s) non remis en place : %s' % not_restored, xbmc.LOGERROR)
            DIALOG.ok(ADDON.getAddonInfo('name'), _(30015, details))
        else:
            DIALOG.ok(ADDON.getAddonInfo('name'), _(30025, errors.localize(ADDON, e)))
        return
    else:
        DIALOG.notification(ADDON.getAddonInfo('name'), _(30011), icon=xbmcgui.NOTIFICATION_INFO)
        if unmatched_art:
            # The move and the movie's DB update succeeded, but at least
            # one local poster/fanart could not be matched in the 'art'
            # table (it still points to the old path): worth reporting
            # precisely rather than implying a fully clean success.
            details = '[CR]'.join('%s[CR]-> %s' % (old, new) for old, new in unmatched_art)
            xbmc.log('[context.movemovie] jaquette(s)/fanart(s) non retrouvée(s) en base : %s' % unmatched_art,
                      xbmc.LOGWARNING)
            DIALOG.ok(ADDON.getAddonInfo('name'), _(30023, details))

        # The entry is complete: nothing to look up online. Kodi only has to
        # reread it. If that fails, the move is still valid, and the lists
        # catch up the next time Kodi starts.
        try:
            videodb.notify_kodi(dbid)
        except Exception as e:
            xbmc.log('[context.movemovie] listes de Kodi non actualisées : %s' % e, xbmc.LOGWARNING)

    xbmc.executebuiltin('Container.Refresh')
    xbmc.log('[context.movemovie] %s -> %s' % (current_path, new_main_path), xbmc.LOGINFO)


if __name__ == '__main__':
    main()
