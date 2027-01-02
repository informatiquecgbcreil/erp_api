# Mon Centre Social

## Installation Windows avec assistant

La distribution Windows s'installe avec **Mon-Centre-Social-1.0.0-rc2-Setup-x64.exe**
(version actuelle, fixée dans `desktop/installer.iss`). Il est construit et recetté
sur Windows Server par le workflow
[`.github/workflows/windows-installer.yml`](.github/workflows/windows-installer.yml),
qui le publie comme artefact `Mon-Centre-Social-Windows-x64` (avec son empreinte
SHA-256, conservé 30 jours).
Python, PostgreSQL, HTTPS et les bibliothèques sont inclus ; aucune commande
PowerShell ni configuration manuelle du PATH. L'assistant choisit les modules,
crée le compte direction et le dossier confidentiel. Un service Windows et une
icône de notification assurent le fonctionnement en arrière-plan.

Voir [le guide Windows](docs/GUIDE-WINDOWS.md),
[le rapport de sécurité](docs/SECURITE-DISTRIBUTION-WINDOWS.md) et
[la construction reproductible](desktop/README.md).
Sur un serveur Linux : [`docs/GUIDE-LINUX.md`](docs/GUIDE-LINUX.md). L'installation
locale décrite plus bas sert au développement et aux essais.

Application web de gestion interne pour structure associative, sociale ou centre social. Elle centralise le suivi des publics, des activités, des présences, des projets, des subventions, des dépenses, des bilans, de l'insertion, de la pédagogie, de l'inventaire et des indicateurs d'impact.

L'objectif principal est de relier le travail de terrain aux obligations de pilotage et de reporting : justificatifs de présence, suivi des financements, bilans financeurs, contrôle qualité des données et tableaux de bord.

> **Reprise / passation** : si vous devez reprendre la maintenance ou faire
> revivre l'application après une panne, commencez par
> [`docs/PASSATION.md`](docs/PASSATION.md) — production réelle, procédure de
> redéploiement d'urgence, sauvegardes et invariants à ne pas casser.

---

## Sommaire

- [Fonctionnalités principales](#fonctionnalités-principales)
- [Architecture technique](#architecture-technique)
- [Prérequis](#prérequis)
- [Installation locale](#installation-locale)
- [Configuration](#configuration)
- [Premier démarrage](#premier-démarrage)
- [Commandes utiles](#commandes-utiles)
- [Tests et intégration continue](#tests-et-intégration-continue)
- [Déploiement](#déploiement)
- [Sauvegarde et restauration](#sauvegarde-et-restauration)
- [Maintenance opérationnelle](#maintenance-opérationnelle)
- [Sécurité](#sécurité)
- [Structure du dépôt](#structure-du-dépôt)
- [Dépannage](#dépannage)
- [Pistes d'évolution](#pistes-dévolution)

---

## Fonctionnalités principales

### Accueil et navigation

- Tableau de bord avec indicateurs, alertes et actions rapides.
- Menus courts selon le métier ; mode expert et « Toutes les pages » à la demande.
- Aide intégrée, guides et fiche réflexe imprimable ; confort de lecture (contraste, mode sombre, police adaptée).
- Navigation filtrée selon les droits de l'utilisateur.
- Support des modes desktop, mobile, tablette et kiosk.
- Personnalisation des raccourcis et widgets du tableau de bord.

### Publics et participants

- Liste et recherche de participants.
- Création, édition et synthèse de fiche participant.
- Détection et fusion de doublons.
- Anonymisation et suppression contrôlée.
- Suivi insertion et parcours selon les modules activés.

### Inscriptions annuelles (campagne de rentrée)

- Saisie du bulletin d'inscription de l'année scolaire : coordonnées, date de
  naissance, secteur qui fait venir la personne, ateliers choisis (cases +
  champ libre), envie de bénévolat (mission libre, créneaux jour ×
  demi-journée, « je ne sais pas »).
- Inscription **individuelle ou familiale** : autant de membres du foyer qu'il
  en faut (prénom, nom, date de naissance, filiation facultative). Chacun
  reçoit sa fiche participant, tous rattachés au même foyer que celui composé
  à la main depuis une fiche.
- Transformation en fiche participant portant le statut spécial
  « en attente de 1re participation », qui tombe automatiquement au premier
  émargement. Rattachement à une fiche existante plutôt que création d'un doublon.
- Inscription automatique aux ateliers choisis (jauge et liste d'attente du
  module Activité).
- **Calcul du coût** : adhésion (individuelle ou familiale) + participation par
  personne du foyer, au tarif en vigueur à la date d'inscription — la
  proratisation en cours d'année s'appuie sur le barème existant.
- **Règlement total, partiel ou nul**, ventilé sur les cotisations du module
  Adhésions & participation, et affiché sur la fiche participant comme à
  l'émargement.
- Fiche imprimable à remettre à l'accueil au moment du paiement, détail chiffré
  et cases de règlement comprises.
- Export XLSX complet de la campagne (détail nominatif, synthèse, foyers, bénévolat).

Voir [`docs/inscriptions-annuelles.md`](docs/inscriptions-annuelles.md).

### Activités, ateliers et présences

- Gestion des ateliers et sessions.
- Émargement et suivi des présences.
- Mode kiosk pour saisie terrain.
- Attestations de présence.
- Modèles d'émargement.
- Archivage de documents et envoi par email lorsque le SMTP est configuré.
- Suivi pédagogique, compétences et évaluations selon les parcours.

### Projets, budgets et subventions

- Gestion des projets et actions.
- Budget charges / produits / ventilation / synthèse.
- Suivi des dépenses et pièces justificatives.
- Pilotage des subventions.
- Liaison entre subventions, projets, dépenses et bilans.
- Exports CSV et XLSX selon les écrans.

### Bilans, indicateurs et qualité de données

- Bilans globaux, sectoriels et par subvention.
- Bilans lourds avec export documentaire.
- Statistiques d'activité et d'impact.
- Contrôles de qualité de données.
- Audit de navigation technique pour repérer les liens ou endpoints cassés.

### Espace salarié et ressources humaines

- Accueil à deux onglets : « Activités du centre » et « Espace salarié ».
- Heures supplémentaires et récupérations, circuit signé : salarié → assistant·e de direction (transmet ou refuse) → direction (accepte ou refuse) → prise de connaissance ; e-mail au salarié à chaque étape, heures corrigeables avec justification.
- Frais kilométriques au barème officiel (tranches calculées sur la distance annuelle), justificatifs, passage en dépense sur une ligne de financement.
- Profils salariaux confidentiels (coûts horaires, calculateur) et report dans la masse salariale.
- Coffre-fort de documents (fiches de paie, contrats) à liste d'accès stricte.
- Fiches salariés reliées aux comptes de connexion, automatiquement quand le nom est sans ambiguïté.
- Détails : [`docs/ESPACE-SALARIE.md`](docs/ESPACE-SALARIE.md).

### Salles, partenaires et questionnaires

- Réservation de salles, contrats et factures de location.
- Annuaire des partenaires et orientations des habitants.
- Questionnaires et sondages.
- Veille des financements.

### Administration

- Assistant de premier démarrage.
- Gestion des utilisateurs.
- RBAC : rôles et permissions.
- Paramètres d'instance : nom de l'application, structure, logos, URL publique, SMTP.
- Référentiels métiers selon les modules.

---

## Architecture technique

L'application est une application Flask structurée en blueprints.

Technologies principales :

- Python 3.12 au minimum ; 3.13 en CI et dans l'installateur Windows.
- Flask.
- Flask-SQLAlchemy.
- Flask-Migrate / Alembic.
- Flask-Login.
- Flask-WTF.
- Waitress pour un démarrage simple en environnement serveur.
- SQLite par défaut en local.
- PostgreSQL recommandé en production ou en multi-utilisateur (pilote psycopg 3).
- Pytest pour les tests.

Points techniques importants :

- L'application expose un endpoint de santé : `/healthz`.
- Les migrations peuvent être appliquées automatiquement au démarrage.
- Le RBAC est initialisé au démarrage lorsque les tables nécessaires existent.
- Les warnings et erreurs applicatives sont journalisés dans un fichier rotatif `erreurs.log`.
- Les fichiers utilisateurs sont stockés dans un dossier d'uploads configurable.

---

## Prérequis

### Obligatoires

- Python 3.12 ou plus récent (Ubuntu 24.04, Debian 13). Python 3.13 est utilisé par la CI.
- `pip`.
- Un shell compatible : PowerShell / CMD sous Windows, Bash sous Linux/macOS.

### Recommandés en production

- PostgreSQL.
- Un reverse proxy HTTPS si l'application est exposée hors LAN.
- Une stratégie de sauvegarde automatisée.
- Un compte SMTP pour les emails de réinitialisation ou d'envoi de documents.

### Optionnels

- `pg_dump` et `psql` pour les sauvegardes/restaurations PostgreSQL.
- NSSM, systemd ou un autre superviseur de service pour exécuter l'application en continu.

---

## Installation locale

### 1. Cloner le dépôt

```bash
git clone https://github.com/informatiquecgbcreil/erp_api.git
cd erp_api
```

### 2. Créer un environnement virtuel

Linux/macOS :

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Windows :

```bat
python -m venv .venv
.venv\Scripts\activate.bat
```

### 3. Installer les dépendances

Pour utiliser l'application :

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Pour développer et lancer les tests :

```bash
python -m pip install -r requirements-dev.txt
```

### 4. Configurer les variables d'environnement

En développement, l'application peut démarrer avec sa configuration par défaut et une base SQLite locale.

Pour une configuration plus propre, partez du modèle commenté `.env.example` fourni avec le dépôt (ou exportez les variables dans votre shell). Le fichier `.env` est ignoré par Git.

```bash
cp .env.example .env      # Windows : copy .env.example .env
```

Les scripts `start_linux.sh` et `start_windows.bat` font cette copie d'eux-mêmes si `.env` est absent.

Exemple minimal de `.env` local :

```env
ERP_ENV=development
SECRET_KEY=change-me-local-dev
ERP_HOST=127.0.0.1
ERP_PORT=8000
```

Exemple avec PostgreSQL :

```env
ERP_ENV=development
SECRET_KEY=change-me-local-dev
DATABASE_URL=postgresql://user:password@localhost:5432/app_gestion
ERP_HOST=127.0.0.1
ERP_PORT=8000
```

Une URL `postgresql://` sans pilote explicite est utilisée avec psycopg 3 (`psycopg[binary]`, déclaré dans `requirements.txt`) : `config.py` la convertit en `postgresql+psycopg://`.

### 5. Démarrer l'application

Démarrage direct avec Waitress :

```bash
python run_waitress.py
```

Puis ouvrir :

```text
http://127.0.0.1:8000/
```

Sous Windows, le script fourni peut être utilisé :

```bat
start_windows.bat
```

Sous Linux/macOS :

```bash
./start_linux.sh
```

---

## Configuration

La configuration se fait principalement par variables d'environnement.

### Variables générales

| Variable | Exemple | Description |
|---|---|---|
| `ERP_ENV` | `development` ou `production` | Environnement applicatif. |
| `SECRET_KEY` | chaîne longue aléatoire | Clé secrète Flask. Obligatoire en production. |
| `APP_NAME` | `App Gestion` | Nom affiché de l'application. |
| `ORGANIZATION_NAME` | `Ma structure` | Nom de la structure. |
| `MAX_CONTENT_LENGTH` | `10485760` | Taille maximale des uploads, en octets. |
| `WTF_CSRF_TIME_LIMIT` | `28800` | Durée de validité CSRF, en secondes. |

### Serveur Waitress

| Variable | Exemple | Description |
|---|---|---|
| `ERP_HOST` | `127.0.0.1` ou `0.0.0.0` | Interface d'écoute. |
| `ERP_PORT` | `8000` | Port HTTP. |
| `ERP_THREADS` | `12` | Nombre de threads Waitress, 15 au plus. Ne pas lancer plusieurs processus : voir `docs/PASSATION.md`, §2. |
| `ERP_TRUSTED_PROXY` | `127.0.0.1` | Derrière nginx : adresse du proxy dont `X-Forwarded-For` fait foi (compteurs anti-abus du kiosque par appareil). Vide par défaut. |
| `ERP_TRUSTED_PROXY_COUNT` | `1` | Nombre de proxys chaînés de confiance. |
| `SESSION_INACTIVITE_MINUTES` | `120` | Déconnexion de l'équipe après inactivité. |
| `SESSION_DUREE_MAX_HEURES` | `12` | Durée maximale d'une session, activité ou non. |
| `LOGIN_MAX_ECHECS_ADRESSE` | `30` | Échecs de connexion tolérés par adresse, tous comptes confondus, sur la fenêtre de verrouillage. |

### Base de données

| Variable | Exemple | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql://user:pass@host:5432/db` | URL DB prioritaire si `SQLALCHEMY_DATABASE_URI` absent. |
| `SQLALCHEMY_DATABASE_URI` | `sqlite:///instance/database.db` | URL SQLAlchemy explicite. |
| `DB_AUTO_UPGRADE_ON_START` | `1` | Lance les migrations Alembic au démarrage. |
| `DB_ENABLE_LEGACY_SCHEMA_PATCH` | `0` | Active des patchs legacy légers. À utiliser avec prudence. |

Si aucune URL de base n'est fournie, l'application utilise SQLite dans `instance/database.db`.

### URL publique, cookies et QR codes

| Variable | Exemple | Description |
|---|---|---|
| `ERP_PUBLIC_BASE_URL` | `https://erp.example.org` | URL publique utilisée pour emails et QR codes. |
| `SESSION_COOKIE_SECURE` | `1` | Force les cookies HTTPS-only. Auto-activé si l'URL publique commence par `https://`. |
| `SESSION_COOKIE_SAMESITE` | `Lax` | Politique SameSite du cookie de session. |

### Uploads et médias

| Variable | Exemple | Description |
|---|---|---|
| `APP_UPLOAD_DIR` | `/var/lib/app-gestion/uploads` | Dossier de stockage des pièces jointes, logos et médias. |
| `APP_DATA_DIR` | `/var/lib/app-gestion` | Registres tenus hors de la base (numéros de reçus, effacements). Vide = non tenus. |
| `MCS_INSTANCE_DIR` | `/var/lib/app-gestion/instance` | Archives d'émargement, modèles et base SQLite éventuelle. Défaut : `instance`. |
| `MCS_BACKUP_DIR` | `/var/lib/app-gestion/backups` | Dossier des sauvegardes. Défaut : `backups`. |

Par défaut, les uploads sont stockés dans `static/uploads`.

### Journalisation

| Variable | Exemple | Description |
|---|---|---|
| `ERP_LOG_DIR` | `/var/log/app-gestion` | Dossier où écrire `erreurs.log`. |

Si `ERP_LOG_DIR` est absent, les logs applicatifs sont écrits dans `instance/logs`.

### SMTP et emails

| Variable | Exemple | Description |
|---|---|---|
| `MAIL_HOST` | `smtp.example.org` | Serveur SMTP. |
| `MAIL_PORT` | `587` ou `465` | Port SMTP. `465` utilise SSL implicite. |
| `MAIL_USERNAME` | `user@example.org` | Identifiant SMTP. |
| `MAIL_PASSWORD` | `secret` | Mot de passe SMTP. |
| `MAIL_USE_TLS` | `1` | Active STARTTLS sur les ports non SSL implicites. |
| `MAIL_SENDER` | `no-reply@example.org` | Adresse expéditeur. |
| `MAIL_TIMEOUT_SECONDS` | `10` | Timeout SMTP. |

### Réinitialisation de mot de passe

| Variable | Exemple | Description |
|---|---|---|
| `PASSWORD_RESET_TOKEN_MAX_AGE_SECONDS` | `3600` | Durée de validité des liens de reset. |
| `PASSWORD_RESET_ALLOW_DEBUG_LINK` | `0` | Affiche un lien de reset en debug local si l'email ne part pas. Ne pas activer en production. |

### Sauvegardes

| Variable | Exemple | Description |
|---|---|---|
| `BACKUP_RETENTION_LOTS` | `30` | Nombre de lots conservés sur le serveur (rotation automatique). |
| `BACKUP_ALERT_DAYS` | `2` | Seuil d'alerte « aucune sauvegarde récente », en jours. |
| `BACKUP_OFFSITE_DIRS` | `D:\Sauvegardes;\\NAS\backups` | **Destinations hors serveur**, séparées par des points-virgules. Vide = les sauvegardes ne quittent pas la machine (déconseillé). |
| `BACKUP_OFFSITE_RETENTION_LOTS` | `30` | Rétention aux destinations (défaut : `BACKUP_RETENTION_LOTS`). |
| `BACKUP_OFFSITE_ALERT_DAYS` | `2` | Seuil d'alerte « copie hors serveur trop ancienne » (défaut : `BACKUP_ALERT_DAYS`). |

Le séparateur est le **point-virgule** : la virgule et le deux-points
apparaissent dans les chemins Windows (`D:\...`). Voir la section
« Sauvegarde et restauration » pour le détail du mécanisme.

---

## Premier démarrage

Au premier démarrage, si aucun utilisateur n'existe, l'application redirige vers l'assistant d'installation :

```text
/setup/
```

L'assistant permet de configurer :

- le nom de l'application ;
- le nom de la structure ;
- l'URL publique ;
- les paramètres SMTP ;
- le premier compte administrateur.

Après validation, connectez-vous avec le compte créé.

---

## Commandes utiles

### Lancer l'application

```bash
python run_waitress.py
```

### Lancer les tests

```bash
python -m pytest
```

### Lancer le préflight de déploiement

```bash
python tools/preflight_deploy.py
```

### Vérifier rapidement la fiabilité de l'installation

```bash
python tools/run_reliability_checks.py
```

Avec vérification du reset password :

```bash
python tools/run_reliability_checks.py --check-password-reset
```

Avec obligation de comptes de test spécifiques :

```bash
python tools/run_reliability_checks.py --require-test-users
```

### Créer des utilisateurs de test

```bash
python tools/create_test_users.py
```

### Importer un référentiel de compétences depuis CSV

```bash
python tools/import_skills_csv.py --framework DIGCOMP_2_2 --name DigComp --version 2.2 --csv data/skills_template.csv
```

### Sauvegarder l'instance

```bash
python tools/backup_instance.py
```

### Restaurer l'instance

```bash
python tools/restore_instance.py --db <sauvegarde.db-ou.sql> --uploads <uploads.zip>
```

---

## Tests et intégration continue

Les tests sont écrits avec Pytest et configurés via `pytest.ini`.

Ils couvrent notamment :

- démarrage applicatif ;
- endpoint `/healthz` ;
- routes principales ;
- installation initiale ;
- authentification ;
- RBAC ;
- pages sensibles ;
- exports ;
- journalisation des erreurs et avertissements.

Commande locale (base SQLite jetable) :

```bash
python -m pytest
```

La même suite sur PostgreSQL : les bases de travail sont dérivées de l'URL, créées puis supprimées ; la base nommée dans l'URL n'est jamais touchée (voir `tests/conftest.py`) :

```bash
TESTS_DATABASE_URL=postgresql+psycopg://user:motdepasse@localhost:5432/erp python -m pytest
```

Les tests de fumée navigateur demandent Chromium (`python -m playwright install chromium`) ; sans lui, ils se sautent proprement.

Deux workflows GitHub Actions :

- [`.github/workflows/tests.yml`](.github/workflows/tests.yml), à chaque `push` et `pull_request`, sous Python 3.13 : la suite sur **SQLite** (avec le test de fumée navigateur et le banc ACME Pebble du certificat reconnu), puis la même suite sur **PostgreSQL 16 et 18**, le moteur de production ;
- [`.github/workflows/windows-installer.yml`](.github/workflows/windows-installer.yml) : construction de l'installateur Windows et recette sur Windows Server (installation, service, HTTPS, reprise d'une ancienne base, mise à jour, désinstallation), quand `desktop/`, `app/`, `migrations/`, `config.py` ou `requirements.txt` changent.

---

## Déploiement

- **Windows** : l'installateur fait tout, voir [`docs/GUIDE-WINDOWS.md`](docs/GUIDE-WINDOWS.md).
- **Linux** (Ubuntu 24.04, Debian 13) : [`docs/GUIDE-LINUX.md`](docs/GUIDE-LINUX.md),
  pas à pas : PostgreSQL, service, HTTPS par nginx, sauvegarde chaque nuit, mise à
  jour et restauration. Les fichiers prêts à copier sont dans `deploy/linux/`.

L'application complète ne s'expose jamais sur Internet. Hors du centre, passer par un
VPN (Réglages > Travailler hors du centre).

### Préflight avant mise en production

Avant chaque déploiement ou mise à jour :

```bash
python tools/preflight_deploy.py
```

Le script vérifie notamment :

- l'environnement ;
- la présence d'une clé secrète ;
- le type de base ;
- l'URL publique ;
- la version de Python ;
- l'adresse du proxy, les registres hors base et la copie hors serveur ;
- l'accessibilité du dossier d'uploads.

---

## Sauvegarde et restauration

### Sauvegarde

```bash
python tools/backup_instance.py
```

C'est le script appelé par la tâche planifiée quotidienne. Il enchaîne :

1. **création du lot** dans `backups/` — copie `.db` (SQLite) ou dump `.sql`
   via `pg_dump` (PostgreSQL), archive zip des uploads, empreintes `.sha256` ;
2. **rotation locale** — `BACKUP_RETENTION_LOTS` lots conservés ;
3. **copie hors serveur** vers chaque destination `BACKUP_OFFSITE_DIRS`, puis
   rotation à la destination.

Code de sortie `1` si la sauvegarde échoue **ou** si une copie hors serveur
n'aboutit pas : la tâche planifiée remonte alors une erreur, seule façon de
savoir qu'on a cessé d'être protégé.

### Copies hors serveur (indispensable)

Une sauvegarde stockée sur la machine qu'elle protège n'en est pas une : une
panne de disque, un vol, un rançongiciel ou une réinstallation emportent
l'application **et** ses sauvegardes d'un seul coup. `BACKUP_OFFSITE_DIRS`
liste les destinations externes — disque amovible, partage réseau/NAS (chemin
UNC), dossier synchronisé par un client cloud :

```env
# Windows (points-virgules entre destinations)
BACKUP_OFFSITE_DIRS=D:\SauvegardesAppGestion;\\NAS\backups\appgestion
# Linux
BACKUP_OFFSITE_DIRS=/mnt/disque-externe/appgestion;/mnt/nas/appgestion
```

Garanties du mécanisme :

- **empreintes revérifiées à l'arrivée** : une copie tronquée par un disque
  plein ou un lien réseau coupé est détectée tout de suite, pas le jour de la
  panne ;
- **copie atomique** : chaque fichier transite par un `.part` renommé en
  dernier, donc une copie interrompue ne laisse jamais un lot d'apparence
  complète ;
- **échec bruyant** : le dossier parent d'une destination doit exister. Si le
  disque est débranché ou le partage non monté, la copie échoue au lieu de
  fabriquer un dossier local qui ressemble à une sauvegarde externe sans en
  être une ;
- **destinations indépendantes** : un NAS injoignable n'empêche pas la copie
  vers le disque externe ;
- **rotation** à la destination (`BACKUP_OFFSITE_RETENTION_LOTS`), pour ne pas
  la saturer.

L'état des copies est visible dans **Administration → Sauvegardes**, remonté
dans le digest de notifications, et contrôlable en ligne de commande :

```bash
python tools/run_reliability_checks.py --require-offsite
```

### Restauration

```bash
python tools/restore_instance.py --db backups/ma_sauvegarde.db --uploads backups/ma_sauvegarde_uploads.zip
```

ou, avec PostgreSQL :

```bash
python tools/restore_instance.py --db backups/ma_sauvegarde.sql --uploads backups/ma_sauvegarde_uploads.zip
```

### Recommandations

- Faire une sauvegarde avant chaque mise à jour.
- Tester régulièrement une restauration sur une instance de préproduction :
  une sauvegarde jamais restaurée est une hypothèse, pas une sauvegarde.
- Renseigner `BACKUP_OFFSITE_DIRS` : sans copie hors serveur, la perte de la
  machine est définitive.
- Vérifier de temps en temps que la destination externe est bien alimentée
  (Administration → Sauvegardes, ou `tools/run_reliability_checks.py --require-offsite`).
- Ne pas versionner le dossier `backups/`.

---

## Maintenance opérationnelle

### Logs applicatifs

Les erreurs et avertissements sont écrits dans :

```text
$ERP_LOG_DIR/erreurs.log
```

ou, si `ERP_LOG_DIR` est absent :

```text
instance/logs/erreurs.log
```

Le fichier est rotatif : l'application conserve plusieurs fichiers de log pour éviter une croissance illimitée.

### Santé applicative

Endpoint :

```text
/healthz
```

Réponse attendue :

```json
{"status":"ok"}
```

### Migrations

Par défaut, `DB_AUTO_UPGRADE_ON_START=1` permet d'appliquer les migrations au démarrage.

En environnement sensible, une stratégie plus contrôlée est recommandée :

1. arrêter l'application ;
2. sauvegarder base et uploads ;
3. appliquer la mise à jour ;
4. démarrer l'application ;
5. vérifier `/healthz` ;
6. vérifier les logs ;
7. lancer les tests ou smoke checks disponibles.

### Contrôles recommandés après mise à jour

```bash
python tools/preflight_deploy.py
python tools/run_reliability_checks.py
python -m pytest
```

En production, `python -m pytest` doit être lancé uniquement si l'environnement est prévu pour cela et ne pointe pas vers une base réelle sensible. Les tests du dépôt sont conçus pour utiliser une base jetable lorsqu'ils sont lancés dans leur configuration standard.

---

## Sécurité

### À faire impérativement en production

- Définir `ERP_ENV=production`.
- Définir une `SECRET_KEY` longue, aléatoire et confidentielle.
- Utiliser HTTPS si l'application sort du LAN.
- Définir `SESSION_COOKIE_SECURE=1` derrière HTTPS.
- Restreindre l'accès réseau si l'application est interne.
- Sauvegarder régulièrement la base et les uploads.
- Vérifier les droits RBAC des utilisateurs.
- Surveiller `erreurs.log`.

### Données sensibles

L'application peut contenir :

- données personnelles de participants ;
- informations de suivi social ou insertion ;
- documents justificatifs ;
- données financières ;
- pièces jointes ;
- traces d'activité ;
- emails utilisateurs.

Il faut donc appliquer les pratiques habituelles :

- comptes nominatifs ;
- principe du moindre privilège ;
- mots de passe robustes ;
- sauvegardes protégées ;
- accès serveur limité ;
- suppression ou anonymisation selon les règles internes.

### RBAC

Les rôles principaux sont :

- `admin_tech` : administration technique, utilisateurs, RBAC, contrôle ;
- `direction` : accès global ;
- `finance` : accès global orienté pilotage ;
- `responsable_secteur` : accès métier large, généralement borné au secteur ;
- `animateur` : ses ateliers, ses présences et les publics de son secteur ;
- `accueil` : inscriptions, caisse et publics de toute la structure.

La liste complète est dans `app/rbac.py` (`ROLE_TEMPLATES`).

Les permissions sont initialisées automatiquement par le bootstrap RBAC.

---

## Structure du dépôt

```text
app/
  __init__.py                 # fabrique Flask, blueprints, init DB, contexte Jinja
  auth/                       # connexion, déconnexion, reset password
  admin/                      # administration utilisateurs, RBAC, instance
  activite/                   # ateliers, sessions, émargement, attestations, kiosk
  participants/               # fiches participants, recherche, doublons
  inscriptions_annuelles/     # campagne de rentrée : bulletins, règlements, export
  projets/                    # projets, actions, budgets, finance
  budget/                     # dépenses et justificatifs
  bilans/                     # bilans, exports, narratifs
  statsimpact/                # statistiques d'impact et exports
  insertion/                  # parcours insertion, certifications, référentiels
  pedagogie/                  # logique pédagogique
  previsionnel/               # budget prévisionnel et référentiels
  salaries/                   # espace salarié : heures sup, récupérations, frais km, coffre RH
  kiosk/                      # émargement sur tablette, seule façade publique
  nouvelle_interface/         # interface actuelle : menus par métier, pages refaites
  main/                       # accueil, agenda, adhésions et caisse, coûts, justification
  salles/, partenaires/, quartiers/, questionnaires/, transitions/, veille_financements/
  inventaire/, inventaire_materiel/
  aide/                       # contenu de l'aide intégrée
  pwa/                        # application installable sur téléphone et tablette
  setup/                      # assistant de premier démarrage
  models.py, rbac.py          # tables de la base ; rôles et permissions
  templates/                  # templates Jinja
  services/                   # services métier partagés
  utils/                      # helpers partagés

desktop/                      # distribution Windows : installateur, service, recettes

docs/
  PASSATION.md                # reprise / passation, procédures d'urgence
  GUIDE-WINDOWS.md            # installation, reprise, sauvegarde avec l'installateur
  GUIDE-LINUX.md              # installation, sauvegarde, mise à jour sous Linux
  AUDIT-SUIVI.md              # points d'audit réglés et points encore ouverts

deploy/linux/                 # fichiers du guide Linux : réglages, services, nginx

migrations/
  versions/                   # migrations Alembic

tests/
  conftest.py                 # fixtures de tests
  test_*.py                   # tests Pytest

tools/
  preflight_deploy.py         # diagnostic avant déploiement
  backup_instance.py          # sauvegarde base + uploads
  restore_instance.py         # restauration base + uploads
  verify_backup.py            # contrôle d'une sauvegarde, sans rien restaurer
  run_reliability_checks.py   # smoke checks de fiabilité
  smoke_crawl_buttons.py      # ouvre les pages à la suite et signale les liens cassés
  sync_portail.py, sync_geocodage.py, publish_programme.py   # tâches planifiables

config.py                     # configuration applicative
run_waitress.py               # démarrage Waitress
wsgi.py                       # point d'entrée WSGI
requirements.txt              # dépendances runtime
requirements-dev.txt          # dépendances dev/test
pytest.ini                    # configuration Pytest
```

---

## Dépannage

### L'application redirige vers `/setup/`

C'est normal si aucun utilisateur n'existe encore. Créez le premier compte administrateur via l'assistant.

### Erreur `SECRET_KEY par défaut interdite en production`

En production, définissez une vraie clé :

```bash
export SECRET_KEY="une-cle-longue-aleatoire"
export ERP_ENV=production
```

Sous Windows :

```bat
set SECRET_KEY=une-cle-longue-aleatoire
set ERP_ENV=production
```

### Les emails de reset ne partent pas

Vérifier :

- `MAIL_HOST` ;
- `MAIL_PORT` ;
- `MAIL_USERNAME` ;
- `MAIL_PASSWORD` ;
- `MAIL_USE_TLS` ;
- `MAIL_SENDER` ;
- `ERP_PUBLIC_BASE_URL`.

Consulter aussi `erreurs.log`.

### Les QR codes ou liens email pointent vers la mauvaise adresse

Définir :

```env
ERP_PUBLIC_BASE_URL=https://votre-url-publique
```

ou, en LAN :

```env
ERP_PUBLIC_BASE_URL=http://adresse-ip-du-serveur:8000
```

### Les uploads ne fonctionnent pas

Vérifier :

- `APP_UPLOAD_DIR` ;
- les droits d'écriture du processus applicatif ;
- l'espace disque ;
- la taille maximale `MAX_CONTENT_LENGTH`.

Le préflight peut aider :

```bash
python tools/preflight_deploy.py
```

### Une mise à jour casse le démarrage

Procédure recommandée :

1. consulter `erreurs.log` ;
2. vérifier les variables d'environnement ;
3. vérifier la connexion DB ;
4. restaurer la sauvegarde si nécessaire ;
5. relancer le préflight ;
6. relancer les smoke checks.

---

## Pistes d'évolution

Déjà réalisé depuis la première version de cette liste : `.env.example` versionné, page Administration → Santé du système, journalisation applicative (`erreurs.log`) à la place des sorties console, limitation des tentatives de connexion (`app/services/connexion_securite.py`) et des demandes de réinitialisation de mot de passe (`app/auth/routes.py`), restauration des archives zip protégée contre le « zip-slip », page des parcours par métier, assistant de bilan financeur et écrans de qualité des données.

Évolutions à faible effort et fort impact :

- ajouter des états vides pédagogiques là où il en manque ;
- automatiser quelques captures responsive.

Évolutions moyen terme :

- étendre le journal d'audit (`app/services/audit.py`, aujourd'hui centré sur les actions sensibles) en journal métier transverse ;
- refactor progressif des gros modules routes vers services ;
- exports PDF financeurs ;
- étendre les tests de fumée navigateur (Playwright) en vrais parcours de bout en bout.

Évolutions long terme :

- multi-structure / multi-tenant ;
- API interne ;
- workflows de validation ;
- intégration comptable ;
- tableaux de bord décisionnels avancés.

---

## Licence et usage

Ce dépôt est distribué sous **GNU Affero General Public License v3.0** (voir le fichier `LICENSE`).

Conséquence pratique de l'AGPL : toute personne à qui l'application est fournie — y compris **via le réseau**, ce qui est le cas d'une instance accessible par navigateur — peut exiger le code source correspondant, modifications comprises. Une reprise ou une adaptation par une autre structure est donc permise, à condition de rester sous la même licence.

Corollaire : **aucun secret ne doit être versionné** dans ce dépôt (mots de passe, `SECRET_KEY`, jetons). Ils vivent dans le fichier `.env`, exclu par `.gitignore`.

---

## Support opérationnel minimal

Pour qualifier rapidement l'état d'une instance :

```bash
git status --short --branch
python tools/preflight_deploy.py
python tools/run_reliability_checks.py
python -m pytest
```

Puis vérifier dans le navigateur :

- `/healthz` ;
- `/` ;
- `/dashboard` ;
- `/controle/navigation` ;
- les logs dans `erreurs.log`.
