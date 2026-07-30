# -*- coding: utf-8 -*-
"""Point d'entrée du menu contextuel "Déplacer vers...".

Lancé par Kodi avec sys.listitem pointant sur le film sélectionné (voir
l'extension kodi.context.item dans addon.xml).
"""

import os
import sys

import xbmc
import xbmcaddon
import xbmcgui

ADDON = xbmcaddon.Addon()
ADDON_PATH = ADDON.getAddonInfo('path')
sys.path.insert(0, os.path.join(ADDON_PATH, 'resources', 'lib'))

import mover  # noqa: E402
import settings as addon_settings  # noqa: E402
import videodb  # noqa: E402

DIALOG = xbmcgui.Dialog()


def _(string_id, *args):
    text = ADDON.getLocalizedString(string_id)
    return text % args if args else text


def _current_relative_folder(current_dir, root):
    if not current_dir.startswith(root):
        return None
    return current_dir[len(root):].rstrip('/')


def _choose_destination(title, genres, current_dir, root, folders):
    if not folders:
        DIALOG.notification(ADDON.getAddonInfo('name'), _(30020), icon=xbmcgui.NOTIFICATION_WARNING)
        return None

    current_relative = _current_relative_folder(current_dir, root)

    if addon_settings.get_auto_suggest():
        suggestion = addon_settings.suggest_folder(genres)
        if suggestion and suggestion in folders and suggestion != current_relative:
            choice = DIALOG.yesno(
                heading=title,
                message=_(30017, suggestion),
                yeslabel=_(30018),
                nolabel=_(30019),
            )
            if choice:
                return suggestion
            # sinon, on continue vers la liste complète ci-dessous

    labels = [f + '  ✓' if f == current_relative else f for f in folders]
    index = DIALOG.select(_(30009, title), labels)
    if index == -1:
        return None
    return folders[index]


def main():
    listitem = sys.listitem
    tag = listitem.getVideoInfoTag()

    dbid = tag.getDbId()
    current_path = listitem.getPath()
    title = tag.getTitle() or current_path
    genres = tag.getGenres()

    if dbid is None or dbid <= 0 or not current_path:
        DIALOG.notification(ADDON.getAddonInfo('name'), _(30013), icon=xbmcgui.NOTIFICATION_ERROR)
        return

    root = addon_settings.get_root_folder()
    folders = addon_settings.get_folders()

    current_dir = current_path[:current_path.rfind('/') + 1]

    chosen_folder = _choose_destination(title, genres, current_dir, root, folders)
    if not chosen_folder:
        return

    dest_dir = root + chosen_folder + '/'

    if dest_dir == current_dir:
        DIALOG.notification(ADDON.getAddonInfo('name'), _(30012), icon=xbmcgui.NOTIFICATION_INFO)
        return

    if addon_settings.get_confirm():
        if not DIALOG.yesno(heading=title, message=_(30010, title, chosen_folder)):
            return

    related_files = mover.find_related_files(current_path)

    try:
        new_paths = mover.move_files(related_files, dest_dir)
    except mover.MoveError as e:
        xbmc.log('[context.movemovie] %s' % e, xbmc.LOGERROR)
        DIALOG.notification(ADDON.getAddonInfo('name'), '%s : %s' % (_(30014), e),
                             icon=xbmcgui.NOTIFICATION_ERROR, time=10000)
        return

    new_main_path = new_paths[0]
    old_filename = current_path[current_path.rfind('/') + 1:]
    new_filename = new_main_path[new_main_path.rfind('/') + 1:]
    art_path_map = dict(zip(related_files, new_paths))

    try:
        videodb.update_movie_path(dbid, current_dir, old_filename, dest_dir, new_filename, art_path_map)
        DIALOG.notification(ADDON.getAddonInfo('name'), _(30011), icon=xbmcgui.NOTIFICATION_INFO)
    except videodb.PathNotLibraryKnown:
        # Le fichier est déplacé sur le disque, mais ce dossier de destination
        # n'est pas encore connu de la bibliothèque Kodi : on ne déclenche
        # AUCUN scan ni scraping automatique (choix explicite). La fiche du
        # film reste donc en base avec l'ancien chemin ; un scan manuel de ce
        # dossier, fait par l'utilisateur quand il le souhaite, est nécessaire.
        DIALOG.notification(ADDON.getAddonInfo('name'), _(30016), icon=xbmcgui.NOTIFICATION_WARNING, time=10000)
    except videodb.VideoDbError as e:
        xbmc.log('[context.movemovie] %s' % e, xbmc.LOGERROR)
        DIALOG.notification(ADDON.getAddonInfo('name'), _(30015), icon=xbmcgui.NOTIFICATION_ERROR)
        return

    xbmc.executebuiltin('Container.Refresh')
    xbmc.log('[context.movemovie] %s -> %s' % (current_path, new_main_path), xbmc.LOGINFO)


if __name__ == '__main__':
    main()
