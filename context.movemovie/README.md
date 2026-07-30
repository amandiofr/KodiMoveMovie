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

Cet addon utilise donc l'approche recommandée par le wiki Kodi ("HOW-TO:Update SQL databases when files move") et par des addons connus comme *Database Cleaner* : il modifie **directement** les tables `path`/`files`/`art` de la base `MyVideosNNN.db` après avoir déplacé le fichier sur le disque via les API `xbmcvfs` (compatibles SMB).

1. Le fichier vidéo + tous les fichiers du même nom (`.nfo`, `-poster.jpg`, `-fanart.jpg`, etc.) sont **déplacés** (`xbmcvfs.rename`, pas une copie) vers le dossier de destination. Source et destination étant sur le même partage SMB, c'est une opération de métadonnées côté serveur NAS — quasi instantané, même pour un fichier de plusieurs Go, contrairement à une copie qui ferait transiter toutes les données sur le réseau. Si un nom identique existe déjà à destination, le nom est incrémenté (`Film (1).mkv`, etc.) pour tout le lot plutôt que d'échouer.
2. La base Kodi est mise à jour pour pointer vers le nouveau chemin (et le nouveau nom si incrémenté), **sans toucher au reste des métadonnées** (donc le casting est bien conservé, contrairement à un scénario "supprimer puis réimporter").

**Si `rename()` échoue** (serveur/partage qui refuse l'opération), l'addon **n'essaie jamais de copier** à la place — il annule ce qui a déjà été déplacé dans le même lot (remise en place automatique) et vous indique l'erreur exacte renvoyée par le serveur.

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

Dans tous les cas, l'addon s'active automatiquement après installation (visible dans *Paramètres → Extensions → Mes extensions → Extensions diverses* si besoin de vérifier).

Pensez à adapter le **dossier racine** et la **liste des dossiers de catégorie** dans les paramètres de l'addon avant la première utilisation (voir [Configuration](#configuration)).

## Configuration

Dans les paramètres de l'addon :

| Réglage | Description |
|---|---|
| Dossier racine | Le dossier contenant vos sous-dossiers de catégorie, ex. `smb://NAS/Films/` |
| Dossiers de catégorie | Liste des noms de sous-dossiers séparés par `\|`, ex. `Action\|Comédie\|Drame\|Science-Fiction\|Thriller\|A voir` |
| Demander confirmation | Affiche une confirmation avant chaque déplacement |
| Suggérer un dossier à partir des genres | Propose automatiquement un dossier selon les genres Kodi du film |
| Correspondance genre → dossier | Table `Genre=Dossier` séparée par `;`, ex. `Science-Fiction=Science-Fiction;Comedy=Comédie;Drama=Drame` |

Ces réglages sont modifiables sans toucher au code.

## Utilisation

Sur un film, dans la bibliothèque Kodi : appui long / OK long → **"Déplacer vers..."** → choisir le dossier → confirmer.

---

## Limitations connues

- Ne gère que les films de la bibliothèque vidéo (pas les séries).
- Le déplacement repose sur `xbmcvfs.rename()` entre deux sous-dossiers du **même** partage SMB (le dossier racine configuré). Si votre configuration NAS/SMB ne supporte pas cette opération pour une raison quelconque, l'addon ne fera **aucune** copie de repli — il vous préviendra simplement de l'échec, sans rien avoir déplacé.
- Testé conceptuellement contre la documentation et le schéma de base Kodi 19–21 ; n'a pas pu être testé en conditions réelles (Shield + NAS QNAP) au moment de l'écriture — validez sur un film sans importance avant de l'utiliser sur toute votre bibliothèque.
