# -*- coding: utf-8 -*-
"""Lecture des paramètres de l'addon."""

import xbmcaddon

ADDON = xbmcaddon.Addon()


def get_root_folder():
    root = ADDON.getSettingString('root_folder').strip()
    if not root.endswith('/'):
        root += '/'
    return root


def get_folders():
    raw = ADDON.getSettingString('folders')
    return [f.strip() for f in raw.split('|') if f.strip()]


def get_confirm():
    return ADDON.getSettingBool('confirm')


def get_auto_suggest():
    return ADDON.getSettingBool('auto_suggest')


def get_genre_map():
    """Retourne {genre_kodi: nom_dossier} à partir du réglage 'Genre=Dossier;Genre=Dossier'."""
    raw = ADDON.getSettingString('genre_map')
    mapping = {}
    for pair in raw.split(';'):
        pair = pair.strip()
        if not pair or '=' not in pair:
            continue
        genre, folder = pair.split('=', 1)
        mapping[genre.strip()] = folder.strip()
    return mapping


def suggest_folder(genres):
    """Renvoie le premier dossier de la table de correspondance qui matche un des genres du film."""
    mapping = get_genre_map()
    for genre in genres or []:
        if genre in mapping:
            return mapping[genre]
    return None
