# -*- coding: utf-8 -*-
"""Mise à jour directe de la base vidéo Kodi (MyVideosNNN.db) pour refléter
le nouveau chemin d'un film SANS déclencher de nouveau scraping.

Il n'existe aucune méthode JSON-RPC officielle pour changer le chemin d'un
film (VideoLibrary.SetMovieDetails n'a pas de paramètre 'file') : c'est
l'approche documentée par le wiki Kodi lui-même ("HOW-TO:Update SQL
databases when files move") et utilisée par des addons connus comme
Database Cleaner. Cette approche modifie directement les tables 'path' et
'files', jointes par idPath, et 'art' pour les jaquettes/fanarts locaux.

ATTENTION : cette écriture directe est backupée nulle part par ce script.
Faites une sauvegarde de votre base avant la première utilisation (voir
README). En cas de verrou SQLite (Kodi qui écrit en même temps), quelques
tentatives sont faites avant d'abandonner proprement.
"""

import glob
import os
import re
import sqlite3
import time

import xbmcvfs


class VideoDbError(Exception):
    pass


class PathNotLibraryKnown(VideoDbError):
    """Le dossier de destination n'a pas encore de ligne dans la table 'path'."""


def _db_path():
    local_dir = xbmcvfs.translatePath('special://database/')
    candidates = glob.glob(os.path.join(local_dir, 'MyVideos*.db'))
    if not candidates:
        raise VideoDbError('Aucun fichier MyVideosNNN.db trouvé dans %s' % local_dir)

    def version(path):
        m = re.search(r'MyVideos(\d+)\.db$', path)
        return int(m.group(1)) if m else -1

    return max(candidates, key=version)


def _connect(retries=5, delay=0.5):
    last_err = None
    for _ in range(retries):
        try:
            conn = sqlite3.connect(_db_path(), timeout=10)
            conn.execute('PRAGMA busy_timeout = 5000')
            return conn
        except sqlite3.OperationalError as e:
            last_err = e
            time.sleep(delay)
    raise VideoDbError('Base vidéo verrouillée, abandon : %s' % last_err)


def get_movie_file_info(dbid):
    """Renvoie (idFile, idPath, current_dir, filename) pour ce dbid, ou lève VideoDbError."""
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute('SELECT idFile FROM movie WHERE idMovie = ?', (dbid,))
        row = cur.fetchone()
        if not row:
            raise VideoDbError('Film introuvable en base (idMovie=%s)' % dbid)
        id_file = row[0]

        cur.execute('SELECT idPath, strFilename FROM files WHERE idFile = ?', (id_file,))
        row = cur.fetchone()
        if not row:
            raise VideoDbError('Fichier introuvable en base (idFile=%s)' % id_file)
        id_path, filename = row

        cur.execute('SELECT strPath FROM path WHERE idPath = ?', (id_path,))
        row = cur.fetchone()
        if not row:
            raise VideoDbError('Chemin introuvable en base (idPath=%s)' % id_path)

        return id_file, id_path, row[0], filename
    finally:
        conn.close()


def _find_path_id(cur, directory):
    cur.execute('SELECT idPath FROM path WHERE strPath = ?', (directory,))
    row = cur.fetchone()
    return row[0] if row else None


def update_movie_path(dbid, old_dir, old_filename, new_dir, new_filename, art_path_map):
    """Répercute en base le déplacement de old_dir vers new_dir pour ce film,
    et un éventuel renommage (old_filename -> new_filename, quand le nom a dû
    être incrémenté pour éviter un conflit à la destination).

    art_path_map associe le chemin complet AVANT déplacement de chaque
    fichier du lot (vidéo + .nfo + poster + fanart...) à son chemin complet
    APRÈS déplacement ; il sert à corriger les 'art.url' qui pointent vers un
    fichier local exactement (comparaison exacte, pas de préfixe), pour ne
    jamais toucher aux références image://, thumb:// issues du cache Kodi.

    Ne fonctionne que si new_dir a déjà une ligne dans la table 'path'
    (c-à-d que Kodi a déjà scanné ce dossier au moins une fois, même vide,
    car c'est un sous-dossier de la source vidéo déjà configurée). Si ce
    n'est pas le cas, lève PathNotLibraryKnown plutôt que de créer une ligne
    à l'aveugle : les colonnes annexes de 'path' (parent, contenu, scraper)
    sont gérées par Kodi et une ligne mal formée pourrait perturber le scan
    suivant.
    """
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute('BEGIN IMMEDIATE')

        id_file, id_path, current_dir, current_filename = get_movie_file_info(dbid)
        if current_dir != old_dir or current_filename != old_filename:
            # Le film a changé de chemin entre-temps (autre déplacement, scan...).
            raise VideoDbError(
                'Le chemin en base (%s%s) ne correspond plus à celui attendu (%s%s)'
                % (current_dir, current_filename, old_dir, old_filename)
            )

        new_id_path = _find_path_id(cur, new_dir)
        if new_id_path is None:
            raise PathNotLibraryKnown(new_dir)

        cur.execute(
            'UPDATE files SET idPath = ?, strFilename = ? WHERE idFile = ?',
            (new_id_path, new_filename, id_file)
        )

        cur.execute(
            "SELECT art_id, url FROM art WHERE media_id = ? AND media_type = 'movie'",
            (dbid,)
        )
        for art_id, url in cur.fetchall():
            if url in art_path_map:
                cur.execute('UPDATE art SET url = ? WHERE art_id = ?', (art_path_map[url], art_id))

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
