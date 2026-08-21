# KodiMoveMovie

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/amandiofr)

Dépôt de développement de **context.movemovie**, un addon Kodi qui ajoute une action « Déplacer vers... » dans le menu contextuel d'un film, pour le ranger dans un autre sous-dossier de catégorie (ex. `A voir/` → `Science-Fiction/`) sans perdre les métadonnées déjà scrapées par Kodi (jaquette, résumé, casting, réalisateur, genres, note, statut vu/non vu).

## Installation

Télécharger `context.movemovie.zip` depuis la page [Releases](https://github.com/amandiofr/KodiMoveMovie/releases/latest), puis dans Kodi : *Paramètres → Extensions → Installer depuis un fichier zip*.

Documentation complète (fonctionnement, configuration, limitations connues) : [context.movemovie/README.md](context.movemovie/README.md).

## Développement

- `build_zip.py` reconstruit `context.movemovie.zip` à partir du dossier `context.movemovie/` (chemins internes en `/`, sans `__pycache__`).
- `test_videodb.py` est un bac à sable de tests pour `resources/lib/videodb.py`, hors environnement Kodi réel (stubs `xbmc`/`xbmcvfs`).
