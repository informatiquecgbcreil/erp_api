import smtplib
import ssl
from email.message import EmailMessage
from socket import timeout as SocketTimeout
from urllib.parse import urljoin

from flask import Blueprint, current_app, render_template, request, redirect, session, url_for, flash
from flask_login import current_user, login_user, logout_user, login_required
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.extensions import db
from app.models import User
from app.services.instance_settings import resolve_mail_settings, resolve_public_base_url

bp = Blueprint("auth", __name__)

PASSWORD_RESET_SALT = "password-reset"
from werkzeug.security import generate_password_hash, check_password_hash
from app.utils.passwords import MIN_PASSWORD_LENGTH, PASSWORD_REQUIREMENT
_UNKNOWN_PASSWORD_HASH = generate_password_hash("compte-absent-non-utilisable")
# Mineur sécurité de l'audit : les anciens comptes gardaient un hachage
# PBKDF2, plus rapide que le hachage actuel ; la durée de réponse disait si
# un e-mail correspondait à un ancien compte. Chaque tentative vérifie donc
# UN hachage de chaque sorte (le vrai et un leurre), et le hachage d'un
# ancien compte est renouvelé à sa prochaine connexion réussie.
_LEURRE_PBKDF2 = generate_password_hash("compte-absent-non-utilisable", method="pbkdf2:sha256")


def _verifier_a_duree_constante(user, password: str) -> bool:
    ancien = bool(user) and (user.password_hash or "").startswith("pbkdf2:")
    if user is None:
        check_password_hash(_LEURRE_PBKDF2, password)
        check_password_hash(_UNKNOWN_PASSWORD_HASH, password)
        return False
    valide = user.check_password(password)
    check_password_hash(_UNKNOWN_PASSWORD_HASH if ancien else _LEURRE_PBKDF2, password)
    return valide


_DEMANDES_REINIT_ADRESSE = None
_DEMANDES_REINIT_EMAIL = None


def _limiteurs_reinitialisation():
    """Réinitialisation : 5 demandes par adresse et 3 par e-mail et par heure
    (mineur sécurité : aucun plafond, envoi de courriels en rafale)."""
    global _DEMANDES_REINIT_ADRESSE, _DEMANDES_REINIT_EMAIL
    if _DEMANDES_REINIT_ADRESSE is None:
        from app.utils.limiteur import Limiteur
        _DEMANDES_REINIT_ADRESSE = Limiteur(maximum=5, fenetre_secondes=3600)
        _DEMANDES_REINIT_EMAIL = Limiteur(maximum=3, fenetre_secondes=3600)
    return _DEMANDES_REINIT_ADRESSE, _DEMANDES_REINIT_EMAIL


def _reset_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"])


def _build_password_reset_token(user: User) -> str:
    """Construit un jeton signé invalide après changement de mot de passe."""
    payload = {
        "uid": user.id,
        "pwd_sig": (user.password_hash or "")[-24:],
    }
    return _reset_serializer().dumps(payload, salt=PASSWORD_RESET_SALT)


def _load_password_reset_user(token: str) -> User | None:
    max_age = int(current_app.config.get("PASSWORD_RESET_TOKEN_MAX_AGE_SECONDS", 3600))
    try:
        payload = _reset_serializer().loads(token, salt=PASSWORD_RESET_SALT, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None

    user = db.session.get(User, payload.get("uid"))
    if not user:
        return None

    if payload.get("pwd_sig") != (user.password_hash or "")[-24:]:
        return None

    return user




_HOTES_LOCAUX = {"localhost", "127.0.0.1", "::1", "[::1]"}


def _build_external_reset_link(token: str) -> str | None:
    """Construit un lien de reset utilisable hors du poste hôte.

    Sécurité (« empoisonnement du lien de réinitialisation ») : l'adresse
    du lien ne doit JAMAIS être déduite de l'en-tête Host de la requête,
    que l'auteur de la demande choisit librement. Sinon, il suffit de
    demander la réinitialisation du compte de la direction en annonçant
    « Host: site-pirate.fr » : l'e-mail légitime part avec un lien vers ce
    site, et le premier clic y dépose le jeton.

    D'où : URL publique configurée (installateur, page « Ma structure » ou
    ERP_PUBLIC_BASE_URL) ; à défaut, seul un accès local au serveur est
    accepté ; sinon, pas de lien du tout (journalisé).
    """
    public_base_url = resolve_public_base_url(current_app.config)
    reset_path = url_for("auth.password_reset_token", token=token)
    if public_base_url:
        return urljoin(public_base_url + "/", reset_path.lstrip("/"))

    hote = (request.host or "").rsplit(":", 1)[0].strip().lower() if request.host else ""
    if request.host and request.host.startswith("["):
        hote = request.host.split("]", 1)[0] + "]"
    if hote in _HOTES_LOCAUX:
        request_base = (request.host_url or "").strip().rstrip("/")
        return urljoin(request_base + "/", reset_path.lstrip("/"))

    current_app.logger.error(
        "Réinitialisation de mot de passe : aucune URL publique configurée "
        "(Administration > Ma structure, ou ERP_PUBLIC_BASE_URL). Lien non envoyé."
    )
    return None

def _send_password_reset_email(to_email: str, reset_link: str) -> bool:
    mail_cfg = resolve_mail_settings(current_app.config)
    host = mail_cfg["host"]
    sender = mail_cfg["sender"]
    if not host or not sender:
        return False

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to_email
    msg["Subject"] = f"{current_app.config.get('APP_NAME', 'Application')} - Réinitialisation du mot de passe"
    msg.set_content(
        "Bonjour,\n\n"
        "Une demande de réinitialisation de mot de passe a été reçue.\n"
        f"Lien de réinitialisation : {reset_link}\n\n"
        f"Ce lien expire dans {int(current_app.config.get('PASSWORD_RESET_TOKEN_MAX_AGE_SECONDS', 3600)) // 60} minutes.\n"
        "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message.\n"
    )

    port = int(mail_cfg["port"])
    use_tls = bool(mail_cfg["use_tls"])
    username = (mail_cfg["username"] or "").strip()
    password = mail_cfg["password"] or ""
    smtp_timeout = float(current_app.config.get("MAIL_TIMEOUT_SECONDS", 10))

    server = None
    try:
        # Compat fournisseurs: 465 = SSL implicite (SMTPS), 587 = STARTTLS explicite.
        use_ssl_implicit = (port == 465)
        if use_ssl_implicit:
            server = smtplib.SMTP_SSL(host, port, timeout=smtp_timeout, context=ssl.create_default_context())
            server.ehlo()
        else:
            server = smtplib.SMTP(host, port, timeout=smtp_timeout)
            server.ehlo()
            if use_tls:
                server.starttls(context=ssl.create_default_context())
                server.ehlo()

        if username and password:
            server.login(username, password)
        server.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException, SocketTimeout) as exc:
        current_app.logger.warning(
            "Password reset email send failed (host=%s port=%s tls=%s ssl_implicit=%s): %s",
            host,
            port,
            use_tls,
            (port == 465),
            exc,
        )
        return False
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass

@bp.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        from app.services.connexion_securite import (
            enregistrer_echec,
            enregistrer_succes,
            minutes_avant_deverrouillage,
        )

        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        adresse_ip = request.remote_addr

        from app.services.connexion_securite import minutes_avant_deverrouillage_adresse
        minutes = max(minutes_avant_deverrouillage(email, adresse_ip),
                      minutes_avant_deverrouillage_adresse(adresse_ip))
        if minutes > 0:
            flash(
                "Trop de tentatives échouées. Par sécurité, la connexion est "
                f"bloquée depuis cette adresse : réessayez dans {minutes} minute(s).",
                "danger",
            )
            current_app.logger.warning(
                "Connexion refusée (compte verrouillé) pour %s depuis %s", email, adresse_ip
            )
            return render_template("login.html")

        u = User.query.filter_by(email=email).first()
        valid = _verifier_a_duree_constante(u, password)
        if not u or not valid:
            minutes = enregistrer_echec(email, adresse_ip)
            if minutes > 0:
                current_app.logger.warning(
                    "Verrouillage déclenché pour %s depuis %s (%s min)",
                    email, adresse_ip, minutes,
                )
            flash("Identifiants invalides : vérifiez votre adresse e-mail et votre mot de passe.", "danger")
            return render_template("login.html")

        if not getattr(u, "actif", True):
            flash("Ce compte est désactivé. Contactez un administrateur.", "danger")
            current_app.logger.warning("Connexion refusée (compte désactivé) pour %s", email)
            return render_template("login.html")

        enregistrer_succes(email, adresse_ip)
        if (u.password_hash or "").startswith("pbkdf2:"):
            u.set_password(password)  # hachage renouvelé au format actuel
            db.session.commit()
        login_user(u)
        from app.services.sessions_securite import ouvrir
        ouvrir()
        return redirect(url_for("main.dashboard"))

    return render_template("login.html")


@bp.route("/password-reset", methods=["GET", "POST"])
def password_reset_request():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        user = User.query.filter_by(email=email).first()
        par_adresse, par_email = _limiteurs_reinitialisation()
        autorise = par_adresse.autoriser(request.remote_addr or "?") and par_email.autoriser(email)
        if not autorise:
            current_app.logger.warning("Réinitialisation : demandes trop nombreuses (adresse %s)", request.remote_addr)

        debug_link = None
        if user and autorise:
            token = _build_password_reset_token(user)
            reset_link = _build_external_reset_link(token)
            sent = bool(reset_link) and _send_password_reset_email(user.email, reset_link)

            if not sent and current_app.debug and current_app.config.get("PASSWORD_RESET_ALLOW_DEBUG_LINK", False):
                debug_link = reset_link

            current_app.logger.info("Password reset requested for %s (sent=%s)", user.email, sent)

        flash(
            "Si un compte correspond à cette adresse e-mail, un lien de réinitialisation vient de vous être envoyé.",
            "info",
        )
        return render_template("password_reset_request.html", debug_link=debug_link)

    return render_template("password_reset_request.html")


@bp.route("/password-reset/<token>", methods=["GET", "POST"])
def password_reset_token(token: str):
    user = _load_password_reset_user(token)
    if not user:
        flash("Le lien de réinitialisation est invalide ou expiré.", "danger")
        return redirect(url_for("auth.password_reset_request"))

    if request.method == "POST":
        password = request.form.get("password") or ""
        password_confirm = request.form.get("password_confirm") or ""

        if len(password) < MIN_PASSWORD_LENGTH:
            flash(PASSWORD_REQUIREMENT, "danger")
            return render_template("password_reset_form.html", token=token)
        if password != password_confirm:
            flash("La confirmation du mot de passe ne correspond pas.", "danger")
            return render_template("password_reset_form.html", token=token)

        user.set_password(password)
        user.mdp_provisoire = False
        db.session.commit()
        flash("Votre mot de passe a été réinitialisé. Vous pouvez vous connecter.", "success")
        return redirect(url_for("auth.login"))

    return render_template("password_reset_form.html", token=token)

_ESSAIS_MOT_DE_PASSE = None


def _limiteur_changement():
    """Cinq erreurs sur le mot de passe actuel par quart d'heure et par compte :
    un poste laissé ouvert à l'accueil ne doit pas servir à le deviner."""
    global _ESSAIS_MOT_DE_PASSE
    if _ESSAIS_MOT_DE_PASSE is None:
        from app.utils.limiteur import Limiteur
        _ESSAIS_MOT_DE_PASSE = Limiteur(maximum=5, fenetre_secondes=900)
    return _ESSAIS_MOT_DE_PASSE


def _refus_du_mot_de_passe_actuel() -> str | None:
    essais, cle = _limiteur_changement(), str(current_user.id)
    if essais.depasse(cle):
        return "Trop d'essais. Réessayez dans un quart d'heure, ou déconnectez-vous et passez par « Mot de passe oublié »."
    if current_user.check_password(request.form.get("password_actuel") or ""):
        return None
    essais.noter(cle)
    return "Ce n'est pas votre mot de passe actuel."


@bp.route("/mon-mot-de-passe", methods=["GET", "POST"])
@login_required
def choisir_mot_de_passe():
    """Choisir son mot de passe : à la première connexion, puis quand on veut.

    Le provisoire remis en main propre est connu d'au moins deux personnes :
    tant qu'il n'est pas remplacé, app/__init__.py ramène ici. Ensuite, le mot
    de passe actuel est demandé, sinon un poste laissé ouvert suffirait à
    prendre le compte de quelqu'un."""
    provisoire = bool(current_user.mdp_provisoire)
    probleme = None
    if request.method == "POST":
        password = request.form.get("password") or ""
        probleme = None if provisoire else _refus_du_mot_de_passe_actuel()
        if probleme:
            pass
        elif len(password) < MIN_PASSWORD_LENGTH:
            probleme = PASSWORD_REQUIREMENT
        elif password != (request.form.get("password_confirm") or ""):
            probleme = "Les deux mots de passe ne sont pas identiques."
        elif current_user.check_password(password):
            probleme = ("C'est le mot de passe provisoire : choisissez-en un autre, que vous serez seul·e à connaître."
                        if provisoire else "C'est déjà votre mot de passe : choisissez-en un autre.")
        else:
            current_user.set_password(password)
            current_user.mdp_provisoire = False
            db.session.commit()
            # La session est liée au mot de passe : sans cela, elle se fermerait
            # ici. Celles des autres appareils, elles, se ferment : c'est voulu.
            login_user(current_user._get_current_object())
            from app.services.audit import journaliser
            journaliser("user.password_self", cible=current_user.email)
            flash("C'est enregistré : ce mot de passe n'est connu que de vous."
                  + ("" if provisoire else " Sur vos autres appareils, il faudra vous reconnecter."), "success")
            return redirect(url_for("main.dashboard"))
    return (render_template("mot_de_passe_provisoire.html", probleme=probleme, provisoire=provisoire),
            400 if probleme else 200)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    from app.services.sessions_securite import fermer
    fermer()
    logout_user()
    session.clear()
    return redirect(url_for("auth.login"))
