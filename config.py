import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DEFAULT_SECRET_KEY = "Uneapplicationdesuivibudgétairequisimplifielaviedetoutlemondenormalement"


def _charger_dotenv(chemin: str) -> None:
    """Charge le fichier .env (clé=valeur) dans os.environ.

    - Les variables déjà présentes dans l'environnement restent prioritaires.
    - Format supporté: lignes 'CLE=valeur', commentaires '#', lignes vides.
    Permet au service Windows (NSSM/waitress) et aux scripts d'hériter de
    la même configuration sans dépendance externe.
    """
    try:
        with open(chemin, encoding="utf-8") as fh:
            for ligne in fh:
                ligne = ligne.strip()
                if not ligne or ligne.startswith("#") or "=" not in ligne:
                    continue
                cle, _, valeur = ligne.partition("=")
                cle = cle.strip()
                valeur = valeur.strip().strip('"').strip("'")
                if cle and cle not in os.environ:
                    os.environ[cle] = valeur
    except OSError:
        pass


_charger_dotenv(os.path.join(BASE_DIR, ".env"))

# Dossier des données du centre (registres hors base). Seulement s'il est réglé :
# un « data » créé d'office à côté du programme ne servait à rien, et empêchait
# l'application de démarrer sous Linux (/opt appartient à root).
if os.environ.get("APP_DATA_DIR"):
    os.makedirs(os.environ["APP_DATA_DIR"], exist_ok=True)


class Config:

    APP_NAME = os.environ.get("APP_NAME", "Mon Centre Social")
    ENABLED_MODULES = os.environ.get("MCS_MODULES")
    # L'assistant natif crée le premier compte avant l'ouverture du serveur.
    SETUP_DISABLED = os.environ.get("MCS_SETUP_DISABLED", "0") == "1"
    BACKUP_DIR = os.environ.get("MCS_BACKUP_DIR")
    ORGANIZATION_NAME = os.environ.get("ORGANIZATION_NAME", "Votre structure")
    ERP_ENV = os.environ.get("ERP_ENV", "development").strip().lower()

    SECRET_KEY = os.environ.get(
        "SECRET_KEY",
        DEFAULT_SECRET_KEY,
    )
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH", str(10 * 1024 * 1024)))
    WTF_CSRF_TIME_LIMIT = int(os.environ.get("WTF_CSRF_TIME_LIMIT", str(8 * 60 * 60)))

    # --- Cookies de session ---------------------------------------------------
    # HttpOnly: cookie jamais accessible en JavaScript (mitigation vol de session XSS).
    # SameSite=Lax: cookie non envoyé sur les requêtes cross-site (renfort CSRF).
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = os.environ.get("SESSION_COOKIE_SAMESITE", "Lax")
    # Secure: cookie transmis uniquement en HTTPS. Auto-activé si l'URL publique
    # est en https://, sinon surcharger via SESSION_COOKIE_SECURE=1.
    # Ne pas forcer sur un déploiement LAN en HTTP pur: la connexion casserait.
    _public_url = os.environ.get("ERP_PUBLIC_BASE_URL", "").strip().lower()
    SESSION_COOKIE_SECURE = os.environ.get(
        "SESSION_COOKIE_SECURE",
        "1" if _public_url.startswith("https://") else "0",
    ) in {"1", "true", "True", "yes", "YES"}
    # Sessions (mineur sécurité de l'audit) : déconnexion après inactivité et
    # durée maximale, quel que soit le navigateur (un cookie « de session »
    # peut survivre des semaines à la fermeture du navigateur).
    SESSION_INACTIVITE_MINUTES = int(os.environ.get("SESSION_INACTIVITE_MINUTES", "120"))
    SESSION_DUREE_MAX_HEURES = int(os.environ.get("SESSION_DUREE_MAX_HEURES", "12"))
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE

    # --- DB -----------------------------------------------------------------
    # Objectif :
    # - Priorité aux variables d'environnement (Postgres ou autre)
    # - Fallback SQLite local si rien n'est défini
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # pool_pre_ping : vérifier une connexion gardée en réserve avant de s'en
    # servir. Quand PostgreSQL redémarre (mise à jour Windows, restauration),
    # les anciennes sont mortes, et chaque poste voyait une page d'erreur avant
    # que l'application s'en aperçoive.
    SQLALCHEMY_ENGINE_OPTIONS = {"hide_parameters": True, "pool_pre_ping": True}

    INSTANCE_DIR = os.environ.get("MCS_INSTANCE_DIR", os.path.join(BASE_DIR, "instance"))
    os.makedirs(INSTANCE_DIR, exist_ok=True)

    # Fallback SQLite unique (stable, version Flask standard)
    DB_PATH = os.path.join(INSTANCE_DIR, "database.db")
    _default_sqlite_uri = "sqlite:///" + DB_PATH.replace("\\", "/")

    # Priorité aux variables d'environnement (dans cet ordre)
    _db_url = (
        os.environ.get("SQLALCHEMY_DATABASE_URI")
        or os.environ.get("DATABASE_URL")
        or _default_sqlite_uri
    )

    # Compat anciens formats (Heroku-like)
    if _db_url.startswith("postgres://"):
        _db_url = _db_url.replace("postgres://", "postgresql://", 1)

    # Un « postgresql:// » sans pilote explicite fait chercher psycopg2 à
    # SQLAlchemy — c'est son défaut historique. Or nous tournons sur
    # psycopg 3. Sans cette bascule, une installation neuve démarre sur
    # « ModuleNotFoundError: No module named 'psycopg2' » alors que le
    # pilote est bien installé, simplement pas celui qu'on lui demande.
    # On ne touche à rien si l'URL nomme déjà son pilote (« +psycopg »,
    # « +psycopg2 », « +pg8000 »…) : le choix explicite gagne toujours.
    if _db_url.startswith("postgresql://"):
        try:
            import psycopg  # noqa: F401  (psycopg 3)
        except ImportError:
            pass
        else:
            _db_url = _db_url.replace("postgresql://", "postgresql+psycopg://", 1)

    SQLALCHEMY_DATABASE_URI = _db_url

    # --- Domaines / constantes ----------------------------------------------
    # Secteurs du centre d'origine, pour les bases d'avant la table Secteur.
    # Un nouveau centre choisit les siens au premier démarrage (app/secteurs.py).
    SECTEURS = [
        "Numérique",
        "Familles",
        "EPE",
        "Santé Transition",
        "Insertion Sociale et Professionnelle",
        "Animation Globale",
    ]

    # SMTP optionnel (envoi des feuilles d'émargement)
    MAIL_HOST = os.environ.get("MAIL_HOST", "")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "1") in {"1", "true", "True", "yes", "YES"}
    MAIL_SENDER = os.environ.get("MAIL_SENDER", "")
    MAIL_TIMEOUT_SECONDS = float(os.environ.get("MAIL_TIMEOUT_SECONDS", "10"))

    # URL publique (LAN) de l'application, utilisée pour générer des QR codes.
    # Exemple : http://erp-cgb:8000 ou http://192.168.1.10:8000
    PUBLIC_BASE_URL = os.environ.get("ERP_PUBLIC_BASE_URL", "")
    SOURCE_ARCHIVE = os.environ.get("MCS_SOURCE_ARCHIVE", "")

    # --- Synchronisation Google Agenda (push temps réel) ---------------------
    # Identifiants OAuth 2.0 créés dans la console Google Cloud (type
    # « application Web », URI de redirection : <URL publique>/mon-agenda/google/retour).
    # Vides = fonctionnalité masquée ; le flux iCal reste disponible.
    # Mode d'emploi : docs/google-agenda.md
    GOOGLE_OAUTH_CLIENT_ID = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    GOOGLE_OAUTH_CLIENT_SECRET = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()
    # Base de l'URI de retour OAuth, si différente de l'URL publique. Google
    # n'accepte en http que localhost/127.0.0.1 (port libre) : quand
    # ERP_PUBLIC_BASE_URL pointe sur l'IP LAN (QR codes), mettre ici
    # http://127.0.0.1:<port> et faire la connexion Google depuis le serveur.
    GOOGLE_OAUTH_REDIRECT_BASE = os.environ.get("GOOGLE_OAUTH_REDIRECT_BASE", "").strip().rstrip("/")

    # Façade kiosque « hors les murs » : nom d'hôte PUBLIC (tunnel Cloudflare,
    # Tailscale Funnel…) par lequel SEUL l'émargement kiosque doit répondre.
    # Quand une requête arrive par cet hôte, tout le reste de l'application
    # (connexion, données, admin) renvoie 403. Vide = désactivé.
    # Exemple : kiosque-cgb.exemple.fr (sans http:// ni port).
    KIOSK_PUBLIC_HOST = os.environ.get("KIOSK_PUBLIC_HOST", "").strip().lower()
    # Noms sous lesquels les salariés joignent l'ERP sur le réseau local, en
    # plus de ceux reconnus d'office (hôte de ERP_PUBLIC_BASE_URL, nom de ce
    # serveur, adresses IP privées ou du tailnet, noms en .local/.lan/
    # .home.arpa/.internal). Séparés par des virgules, ex. « erp-cgb,erp.cgb.fr ».
    # Sans effet si la façade « hors les murs » (KIOSK_PUBLIC_HOST) est vide.
    LAN_HOSTS = [h.strip().lower() for h in os.environ.get("ERP_LAN_HOSTS", "").split(",") if h.strip()]
    # Adresse LAN dédiée aux QR codes du kiosque Windows. Elle est générée par
    # l'assistant quand le mode réseau est choisi et reste distincte de l'URL
    # HTTPS d'administration (les téléphones n'ont alors aucun certificat à
    # installer). Une valeur explicite reste utile pour un reverse-proxy DSI.
    KIOSK_PUBLIC_BASE_URL = os.environ.get("KIOSK_PUBLIC_BASE_URL", "").strip().rstrip("/")

    # Répertoire des uploads (pièces jointes, logos, exports visuels).
    # Par défaut: ./static/uploads (compatible Windows/Linux + hébergement web simple).
    APP_UPLOAD_DIR = os.environ.get("APP_UPLOAD_DIR", os.path.join(BASE_DIR, "static", "uploads"))

    # Migration DB industrialisée
    DB_AUTO_UPGRADE_ON_START = os.environ.get("DB_AUTO_UPGRADE_ON_START", "1") in {"1", "true", "True", "yes", "YES"}
    DB_ENABLE_LEGACY_SCHEMA_PATCH = os.environ.get("DB_ENABLE_LEGACY_SCHEMA_PATCH", "0") in {"1", "true", "True", "yes", "YES"}

    # Réinitialisation mot de passe
    PASSWORD_RESET_TOKEN_MAX_AGE_SECONDS = int(os.environ.get("PASSWORD_RESET_TOKEN_MAX_AGE_SECONDS", "3600"))
    # Affichage du lien de réinitialisation dans la page (dev local sans SMTP).
    # DOIT rester désactivé par défaut: un lien valide affiché à l'écran permet
    # de prendre le contrôle d'un compte. Activer uniquement en local via
    # PASSWORD_RESET_ALLOW_DEBUG_LINK=1.
    PASSWORD_RESET_ALLOW_DEBUG_LINK = os.environ.get("PASSWORD_RESET_ALLOW_DEBUG_LINK", "0") in {"1", "true", "True", "yes", "YES"}

    # --- Publication du programme public (FTPS vers un hébergement) ----------
    # Pousse la page programme.html vers un site (ex: cPanel) en connexion
    # SORTANTE chiffrée (FTP_TLS). Optionnel : tant que l'hôte et les
    # identifiants ne sont pas renseignés, la publication est désactivée.
    PROGRAMME_FTP_HOST = os.environ.get("PROGRAMME_FTP_HOST", "")
    PROGRAMME_FTP_PORT = int(os.environ.get("PROGRAMME_FTP_PORT", "21"))
    PROGRAMME_FTP_USER = os.environ.get("PROGRAMME_FTP_USER", "")
    PROGRAMME_FTP_PASSWORD = os.environ.get("PROGRAMME_FTP_PASSWORD", "")
    PROGRAMME_FTP_DIR = os.environ.get("PROGRAMME_FTP_DIR", "")
    PROGRAMME_FTP_FILENAME = os.environ.get("PROGRAMME_FTP_FILENAME", "programme.html")
    PROGRAMME_PUBLIC_URL = os.environ.get("PROGRAMME_PUBLIC_URL", "")

    # --- Portail des apprenants (intégration REST externe) -------------------
    # Le portail ne stocke aucune donnée personnelle : on lui transmet seulement
    # notre ID interne de stagiaire (externalId). Auth par en-tête x-api-token.
    # Optionnel : tant que l'URL et le jeton ne sont pas renseignés,
    # l'intégration reste désactivée.
    PORTAIL_BASE_URL = os.environ.get("PORTAIL_BASE_URL", "")
    PORTAIL_TOKEN = os.environ.get("PORTAIL_TOKEN", "")

    # --- Cartographie / géocodage (Base Adresse Nationale) -------------------
    # Géocodage des adresses participants via l'API publique et gratuite de
    # l'État (https://api-adresse.data.gouv.fr) : aucune clé requise. On ne
    # transmet qu'une chaîne d'adresse (jamais l'identité). L'adresse reste
    # FACULTATIVE : sans adresse exploitable, le participant est « non localisé ».
    GEOCODAGE_BASE_URL = os.environ.get("GEOCODAGE_BASE_URL", "https://api-adresse.data.gouv.fr")
    GEOCODAGE_USER_AGENT = os.environ.get("GEOCODAGE_USER_AGENT", "AppGestion-ERP/1.0 (geocodage interne)")
    GEOCODAGE_BATCH = int(os.environ.get("GEOCODAGE_BATCH", "50"))
    # Fond de carte (tuiles). OpenStreetMap par défaut ; surchargeable pour
    # pointer un serveur de tuiles interne (utile en LAN sans Internet côté postes).
    CARTO_TILE_URL = os.environ.get(
        "CARTO_TILE_URL", "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
    )
    CARTO_TILE_ATTRIBUTION = os.environ.get(
        "CARTO_TILE_ATTRIBUTION", "© contributeurs OpenStreetMap"
    )

    # --- Sauvegardes ---------------------------------------------------------
    # Nombre de lots de sauvegarde conservés (rotation automatique) et seuil
    # d'alerte « aucune sauvegarde récente » (en jours).
    BACKUP_RETENTION_LOTS = int(os.environ.get("BACKUP_RETENTION_LOTS", "30"))
    BACKUP_ALERT_DAYS = int(os.environ.get("BACKUP_ALERT_DAYS", "2"))

    # Copies HORS SERVEUR des sauvegardes. Sans elles, les sauvegardes vivent
    # sur le disque qu'elles sont censées protéger : un serveur perdu (panne,
    # vol, rançongiciel, réinstallation) emporte l'application ET ses
    # sauvegardes. Chaque destination est un dossier accessible en écriture :
    # disque externe, partage réseau/NAS (UNC), ou dossier synchronisé par un
    # client cloud. Séparateur : point-virgule (ou une destination par ligne).
    #   BACKUP_OFFSITE_DIRS=D:\SauvegardesAppGestion;\\NAS\backups\appgestion
    BACKUP_OFFSITE_DIRS = os.environ.get("BACKUP_OFFSITE_DIRS", "")
    # Rétention propre aux destinations (défaut : celle du serveur).
    BACKUP_OFFSITE_RETENTION_LOTS = int(
        os.environ.get("BACKUP_OFFSITE_RETENTION_LOTS", "") or BACKUP_RETENTION_LOTS
    )
    # Seuil d'alerte « copie hors serveur trop ancienne » (défaut : celui des
    # sauvegardes locales). Une destination injoignable devient visible ici.
    BACKUP_OFFSITE_ALERT_DAYS = int(
        os.environ.get("BACKUP_OFFSITE_ALERT_DAYS", "") or BACKUP_ALERT_DAYS
    )

    # --- Bénévolat -----------------------------------------------------------
    # Taux horaire de valorisation du bénévolat (contributions volontaires,
    # compte 87) — usuellement le SMIC horaire chargé.
    BENEVOLAT_TAUX_HORAIRE = float(os.environ.get("BENEVOLAT_TAUX_HORAIRE", "13"))
