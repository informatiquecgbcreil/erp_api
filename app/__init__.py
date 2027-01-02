import logging
import os
from logging.handlers import RotatingFileHandler

from flask import Flask, url_for, request, redirect, session
from flask_login import current_user
from werkzeug.routing import BuildError

from sqlalchemy import text, inspect

from config import Config, DEFAULT_SECRET_KEY
from app.extensions import db, login_manager, csrf, migrate
from app.models import User
from app.services.dashboard_customization import load_dashboard_pref


class _DatabasePrivacyFilter(logging.Filter):
    """Un diagnostic SQL ne doit pas recopier ses paramètres ou le DETAIL du pilote."""
    def filter(self, record):
        from sqlalchemy.exc import SQLAlchemyError
        import traceback
        error = record.exc_info[1] if record.exc_info else None
        seen = set()
        while error is not None and id(error) not in seen:
            seen.add(id(error))
            if isinstance(error, SQLAlchemyError):
                # hide_parameters ne masque pas le DETAIL PostgreSQL (« clé
                # email=... existe déjà »). Retirer aussi le texte de l'erreur,
                # y compris lorsqu'un appelant l'a recopié dans son message.
                record.msg = "Erreur de base de données (%s). Détails métier masqués."
                record.args = (type(error).__name__,)
                record.exc_text = "".join(
                    f'  File "{frame.filename}", line {frame.lineno}, in {frame.name}\n'
                    for frame in traceback.extract_tb(record.exc_info[2])
                )
                record.exc_info = None
                break
            error = error.__cause__ or error.__context__
        return True


def _configure_error_logging(app):
    """Journalise avertissements et erreurs dans un fichier avec rotation.

    En production (waitress sous Windows Server), les erreurs 500 sont
    invisibles sans cela : ce fichier est la boîte noire de l'application.
    Flask y écrit automatiquement la trace complète de chaque exception
    non gérée, avec l'URL concernée.

    Emplacement : ERP_LOG_DIR (variable d'environnement) ou, à défaut,
    le dossier instance/logs/. Rotation : 2 Mo x 10 fichiers.
    """
    log_dir = os.environ.get("ERP_LOG_DIR") or os.path.join(app.instance_path, "logs")
    os.makedirs(log_dir, exist_ok=True)

    handler = RotatingFileHandler(
        os.path.join(log_dir, "erreurs.log"),
        maxBytes=2_000_000,
        backupCount=10,
        encoding="utf-8",
    )
    handler.setLevel(logging.WARNING)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    )
    app.logger.addHandler(handler)
    if not any(isinstance(f, _DatabasePrivacyFilter) for f in app.logger.filters):
        # Filtre au niveau du logger : protège également stderr, repris dans
        # logs/runtime.log par le service Windows.
        app.logger.addFilter(_DatabasePrivacyFilter())


from flask.sessions import SecureCookieSessionInterface


class _SessionKiosqueHttp(SecureCookieSessionInterface):
    """Cookie de session « HTTPS uniquement »… sauf pour le kiosque en HTTP.

    En réseau, la distribution Windows sert l'administration en HTTPS
    (SESSION_COOKIE_SECURE=1) et le kiosque des téléphones en simple HTTP sur
    l'adresse du réseau local. Un cookie marqué Secure y est refusé par le
    navigateur : les messages du kiosque (« Code invalide », « Tu es déjà
    émargé(e) », « Merci ! ») ne s'affichaient jamais. Le kiosque n'ouvre
    aucune session de compte : son cookie ne porte que ces messages. Il
    n'est donc non sécurisé que pour les pages du kiosque servies en HTTP ;
    l'administration garde un cookie sécurisé.
    """

    def get_cookie_name(self, app):
        from flask import has_request_context, request
        name = super().get_cookie_name(app)
        if has_request_context() and request.path.startswith("/kiosk"):
            return name + "_kiosk"
        return name

    def get_cookie_secure(self, app):
        securise = super().get_cookie_secure(app)
        if securise:
            from flask import has_request_context, request as _requete

            if has_request_context() and not _requete.is_secure and _requete.blueprint == "kiosk":
                return False
        return securise


def _transactions_sqlite_fiables(engine) -> None:
    """SQLite : un point de sauvegarde toujours DANS une transaction.

    Le pilote ``sqlite3`` n'ouvre sa transaction qu'à la première écriture.
    Un ``SAVEPOINT`` émis avant (``begin_nested`` en tête de transaction :
    purge par lots, une fiche par point de sauvegarde) démarrait donc seul,
    et son ``RELEASE`` VALIDAIT pour de bon : l'annulation de la transaction
    extérieure ne défaisait plus rien. On ouvre la transaction juste avant le
    point de sauvegarde quand elle ne l'est pas encore. Les lectures gardent
    le comportement du pilote (pas de verrou tenu). Sans effet sur PostgreSQL.
    """
    if engine.dialect.name != "sqlite":
        return
    from sqlalchemy import event as _event

    if not _event.contains(engine, "savepoint", _sqlite_savepoint_en_transaction):
        _event.listen(engine, "savepoint", _sqlite_savepoint_en_transaction)


def _sqlite_savepoint_en_transaction(connexion, _nom):
    brute = connexion.connection.dbapi_connection
    if not brute.in_transaction:
        brute.execute("BEGIN")


def create_app():
    app = Flask(__name__, instance_relative_config=True, instance_path=Config.INSTANCE_DIR)
    app.config.from_object(Config)
    app.session_interface = _SessionKiosqueHttp()

    # Instance folder (sqlite db, uploads, etc.)
    os.makedirs(app.instance_path, exist_ok=True)

    _configure_error_logging(app)

    default_secret = app.config.get("SECRET_KEY") in {
        DEFAULT_SECRET_KEY, "change-me-local-dev", "remplacer-par-une-cle-tres-longue-et-aleatoire",
        "une-cle-longue-aleatoire",
    }
    is_prod_env = app.config.get("ERP_ENV") == "production"

    if is_prod_env and (default_secret or not app.config.get("SECRET_KEY") or len(app.config["SECRET_KEY"]) < 32):
        raise RuntimeError(
            "SECRET_KEY par défaut interdite en production. Définis SECRET_KEY via variable d'environnement."
        )

    if default_secret and not app.debug:
        app.logger.warning(
            "SECRET_KEY par défaut détectée. Définis SECRET_KEY via variable d'environnement pour la prod."
        )

    # Extensions
    db.init_app(app)
    with app.app_context():
        _transactions_sqlite_fiables(db.engine)
    # Dossier des migrations en chemin ABSOLU : Flask-Migrate le cherche sinon
    # par rapport au dossier courant, qui n'est pas celui du code quand
    # l'application est lancée par une tâche planifiée ou un service
    # (dossier courant C:\Windows\System32).
    migrate.init_app(app, db, directory=os.path.join(os.path.dirname(app.root_path), "migrations"))
    login_manager.init_app(app)
    csrf.init_app(app)

    # Aucune valeur NaN/infinie ne doit atteindre la base (caisse, dons…) :
    # un « nan » saisi rendait la caisse définitivement incalculable.
    from app.utils.montants import MontantIllisible, NombreNonFini, installer_garde_nombres
    installer_garde_nombres()
    # Tout versement a son encaissement : la caisse ne peut rien ignorer.
    from app.services.encaissements import installer_invariant_versements
    installer_invariant_versements()

    @app.context_processor
    def _jeton_formulaire():
        # Jeton à usage unique des formulaires d'argent : un double clic ou un
        # renvoi après coupure n'enregistre pas deux fois la même somme.
        import uuid as _uuid
        return {"nouveau_jeton": lambda: _uuid.uuid4().hex}

    # Exports Excel : une chaîne « =… » saisie (kiosque, fiche) reste du texte.
    from app.utils.xlsx_safe import installer_garde_formules
    installer_garde_formules()

    from app.services.mode_entrainement import EmissionEnEntrainement
    from app.services.registre_externe import RegistreErreur

    @app.errorhandler(EmissionEnEntrainement)
    def _emission_en_entrainement(error):
        # Refus voulu, pas une panne : rien dans erreurs.log (ni dans le rapport SOS).
        db.session.rollback()
        from flask import flash
        flash(f"{error} Rien n'a été enregistré.", "warning")
        retour = request.referrer if request.referrer and request.referrer.startswith(request.host_url) else "/"
        return redirect(retour), 303

    @app.errorhandler(RegistreErreur)
    def _registre_indisponible(error):
        # Un numéro de reçu ou de facture ne s'émet pas sans sa protection
        # hors base : rien n'est enregistré, l'utilisateur sait quoi faire.
        db.session.rollback()
        app.logger.error("Registre hors base indisponible : %s", getattr(error, "detail", "") or error)
        from flask import flash
        flash(f"{error} Rien n'a été enregistré. Si le problème persiste, un administrateur "
              "trouvera le détail dans Contrôle → Registres.", "danger")
        retour = request.referrer if request.referrer and request.referrer.startswith(request.host_url) else "/"
        return redirect(retour), 303

    @app.errorhandler(NombreNonFini)
    def _nombre_non_fini(error):
        db.session.rollback()
        app.logger.warning("Saisie refusée : %s", error)
        from flask import flash
        flash("Un montant ou un nombre saisi n'est pas valide : rien n'a été enregistré.", "danger")
        retour = request.referrer if request.referrer and request.referrer.startswith(request.host_url) else "/"
        return redirect(retour), 303

    # « 5.000 » vaut-il cinq mille ou cinq ? Un écran qui n'a pas prévu la
    # question ne doit ni deviner ni tomber en erreur : rien n'est enregistré,
    # la personne revient à son formulaire avec le message qui dit quoi écrire.
    @app.errorhandler(MontantIllisible)
    def _montant_illisible(error):
        db.session.rollback()
        from flask import flash
        flash(f"{error} Rien n'a été enregistré.", "danger")
        retour = request.referrer if request.referrer and request.referrer.startswith(request.host_url) else "/"
        if retour == request.url and request.method == "GET":
            retour = "/"  # sinon la page renverrait sur elle-même sans fin
        return redirect(retour), 303

    login_manager.login_view = "auth.login"

    # ------------------------------------------------------------------
    # Pages d'erreur en français, qui disent ce qui s'est passé : le droit
    # qui manque, l'adresse introuvable, le formulaire expiré… et, pour une
    # panne, une référence que l'administrateur retrouve dans erreurs.log.
    # ------------------------------------------------------------------
    from werkzeug.exceptions import HTTPException

    _ERREURS = {
        400: ("Demande invalide", "L'action demandée n'a pas pu être comprise. Revenez à l'écran précédent puis réessayez."),
        401: ("Connexion nécessaire", "Cette page demande d'être connecté. Connectez-vous puis recommencez."),
        403: ("Accès refusé", "Votre compte n'a pas accès à cette page."),
        404: ("Page introuvable", "Cette adresse ne correspond à aucune page, ou l'élément demandé n'existe plus "
                                   "(supprimé, archivé ou fusionné avec une autre fiche)."),
        405: ("Action non permise", "Cette adresse ne s'utilise pas de cette façon : passez par le bouton prévu "
                                     "dans l'application plutôt que par un lien ou un favori."),
        409: ("Opération en conflit", "Cette opération entre en conflit avec une autre en cours. Rechargez la page puis réessayez."),
        410: ("Élément expiré", "Cet élément n'est plus disponible. Recommencez l'opération depuis le début."),
        413: ("Fichier trop volumineux", "Le fichier envoyé dépasse la taille autorisée."),
        429: ("Trop de demandes", "Trop de demandes en peu de temps. Patientez une minute puis réessayez."),
        500: ("Une erreur est survenue", "L'application a rencontré un problème inattendu : l'action n'a sans doute "
                                          "pas été enregistrée. Réessayez dans quelques instants."),
        503: ("Service momentanément indisponible", "L'application est en maintenance ou surchargée. Réessayez dans quelques minutes."),
    }

    def _libelle_permission(code: str) -> str:
        from app.rbac import DEFAULT_PERMS
        return dict(DEFAULT_PERMS).get(code, code)

    def _decrire_erreur(erreur: HTTPException) -> dict:
        from flask import g as _g
        from flask_wtf.csrf import CSRFError

        code = erreur.code or 500
        titre, message = _ERREURS.get(code, ("Erreur", "La demande n'a pas pu aboutir."))
        details = []
        # Message rédigé par l'application (abort(403, description=…)) :
        # il dit mieux que tout autre ce qui s'est passé. Les descriptions par
        # défaut de Werkzeug, en anglais, sont écartées.
        propre = erreur.description if erreur.description and erreur.description != type(erreur).description else None
        if isinstance(erreur, CSRFError):
            titre = "Formulaire expiré"
            message = ("Ce formulaire est resté ouvert trop longtemps, ou la session a été fermée entre-temps : "
                       "il n'a pas été enregistré. Revenez à la page précédente, rechargez-la, puis recommencez.")
            propre = None
        elif code == 403 and getattr(_g, "permission_refusee", None):
            message = (f"Votre compte n'a pas le droit « {_libelle_permission(_g.permission_refusee)} ». "
                       "Si vous en avez besoin pour votre travail, demandez-le à la direction "
                       "(Administration → Droits d'accès).")
        elif code == 413:
            plafond = app.config.get("MAX_CONTENT_LENGTH")
            if plafond:
                message += f" Taille maximale : {plafond / (1024 * 1024):.0f} Mo."
        if propre:
            message = propre
        if code in (403, 404, 405):
            details.append(f"Adresse demandée : {request.path}")
        if code == 403 and current_user.is_authenticated:
            from app.rbac import ROLE_LABELS
            roles = ", ".join(ROLE_LABELS.get(r, r) for r in (current_user.role_codes or [])) or "aucun"
            details.append(f"Votre rôle : {roles} · Secteur : {current_user.secteur_assigne or 'aucun'}")
        return {"code": code, "titre": titre, "message": message, "details": details}

    @app.errorhandler(HTTPException)
    def _page_erreur(erreur):
        if erreur.code is None or erreur.code < 400:
            return erreur
        from flask import jsonify, render_template as _rendu

        if erreur.code >= 500:
            # Une base dans un état d'erreur ne doit pas empêcher d'afficher la page.
            try:
                db.session.rollback()
            except Exception:  # noqa: BLE001
                pass
        infos = _decrire_erreur(erreur)
        if erreur.code >= 500:
            import secrets
            from app.utils.dates import utcnow
            infos["reference"] = utcnow().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
            app.logger.error("Erreur %s affichée sous la référence %s (%s %s)",
                             erreur.code, infos["reference"], request.method, request.path)
            infos["details"].append(f"Référence à donner à l'administrateur : {infos['reference']}")
        if request.is_json or request.accept_mimetypes.best == "application/json":
            return jsonify(erreur=infos["titre"], detail=infos["message"]), erreur.code
        gabarit = "kiosk/erreur.html" if (request.blueprint == "kiosk" or request.path.startswith("/kiosk")) else "erreur.html"
        try:
            # Ni aide ni fil d'Ariane de la page refusée ou introuvable : ils
            # décriraient un écran que la personne ne voit pas.
            return _rendu(gabarit, erreur=infos, page_erreur=True, AIDE_PAGE=None), erreur.code
        except Exception:  # noqa: BLE001 — une page d'erreur ne doit jamais elle-même planter
            app.logger.exception("Page d'erreur impossible à afficher")
            from markupsafe import escape
            return (f"<!doctype html><html lang='fr'><meta charset='utf-8'><title>{escape(infos['titre'])}</title>"
                    f"<body style='font-family:sans-serif;max-width:40em;margin:10vh auto;line-height:1.5'>"
                    f"<h1>{escape(infos['titre'])}</h1><p>{escape(infos['message'])}</p>"
                    f"<p><a href='/'>Retour à l'accueil</a></p></body></html>", erreur.code)


    # ------------------------------------------------------------------
    # Jinja helper: safe_url_for
    # ------------------------------------------------------------------
    def safe_url_for(endpoint: str, fallback: str = "#", **values) -> str:
        try:
            return url_for(endpoint, **values)
        except BuildError:
            return fallback

    app.jinja_env.globals["safe_url_for"] = safe_url_for

    # Une donnée absente s'affiche vide, jamais « None ». Dans un formulaire,
    # ce mot repartait à l'enregistrement et devenait la donnée ; dans un
    # champ e-mail, le navigateur refusait d'enregistrer toute la fiche.
    app.jinja_env.finalize = lambda valeur: "" if valeur is None else valeur

    # Référentiel du genre. Posé en GLOBALE et non en context_processor :
    # une macro importée (« {% import "_genre.html" %} ») ne voit pas le
    # contexte de la page, mais voit les globales. Le libellé dépend de
    # l'âge (fille / femme, garçon / homme) : les gabarits ont besoin de la
    # fonction, pas d'une liste figée.
    from app.services.genre import (
        choix as _genre_choix,
        libelle as _genre_libelle,
        libelle_participant as _genre_de,
        normaliser as _genre_code,
    )

    app.jinja_env.globals["genre_choix"] = _genre_choix
    app.jinja_env.globals["genre_code"] = _genre_code
    app.jinja_env.globals["genre_libelle"] = _genre_libelle
    app.jinja_env.globals["genre_de"] = _genre_de

    from app.services.storage import send_media_file

    @app.route("/media/<path:filename>")
    def media_file(filename):
        from app.services.storage import authorize_public_media
        authorize_public_media(filename)
        return send_media_file(filename, as_attachment=False)

    @app.route("/healthz")
    def healthz():
        return {"status": "ok"}, 200

    @app.route("/sources")
    def source_archive():
        from flask import abort, send_file
        from pathlib import Path
        archive = app.config.get("SOURCE_ARCHIVE")
        if not archive or not Path(archive).is_file():
            abort(404)
        # Chemin fixé au déploiement, jamais issu d'un paramètre de requête.
        return send_file(archive, as_attachment=True, download_name="sources-Mon-Centre-Social.zip")

    @app.context_processor
    def _inject_source_offer():
        return {"SOURCE_URL": url_for("source_archive") if app.config.get("SOURCE_ARCHIVE")
                else "https://github.com/informatiquecgbcreil/erp_api"}

    @login_manager.user_loader
    def load_user(user_id):
        import hmac
        try:
            identifiant, _ = user_id.split(".", 1)
            user = db.session.get(User, int(identifiant))
        except (ValueError, AttributeError, TypeError):
            return None
        return user if user and user.is_active and hmac.compare_digest(user.get_id(), user_id) else None

    # ------------------------------------------------------------------
    # Blueprints
    # ------------------------------------------------------------------
    from app.auth.routes import bp as auth_bp
    from app.main.routes import bp as main_bp
    from app.budget.routes import bp as budget_bp
    from app.previsionnel.routes import bp as previsionnel_bp
    from app.projets.routes import bp as projets_bp
    from app.admin.routes import bp as admin_bp
    from app.activite import bp as activite_bp
    from app.kiosk import bp as kiosk_bp
    from app.statsimpact.routes import bp as statsimpact_bp
    from app.bilans.routes import bp as bilans_bp
    from app.inventaire.routes import bp as inventaire_bp
    from app.inventaire_materiel.routes import bp as inventaire_materiel_bp
    from app.participants.routes import bp as participants_bp
    from app.launcher import bp as launcher_bp
    from app.pwa import bp as pwa_bp
    from app.pedagogie.routes import bp as pedagogie_bp
    from app.quartiers import bp as quartiers_bp
    from app.partenaires import bp as partenaires_bp
    from app.questionnaires import bp as questionnaires_bp
    from app.transitions import bp as transitions_bp
    from app.insertion.routes import bp as insertion_bp
    from app.setup import bp as setup_bp
    from app.aide import bp as aide_bp
    from app.veille_financements import bp as veille_bp
    from app.inscriptions_annuelles import bp as inscriptions_annuelles_bp
    from app.salles import bp as salles_bp
    from app.salaries import bp as salaries_bp

    app.register_blueprint(setup_bp)
    app.register_blueprint(aide_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(budget_bp)
    app.register_blueprint(previsionnel_bp)
    app.register_blueprint(projets_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(activite_bp)
    app.register_blueprint(kiosk_bp)
    app.register_blueprint(statsimpact_bp)
    app.register_blueprint(bilans_bp)
    app.register_blueprint(inventaire_bp)
    app.register_blueprint(inventaire_materiel_bp)
    app.register_blueprint(participants_bp)
    app.register_blueprint(launcher_bp)
    app.register_blueprint(pwa_bp)
    app.register_blueprint(pedagogie_bp)
    app.register_blueprint(quartiers_bp)
    app.register_blueprint(partenaires_bp)
    app.register_blueprint(questionnaires_bp)
    app.register_blueprint(insertion_bp)
    app.register_blueprint(transitions_bp)
    app.register_blueprint(veille_bp)
    app.register_blueprint(inscriptions_annuelles_bp)
    app.register_blueprint(salles_bp)
    app.register_blueprint(salaries_bp)
    from app.nouvelle_interface.routes import bp as nouvelle_bp
    app.register_blueprint(nouvelle_bp)

    from app.services.modules import endpoint_module, module_enabled, can_manage_modules

    @app.before_request
    def _maintenance_restauration():
        # Restauration non terminée (en cours, interrompue ou en échec) : personne
        # ne travaille sur une base à moitié remise en service. Seules la
        # connexion et l'administration des sauvegardes restent ouvertes, pour
        # terminer ou annuler (droits habituels : admin:rbac).
        from app.services.sauvegarde import restauration_inachevee
        etat = restauration_inachevee()
        if etat is None:
            return None
        ouverts = {"static", "healthz", "auth.login", "auth.logout", "admin.sauvegardes",
                   "admin.sauvegarde_restaurer", "admin.sauvegarde_verifier"}
        if (request.endpoint or "") in ouverts:
            return None
        from markupsafe import escape
        securite = escape(etat.get("securite") or "—")
        page = (
            "<!doctype html><html lang='fr'><meta charset='utf-8'><title>Maintenance</title>"
            "<body style='font-family:sans-serif;max-width:720px;margin:40px auto;line-height:1.5'>"
            "<h1>Maintenance en cours</h1>"
            "<p>Une restauration de sauvegarde est en cours ou n'a pas pu se terminer. L'application est "
            "indisponible pour éviter tout travail sur une base incomplète.</p>"
            "<p><strong>Administrateur :</strong> ouvrez <a href='/admin/sauvegardes'>Administration → "
            "Sauvegardes</a>. Si la restauration a échoué, restaurez la sauvegarde de sécurité "
            f"<code>{securite}</code> (état d'avant la restauration), ou relancez la restauration voulue.</p>"
            "</body></html>")
        return page, 503, {"Retry-After": "120"}

    @app.before_request
    def _enforce_module_scope():
        from flask import abort
        import posixpath
        static_path = posixpath.normpath(str((request.view_args or {}).get("filename", "")).replace("\\", "/"))
        if request.endpoint == "static" and (static_path == "uploads" or static_path.startswith("uploads/")):
            abort(404)
        key = endpoint_module(request.endpoint or "")
        if key and not module_enabled(key):
            # Personne connectée : une page qui explique (outil non activé,
            # où l'activer) plutôt qu'une erreur « introuvable » déroutante.
            # Visiteur anonyme ou kiosque : rien à expliquer.
            if request.blueprint == "kiosk" or not current_user.is_authenticated:
                abort(404)
            from flask import render_template as _rendu
            from app.services.modules import CATALOG as _catalogue

            libelle, description = _catalogue.get(key, (key, ""))
            return _rendu("module_inactif.html", libelle=libelle, description=description,
                          peut_activer=can_manage_modules(current_user)), 403

    @app.after_request
    def _response_security(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        # Origine seule vers les autres sites (jamais les adresses internes,
        # qui peuvent contenir un identifiant de participant). « same-origin »
        # ne transmettait rien du tout, et les serveurs de tuiles
        # OpenStreetMap refusent alors les cartes (partenaires, quartiers).
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        if request.endpoint == "media_file":
            response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
            response.headers["Cache-Control"] = "private, no-store"
        # Vu par une personne connectée : souvent des noms, des dossiers, des
        # montants. Sans cela, le navigateur en garde une copie sur le disque,
        # lisible sur un portable volé, et « Retour » la remontre après la
        # déconnexion. Les fichiers de présentation (CSS, polices) restent gardés.
        elif (request.blueprint != "pwa" and not (request.endpoint or "").endswith("static")
              and "_user_id" in session and "no-store" not in response.headers.get("Cache-Control", "")):
            response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.after_request
    def _bouton_apres_telechargement(response):
        """Dit à la page que son fichier est parti : feedback-kit.js attend la
        disparition de ce témoin pour rendre le bouton grisé à l'envoi."""
        if "attente_fichier" in request.cookies and \
                response.headers.get("Content-Disposition", "").lower().startswith("attachment"):
            response.delete_cookie("attente_fichier", path="/", samesite="Lax")
        return response

    # Seules routes autorisées à renvoyer le navigateur vers un autre site.
    _REDIRECTIONS_EXTERNES_AUTORISEES = {"main.google_agenda_connecter"}

    def _hotes_autorises() -> set[str]:
        """Hôtes vers lesquels une redirection reste « interne »."""
        from urllib.parse import urlsplit as _us

        hotes = {(request.host or "").lower()}
        for cle in ("PUBLIC_BASE_URL", "KIOSK_PUBLIC_BASE_URL"):
            valeur = (app.config.get(cle) or "").strip()
            if valeur:
                hotes.add(_us(valeur).netloc.lower())
        kiosque = (app.config.get("KIOSK_PUBLIC_HOST") or "").strip().lower()
        if kiosque:
            hotes.add(kiosque)
        hotes.discard("")
        return hotes

    @app.after_request
    def _bloquer_redirections_ouvertes(reponse):
        """Filet de sécurité contre les redirections ouvertes.

        Une vingtaine d'écrans renvoient vers l'adresse reçue dans un champ
        « next » / « retour » ou dans l'en-tête Referer. Un lien piégé pouvait
        ainsi faire atterrir un utilisateur connecté sur un site imitant
        l'application (hameçonnage). Plutôt que de compter sur chaque écran,
        on vérifie ici toute redirection : si elle sort de l'application
        (autre hôte, « //site », « /\\site », « https:site », schéma exotique,
        caractère de contrôle), elle est remplacée par l'accueil.
        """
        if reponse.status_code not in (301, 302, 303, 307, 308):
            return reponse
        if (request.endpoint or "") in _REDIRECTIONS_EXTERNES_AUTORISEES:
            return reponse
        cible = (reponse.headers.get("Location") or "").strip()
        if not cible:
            return reponse
        from urllib.parse import urlsplit

        # Les navigateurs lisent « \\ » comme « / » : « /\\site.fr » == « //site.fr ».
        normalisee = cible.replace("\\", "/")
        if any(ord(c) < 33 or ord(c) == 127 for c in normalisee):
            externe = True
        else:
            morceaux = urlsplit(normalisee)
            hotes = _hotes_autorises()
            if morceaux.scheme:
                # « https:site.fr » devient « https:///site.fr » une fois encodé :
                # schéma sans hôte, que le navigateur complète vers site.fr.
                externe = (morceaux.scheme.lower() not in {"http", "https"}
                           or morceaux.netloc.lower() not in hotes)
            elif morceaux.netloc:
                externe = morceaux.netloc.lower() not in hotes
            else:
                # « ////site.fr » : chemin commençant par « // », lu comme un hôte.
                externe = morceaux.path.startswith("//")
        if externe:
            app.logger.warning("Redirection externe bloquée vers %r (page %s)", cible, request.path)
            reponse.headers["Location"] = "/"
        return reponse

    @app.context_processor
    def _inject_modules():
        return {"module_enabled": module_enabled,
                "can_manage_modules": can_manage_modules(current_user)}

    # Blocage automatique des salles : une séance ou un créneau d'agenda
    # qui porte une salle crée son occupation tout seul, quel que soit le
    # chemin d'écriture (saisie, grille hebdo, import Excel, reprise
    # historique…). Un point d'écoute unique plutôt que sept appels
    # dispersés qu'on finirait par oublier d'ajouter au huitième.
    from app.services.salles import enregistrer_synchronisation_auto
    enregistrer_synchronisation_auto()

    # Recherche accent-insensible : le « lower() » de SQLite ne connaît que
    # l'ASCII, si bien qu'« Étienne » ne se trouvait pas lui-même. On donne
    # à la base la même normalisation que celle appliquée à ce qu'on tape.
    from app.services.recherche_texte import installer as installer_recherche_texte
    installer_recherche_texte()

    @app.before_request
    def _controler_session_equipe():
        """Fin de session après inactivité, durée maximale et session fermée
        par une déconnexion (mineur sécurité de l'audit). Le kiosque, qui
        n'utilise pas de compte, n'est pas concerné."""
        from flask import flash as _flash, redirect as _redirect, session as _session
        from flask_login import logout_user as _logout_user
        endpoint = request.endpoint or ""
        if (not current_user.is_authenticated or request.blueprint == "kiosk"
                or endpoint.startswith("static") or endpoint in {"healthz", "auth.logout"}):
            return None
        from app.services.sessions_securite import motif_de_fin
        motif = motif_de_fin(current_user)
        if motif is None:
            from app.services.acces_dehors import noter_entree
            noter_entree(current_user)
            return None
        _logout_user()
        _session.clear()
        _flash(motif, "warning")
        return _redirect(url_for("auth.login"))

    @app.before_request
    def _choisir_son_mot_de_passe():
        """Un mot de passe provisoire n'ouvre qu'une page : celle où l'on choisit le sien."""
        from flask import redirect as _redirect
        endpoint = request.endpoint or ""
        if (not current_user.is_authenticated or not current_user.mdp_provisoire or request.blueprint == "kiosk"
                or endpoint.startswith(("static", "pwa."))
                or endpoint in {"healthz", "media_file", "auth.logout", "auth.choisir_mot_de_passe"}):
            return None
        return _redirect(url_for("auth.choisir_mot_de_passe"))

    @app.before_request
    def _memoriser_contexte_de_travail():
        """Retient l'année et le secteur consultés, pour les proposer par
        défaut à l'écran suivant.

        Placé ici plutôt que dans chaque route : un écran qui ne parle ni
        d'année ni de secteur laisse le contexte intact, et aucune route
        n'a à s'en préoccuper. Le paramètre explicite gagne toujours — on
        ne fait que remplacer « repartir de l'année courante » par
        « reprendre là où on en était ».
        """
        from app.services.contexte import memoriser_depuis_la_requete

        try:
            memoriser_depuis_la_requete()
        except Exception:  # noqa: BLE001 - un confort ne casse jamais une page
            app.logger.debug("Contexte de travail : mémorisation ignorée", exc_info=True)
        return None

    @app.before_request
    def _facade_kiosque_publique():
        """Façade « hors les murs » : par l'hôte public (tunnel), SEUL le
        kiosque répond. Connexion, données et admin restent introuvables
        depuis l'extérieur — l'ERP ne sort pas du réseau local.

        Le test se fait sur le CHEMIN de l'URL (request.path), pas sur
        l'endpoint résolu : quand Flask doit encore rediriger vers la
        version avec « / » final (ex. /kiosk -> /kiosk/), l'endpoint
        n'est pas encore connu à ce stade et vaudrait None — un test sur
        l'endpoint bloquerait alors à tort le kiosque lui-même."""
        from app.services.public_ingress import is_public_ingress
        if not is_public_ingress():
            return None
        chemin = request.path or "/"
        if (
            chemin == "/kiosk" or chemin.startswith("/kiosk/")
            or chemin == "/static" or chemin.startswith("/static/")
            or chemin in {"/healthz", "/sources"}
            or chemin.startswith("/media/branding/")
            # Flux calendrier iCal : lu par Google/Apple depuis internet, protégé
            # par un jeton secret dans l'URL (aucune donnée personnelle exposée).
            or chemin.startswith("/calendrier/")
        ):
            return None
        return (
            "<!doctype html><html lang='fr'><meta charset='utf-8'>"
            "<title>Émargement</title>"
            "<body style='font-family:sans-serif;max-width:32em;margin:15vh auto;text-align:center;'>"
            "<h1>🖐️ Cet accès sert uniquement à l'émargement</h1>"
            "<p>Ouvre le lien ou scanne le QR code transmis par l'équipe pour pointer les présences "
            "d'une séance. Le reste de l'application n'est accessible que depuis la structure.</p>"
            "</body></html>",
            403,
        )

    @app.before_request
    def _ensure_initial_setup():
        from app.models import User

        endpoint = (request.endpoint or "")
        # pwa.* : manifeste et service worker doivent rester ce qu'ils sont
        # (JSON, JavaScript), jamais une redirection vers l'assistant.
        if (endpoint.startswith(("static", "setup.", "pwa."))
                or endpoint in {"media_file", "healthz", "source_archive"}):
            return None

        if User.query.count() == 0:
            return redirect(url_for("setup.wizard"))

        return None

    # ------------------------------------------------------------------
    # Purge RGPD quotidienne (anonymisation des participants inactifs).
    # Déclenchement paresseux: à la première requête du jour, sans
    # planificateur externe à configurer. Marqueur en mémoire pour que
    # le coût des autres requêtes soit nul.
    # ------------------------------------------------------------------
    _purge_marqueur = {"jour": None}
    from app.services.maintenance import enregistrer_commande
    enregistrer_commande(app)

    @app.before_request
    def _purge_rgpd_quotidienne():
        from datetime import date as _date

        endpoint = (request.endpoint or "")
        if endpoint.startswith("admin.historical_"):
            return None  # Une prévisualisation de migration ne déclenche aucune purge.
        if endpoint.startswith("static") or endpoint.startswith("setup.") or endpoint in {"media_file", "healthz", "source_archive"}:
            return None

        # Audit 3.5 : la requête ne fait que LANCER la maintenance du jour
        # (fil séparé) ; la purge elle-même ne tourne que si elle est activée.
        from app.utils.dates import utcnow
        aujourd_hui = utcnow().date()
        if _purge_marqueur["jour"] == aujourd_hui:
            return None
        _purge_marqueur["jour"] = aujourd_hui
        from app.services.maintenance import lancer
        lancer(app)
        return None

    # ------------------------------------------------------------------
    # Digest de notifications : au plus une fois par jour, même mécanique
    # que la purge (aucun planificateur externe). Inactif tant qu'aucun
    # type n'est coché dans Administration → Notifications.
    # ------------------------------------------------------------------
    _digest_marqueur = {"jour": None}

    @app.before_request
    def _digest_notifications_quotidien():
        from datetime import date as _date

        endpoint = (request.endpoint or "")
        if endpoint.startswith("admin.historical_"):
            return None
        if endpoint.startswith("static") or endpoint.startswith("setup.") or endpoint in {"media_file", "healthz", "source_archive"}:
            return None

        from app.utils.dates import utcnow
        aujourd_hui = utcnow().date()
        if _digest_marqueur["jour"] == aujourd_hui:
            return None
        _digest_marqueur["jour"] = aujourd_hui

        from app.services.notifications import digest_quotidien_si_necessaire, notifications_actives

        if notifications_actives():
            digest_quotidien_si_necessaire()
        # E-mails de l'espace salarié restés en file (serveur de mail
        # injoignable la veille) : nouvel essai une fois par jour.
        try:
            from app.services.courriels_rh import expedier_en_attente
            expedier_en_attente()
        except Exception:
            app.logger.warning("Relance quotidienne des e-mails RH impossible", exc_info=True)
        return None

    # ------------------------------------------------------------------
    # Veille financements : collecte automatique tous les 3 jours, même
    # mécanique paresseuse que la purge RGPD (aucun planificateur externe).
    # Le marqueur mémoire limite le test à une fois par jour et par
    # processus ; le service vérifie ensuite en base si les 3 jours sont
    # réellement écoulés, puis collecte dans un thread d'arrière-plan pour
    # ne jamais ralentir la requête en cours.
    # ------------------------------------------------------------------
    _veille_marqueur = {"jour": None}

    @app.before_request
    def _veille_financements_periodique():
        from datetime import date as _date

        endpoint = (request.endpoint or "")
        if endpoint.startswith("admin.historical_"):
            return None
        if endpoint.startswith("static") or endpoint.startswith("setup.") or endpoint in {"media_file", "healthz", "source_archive"}:
            return None

        # Jamais de collecte réseau pendant les tests, ni si désactivée.
        if app.config.get("TESTING") or not app.config.get("VEILLE_AUTO", True) or not module_enabled("finances"):
            return None

        aujourd_hui = _date.today()
        if _veille_marqueur["jour"] == aujourd_hui:
            return None
        _veille_marqueur["jour"] = aujourd_hui

        from app.services.veille_financements import lancer_rafraichissement_arriere_plan

        try:
            lancer_rafraichissement_arriere_plan(app)
        except Exception:
            app.logger.exception("Veille financements : échec du déclenchement")
        return None

    # ------------------------------------------------------------------
    # Google Agenda : synchro push temps réel. Les écouteurs SQLAlchemy
    # détectent séances/présences modifiées et poussent en arrière-plan
    # dès le commit ; un rattrapage périodique (même mécanique paresseuse
    # que la veille) resynchronise tout si quelque chose a été manqué.
    # Coût nul tant que GOOGLE_OAUTH_CLIENT_ID/SECRET ne sont pas définis.
    # ------------------------------------------------------------------
    from app.services.google_agenda import enregistrer_ecouteurs as _ga_ecouteurs

    _ga_ecouteurs(app)
    _google_agenda_marqueur = {"heure": None}

    @app.before_request
    def _google_agenda_rattrapage_periodique():
        from datetime import datetime as _datetime

        endpoint = (request.endpoint or "")
        if endpoint.startswith("admin.historical_"):
            return None
        if endpoint.startswith("static") or endpoint.startswith("setup.") or endpoint in {"media_file", "healthz", "source_archive"}:
            return None
        if app.config.get("TESTING") or not app.config.get("GOOGLE_AGENDA_AUTO", True) or not module_enabled("presences"):
            return None

        heure_courante = _datetime.now().strftime("%Y-%m-%d %H")
        if _google_agenda_marqueur["heure"] == heure_courante:
            return None
        _google_agenda_marqueur["heure"] = heure_courante

        from app.services.google_agenda import lancer_rattrapage_arriere_plan

        try:
            lancer_rattrapage_arriere_plan(app)
        except Exception:
            app.logger.exception("Google Agenda : échec du déclenchement du rattrapage")
        return None

    # ------------------------------------------------------------------
    # RBAC helpers
    # ------------------------------------------------------------------
    from app.rbac import bootstrap_rbac, can

    @app.context_processor
    def _inject_rbac_helpers():
        return {"can": can}

    # Libellés officiels des rôles, pour le badge du nom dans l'en-tête.
    from app.rbac import ROLE_LABELS
    app.jinja_env.globals["ROLE_LABELS"] = ROLE_LABELS

    @app.context_processor
    def _inject_alerte_certificat():
        # Certificat reconnu proche de l'échéance sans renouvellement :
        # bandeau pour les administrateurs seulement.
        if not current_user.is_authenticated or not can("admin:rbac"):
            return {}
        from app.services.certificat_https import alerte_certificat
        return {"alerte_certificat": alerte_certificat()}

    @app.context_processor
    def _inject_salles():
        """Liste des salles occupables, pour les listes déroulantes.

        Exposée comme fonction plutôt que comme valeur : elle n'est
        interrogée que par les gabarits qui en ont besoin (formulaire
        d'atelier, formulaire de séance), pas sur chaque page. Évite
        surtout de trimballer la même variable dans une dizaine d'appels
        à ``render_template`` répartis dans plusieurs modules.
        """
        def salles_occupables():
            try:
                from app.services.salles import espaces_reservables

                return espaces_reservables()
            except Exception:  # noqa: BLE001 - un formulaire ne doit jamais tomber pour ça
                return []

        def emplacements_stockage():
            """Les lieux où l'on range du matériel : salles ET armoires."""
            try:
                from app.services.salles import espaces_stockage

                return espaces_stockage()
            except Exception:  # noqa: BLE001
                return []

        def valeurs_deja_saisies(modele: str, champ: str, limite: int = 200):
            """Les valeurs distinctes déjà enregistrées dans une colonne.

            Sert à proposer une liste au lieu de laisser retaper. Un champ
            libre sans suggestion, c'est « MAIF », « Maif » et « maif » dans
            la même base, et trois lignes dans le moindre regroupement.
            """
            from app import models as _modeles

            try:
                classe = getattr(_modeles, modele, None)
                colonne = getattr(classe, champ, None)
                if colonne is None:
                    return []
                lignes = (
                    db.session.query(colonne)
                    .filter(colonne.isnot(None), colonne != "")
                    .distinct().order_by(colonne).limit(limite).all()
                )
                return [v for (v,) in lignes]
            except Exception:  # noqa: BLE001 - une suggestion n'empêche pas de saisir
                return []

        return {
            "salles_occupables": salles_occupables,
            "emplacements_stockage": emplacements_stockage,
            "valeurs_deja_saisies": valeurs_deja_saisies,
        }

    @app.context_processor
    def _inject_aide_contextuelle():
        # Aide « Comprendre cette page » : pilotée par le registre central
        # app/aide/contenu.py, affichée automatiquement par layout.html.
        from app.aide.contenu import AIDE_PAGES

        return {"AIDE_PAGE": AIDE_PAGES.get(request.endpoint or "")}

    @app.context_processor
    def inject_app_identity():
        from app.services.instance_settings import resolve_identity
        from app.services.storage import media_url
        from app.services.mode_entrainement import actif as entrainement_actif
        from app.services.territoire import territoire

        app_name, organization_name, app_logo_path, organization_logo_path = resolve_identity(
            app.config.get("APP_NAME", "App Gestion"),
            app.config.get("ORGANIZATION_NAME", "Votre structure"),
        )
        ui_mode = (session.get("ui_mode") or "").strip().lower()
        if current_user.is_authenticated:
            try:
                ui_mode = load_dashboard_pref(current_user).get("ui_mode") or ui_mode
            except Exception:
                pass
        if ui_mode not in {"simple", "expert"}:
            ui_mode = "simple"
        valid_device_modes = {"desktop", "mobile", "tablet", "kiosk"}
        requested_mode = (
            (request.args.get("device_mode") or "").strip().lower()
            or (session.get("ui_device_mode") or "").strip().lower()
            or (request.cookies.get("ui_device_mode") or "").strip().lower()
        )
        if requested_mode not in valid_device_modes:
            ua = (request.user_agent.string or "").lower()
            if "ipad" in ua or "tablet" in ua:
                requested_mode = "tablet"
            elif any(token in ua for token in ["iphone", "android", "mobile"]):
                requested_mode = "mobile"
            else:
                requested_mode = "desktop"
        endpoint = (request.endpoint or "").lower()
        if endpoint.startswith("kiosk."):
            requested_mode = "kiosk"
        guide_actif = None
        try:
            if current_user.is_authenticated:
                from app.services.guides import guide_actif_ctx
                guide_actif = guide_actif_ctx()
        except Exception:
            # Un guide cassé ne doit jamais casser une page.
            guide_actif = None
        # Nouvelle interface : vrai pour les comptes qui l'ont (nouveaux, ou l'ayant choisie).
        from app import nouvelle_interface
        from app.nouvelle_interface.menu import contexte as menu_nouveau
        from app.nouvelle_interface.coups_de_pouce import DUREES, mot_du_jour
        return {
            "NI": nouvelle_interface.active(),
            "ni_menu": menu_nouveau,
            # Une fonction : la base n'est lue que par les accueils, qui l'appellent.
            "mot_du_jour": mot_du_jour,
            "MOT_DU_JOUR_DUREES": DUREES,
            "APP_NAME": app_name,
            "ORGANIZATION_NAME": organization_name,
            "APP_LOGO_URL": media_url(app_logo_path) if app_logo_path else None,
            "ORGANIZATION_LOGO_URL": media_url(organization_logo_path) if organization_logo_path else None,
            "media_url": media_url,
            "UI_MODE": ui_mode,
            "UI_SIMPLIFIED": ui_mode == "simple",
            "UI_DEVICE_MODE": requested_mode,
            "GUIDE_ACTIF": guide_actif,
            "VILLE_SIEGE": territoire().ville_siege,
            "MODE_ENTRAINEMENT": entrainement_actif(),
        }

    # ------------------------------------------------------------------
    # ensure_schema : migrations légères SQLite / Postgres
    # ------------------------------------------------------------------
    def ensure_schema():
        dialect = db.engine.dialect.name
        insp = inspect(db.engine)

        def has_table(name):
            try:
                return insp.has_table(name)
            except Exception:
                return False

        def get_cols(table):
            if not has_table(table):
                return set()
            return {c["name"] for c in insp.get_columns(table)}

        def exec_sql(sql):
            db.session.execute(text(sql))

        def add_col(table, col, sql_sqlite, sql_pg):
            if col in get_cols(table):
                return
            if dialect == "sqlite":
                exec_sql(sql_sqlite)
            else:
                exec_sql(sql_pg)

        # --------------------------------------------------------------
        # 0) LEGACY : colonne user.role (OBLIGATOIRE pour le boot)
        # --------------------------------------------------------------
        try:
            add_col(
                "user",
                "role",
                'ALTER TABLE "user" ADD COLUMN role VARCHAR(50) NOT NULL DEFAULT "responsable_secteur"',
                'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS role VARCHAR(50) NOT NULL DEFAULT \'responsable_secteur\'',
            )
            db.session.commit()
        except Exception:
            db.session.rollback()

        # --------------------------------------------------------------
        # 1) Exemple : colonne nature sur ligne_budget
        # --------------------------------------------------------------
        try:
            add_col(
                "ligne_budget",
                "nature",
                "ALTER TABLE ligne_budget ADD COLUMN nature VARCHAR(10) NOT NULL DEFAULT 'charge'",
                "ALTER TABLE ligne_budget ADD COLUMN IF NOT EXISTS nature VARCHAR(10) NOT NULL DEFAULT 'charge'",
            )
            db.session.commit()
        except Exception:
            db.session.rollback()

        # --------------------------------------------------------------
        # 2) Quartiers: description libre
        # --------------------------------------------------------------
        try:
            add_col(
                "quartier",
                "description",
                "ALTER TABLE quartier ADD COLUMN description TEXT",
                "ALTER TABLE quartier ADD COLUMN IF NOT EXISTS description TEXT",
            )
            db.session.commit()
        except Exception:
            db.session.rollback()

        # --------------------------------------------------------------
        # 3) Bilans lourds : médias + frise chronologique
        # --------------------------------------------------------------
        try:
            add_col(
                "bilan_lourd_narratif",
                "photos_json",
                "ALTER TABLE bilan_lourd_narratif ADD COLUMN photos_json TEXT",
                "ALTER TABLE bilan_lourd_narratif ADD COLUMN IF NOT EXISTS photos_json TEXT",
            )
            add_col(
                "bilan_lourd_narratif",
                "timeline_json",
                "ALTER TABLE bilan_lourd_narratif ADD COLUMN timeline_json TEXT",
                "ALTER TABLE bilan_lourd_narratif ADD COLUMN IF NOT EXISTS timeline_json TEXT",
            )
            db.session.commit()
        except Exception:
            db.session.rollback()

    # ------------------------------------------------------------------
    # INIT DB (mode migration industrialisée)
    # ------------------------------------------------------------------
    with app.app_context():
        if app.config.get("DB_AUTO_UPGRADE_ON_START", True):
            try:
                from flask_migrate import upgrade

                insp_pre = inspect(db.engine)
                tables = set(insp_pre.get_table_names())
                has_legacy_core = {"user", "role", "permission", "atelier_activite"}.issubset(tables)
                if has_legacy_core and "alembic_version" not in tables:
                    raise RuntimeError(
                        "Base existante sans historique Alembic : démarrage refusé. "
                        "Faites analyser une copie du schéma avant la reprise ; aucun marquage automatique n'est effectué."
                    )

                upgrade()
            except Exception:
                app.logger.exception("Echec db upgrade au démarrage")
                raise

        if app.config.get("DB_ENABLE_LEGACY_SCHEMA_PATCH", False):
            ensure_schema()

        insp = inspect(db.engine)
        # Pendant une reprise, les colonnes manquantes d'une base ancienne ne
        # sont complétées qu'APRÈS les migrations : lire les comptes ici
        # échouerait (colonne « role » absente…). La reprise lance elle-même
        # ces initialisations une fois le schéma complété (audit 4.1).
        amorcage = os.environ.get("MCS_SKIP_BOOTSTRAP") != "1"
        if amorcage and insp.has_table("user") and insp.has_table("role") and insp.has_table("permission"):
            bootstrap_rbac()

            from app.secteurs import bootstrap_secteurs_from_config
            bootstrap_secteurs_from_config()

        # Registre des effacements RGPD : recopie hors base des effacements
        # validés restés en attente (arrêt brutal), classement de l'ancien
        # registre et réapplication après une restauration faite hors de
        # l'application. Ne bloque jamais le démarrage ; Contrôle affiche ce
        # qui reste à faire.
        if amorcage and insp.has_table("effacement_rgpd") and insp.has_table("participant"):
            from app.services.registre_effacements import synchroniser
            synchroniser()

        # str(url) masque déjà le mot de passe (***), mais on évite stdout :
        # une trace de log propre plutôt qu'un print non maîtrisé.
        app.logger.info("Base de données : %s (dialecte %s)", db.engine.url, db.engine.dialect.name)

        @app.context_processor
        def inject_secteurs():
            # Secteurs canoniques pour les formulaires.
            # Source: DB (Secteur) avec fallback config.
            from app.secteurs import get_secteur_labels
            return {"SECTEURS": get_secteur_labels(active_only=True)}


        return app
