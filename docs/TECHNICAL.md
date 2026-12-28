# KodiMoveMovie — notes techniques

Ce dépôt contient l'add-on Kodi **context.movemovie** (dossier `context.movemovie/`).

## Fonctionnement détaillé

Le fonctionnement complet (mise à jour directe de la base `MyVideosNNN.db`, déplacement par `xbmcvfs.rename`,
correction des jaquettes, relecture de la fiche par Kodi, cas de repli, limitations) est décrit dans
[context.movemovie/README.md](../context.movemovie/README.md).

## Outils de développement

- `build_zip.py` reconstruit `context.movemovie.zip` à partir du dossier `context.movemovie/` (chemins internes en
  `/`, sans `__pycache__`).
- `test_videodb.py` est un bac à sable de tests pour `resources/lib/videodb.py`, hors environnement Kodi réel
  (stubs `xbmc`/`xbmcvfs`).
- `test_mover.py` vérifie quels fichiers suivent un film, que la base correspond aux fichiers réellement déplacés,
  que Kodi reconnaît le film dans son nouveau dossier sans recherche en ligne, et que tout est remis en place si la base est verrouillée. Il tourne hors Kodi, sur un dossier temporaire et une petite base SQLite : `python3 test_mover.py`.
- `repair.py` (dans l'add-on) corrige en une fois les jaquettes de toute la bibliothèque. Il n'est pas exposé dans
  le menu contextuel ; pour le réactiver, décommenter son `<item>` dans `addon.xml`.
