# context.movemovie

Addon Kodi qui ajoute une action **"Déplacer vers..."** dans le menu contextuel d'un film, pour le ranger dans un autre sous-dossier de votre bibliothèque (ex. `A voir/` → `Science-Fiction/`) sans perdre les infos déjà scrapées par Kodi (titre, jaquette, résumé, acteurs, réalisateur, genres, note, statut vu/non vu).

Conçu pour une structure du type :

```
Films/                  (source vidéo unique dans Kodi)
 ├── A voir/
 ├── Action/
 ├── Comédie/
 ├── Drame/
 ├── Science-Fiction/
 ├── Thriller/
 └── ...
```

---

## Comment ça marche

Kodi ne propose **aucune API officielle** pour changer le chemin d'un film sans le re-scraper (`VideoLibrary.SetMovieDetails` n'a pas de paramètre `file` — c'est une limitation documentée de Kodi lui-même, pas de cet addon).

Cet addon utilise donc l'approche recommandée par le wiki Kodi ("HOW-TO:Update SQL databases when files move") et par des addons connus comme *Database Cleaner* : il modifie **directement** les tables `files`/`movie`/`art` de la base `MyVideosNNN.db` après avoir déplacé le fichier sur le disque via les API `xbmcvfs` (compatibles SMB).

1. Le fichier vidéo + les fichiers qui lui appartiennent (`.nfo`, `.srt`, `-poster.jpg`, `-fanart.jpg`, `-trailer.mkv`, etc. — voir [Quels fichiers suivent le film](#quels-fichiers-suivent-le-film)) sont **déplacés** (`xbmcvfs.rename`, pas une copie) vers le dossier de destination. Source et destination étant sur le même partage SMB, c'est une opération de métadonnées côté serveur NAS — quasi instantané, même pour un fichier de plusieurs Go, contrairement à une copie qui ferait transiter toutes les données sur le réseau. Si un nom identique existe déjà à destination, le nom est incrémenté (`Film (1).mkv`, etc.) pour tout le lot plutôt que d'échouer.
2. La base Kodi est mise à jour pour pointer vers le nouveau chemin (et le nouveau nom si incrémenté), **sans toucher au reste des métadonnées** (donc le casting est bien conservé, contrairement à un scénario "supprimer puis réimporter"). Les jaquettes/fanarts locaux sont également corrigés : Kodi stocke la quasi-totalité des entrées d'artwork au format `image://<chemin encodé>/`, y compris pour un fichier local — l'addon décode systématiquement ce format avant de comparer, sans quoi la jaquette/fanart continuerait de pointer vers l'ancien emplacement (supprimé) après déplacement, sans qu'aucune erreur ne soit visible.
3. **Aucune recherche en ligne n'est faite** : la fiche est déjà complète. L'addon met aussi à jour les colonnes `c22` (chemin du film) et `c23` (dossier) de la table `movie`, par lesquelles Kodi reconnaît un film quand on parcourt un dossier, puis demande à Kodi de relire la fiche en local. Pour cela, il change un court instant la date de dernière lecture du film, puis la remet : c'est le seul moyen de faire actualiser l'écran d'accueil sans recherche en ligne.

**Si `rename()` échoue** (serveur/partage qui refuse l'opération), l'addon **n'essaie jamais de copier** à la place — il annule ce qui a déjà été déplacé dans le même lot (remise en place automatique) et vous indique l'erreur exacte renvoyée par le serveur.

**Si la base ne peut pas être mise à jour** (verrouillée par Kodi, par exemple pendant un scan ou un nettoyage de la bibliothèque), l'addon attend 5 secondes, puis remet les fichiers dans leur dossier d'origine et vous prévient : la fiche et les fichiers restent toujours d'accord. Si un fichier ne peut pas être remis en place, le message donne son emplacement.

### Quels fichiers suivent le film

Pour `Alien.mkv`, les fichiers du même dossier dont le nom commence par `Alien.` ou `Alien-` sont examinés :

- **Suivent** : sous-titres, `.nfo`, images (`Alien.fr.srt`, `Alien-poster.jpg`...), bandes-annonces et bonus (`Alien-trailer.mkv`, `-sample`, `-featurette`, `-interview`, `-deleted`, `-behindthescenes`), et parties (`Alien-cd2.mkv`, `-part2`, `-disc2`...).
- **Restent** : toute autre vidéo (`Alien-3.mkv`, `Alien.Resurrection.mkv`) et tout ce qui porte son nom (`Alien-3.srt`, `Alien-3-poster.jpg`, `Alien-3-trailer.mkv`).
- **Restent aussi** les vidéos qui ont leur propre fiche dans la bibliothèque, même nommées comme une partie (`Dune-part2.mkv` à côté de `Dune.mkv`) : seule la fiche du film choisi est mise à jour, la leur garderait l'ancien chemin.

### Cas de repli — aucun scan automatique

La mise à jour directe ne fonctionne que si le dossier de destination est déjà connu de la bibliothèque Kodi (c-à-d déjà scanné une fois, même vide). Si ce n'est pas le cas, l'addon :
- déplace quand même le fichier (et ses fichiers associés) sur le disque,
- **ne déclenche ni scan ni scraping automatique** (choix délibéré — aucun re-scraping n'est jamais lancé par cet addon, ni en fonctionnement normal, ni en repli),
- vous prévient par une notification que la fiche du film en base pointe encore vers l'ancien chemin et n'a pas été mise à jour.

Dans ce cas, c'est à vous de lancer un scan manuel de ce dossier depuis Kodi quand vous le souhaitez, si vous voulez que le film redevienne visible/jouable depuis sa nouvelle fiche.

**Conseil** : après avoir créé un nouveau sous-dossier de catégorie, faites un scan de bibliothèque une fois (même s'il est vide) avant de vous en servir comme destination — la mise à jour directe fonctionnera alors du premier coup, sans jamais passer par ce cas de repli.

---

## ⚠️ Avant la première utilisation

Cet addon écrit directement dans la base SQLite de Kodi. C'est l'approche standard pour ce genre d'opération, mais **sauvegardez votre base avant d'essayer** :

1. Fermez Kodi (ou au moins ne lancez pas de scan pendant l'opération).
2. Copiez le fichier `MyVideosNNN.db` du dossier `userdata/Database/` (le nom exact dépend de votre version de Kodi) vers un endroit sûr.
3. Testez d'abord sur un film sans grande valeur sentimentale, pour vérifier que tout se comporte comme attendu chez vous (chemins SMB, permissions NAS, etc.).

---

## Installation

Télécharger `context.movemovie.zip` depuis la page [Releases](https://github.com/amandiofr/KodiMoveMovie/releases/latest) de ce dépôt, puis l'amener sur l'appareil Kodi cible par l'une de ces méthodes :

- **Navigateur sur l'appareil** (ex. Shield avec un navigateur installé) : ouvrir la page Releases, télécharger le zip, puis dans Kodi *Paramètres → Extensions → Installer depuis un fichier zip* → naviguer jusqu'au dossier de téléchargement du navigateur (souvent `Download/` en stockage local) → sélectionner `context.movemovie.zip`.
- **Via le NAS** : copier le zip dans un dossier accessible en SMB (le NAS étant déjà une source de confiance pour Kodi), puis *Installer depuis un fichier zip* → naviguer jusqu'à ce partage.
- **Via ADB** : `adb push context.movemovie.zip /sdcard/Download/`, puis *Installer depuis un fichier zip* → dossier `Download`.

Dans tous les cas, l'addon s'active automatiquement après installation (visible dans *Paramètres → Extensions → Mes extensions → Extensions diverses* si besoin de vérifier). Il n'y a aucun réglage à faire avant la première utilisation (voir [Configuration](#configuration)).

## Configuration

Cet addon **n'a aucun réglage** : pas de dossier racine à configurer (déduit automatiquement à chaque utilisation à partir du film sur lequel vous l'invoquez — c'est le dossier qui contient le sous-dossier de catégorie où se trouve déjà ce film, ex. si le film est dans `Films/A voir/`, la racine déduite est `Films/`), pas de liste de dossiers (exactement les sous-dossiers déjà présents sur le disque à cet endroit), et la confirmation avant déplacement est toujours demandée. L'addon **ne crée jamais** de dossier — le dossier de destination doit déjà exister.

## Utilisation

Sur un film, dans la bibliothèque Kodi : appui long / OK long → **"Déplacer vers..."** → choisir le dossier → confirmer.

## Réparation ponctuelle de toute la bibliothèque (outil interne)

`repair.py` analyse et corrige en une fois les jaquettes/fanarts de **toute** la bibliothèque (fichiers locaux cassés, puis rafraîchissement en ligne groupé des films qui en ont besoin), avec confirmation à chaque étape. Il n'est pas exposé dans le menu contextuel par défaut — le déplacement met déjà à jour toute la fiche du film concerné (voir ci-dessus). Pour le réactiver ponctuellement, décommenter son `<item>` dans `addon.xml`.

---

## Limitations connues

- Ne gère que les films de la bibliothèque vidéo (pas les séries).
- **"Déplacer vers..." n'apparaît que sur un film déjà scrapé dans la bibliothèque Kodi** (condition `ListItem.DBTYPE == movie` dans `addon.xml`). Ce n'est pas un bug : l'addon a besoin d'un identifiant de bibliothèque (`dbid`) et des métadonnées déjà en base pour pouvoir les conserver après déplacement — un fichier pas encore scrapé n'a ni l'un ni l'autre, il n'y aurait donc rien à préserver. Faites d'abord un scan de bibliothèque (ou attendez le scan automatique) pour qu'un film fraîchement ajouté dans `A voir/` apparaisse avec cette action.
- **L'action refuse de s'exécuter si le film n'a pas de dossier de catégorie au-dessus de lui** (c-à-d s'il est directement à la racine du partage vidéo, sans aucun sous-dossier), et vous en informe par un message plutôt que de ne rien faire silencieusement. Kodi ne permettant pas de faire dépendre l'affichage d'un élément de menu contextuel d'un réglage/état dynamique, l'entrée "Déplacer vers..." reste visible pour tout film de la bibliothèque — mais un film placé directement à la racine déclenchera ce message au lieu d'ouvrir le sélecteur de dossier, faute de pouvoir en déduire une liste de destinations.
- Le déplacement repose sur `xbmcvfs.rename()` entre deux sous-dossiers du **même** partage SMB (le dossier parent du film, déduit automatiquement). Si votre configuration NAS/SMB ne supporte pas cette opération pour une raison quelconque, l'addon ne fera **aucune** copie de repli — il vous préviendra simplement de l'échec, sans rien avoir déplacé.
- **Les DVD et Blu-ray rangés en dossier complet (`VIDEO_TS`, `BDMV`) sont refusés**, avec un message : l'addon ne déplace que des fichiers nommés comme le film, ce qui casserait un disque.
- Un film déplacé avec une version antérieure à la 3.1.3 peut avoir gardé une fiche incomplète (jaquette absente en parcourant les dossiers). Le déplacer de nouveau depuis la liste des films (*Films → Titres*), ou faire *Informations → Actualiser*, la répare.
