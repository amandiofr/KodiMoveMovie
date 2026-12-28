# KodiMoveMovie

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/amandiofr)

Un add-on pour Kodi qui range un film dans un autre dossier (par exemple de `A voir` vers `Science-Fiction`)
sans perdre sa fiche : jaquette, résumé, acteurs, note, vu / pas vu.

Il est fait pour une bibliothèque rangée en sous-dossiers par catégorie, par exemple sur un NAS :

```
Films/
 ├── A voir/
 ├── Action/
 ├── Comédie/
 └── Science-Fiction/
```

## Avant la première utilisation

L'add-on modifie directement la base de données de Kodi. Par prudence, **faites-en une copie** avant de commencer :
fermez Kodi, puis copiez le fichier `MyVideos…db` du dossier `userdata/Database/` de Kodi dans un endroit sûr.
Essayez ensuite sur un film auquel vous ne tenez pas trop.

## Installation

1. Téléchargez `context.movemovie.zip` : [cliquez ici](https://github.com/amandiofr/KodiMoveMovie/releases/latest/download/context.movemovie.zip).
2. Amenez le fichier sur l'appareil Kodi : téléchargement direct depuis un navigateur sur l'appareil, ou copie dans
   un dossier du NAS que Kodi voit déjà.
3. Dans Kodi : **Paramètres > Extensions > Installer depuis un fichier zip**, puis choisissez le fichier.

Il n'y a rien à régler ensuite.

## Utilisation

Sur un film de la bibliothèque : appui long (ou OK long) → **Déplacer vers...** → choisissez le dossier → confirmez.

Le film et ses fichiers associés (jaquette, sous-titres…) sont déplacés, et sa fiche suit. C'est presque instantané,
même pour un gros fichier.

## Bon à savoir

- Le dossier de destination doit déjà exister, et avoir été scanné une fois par Kodi (même vide). Sinon le film est
  bien déplacé, mais il faudra relancer un scan de ce dossier pour le retrouver.
- **Déplacer vers...** n'apparaît que sur les films déjà dans la bibliothèque Kodi, pas sur les séries.
- Le film doit être dans un sous-dossier de catégorie, pas directement à la racine.
- Les DVD et Blu-ray rangés en dossier complet (`VIDEO_TS`, `BDMV`) ne peuvent pas être déplacés : un message le dit,
  et rien n'est touché.
- Le déplacement ne recherche rien en ligne : la fiche du film est gardée telle quelle, et une connexion internet
  n'est pas nécessaire.
- En cas de problème avec le NAS, l'add-on ne copie jamais le fichier à la place : il remet tout en place et
  affiche l'erreur.
- Si la fiche ne peut pas être mise à jour (par exemple pendant un scan de la bibliothèque), le film est remis
  dans son dossier d'origine et un message le dit. Il suffit de réessayer un peu plus tard.

## Licence

GNU GPL v3 : vous pouvez utiliser, modifier et partager librement ce logiciel, à condition que ce que vous
partagez reste libre et ouvert, sous la même licence. Texte complet : [cliquez ici](LICENSE).

## Pour les développeurs

Fonctionnement détaillé et outils : [cliquez ici](docs/TECHNICAL.md).
