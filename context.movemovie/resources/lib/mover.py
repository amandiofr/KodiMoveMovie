# -*- coding: utf-8 -*-
"""Déplacement physique des fichiers d'un film (fichier vidéo + fichiers associés).

Le déplacement se fait exclusivement via xbmcvfs.rename() : source et
destination étant toujours sur le même partage SMB (même dossier racine
configuré), c'est une opération de métadonnées côté serveur — aucune donnée
ne transite par la Mi Box, donc quasi instantané même pour un gros fichier.

Si rename() échoue, AUCUN repli sur une copie n'est tenté (choix explicite :
une copie de plusieurs Go est nettement plus lente et n'est pas ce que
l'utilisateur veut) — l'opération s'arrête et l'erreur exacte est remontée
à l'appelant pour être affichée à l'utilisateur.
"""

import xbmcvfs


class MoveError(Exception):
    pass


def _split(path):
    """Sépare un chemin Kodi (toujours en '/') en (dossier, nom_fichier)."""
    idx = path.rfind('/')
    return path[:idx + 1], path[idx + 1:]


def _basename_without_ext(filename):
    idx = filename.rfind('.')
    return filename if idx == -1 else filename[:idx]


def find_related_files(main_path):
    """Renvoie la liste des fichiers du même dossier partageant le même nom de base
    (ex: Film.mkv, Film.nfo, Film-poster.jpg, Film-fanart.jpg)."""
    directory, filename = _split(main_path)
    base = _basename_without_ext(filename)

    dirs, files = xbmcvfs.listdir(directory)
    related = [f for f in files if f == filename or f.startswith(base + '.') or f.startswith(base + '-')]

    # Le fichier principal doit être en tête et présent une seule fois.
    if filename in related:
        related.remove(filename)
    return [directory + filename] + [directory + f for f in related]


def _resolve_conflict_free_names(file_paths, dest_dir):
    """Calcule, pour tout le lot, un jeu de noms de destination qui n'entre
    en conflit avec rien dans dest_dir. Le nom de base du fichier principal
    est incrémenté ("Film (1).mkv", "Film (2).mkv"...) jusqu'à ce que TOUS
    les fichiers du lot (vidéo + .nfo + poster + fanart...) soient libres à
    ce nouveau nom de base — sinon .nfo/poster risqueraient de se retrouver
    associés à un nom de base différent de la vidéo."""
    main_path = file_paths[0]
    _, main_filename = _split(main_path)
    original_base = _basename_without_ext(main_filename)

    # Suffixe propre à chaque fichier : '.mkv', '.nfo', '-poster.jpg'...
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
    """Renomme (xbmcvfs.rename) chaque fichier de file_paths vers dest_dir.
    Si un nom existe déjà à la destination, le nom de base est incrémenté
    ("Film (1).mkv", ...) pour tout le lot plutôt que d'abandonner. Si un
    rename() échoue, AUCUNE copie n'est tentée : on annule (en remettant en
    place les fichiers déjà déplacés dans ce même lot) et on lève MoveError
    avec la raison exacte.

    Renvoie la liste des nouveaux chemins (dans le même ordre, noms
    éventuellement incrémentés)."""
    if not dest_dir.endswith('/'):
        dest_dir += '/'

    if not xbmcvfs.exists(dest_dir):
        if not xbmcvfs.mkdirs(dest_dir):
            raise MoveError('Impossible de créer le dossier de destination : %s' % dest_dir)

    dest_names = _resolve_conflict_free_names(file_paths, dest_dir)

    moved = []  # (src, dest) déjà renommés avec succès, pour rollback si besoin
    new_paths = []

    try:
        for src, dest_name in zip(file_paths, dest_names):
            dest = dest_dir + dest_name

            # Garde-fou : un autre processus pourrait avoir créé ce fichier
            # entre la résolution des noms ci-dessus et ce renommage.
            if xbmcvfs.exists(dest):
                raise MoveError('Un fichier existe déjà à la destination : %s' % dest)

            if not xbmcvfs.rename(src, dest):
                raise MoveError('Le déplacement a échoué (rename refusé par le serveur) : %s -> %s'
                                 % (src, dest))

            moved.append((src, dest))
            new_paths.append(dest)

        return new_paths

    except MoveError:
        for src, dest in reversed(moved):
            xbmcvfs.rename(dest, src)
        raise
