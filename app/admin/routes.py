import os
import tempfile
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, jsonify
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

from app.extensions import db
from app.utils.dates import utcnow
from app.utils.passwords import MIN_PASSWORD_LENGTH, PASSWORD_REQUIREMENT, mot_de_passe_provisoire
from app.models import AccesDehors, User, Role, Permission, Secteur, InstanceSettings, Framework, Skill
from app.utils.delete_guard import commit_delete
from app.rbac import require_perm, can, can_access_secteur, HIDDEN_LEGACY_PERMS
from app.services.audit import journaliser
from app.services.storage import ensure_upload_subdir, media_relpath
from app.ateliers.excel_import import import_presences_from_xlsx

bp = Blueprint("admin", __name__, url_prefix="/admin")

CATEGORY_ORDER = [
    "Accueil et navigation",
    "Secteurs et portée",
    "Administration",
    "Contrôle",
    "Activité",
    "Ateliers",
    "Émargement",
    "Participants",
    "Insertion",
    "Quartiers",
    "Partenaires",
    "Questionnaires",
    "Inventaire",
    "Pédagogie",
    "Statistiques et bilans",
    "Projets",
    "Budget AAP",
    "Subventions",
    "Dépenses",
    "Espace salarié",
    "Heures sup et récupérations",
    "Frais kilométriques",
    "Salaires (confidentiel)",
    "Coffre-fort documents",
]


def _get_single_role_code_from_form() -> str | None:
    """Accept both old multi-select ('role_codes') and new single-select ('role_code' or 'roles')."""
    # Old UI: <select multiple name="role_codes">
    role_codes = request.form.getlist("role_codes")
    if role_codes:
        # take the first one deterministically
        return (role_codes[0] or "").strip() or None

    # New UI possibilities
    for key in ("role_code", "roles", "role"):
        v = (request.form.get(key) or "").strip()
        if v:
            return v
    return None


# ---------------------------------------------------------------------------
# Garde-fous « dernier administrateur » : ne jamais laisser une action vider
# l'ensemble des comptes ACTIFS capables de gérer les droits (admin:rbac),
# sous peine de verrouiller toute l'application.
# ---------------------------------------------------------------------------
def _role_ids_admin_rbac() -> set[int]:
    return {
        r.id for r in Role.query.all()
        if any(p.code == "admin:rbac" for p in (r.permissions or []))
    }


def _role_donne_admin(role) -> bool:
    return bool(role) and any(p.code == "admin:rbac" for p in (role.permissions or []))


def _role_attribuable(role) -> bool:
    """Mineur sécurité de l'audit : « admin:users » sans « admin:rbac »
    pouvait créer un compte doté d'un rôle plus puissant que le sien (rôle
    personnalisé de direction). Sans admin:rbac, on n'attribue qu'un rôle
    dont chaque permission est déjà la sienne, et jamais admin:rbac."""
    if role is None:
        return False
    if can("admin:rbac"):
        return True
    codes = {p.code for p in (role.permissions or [])}
    return "admin:rbac" not in codes and all(current_user.has_perm(code) for code in codes)


def _codes_perms(u) -> set[str]:
    return {p.code for r in (getattr(u, "roles", None) or []) for p in (r.permissions or [])}


def _refus_de_portee(u) -> str:
    """Pourquoi le compte connecté ne peut rien changer à « u » (vide : il peut).

    L'accès aux salaires passe avant tout, même pour qui gère les droits : un
    administrateur technique qui donne un nouveau mot de passe à la direction
    entrerait à sa place, et lirait les salaires qu'on lui refuse par ailleurs.
    Quand plus aucun compte ouvert n'a cet accès, _salaires_verrouilles() laisse
    faire : sans cela, un centre dont la direction est partie resterait bloqué.

    Pour le reste, pendant de _role_attribuable : sans ce contrôle,
    « admin:users » seul suffisait à changer le mot de passe d'un compte plus
    puissant, puis à se connecter à sa place. On compare les droits inscrits dans les rôles, pas has_perm() :
    un compte désactivé ou un outil éteint répondrait « aucun droit » et
    passerait à tort pour un compte ordinaire."""
    if _compte_a_salaires(u) and _salaires_verrouilles():
        return MESSAGE_COMPTE_SALAIRES
    if can("admin:rbac") or not _codes_perms(u) - _codes_perms(current_user):
        return ""
    return MESSAGE_HORS_DE_PORTEE


MESSAGE_HORS_DE_PORTEE = ("Ce compte a des droits que le vôtre n'a pas : seule une personne "
                          "qui gère les droits d'accès peut le modifier.")
MESSAGE_COMPTE_SALAIRES = ("Ce compte a accès aux salaires : seule une personne qui gère déjà les salaires peut "
                           "le modifier. En cas d'oubli, « Mot de passe oublié » sur la page de connexion envoie un lien par courriel.")


def _est_admin(u) -> bool:
    admin_ids = _role_ids_admin_rbac()
    return any(r.id in admin_ids for r in (getattr(u, "roles", None) or []))


def _nb_admins_actifs(exclure_user_id=None, exclure_role_id=None) -> int:
    """Comptes ACTIFS pouvant administrer (admin:rbac), en excluant
    éventuellement un utilisateur ou un rôle (pour simuler une action)."""
    admin_ids = _role_ids_admin_rbac()
    if exclure_role_id is not None:
        admin_ids = admin_ids - {exclure_role_id}
    n = 0
    for u in User.query.all():
        if exclure_user_id is not None and u.id == exclure_user_id:
            continue
        if not getattr(u, "actif", True):
            continue
        if any(r.id in admin_ids for r in (getattr(u, "roles", None) or [])):
            n += 1
    return n


# ---------------------------------------------------------------------------
# Garde-fou « salaires » : l'accès aux profils salariaux (salaires:gerer) ne se
# donne ni ne se retire que par quelqu'un qui l'a déjà. Sans cela, quiconque
# gère les droits (admin technique compris) pourrait s'ouvrir les salaires de
# l'équipe : l'application « Récup » garantissait cette étanchéité, l'ERP la
# conserve. Exception : tant qu'aucun compte actif n'a cet accès (premier
# paramétrage), l'administrateur peut le confier.
# ---------------------------------------------------------------------------
SALAIRES_PERM = "salaires:gerer"


def _role_donne_salaires(role) -> bool:
    return bool(role) and any(p.code == SALAIRES_PERM for p in (role.permissions or []))


def _compte_a_salaires(u) -> bool:
    return any(_role_donne_salaires(r) for r in (getattr(u, "roles", None) or []))


def _salaires_verrouilles() -> bool:
    """Vrai si le compte connecté ne peut pas toucher à l'accès aux salaires."""
    if _compte_a_salaires(current_user):
        return False
    # Un compte fermé pour un portable volé sera rouvert : il compte encore.
    # Sinon, l'administrateur technique qui ferme celui de la direction
    # ouvrirait du même geste les salaires qu'on lui refuse.
    return any((u.actif or (u.acces_dehors is not None and u.acces_dehors.perdu_le is not None)) and _compte_a_salaires(u)
               for u in User.query.all())


MESSAGE_SALAIRES = ("Accès aux salaires : seule une personne qui gère déjà les salaires "
                    "peut le donner ou le retirer.")


def _changement_role_refuse(u, nouveau_role) -> bool:
    """Changer le rôle de « u » ferait-il gagner ou perdre l'accès aux salaires ?"""
    return (_compte_a_salaires(u) != _role_donne_salaires(nouveau_role)) and _salaires_verrouilles()


def _changement_perms_refuse(role, perm_codes) -> bool:
    return ((SALAIRES_PERM in perm_codes) != _role_donne_salaires(role)) and _salaires_verrouilles()


# ---------------------------------------------------------------------------
# Les gestes eux-mêmes, avec leurs garde-fous et leur trace. Les écrans
# complets et ceux de la nouvelle interface (app/nouvelle_interface/reglages.py)
# passent tous par ici : un garde-fou recopié finit toujours par manquer
# quelque part.
# ---------------------------------------------------------------------------
class GesteRefuse(Exception):
    """Un garde-fou a dit non. Le message s'affiche tel quel."""


def ouvrir_compte(*, email: str, nom: str, password: str, role_code: str | None, secteur: str | None,
                  provisoire: bool = False):
    if User.query.filter_by(email=email).first():
        raise GesteRefuse("Un utilisateur utilisant cette adresse e-mail existe déjà.")
    role = Role.query.filter_by(code=role_code).first()
    if not _role_attribuable(role):
        raise GesteRefuse("Vous ne pouvez pas attribuer ce rôle : il donne des droits que votre compte n'a pas.")
    if _role_donne_salaires(role) and _salaires_verrouilles():
        raise GesteRefuse(MESSAGE_SALAIRES)
    from app import nouvelle_interface

    u = User(email=email, nom=nom or "Utilisateur", mdp_provisoire=provisoire)
    u.set_password(password)
    u.secteur_assigne = secteur
    u.roles.append(role)
    nouvelle_interface.pour_un_nouveau_compte(u)
    db.session.add(u)
    db.session.commit()
    journaliser("user.create", cible=email, details={"role": role_code, "secteur": secteur})
    return u


def verifier_role(u, nouveau_role) -> None:
    """Peut-on donner ce rôle à ce compte ? Sinon GesteRefuse."""
    if (not _role_donne_admin(nouveau_role) and getattr(u, "actif", True)
            and _nb_admins_actifs(exclure_user_id=u.id) == 0):
        raise GesteRefuse("Impossible : ce changement retirerait le dernier administrateur.")
    if _changement_role_refuse(u, nouveau_role):
        raise GesteRefuse(MESSAGE_SALAIRES)
    # Un autre métier qui garde les salaires passerait le contrôle précédent.
    if refus := _refus_de_portee(u):
        raise GesteRefuse(refus)


def fermer_ou_rouvrir(u, ouvrir: bool) -> None:
    if u.id == current_user.id:
        raise GesteRefuse("Vous ne pouvez pas désactiver votre propre compte.")
    if refus := _refus_de_portee(u):
        raise GesteRefuse(refus)
    if not ouvrir and _est_admin(u) and _nb_admins_actifs(exclure_user_id=u.id) == 0:
        raise GesteRefuse("Impossible de désactiver le dernier administrateur.")
    u.actif = ouvrir
    if ouvrir and u.acces_dehors is not None:
        u.acces_dehors.perdu_le = None
    db.session.commit()
    journaliser("user.enable" if ouvrir else "user.disable", cible=u.email)


# « Portable perdu ou volé ». L'administrateur technique s'en charge, même quand
# c'est le portable de la direction : attendre une autre direction, c'est laisser
# la page ouverte chez le voleur. L'exception s'arrête là : il ferme et rouvre,
# il ne voit ni ne choisit aucun mot de passe d'un compte à salaires.

def fermer_portable_perdu(u) -> None:
    if u.id == current_user.id:
        raise GesteRefuse("Vous ne pouvez pas fermer votre propre compte.")
    if not u.actif:
        raise GesteRefuse(f"Le compte de {u.nom} est déjà fermé.")
    u.actif = False
    u.sessions_coupees_le = utcnow()
    if u.acces_dehors is None:
        u.acces_dehors = AccesDehors()
    u.acces_dehors.perdu_le = utcnow()
    db.session.commit()
    journaliser("portable.perdu", cible=u.email)


def rouvrir_apres_perte(u) -> str | None:
    """Rouvre le compte. Rend le mot de passe provisoire à remettre, ou None
    quand la personne garde le sien et devra en changer en se connectant."""
    if u.actif or u.acces_dehors is None or u.acces_dehors.perdu_le is None:
        raise GesteRefuse(f"Le compte de {u.nom} n'a pas été fermé ici : il se rouvre dans « Comptes ».")
    nouveau = None
    if can("admin:users") and not _refus_de_portee(u):
        nouveau = mot_de_passe_provisoire()
        u.set_password(nouveau)
    u.actif = u.mdp_provisoire = True
    u.acces_dehors.perdu_le = None
    db.session.commit()
    journaliser("portable.rouvrir", cible=u.email)
    return nouveau


def appliquer_droits(role, perm_codes: set[str]) -> None:
    # Garde-fou : ne pas retirer admin:rbac si ce rôle est le dernier à
    # fournir l'accès administrateur à un compte actif.
    if (_role_donne_admin(role) and "admin:rbac" not in perm_codes
            and _nb_admins_actifs(exclure_role_id=role.id) == 0):
        raise GesteRefuse("Impossible : retirer « admin:rbac » de ce rôle verrouillerait l'administration.")
    if _changement_perms_refuse(role, perm_codes):
        raise GesteRefuse(MESSAGE_SALAIRES)
    role.permissions = Permission.query.filter(Permission.code.in_(perm_codes)).all()
    db.session.commit()
    journaliser("role.perms", cible=role.code, details={"nb": len(perm_codes)})


@bp.route("/users", methods=["GET", "POST"])
@login_required
@require_perm("admin:users")
def users():
    from app.models import User, Role
    from app.secteurs import get_secteur_labels

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        nom = request.form.get("nom", "").strip()
        password = request.form.get("password", "")
        role_code = request.form.get("role")
        secteur = request.form.get("secteur_assigne") or None

        if not email or not password or not role_code:
            flash("Certains champs obligatoires sont manquants.", "danger")
            return redirect(url_for("admin.users"))
        if len(password) < MIN_PASSWORD_LENGTH:
            flash(PASSWORD_REQUIREMENT, "danger")
            return redirect(url_for("admin.users"))

        try:
            u = ouvrir_compte(email=email, nom=nom, password=password, role_code=role_code, secteur=secteur)
        except GesteRefuse as refus:
            flash(str(refus), "danger")
            return redirect(url_for("admin.users"))
        # Espace salarié : relie le compte à sa fiche RH si le nom ne laisse aucun doute.
        from app.services.espace_salarie import salarie_de
        fiche = salarie_de(u)
        flash("Le compte utilisateur a bien été créé."
              + (f" Relié à la fiche salarié « {fiche.nom_complet} »." if fiche else ""), "success")
        return redirect(url_for("admin.users"))

    from app.nouvelle_interface import reglages_comptes as simple
    if simple.demandee():
        return simple.repondre()

    users = User.query.order_by(User.nom).all()
    roles = [r for r in Role.query.order_by(Role.code).all() if _role_attribuable(r)]
    secteurs = get_secteur_labels(active_only=True)

    # Les comptes à portée globale n'ont pas besoin d'un secteur assigné.
    role_sector_policy = {
        "admin_tech": {"allow_sector": False},
        "direction": {"allow_sector": False},
        "directrice": {"allow_sector": False},
        "finance": {"allow_sector": False},
    }

    return render_template(
        "admin_users.html",
        users=users,
        roles=roles,
        secteurs=secteurs,
        role_sector_policy=role_sector_policy,
        hors_de_portee={u.id for u in users if _refus_de_portee(u)},
    )


@bp.route("/delete/<int:user_id>", methods=["POST"])
@login_required
@require_perm("admin:users")
def delete_user(user_id):
    if current_user.id == user_id:
        flash("Vous ne pouvez pas supprimer votre propre compte.", "danger")
        return redirect(url_for("admin.users"))

    u = db.get_or_404(User, user_id)
    if refus := _refus_de_portee(u):
        flash(refus, "danger")
        return redirect(url_for("admin.users"))
    if _est_admin(u) and _nb_admins_actifs(exclure_user_id=u.id) == 0:
        flash("Impossible de supprimer le dernier administrateur (compte capable de gérer les droits).", "danger")
        return redirect(url_for("admin.users"))
    cible = u.email
    # La fiche salarié (et son historique RH) reste : seul le lien au compte saute.
    # L'ORM le fait lui-même, SQLite n'appliquant pas les ON DELETE SET NULL.
    from app.models import Salarie
    Salarie.query.filter_by(user_id=u.id).update({"user_id": None})
    db.session.delete(u)
    commit_delete(
        f"l'utilisateur « {u.nom} »",
        "Le compte utilisateur a bien été supprimé.",
        success_category="warning",
        blocked_message=f"Impossible de supprimer l'utilisateur « {u.nom} » : il est encore référencé ailleurs.",
    )
    journaliser("user.delete", cible=cible)
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@login_required
@require_perm("admin:users")
def edit_user(user_id):
    from app.secteurs import get_secteur_labels

    u = db.get_or_404(User, user_id)
    if refus := _refus_de_portee(u):
        flash(refus, "danger")
        return redirect(url_for("admin.users"))
    roles = Role.query.order_by(Role.code).all()
    secteurs = get_secteur_labels(active_only=True)

    if request.method == "POST":
        # Un secteur désactivé reste celui du compte tant qu'on n'en choisit pas
        # un autre : l'effacer fermerait à la personne tous ses écrans.
        secteur = (request.form.get("secteur_assigne", u.secteur_assigne or "")).strip()
        if secteur and secteur != (u.secteur_assigne or "").strip() and secteur not in secteurs:
            flash(f"Le secteur « {secteur} » n'est plus proposé. Rien n'a été enregistré.", "danger")
            return redirect(url_for("admin.edit_user", user_id=u.id))
        u.secteur_assigne = secteur or None
        nom = (request.form.get("nom") or "").strip()
        if nom:
            u.nom = nom

        # Changement de rôle : réservé à qui peut gérer les droits (admin:rbac).
        role_code = (request.form.get("role") or "").strip()
        if role_code and can("admin:rbac"):
            nouveau_role = Role.query.filter_by(code=role_code).first()
            try:
                verifier_role(u, nouveau_role)
            except GesteRefuse as refus:
                flash(str(refus), "danger")
                return redirect(url_for("admin.edit_user", user_id=u.id))
            if nouveau_role:
                u.roles = [nouveau_role]

        # Réinitialisation du mot de passe par l'admin (optionnel, sans SMTP).
        new_pw = request.form.get("password") or ""
        if new_pw:
            if len(new_pw) < MIN_PASSWORD_LENGTH:
                flash(PASSWORD_REQUIREMENT, "danger")
                return redirect(url_for("admin.edit_user", user_id=u.id))
            u.set_password(new_pw)
            current_app.logger.warning(
                "Mot de passe réinitialisé par admin %s pour %s",
                getattr(current_user, "email", "?"), u.email,
            )

        db.session.commit()
        journaliser("user.edit", cible=u.email,
                    details={"role_change": bool(role_code), "password_reset": bool(new_pw)})
        flash("Compte mis à jour.", "success")
        return redirect(url_for("admin.users"))

    return render_template(
        "admin_user_edit.html",
        u=u,
        roles=roles,
        secteurs=secteurs,
        current_role=(u.role_codes[0] if u.role_codes else ""),
        peut_changer_role=can("admin:rbac"),
    )


@bp.route("/users/<int:user_id>/toggle-actif", methods=["POST"])
@login_required
@require_perm("admin:users")
def toggle_user_actif(user_id):
    u = db.get_or_404(User, user_id)
    ouvrir = not getattr(u, "actif", True)
    try:
        fermer_ou_rouvrir(u, ouvrir)
    except GesteRefuse as refus:
        flash(str(refus), "danger")
        return redirect(url_for("admin.users"))
    if ouvrir:
        flash(f"Compte « {u.nom} » réactivé.", "success")
    else:
        flash(f"Compte « {u.nom} » désactivé (il ne peut plus se connecter).", "warning")
    return redirect(url_for("admin.users"))


@bp.route("/droits", methods=["GET", "POST"])
@login_required
@require_perm("admin:rbac")
def droits():
    """UI RBAC: attribuer des rôles à un user, et éditer les perms d'un rôle."""

    from app.nouvelle_interface import reglages_droits as simple
    if simple.demandee():
        return simple.repondre()

    from collections import OrderedDict

    roles = Role.query.order_by(Role.code.asc()).all()
    perms = (
        Permission.query
        .filter(~Permission.code.in_(HIDDEN_LEGACY_PERMS))
        .order_by(Permission.category.asc(), Permission.code.asc())
        .all()
    )
    users_list = User.query.order_by(User.nom.asc()).all()

    grouped_permissions = OrderedDict((cat, []) for cat in CATEGORY_ORDER)
    for perm in perms:
        cat = perm.category or "Autres"
        if cat not in grouped_permissions:
            grouped_permissions[cat] = []
        grouped_permissions[cat].append(perm)

    if request.method == "POST":
        action = request.form.get("action")

        # Une seule porte pour chaque geste : cette page recopiait les deux
        # enregistrements sans le garde-fou « dernier administrateur » ni la
        # trace dans l'historique.
        if action == "set_user_roles":
            return set_user_roles()
        if action == "set_role_perms":
            return save_role_perms()

    return render_template(
        "admin_droits.html",
        roles=roles,
        perms=perms,
        grouped_permissions=grouped_permissions,
        users_list=users_list,
        users=users_list,
    )


# ---------------------------------------------------------------------------
# RBAC: endpoints attendus par le template admin_droits.html
# ---------------------------------------------------------------------------

@bp.route("/set_user_roles", methods=["POST"])
@login_required
@require_perm("admin:users")
@require_perm("admin:rbac")
def set_user_roles():
    user_id = int(request.form.get("user_id") or 0)
    u = db.get_or_404(User, user_id)

    role_code = _get_single_role_code_from_form()

    # Garde-fou : ne pas retirer le dernier administrateur.
    nouveau_role = Role.query.filter_by(code=role_code).first() if role_code else None
    try:
        verifier_role(u, nouveau_role)
    except GesteRefuse as refus:
        flash(str(refus), "danger")
        return redirect(url_for("admin.droits"))

    # Force: 1 seul rôle RBAC
    u.roles = []
    if role_code:
        r = Role.query.filter_by(code=role_code).first()
        if r:
            u.roles.append(r)
            # legacy sync

    db.session.commit()
    journaliser("user.role", cible=u.email, details={"role": role_code})
    flash("Les rôles de l’utilisateur ont bien été mis à jour.", "success")
    return redirect(url_for("admin.droits"))


@bp.route("/save_role_perms", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def save_role_perms():
    role_code = (request.form.get("role_code") or "").strip()
    perm_codes = set(request.form.getlist("perm_codes"))

    role = Role.query.filter_by(code=role_code).first_or_404()

    try:
        appliquer_droits(role, perm_codes)
    except GesteRefuse as refus:
        flash(str(refus), "danger")
        return redirect(url_for("admin.droits"))
    flash("Les permissions du rôle ont bien été mises à jour.", "success")
    return redirect(url_for("admin.droits"))


@bp.route("/create_role", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def create_role():
    code = (request.form.get("code") or "").strip()
    label = (request.form.get("label") or "").strip() or None

    if not code:
        flash("Le code du rôle est obligatoire.", "danger")
        return redirect(url_for("admin.droits"))

    if Role.query.filter_by(code=code).first():
        flash("Un rôle avec ce code existe déjà.", "warning")
        return redirect(url_for("admin.droits"))

    r = Role(code=code, label=label)
    db.session.add(r)
    db.session.commit()

    journaliser("role.create", cible=code)
    flash("Le rôle a bien été créé.", "success")
    return redirect(url_for("admin.droits"))


@bp.route("/delete_role", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def delete_role():
    role_code = (request.form.get("role_code") or "").strip()
    if not role_code:
        flash("Sélectionnez un rôle à supprimer.", "danger")
        return redirect(url_for("admin.droits"))

    r = Role.query.filter_by(code=role_code).first()
    if not r:
        flash("Le rôle demandé est introuvable.", "warning")
        return redirect(url_for("admin.droits"))

    # Garde-fou : supprimer ce rôle ne doit pas vider l'administration.
    if _nb_admins_actifs(exclure_role_id=r.id) == 0:
        flash("Impossible de supprimer ce rôle : il donne l'accès administrateur au dernier compte capable d'administrer.", "danger")
        return redirect(url_for("admin.droits"))
    if _role_donne_salaires(r) and _salaires_verrouilles():
        flash(MESSAGE_SALAIRES, "danger")
        return redirect(url_for("admin.droits"))

    # Détache users + perms (évite erreurs tables d'association)
    for u in User.query.all():
        if hasattr(u, "roles") and r in u.roles:
            u.roles.remove(r)
    r.permissions = []

    db.session.delete(r)
    commit_delete(
        f"le rôle « {r.code} »",
        "Le rôle a bien été supprimé.",
        success_category="warning",
        blocked_message=f"Impossible de supprimer le rôle « {r.code} » : il est encore utilisé ailleurs.",
    )
    journaliser("role.delete", cible=role_code)
    return redirect(url_for("admin.droits"))


@bp.route("/get_role_perms/<role_code>", methods=["GET"])
@login_required
@require_perm("admin:rbac")
def get_role_perms(role_code):
    r = Role.query.filter_by(code=role_code).first()
    if not r:
        return jsonify({"role": role_code, "perms": []})

    perms = [p.code for p in (r.permissions or [])]
    return jsonify({"role": r.code, "perms": perms})




# ------------------------------------------------------------------
# Secteurs (admin)
# ------------------------------------------------------------------

@bp.route("/secteurs", methods=["GET", "POST"])
@login_required
@require_perm("secteurs:edit")
def secteurs():
    """Page d'administration des secteurs."""
    from app.secteurs import SecteurRefuse, creer_secteur, noms_orphelins

    if request.method == "POST":
        try:
            s = creer_secteur(request.form.get("label"), (request.form.get("code") or "").strip() or None)
            flash(f"Le secteur « {s.label} » est actif.", "success")
        except SecteurRefuse as exc:
            flash(str(exc), "danger")
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erreur création secteur")
            flash("Le secteur n'a pas pu être créé. Rien n'a été modifié.", "danger")
        return redirect(_retour_secteurs())

    secteurs = Secteur.query.order_by(Secteur.label.asc()).all()
    return render_template("admin_secteurs.html", secteurs=secteurs, orphelins=noms_orphelins())


def _retour_secteurs() -> str:
    """L'écran « Le centre » de la nouvelle interface envoie ici ses secteurs."""
    if request.form.get("ecran") == "centre" and can("admin:rbac"):
        return url_for("admin.instance_settings") + "#secteurs"
    return url_for("admin.secteurs")


def _fiches(nombre: int) -> str:
    return "aucune fiche" if not nombre else "1 fiche" if nombre == 1 else f"{nombre} fiches"


def _sauvegarde_avant_fusion() -> bool:
    """Deux noms réunis ne se séparent plus : pas de fusion sans sauvegarde."""
    from app.services import imports_lots
    try:
        imports_lots.sauvegarder_avant_import()
    except imports_lots.SauvegardeImpossible:
        current_app.logger.exception("Sauvegarde avant fusion de secteurs impossible")
        flash("Rien n'a été modifié : la sauvegarde de sécurité a échoué. "
              "Vérifiez Administration → Sauvegardes, puis recommencez.", "danger")
        return False
    return True


@bp.route("/secteurs/<int:secteur_id>/rename", methods=["POST"])
@login_required
@require_perm("secteurs:edit")
def secteur_rename(secteur_id: int):
    from app.secteurs import SecteurRefuse, nb_fiches, renommer_secteur

    s = db.get_or_404(Secteur, secteur_id)
    ancien, nouveau = s.label, " ".join((request.form.get("label") or "").split())
    ici = _retour_secteurs()
    if nouveau == ancien:
        flash("Le nom est inchangé.", "info")
        return redirect(ici)
    try:
        # Des fiches portent déjà ce nom : après, on ne les distinguera plus.
        fusion = (Secteur.query.filter_by(label=nouveau).first() is None and nb_fiches(nouveau))
        if fusion and not _sauvegarde_avant_fusion():
            return redirect(ici)
        total = renommer_secteur(s, nouveau)
    except SecteurRefuse as exc:
        flash(str(exc), "danger")
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Erreur renommage secteur")
        flash("Le secteur n'a pas pu être renommé. Rien n'a été modifié.", "danger")
    else:
        journaliser("secteur.rename", cible=nouveau, details={"ancien": ancien, "fiches": total})
        flash(f"« {ancien} » s'appelle maintenant « {nouveau} » ({_fiches(total)} à jour).", "success")
    return redirect(ici)


@bp.route("/secteurs/rattacher", methods=["POST"])
@login_required
@require_perm("secteurs:edit")
def secteur_rattacher():
    """Range sous un secteur les fiches restées à un ancien nom."""
    from app.secteurs import SecteurRefuse, rattacher_ancien_nom

    ancien = request.form.get("ancien") or ""
    s = db.session.get(Secteur, request.form.get("secteur_id", type=int) or 0)
    if s is None:
        flash("Choisissez le secteur qui reçoit ces fiches.", "danger")
        return redirect(url_for("admin.secteurs"))
    if not _sauvegarde_avant_fusion():
        return redirect(url_for("admin.secteurs"))
    cible = s.label
    try:
        total = rattacher_ancien_nom(ancien, s)
    except SecteurRefuse as exc:
        flash(str(exc), "warning")
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Erreur rattachement secteur")
        flash("Les fiches n'ont pas pu être rattachées. Rien n'a été modifié.", "danger")
    else:
        journaliser("secteur.rattacher", cible=cible, details={"ancien": ancien, "fiches": total})
        flash(f"« {ancien} » rejoint « {cible} » ({_fiches(total)} à jour).", "success")
    return redirect(url_for("admin.secteurs"))


@bp.route("/secteurs/<int:secteur_id>/toggle", methods=["POST"])
@login_required
@require_perm("secteurs:edit")
def secteur_toggle(secteur_id: int):
    s = db.get_or_404(Secteur, secteur_id)
    s.is_active = not bool(s.is_active)
    try:
        db.session.commit()
        flash("Le statut du secteur a bien été mis à jour.", "success")
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception("Erreur toggle secteur")
        flash(f"Impossible de modifier le statut : {e}", "danger")
    return redirect(url_for("admin.secteurs"))


@bp.route('/debug_rbac', methods=['GET'])
@login_required
@require_perm("admin:rbac")
@require_perm('admin:rbac')
def debug_rbac():
    # Liste des permissions effectives pour l'utilisateur courant (debug)
    perms=set()
    for r in getattr(current_user,'roles',[]) or []:
        for p in getattr(r,'permissions',[]) or []:
            perms.add(p.code)
    return render_template('admin_debug_rbac.html', perms=sorted(perms))


def enregistrer_logo(row, champ: str) -> bool:
    """« app_logo » ou « organization_logo ». Rend False si ce n'est pas une image."""
    fichier = request.files.get(champ)
    if not fichier or not fichier.filename:
        return True
    ext = os.path.splitext(secure_filename(fichier.filename))[1].lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
        return False
    nom = f"{champ}{ext}"
    fichier.save(os.path.join(ensure_upload_subdir("branding"), nom))
    setattr(row, f"{champ}_path", media_relpath("branding", nom))
    return True


@bp.route("/instance", methods=["GET", "POST"])
@login_required
@require_perm("admin:rbac")
def instance_settings():
    row = InstanceSettings.query.first() or InstanceSettings()

    if request.method == "POST":
        app_name = (request.form.get("app_name") or "").strip()
        org_name = (request.form.get("organization_name") or "").strip()
        public_base_url = (request.form.get("public_base_url") or "").strip() or None

        smtp_host = (request.form.get("smtp_host") or "").strip() or None
        smtp_port_raw = (request.form.get("smtp_port") or "").strip()
        smtp_port = int(smtp_port_raw) if smtp_port_raw.isdigit() else None
        smtp_username = (request.form.get("smtp_username") or "").strip() or None
        smtp_password = (request.form.get("smtp_password") or "").strip() or None
        smtp_sender = (request.form.get("smtp_sender") or "").strip() or None
        smtp_use_tls = request.form.get("smtp_use_tls") in {"1", "true", "on", "yes", "YES"}

        if smtp_host and (not smtp_port or smtp_port <= 0):
            flash("Port SMTP invalide.", "danger")
            return redirect(url_for("admin.instance_settings"))
        if smtp_host and not smtp_sender:
            flash("Adresse expéditeur SMTP requise.", "danger")
            return redirect(url_for("admin.instance_settings"))

        from app.services import vacances

        periodes, probleme_vacances = vacances.depuis_formulaire(request.form)
        if probleme_vacances:
            flash(f"{probleme_vacances} Rien n'est enregistré.", "danger")
            return redirect(url_for("admin.instance_settings") + "#vacances")

        if not row.id:
            db.session.add(row)

        row.app_name = app_name or None
        row.organization_name = org_name or None
        row.public_base_url = public_base_url
        row.smtp_host = smtp_host
        row.smtp_port = smtp_port
        row.smtp_username = smtp_username
        if smtp_password:
            row.smtp_password = smtp_password
        row.smtp_sender = smtp_sender
        row.smtp_use_tls = smtp_use_tls if smtp_host else None

        enregistrer_logo(row, "app_logo")
        enregistrer_logo(row, "organization_logo")

        from app.services import territoire as territoire_service

        # Un envoi sans ces champs (ancien onglet resté ouvert) ne doit rien effacer.
        if "vacances_du" in request.form:
            row.vacances_scolaires_json = vacances.ecrire(periodes)
            row.location_assurance_exigee = request.form.get("location_assurance_exigee") == "1"

        avertissement_carte = territoire_service.enregistrer(
            row,
            ville=request.form.get("territoire_ville"),
            code_postal=request.form.get("territoire_code_postal"),
            qpv_suivis=request.form.get("territoire_qpv_suivis"),
            quartiers_distingues=request.form.get("territoire_quartiers_distingues"),
        )

        db.session.commit()
        territoire_service.oublier()
        vacances.oublier()
        flash("Paramètres de votre structure enregistrés ✅", "success")
        if avertissement_carte:
            flash(avertissement_carte, "warning")
        return redirect(url_for("admin.instance_settings"))

    from app.nouvelle_interface import reglages_centre as simple
    if simple.demandee():
        return simple.repondre()

    from app.models import Quartier
    from app.services.territoire import depuis_reglages, qpv_deja_saisis
    from app.services.vacances import LIGNES_VIDES, a_montrer

    terr = depuis_reglages(row if row.id else None)
    return render_template(
        "admin_instance.html",
        settings=row,
        vacances=a_montrer(row.vacances_scolaires_json),
        lignes_vacances=LIGNES_VIDES,
        territoire=terr,
        qpv_deja_saisis=qpv_deja_saisis(),
        # Un quartier homonyme d'une autre commune n'est plus compté dans la
        # ligne du quartier distingué : on le dit, au cas où c'était lui.
        homonymes_ecartes=terr.homonymes_ecartes(Quartier.query.all()) if terr.quartiers_distingues else [],
    )


def enregistrer_outils(selected: list[str]) -> None:
    import json

    from flask import g

    row = InstanceSettings.query.first() or InstanceSettings()
    row.enabled_modules_json = json.dumps(selected)
    db.session.add(row)
    db.session.commit()
    journaliser("instance.modules", cible="structure", details={"modules": selected})
    g.pop("mcs_modules", None)


@bp.route("/modules", methods=["GET", "POST"])
@login_required
@require_perm("admin:rbac")
def modules():
    from flask import abort
    from app.services.modules import CATALOG, PROFILES, normalize, enabled_modules, can_manage_modules
    if not can_manage_modules(current_user):
        abort(403)
    if request.method == "POST":
        try:
            selected = normalize(request.form.getlist("modules"))
        except ValueError:
            abort(400)
        enregistrer_outils(selected)
        flash("Modules enregistrés. Les données des modules désactivés sont conservées.", "success")
        return redirect(url_for("admin.modules"))
    from app.services.modules import PROFILE_LABELS, SOCLE
    return render_template("admin_modules.html", catalog=CATALOG, profiles=PROFILES, selected=enabled_modules(),
                           profile_labels=PROFILE_LABELS, socle=SOCLE)


@bp.route("/sauvegardes", methods=["GET"])
@login_required
@require_perm("admin:rbac")
def sauvegardes():
    from app.nouvelle_interface import reglages_suivi as simple
    if simple.demandee():
        return simple.afficher_sauvegardes()

    from app.services.sauvegarde import (
        dossier_sauvegardes,
        etat_hors_serveur,
        jours_depuis_derniere,
        lister_lots,
    )

    db_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "") or ""
    if db_uri.startswith("postgresql"):
        moteur = "PostgreSQL"
    elif db_uri.startswith("sqlite"):
        moteur = "SQLite"
    else:
        moteur = "inconnu"
    from app.services.sauvegarde import (conservation_lots, destination_cloud, destinations_support, etat_321,
                                         lire_etat_sauvegarde, lister_lots_cloud, meme_disque_que_le_serveur,
                                         ressemble_cloud, restauration_inachevee, seuil_alerte_jours, trousseau)
    seuil = seuil_alerte_jours()
    etat_restauration = restauration_inachevee()
    if etat_restauration:
        flash(f"Maintenance : la restauration « {etat_restauration.get('lot') or '?'} » n'est pas terminée "
              f"({etat_restauration.get('etat')}). Restaurez la sauvegarde de sécurité "
              f"« {etat_restauration.get('securite') or '—'} » pour revenir à l'état d'avant, ou relancez la "
              "restauration voulue.", "danger")
    hors_serveur = etat_hors_serveur()
    return render_template(
        "admin_sauvegardes.html",
        lots=lister_lots(),
        jours_depuis=jours_depuis_derniere(),
        seuil_alerte=seuil,
        moteur=moteur,
        hors_serveur=hors_serveur,
        voyants=etat_321(hors_serveur),
        supports=[{"chemin": str(c), "cloud": ressemble_cloud(c), "meme_disque": meme_disque_que_le_serveur(c)}
                  for c in destinations_support()],
        cloud=destination_cloud(),
        phrase_definie=trousseau() is not None,
        lots_cloud=lister_lots_cloud(),
        dossier_local=str(dossier_sauvegardes()),
        conservation=conservation_lots(),
        etat_quotidien=lire_etat_sauvegarde(),
    )


@bp.route("/sauvegardes/hors-serveur", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def sauvegarde_hors_serveur():
    """Destinations des copies hors serveur (audit 6.5), puis test d'écriture
    sous le compte de l'application, celui de la sauvegarde quotidienne."""
    from pathlib import Path
    from app.models import InstanceSettings

    brut = "\n".join(request.form.getlist("destinations"))
    lignes = [l.strip().strip('"') for l in brut.replace(";", "\n").splitlines()]
    lignes = list(dict.fromkeys(l for l in lignes if l))
    reglages = InstanceSettings.query.first()
    if reglages is None:
        reglages = InstanceSettings()
        db.session.add(reglages)
    reglages.sauvegarde_hors_serveur = "\n".join(lignes) or None
    db.session.commit()
    journaliser("backup.offsite_reglage", details={"destinations": len(lignes)})
    if not lignes:
        flash("Copies hors serveur désactivées : les sauvegardes restent sur cette machine uniquement.", "warning")
        return redirect(url_for("admin.sauvegardes"))
    _flash_tests_destinations(lignes)
    from app.services.sauvegarde import meme_disque_que_le_serveur, ressemble_cloud
    for ligne in lignes:
        if ressemble_cloud(ligne):
            flash(f"⚠️ {ligne} ressemble à un dossier synchronisé vers un cloud : la copie y part en clair. "
                  "Indiquez-le plutôt dans la case « Hors du centre », où les copies sont chiffrées.", "warning")
        elif meme_disque_que_le_serveur(Path(ligne)):
            flash(f"⚠️ {ligne} est sur le même disque que le serveur : une panne de ce disque emporterait "
                  "aussi cette copie. Choisissez un disque externe ou un partage réseau.", "warning")
    return redirect(url_for("admin.sauvegardes"))


def _flash_tests_destinations(lignes):
    """Test d'écriture de chaque destination, sous le compte de la sauvegarde quotidienne."""
    from pathlib import Path
    from app.services.sauvegarde import tester_destination

    for resultat in (tester_destination(Path(l)) for l in lignes):
        compte = f" (compte : {resultat['compte']})" if resultat.get("compte") else ""
        if resultat["ok"]:
            flash(f"✅ {resultat['destination']} : {resultat['detail']}{compte}.", "success")
        else:
            flash(f"❌ {resultat['destination']} : {resultat['detail']}{compte}. La sauvegarde quotidienne "
                  "ne pourra pas y écrire : donnez les droits d'écriture à ce compte.", "danger")


def _reglages_instance():
    from app.models import InstanceSettings

    reglages = InstanceSettings.query.first()
    if reglages is None:
        reglages = InstanceSettings()
        db.session.add(reglages)
    return reglages


@bp.route("/sauvegardes/cloud", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def sauvegarde_cloud():
    """Dossier synchronisé vers un cloud (règle 3-2-1) : les copies y partent chiffrées."""
    from app.services.sauvegarde import destinations_support, trousseau

    chemin = (request.form.get("dossier") or "").strip().strip('"')
    if chemin and chemin in {str(c) for c in destinations_support()}:
        flash("Ce dossier est déjà une copie en clair (« Autre support ») : choisissez un dossier distinct.", "danger")
        return redirect(url_for("admin.sauvegardes"))
    _reglages_instance().sauvegarde_cloud = chemin or None
    db.session.commit()
    journaliser("backup.cloud_reglage", details={"configure": bool(chemin)})
    if not chemin:
        flash("Copie hors du centre désactivée.", "warning")
        return redirect(url_for("admin.sauvegardes"))
    _flash_tests_destinations([chemin])
    if trousseau() is None:
        flash("Définissez maintenant la phrase secrète : sans elle, rien ne part vers le cloud.", "warning")
    return redirect(url_for("admin.sauvegardes"))


@bp.route("/sauvegardes/phrase", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def sauvegarde_phrase():
    """Définir ou changer la phrase secrète des copies cloud (jamais enregistrée)."""
    from app.services.chiffrement_sauvegarde import LONGUEUR_MIN_PHRASE
    from app.services.sauvegarde import definir_phrase_secrete, trousseau

    phrase = request.form.get("phrase") or ""
    if len(phrase) < LONGUEUR_MIN_PHRASE:
        flash(f"La phrase secrète doit faire au moins {LONGUEUR_MIN_PHRASE} caractères : "
              "plusieurs mots faciles à retenir, par exemple.", "danger")
    elif phrase != (request.form.get("confirmation") or ""):
        flash("Les deux phrases ne sont pas identiques : rien n'a été changé.", "danger")
    elif not request.form.get("notee"):
        flash("Cochez la case qui confirme que la phrase est notée hors du serveur : sans elle, "
              "les copies cloud seraient perdues.", "danger")
    else:
        changement = trousseau() is not None
        definir_phrase_secrete(phrase)
        db.session.commit()
        journaliser("backup.phrase_changee" if changement else "backup.phrase_definie", cible="structure")
        flash("Phrase secrète enregistrée : les prochaines copies cloud sont chiffrées avec elle."
              + (" Les copies déjà faites s'ouvrent toujours avec l'ancienne phrase." if changement else ""),
              "success")
    return redirect(url_for("admin.sauvegardes"))


@bp.route("/sauvegardes/phrase/verifier", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def sauvegarde_phrase_verifier():
    from app.services.sauvegarde import phrase_secrete_correcte

    if phrase_secrete_correcte(request.form.get("phrase") or ""):
        flash("✅ C'est la bonne phrase secrète : les copies cloud s'ouvriront avec elle.", "success")
    else:
        flash("❌ Ce n'est pas la phrase secrète actuelle.", "danger")
    return redirect(url_for("admin.sauvegardes"))


@bp.route("/sauvegardes/cloud/rapatrier", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def sauvegarde_cloud_rapatrier():
    """Déchiffre une copie cloud sur le serveur ; elle se restaure ensuite comme les autres."""
    from app.services.chiffrement_sauvegarde import CopieIllisible, PhraseIncorrecte
    from app.services.sauvegarde import DejaSurLeServeur, rapatrier_lot_chiffre

    base = request.form.get("base") or ""
    try:
        resultat = rapatrier_lot_chiffre(base, request.form.get("phrase") or "")
    except DejaSurLeServeur as exc:
        flash(f"Rien à rapatrier : {exc}.", "info")
    except PhraseIncorrecte:
        flash("Phrase secrète incorrecte pour cette copie : rien n'a été rapatrié.", "danger")
    except CopieIllisible as exc:
        flash(f"Copie cloud inutilisable ({exc}) : rien n'a été rapatrié. Essayez une copie plus ancienne.", "danger")
    else:
        journaliser("backup.cloud_rapatrie", details={"lot": resultat["base"]})
        flash(f"Copie « {resultat['base']} » rapatriée et vérifiée : elle apparaît dans la liste des sauvegardes "
              "du serveur, où vous pouvez la restaurer.", "success")
    return redirect(url_for("admin.sauvegardes"))


@bp.route("/sauvegardes/reglages", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def sauvegarde_reglages():
    """Nombre de sauvegardes gardées et seuil d'alerte (prioritaires sur la configuration)."""
    try:
        conservation = int(request.form.get("conservation") or 0)
        seuil = int(request.form.get("seuil") or 0)
    except ValueError:
        conservation = seuil = 0
    if not (3 <= conservation <= 365 and 1 <= seuil <= 30):
        flash("Gardez entre 3 et 365 sauvegardes, avec une alerte entre 1 et 30 jours.", "danger")
        return redirect(url_for("admin.sauvegardes"))
    reglages = _reglages_instance()
    reglages.sauvegarde_conservation_lots = conservation
    reglages.sauvegarde_alerte_jours = seuil
    db.session.commit()
    journaliser("backup.reglages", details={"conservation": conservation, "seuil": seuil})
    flash(f"Réglages enregistrés : {conservation} sauvegardes gardées, alerte après {seuil} jour(s).", "success")
    return redirect(url_for("admin.sauvegardes"))


@bp.get("/sauvegardes/parcourir")
@login_required
@require_perm("admin:rbac")
def sauvegarde_parcourir():
    """Dossiers du serveur, tels que les voit le service (app/services/parcourir_dossiers.py)."""
    from app.services.parcourir_dossiers import racines, sous_dossiers

    chemin = (request.args.get("chemin") or "").strip()
    vue = sous_dossiers(chemin) if chemin else {"chemin": "", "parent": None, "dossiers": [], "erreur": None}
    vue["racines"] = racines()
    return jsonify(vue)


@bp.route("/sauvegardes/creer", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def sauvegarde_creer():
    from app.services.sauvegarde import (
        copier_lot_hors_serveur,
        creer_sauvegarde,
        destinations_hors_serveur,
        nettoyer_sauvegardes,
    )

    try:
        info = creer_sauvegarde()
        supprimes = nettoyer_sauvegardes()  # rotation/rétention
        current_app.logger.info(
            "Sauvegarde manuelle créée par %s : %s (%s ancien(s) fichier(s) purgé(s))",
            getattr(current_user, "email", "?"),
            info.get("base"),
            supprimes,
        )
        flash("Sauvegarde créée avec succès ✅", "success")
    except Exception as exc:  # message lisible remonté à l'utilisateur
        current_app.logger.exception("Échec de la sauvegarde manuelle")
        flash(f"La sauvegarde a échoué : {exc}", "danger")
        return redirect(url_for("admin.sauvegardes"))

    # Copie hors serveur : une sauvegarde restée sur la machine qu'elle protège
    # ne protège de rien. L'échec est signalé sans annuler la sauvegarde locale.
    if not destinations_hors_serveur():
        flash(
            "⚠️ Aucune copie hors serveur configurée : cette sauvegarde est sur la "
            "machine qu'elle protège. Installez une copie ailleurs, plus bas dans cette page.",
            "warning",
        )
        return redirect(url_for("admin.sauvegardes"))
    try:
        rapports = copier_lot_hors_serveur(info["base"])
    except Exception as exc:
        current_app.logger.exception("Échec de la copie hors serveur")
        flash(f"Sauvegarde locale faite, mais copie hors serveur impossible : {exc}", "danger")
        return redirect(url_for("admin.sauvegardes"))
    echecs = [r for r in rapports if not r["ok"]]
    if echecs:
        detail = " ; ".join(f"{r['destination']} ({r['detail']})" for r in echecs)
        flash(f"Copie hors serveur en échec — {detail}", "danger")
    else:
        flash(f"Copiée hors serveur vers {len(rapports)} destination(s) ✅", "success")
    return redirect(url_for("admin.sauvegardes"))


@bp.route("/notifications", methods=["GET", "POST"])
@login_required
@require_perm("admin:rbac")
def notifications():
    """Réglage des notifications automatiques (digest e-mail).

    Rien n'est actif par défaut : chaque type se coche avec ses
    destinataires, sa fréquence et son seuil. « Envoyer un aperçu »
    permet de vérifier le rendu sans attendre le lendemain."""
    from app.services.notifications import (
        FREQUENCES,
        enregistrer_reglage,
        reglages_effectifs,
    )

    if request.method == "POST":
        for reglage in reglages_effectifs():
            code = reglage["code"]
            seuil_brut = (request.form.get(f"seuil_{code}") or "").strip()
            try:
                seuil = int(seuil_brut) if seuil_brut else None
            except ValueError:
                seuil = None
            enregistrer_reglage(
                code,
                actif=bool(request.form.get(f"actif_{code}")),
                destinataires=request.form.get(f"destinataires_{code}") or "",
                frequence=(request.form.get(f"frequence_{code}") or "quotidien").strip(),
                seuil_jours=seuil,
            )
        flash("Réglages des notifications enregistrés ✅", "success")
        return redirect(url_for("admin.notifications"))

    from app.nouvelle_interface import reglages_suivi as simple
    if simple.demandee():
        return simple.afficher_messages()

    from app.services.courriels_rh import etat_file
    from app.services.instance_settings import resolve_mail_settings
    smtp = resolve_mail_settings(current_app.config)
    return render_template(
        "admin_notifications.html",
        reglages=reglages_effectifs(),
        frequences=FREQUENCES,
        file_rh=etat_file(),
        smtp_configure=bool(smtp.get("host") and smtp.get("sender")),
    )


@bp.route("/notifications/courriels-rh/relancer", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def notifications_relancer_rh():
    """Remet en file les e-mails RH abandonnés puis tente l'envoi."""
    from app.services.courriels_rh import expedier_en_attente, relancer_abandonnes
    remis = relancer_abandonnes()
    bilan = expedier_en_attente(limite=200)
    journaliser("notifications.relance_rh", details={"remis": remis, **{k: v for k, v in bilan.items()}})
    if not bilan["smtp"]:
        flash("Le serveur de mail n'est pas configuré : les e-mails restent en file.", "warning")
    else:
        flash(f"E-mails RH : {bilan['envoyes']} envoyé(s), {bilan['echecs']} échec(s).",
              "success" if not bilan["echecs"] else "warning")
    return redirect(url_for("admin.notifications"))


@bp.route("/notifications/apercu", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def notifications_apercu():
    """Envoie le digest immédiatement (types actifs, fréquence ignorée)."""
    from app.services.notifications import envoyer_digest

    try:
        resultat = envoyer_digest(forcer=True)
        if resultat["envoyes"]:
            flash(
                f"Aperçu envoyé à {resultat['envoyes']} destinataire(s) : "
                f"{', '.join(resultat['destinataires'])} ✅",
                "success",
            )
        else:
            flash(
                "Rien à envoyer : aucun type actif n'a de contenu aujourd'hui "
                "(ou aucun destinataire n'est renseigné).",
                "info",
            )
    except Exception as exc:  # noqa: BLE001
        current_app.logger.exception("Échec de l'aperçu du digest")
        flash(f"L'envoi de l'aperçu a échoué : {exc}", "danger")
    return redirect(url_for("admin.notifications"))


@bp.route("/sauvegardes/verifier", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def sauvegarde_verifier():
    """Vérification à blanc : le lot est-il réellement restaurable ?
    Ne touche ni la base courante ni les fichiers du lot."""
    from app.services.sauvegarde import verifier_lot

    base = (request.form.get("base") or "").strip()
    if not base:
        flash("Sélectionnez une sauvegarde à vérifier.", "danger")
        return redirect(url_for("admin.sauvegardes"))
    try:
        rapport = verifier_lot(base)
        details = " · ".join(
            f"{c['nom']} : {'OK' if c['ok'] else ('inconnu' if c['ok'] is None else 'ÉCHEC')}"
            for c in rapport["controles"]
        )
        if rapport["ok"]:
            flash(f"Sauvegarde « {base} » vérifiée : RESTAURABLE ✅ ({details})", "success")
        else:
            echecs = "; ".join(
                f"{c['nom']} — {c['detail']}" for c in rapport["controles"] if c["ok"] is False
            )
            flash(f"Sauvegarde « {base} » NON FIABLE ❌ : {echecs}", "danger")
    except Exception as exc:  # noqa: BLE001
        current_app.logger.exception("Échec de la vérification de sauvegarde")
        flash(f"La vérification a échoué : {exc}", "danger")
    return redirect(url_for("admin.sauvegardes"))


@bp.route("/sauvegardes/restaurer", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def sauvegarde_restaurer():
    from app.services.sauvegarde import restaurer_lot

    base = (request.form.get("base") or "").strip()
    if not base:
        flash("Sélectionnez une sauvegarde à restaurer.", "danger")
        return redirect(url_for("admin.sauvegardes"))
    try:
        res = restaurer_lot(base)
        journaliser("backup.restore", cible=base, details={"securite": res.get("securite")})
        current_app.logger.warning(
            "RESTAURATION effectuée par %s depuis « %s » (sécurité : %s)",
            getattr(current_user, "email", "?"), base, res.get("securite"),
        )
        flash(
            "Restauration effectuée ✅ Une sauvegarde de sécurité de l'état précédent "
            "a été créée juste avant. Reconnectez-vous si nécessaire.",
            "success",
        )
        if res.get("reanonymises"):
            flash(f"{len(res['reanonymises'])} fiche(s) anonymisée(s) ou supprimée(s) après cette sauvegarde "
                  "étaient revenues avec leur identité : elles ont été anonymisées de nouveau "
                  "(voir le journal d'audit).", "warning")
        if res.get("erreur_rgpd"):
            flash("Attention : les anonymisations postérieures à cette sauvegarde n'ont pas pu être "
                  f"réappliquées ({res['erreur_rgpd']}). Vérifiez Contrôle → Registres.", "danger")
        registres = res.get("registres")
        if registres and registres.get("erreur"):
            flash("La copie des registres jointe à cette sauvegarde n'a pas pu être reprise ; les registres "
                  "de l'installation sont inchangés (ils ne reculent jamais). Détail : Contrôle → Registres.",
                  "warning")
    except Exception as exc:  # noqa: BLE001
        current_app.logger.exception("Échec de la restauration")
        flash(f"La restauration a échoué : {exc}", "danger")
    return redirect(url_for("admin.sauvegardes"))



@bp.route("/journal")
@login_required
@require_perm("admin:rbac")
def journal_audit():
    from app.nouvelle_interface import reglages_suivi as simple
    if simple.demandee():
        return simple.afficher_historique()

    from app.models import AuditLog

    action = (request.args.get("action") or "").strip()
    cible = (request.args.get("cible") or "").strip()
    q = AuditLog.query
    if action:
        q = q.filter(AuditLog.action == action)
    if cible:
        q = q.filter(AuditLog.cible.ilike(f"%{cible}%"))
    entrees = q.order_by(AuditLog.created_at.desc()).limit(300).all()
    actions = [a for (a,) in db.session.query(AuditLog.action).distinct().order_by(AuditLog.action).all()]
    return render_template("admin_journal.html", entrees=entrees, actions=actions, action=action, cible=cible)


@bp.route("/droits/matrice")
@login_required
@require_perm("admin:rbac")
def matrice_droits():
    """B4 — Matrice lisible des droits par rôle, orientée non-développeur."""
    categories = [
        ("Publics", ["participants:view", "participants:view_all", "participants:edit", "participants:delete", "insertion:sensitive_view"]),
        ("Activités", ["emargement:view", "emargement:edit", "ateliers:edit", "pedagogie:view"]),
        ("Finances", ["subventions:view", "subventions:edit", "depenses:view", "depenses:create", "aap:view"]),
        ("Bilans", ["stats:view", "stats:view_all", "bilans:view", "bilans:edit", "questionnaires:export"]),
        ("Ressources sensibles", ["rh:view", "dons:view", "caisse:view", "admin:users", "admin:rbac"]),
        ("Espace salarié", ["salarie:espace", "recup:transmettre", "recup:decider", "frais_km:suivi",
                            "salaires:gerer"]),
    ]
    roles = Role.query.order_by(Role.label.asc()).all()
    permission_labels = {p.code: p.label for p in Permission.query.all()}
    rows = []
    for title, codes in categories:
        rows.append({
            "title": title,
            "permissions": [
                {
                    "code": code,
                    "label": permission_labels.get(code, code),
                    "roles": {role.code: any(p.code == code for p in role.permissions) for role in roles},
                }
                for code in codes
            ],
        })
    return render_template("admin_matrice_droits.html", roles=roles, rows=rows)


@bp.route("/sante")
@login_required
@require_perm("admin:rbac")
def sante_systeme():
    import shutil as _shutil
    from sqlalchemy import text
    from app.services.sauvegarde import jours_depuis_derniere, dossier_sauvegardes
    from app.services.instance_settings import resolve_mail_settings
    from app.services.portail_apprenants import portail_configure

    # Base de données
    db_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "") or ""
    moteur = "PostgreSQL" if db_uri.startswith("postgresql") else ("SQLite" if db_uri.startswith("sqlite") else "inconnu")
    try:
        db.session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # noqa: BLE001
        db_ok = False

    # Espace disque (dossier des sauvegardes)
    disque = None
    try:
        usage = _shutil.disk_usage(str(dossier_sauvegardes()))
        disque = {
            "libre": usage.free,
            "total": usage.total,
            "pct_libre": round(usage.free / usage.total * 100) if usage.total else 0,
        }
    except Exception:  # noqa: BLE001
        disque = None

    # Recherche accent-insensible. Sur SQLite, une fonction posée sur la
    # connexion : toujours là. Sur PostgreSQL, l'extension unaccent, dont
    # l'installation demande des droits que le compte applicatif n'a pas
    # forcément — et son absence ne se voit nulle part ailleurs : la
    # recherche répond, elle trouve seulement un peu moins.
    from app.services.recherche_texte import unaccent_disponible

    if moteur == "PostgreSQL":
        try:
            recherche_sans_accent = unaccent_disponible(db.engine)
        except Exception:  # noqa: BLE001 — un diagnostic ne casse pas une page
            recherche_sans_accent = False
    else:
        recherche_sans_accent = moteur == "SQLite"

    mail = resolve_mail_settings(current_app.config)
    from app.services.sauvegarde import seuil_alerte_jours
    seuil = seuil_alerte_jours()

    return render_template(
        "admin_sante.html",
        moteur=moteur,
        db_ok=db_ok,
        recherche_sans_accent=recherche_sans_accent,
        jours_depuis=jours_depuis_derniere(),
        seuil_alerte=seuil,
        disque=disque,
        smtp_configure=bool(mail["host"] and mail["sender"]),
        portail_configure=portail_configure(),
        nb_users=User.query.count(),
        nb_actifs=User.query.filter_by(actif=True).count(),
        nb_admins=_nb_admins_actifs(),
    )


@bp.route("/sante/sos", methods=["GET", "POST"])
@login_required
@require_perm("admin:rbac")
def rapport_sos():
    """Rapport SOS anonymisé, à coller dans une IA ou à envoyer (app/services/rapport_sos.py)."""
    from datetime import datetime

    from flask import Response

    from app.services.rapport_sos import generer

    if request.method == "GET":
        return render_template("admin_rapport_sos.html", rapport=None, contexte="")

    contexte = (request.form.get("contexte") or "").strip()[:2000]
    rapport = generer(contexte)
    journaliser("sos.rapport", cible="structure")
    if request.form.get("action") == "telecharger":
        nom = f"rapport-sos-{datetime.now():%Y%m%d-%H%M}.md"
        return Response(rapport, mimetype="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{nom}"'})
    return render_template("admin_rapport_sos.html", rapport=rapport, contexte=contexte)


@bp.route("/entrainement", methods=["GET", "POST"])
@login_required
@require_perm("admin:rbac")
def mode_entrainement():
    """Activer le mode entraînement (base vierge) ou le quitter (app/services/mode_entrainement.py)."""
    from flask import abort

    from app.services import mode_entrainement as entrainement

    if request.method == "POST":
        action = request.form.get("action")
        try:
            if action == "activer":
                resume = entrainement.activer(getattr(current_user, "id", None))
                flash(f"Mode entraînement activé : {resume['habitants']} habitants, {resume['activites']} activités, "
                      f"{resume['seances']} séances et {resume['adhesions']} adhésions d'exemple. "
                      "Essayez tout, rien ne compte !", "success")
            elif action == "quitter":
                if (request.form.get("confirmation") or "").strip().upper() != "EFFACER":
                    flash("Pour tout effacer, tapez EFFACER dans la case de confirmation.", "warning")
                    return redirect(url_for("admin.mode_entrainement"))
                resume = entrainement.quitter(getattr(current_user, "id", None))
                flash(f"Mode réel : {resume['lignes_effacees']} éléments d'entraînement effacés. Une sauvegarde a été "
                      f"faite juste avant ({resume['sauvegarde']}). Vous pouvez saisir vos vraies données.", "success")
            else:
                abort(400)
        except entrainement.EntrainementImpossible as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        return redirect(url_for("admin.mode_entrainement"))

    from app.models import InstanceSettings

    reglages = InstanceSettings.query.first()
    actif = entrainement.actif()
    return render_template(
        "admin_entrainement.html",
        actif=actif,
        depuis=reglages.entrainement_depuis if reglages else None,
        donnees_reelles=[] if actif else entrainement.donnees_reelles(),
    )


@bp.get("/appareils")
@login_required
@require_perm("admin:rbac")
def connecter_appareil():
    """Tablette d'émargement, poste d'un collègue : QR codes et alerte de sécurité
    (app/services/connexion_appareils.py)."""
    from app.services.connexion_appareils import etat

    return render_template("admin_appareils.html", connexion=etat())


@bp.route("/sante/test-smtp", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def sante_test_smtp():
    from app.services.instance_settings import envoyer_email_test

    try:
        envoyer_email_test(current_app.config, getattr(current_user, "email", ""))
        flash(f"E-mail de test envoyé à {current_user.email} ✅ Vérifiez votre boîte.", "success")
    except Exception as exc:  # noqa: BLE001
        flash(f"Échec de l'envoi SMTP : {exc}", "danger")
    return redirect(url_for("admin.notifications" if request.form.get("ecran") == "messages" else "admin.sante_systeme"))


@bp.route("/sante/test-portail", methods=["POST"])
@login_required
@require_perm("admin:rbac")
def sante_test_portail():
    from app.services import portail_apprenants as portail

    if not portail.portail_configure():
        flash("Portail des apprenants non configuré.", "warning")
        return redirect(url_for("admin.sante_systeme"))
    try:
        ok = portail.health()
        flash("Portail joignable ✅" if ok else "Portail joint mais réponse inattendue.", "success" if ok else "warning")
    except Exception as exc:  # noqa: BLE001
        flash(f"Portail injoignable : {exc}", "danger")
    return redirect(url_for("admin.sante_systeme"))


@bp.route("/import-excel", methods=["GET", "POST"])
@login_required
@require_perm("ateliers:sync")
def import_excel():
    """Import Excel des présences (format tableaux Antoine)."""
    from app.secteurs import get_secteur_labels

    from app.services import imports_lots

    from app.services.territoire import TERRITOIRE_HISTORIQUE, territoire

    secteurs = [s for s in get_secteur_labels(active_only=True) if can_access_secteur(s)]
    # La reprise du classeur historique range les quartiers dans la ville du
    # centre d'origine : ailleurs, elle fausserait les fiches.
    reprise_historique = territoire().habite_ville_siege(TERRITOIRE_HISTORIQUE["territoire_ville"])

    def page(code=200, **contexte):
        dernier = imports_lots.dernier_lot("presences_excel")
        return render_template(
            "admin_import_excel.html", reprise_historique=reprise_historique, secteurs=secteurs, dernier_import=dernier,
            dernier_import_elements=imports_lots.elements(dernier) if dernier else None,
            dernier_import_annulable=imports_lots.peut_annuler(dernier, current_user),
            dernier_import_compte_rendu=imports_lots.compte_rendu(dernier) if dernier else None,
            **contexte), code

    if request.method == "GET":
        return page(dry_run=True)

    f = request.files.get("xlsx_file")
    secteur = (request.form.get("secteur") or "").strip()
    dry_run = request.form.get("dry_run", "1") != "0"

    if secteur not in secteurs:
        flash("Choisissez un secteur actif auquel vous avez accès.", "danger")
        return page(400, dry_run=True)

    if not f or not f.filename:
        flash("Fichier manquant.", "danger")
        return redirect(url_for("admin.import_excel"))

    filename = secure_filename(f.filename)
    tmpdir = tempfile.mkdtemp(prefix="import_excel_")
    tmp_path = os.path.join(tmpdir, filename)
    f.save(tmp_path)

    try:
        journal = sauvegarde = None
        if not dry_run:
            # Le parachute : pas d'import réel sans sauvegarde juste avant.
            try:
                sauvegarde = imports_lots.sauvegarder_avant_import()
            except imports_lots.SauvegardeImpossible as exc:
                flash("Import non lancé : la sauvegarde de sécurité d'avant import a échoué "
                      f"({exc}). Vérifiez Administration > Sauvegardes, puis recommencez.", "danger")
                return page(secteur=secteur, dry_run=dry_run)
            journal = imports_lots.Journal()

        def enregistrer_le_lot(_stats):
            if not journal.vide:
                imports_lots.enregistrer("presences_excel", filename, journal, sauvegarde,
                                         getattr(current_user, "id", None))

        stats = import_presences_from_xlsx(tmp_path, secteur=secteur, dry_run=dry_run, journal=journal,
                                           avant_validation=None if dry_run else enregistrer_le_lot)
        if dry_run:
            flash("Dry-run OK : rien n'a été enregistré (rollback).", "info")
        else:
            flash(f"Import terminé ✅ Une sauvegarde a été faite juste avant ({sauvegarde}) ; "
                  "vous pouvez aussi annuler cet import ci-dessous.", "success")
        return page(stats=stats, secteur=secteur, dry_run=dry_run)
    except Exception as e:
        db.session.rollback()
        flash(f"Erreur import : {e}", "danger")
        return page(secteur=secteur, dry_run=dry_run)
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass
        try:
            os.rmdir(tmpdir)
        except Exception:
            pass


@bp.route("/import-excel/annuler/<int:lot_id>", methods=["POST"])
@login_required
@require_perm("ateliers:sync")
def import_excel_annuler(lot_id):
    """Annule le dernier import Excel des présences (voir app/services/imports_lots.py)."""
    from flask import abort

    from app.models import ImportLot
    from app.services import imports_lots

    lot = db.session.get(ImportLot, lot_id)
    if lot is None or lot.nature != "presences_excel":
        abort(404)
    if imports_lots.annulable(lot) and not imports_lots.peut_annuler(lot, current_user):
        abort(403)
    try:
        rapport = imports_lots.annuler(lot, getattr(current_user, "id", None))
    except ValueError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("admin.import_excel"))
    flash(imports_lots.message_annulation(rapport), "success")
    return redirect(url_for("admin.import_excel"))


# ---------------------------------------------------------------------------
# Référentiels / Compétences (DigComp, Pix, CléA...) - import CSV
# ---------------------------------------------------------------------------

@bp.route("/referentiels")
@login_required
@require_perm("admin:rbac")
def referentiels():
    # Nombre de compétences par framework
    frameworks = Framework.query.order_by(Framework.code.asc()).all()
    out = []
    for fw in frameworks:
        cnt = Skill.query.filter_by(framework_id=fw.id).count()
        out.append({
            "id": fw.id,
            "code": fw.code,
            "nom": fw.nom,
            "version": fw.version,
            "lang": fw.lang,
            "actif": fw.actif,
            "skill_count": cnt,
        })
    return render_template("admin_referentiels.html", frameworks=out)


@bp.route("/referentiels/import", methods=["GET", "POST"])
@login_required
@require_perm("admin:rbac")
def import_skills():
    preset_code = (request.args.get("framework_code") or "").strip() or None

    if request.method == "POST":
        fw_code = (request.form.get("framework_code") or "").strip()
        fw_name = (request.form.get("framework_name") or "").strip()
        fw_version = (request.form.get("framework_version") or "").strip() or None
        fw_lang = (request.form.get("framework_lang") or "").strip() or "fr"
        source_url = (request.form.get("source_url") or "").strip() or None

        f = request.files.get("csv_file")
        if not fw_code or not fw_name or not f:
            flash("Champs manquants (code, nom, CSV).", "danger")
            return redirect(url_for("admin.import_skills", framework_code=fw_code or ""))

        # Enregistrer temporairement (Windows-friendly) puis lire en utf-8-sig
        tmpdir = tempfile.mkdtemp(prefix="skills_import_")
        filename = secure_filename(f.filename or "skills.csv")
        csv_path = os.path.join(tmpdir, filename)
        f.save(csv_path)

        import csv as _csv

        fw = Framework.query.filter_by(code=fw_code).first()
        if not fw:
            fw = Framework(code=fw_code, nom=fw_name, version=fw_version, lang=fw_lang, source_url=source_url, actif=True)
            db.session.add(fw)
            db.session.flush()
        else:
            fw.nom = fw_name
            fw.version = fw_version
            fw.lang = fw_lang
            fw.source_url = source_url

        created = 0
        updated = 0

        with open(csv_path, "r", encoding="utf-8-sig", newline="") as fh:
            reader = _csv.DictReader(fh)
            required = {"code", "label"}
            missing = required - set(reader.fieldnames or [])
            if missing:
                flash(f"CSV invalide : colonnes manquantes {sorted(missing)}", "danger")
                return redirect(url_for("admin.import_skills", framework_code=fw_code))

            for row in reader:
                code = (row.get("code") or "").strip()
                if not code:
                    continue

                sk = Skill.query.filter_by(framework_id=fw.id, code=code).first()
                if not sk:
                    sk = Skill(framework_id=fw.id, code=code, label=(row.get('label') or '').strip() or code)
                    db.session.add(sk)
                    created += 1
                else:
                    updated += 1

                sk.label = (row.get("label") or "").strip() or sk.label
                sk.description = (row.get("description") or "").strip() or None
                sk.domain_code = (row.get("domain_code") or "").strip() or None
                sk.domain_label = (row.get("domain_label") or "").strip() or None

                so = (row.get("sort_order") or "").strip()
                if so.isdigit():
                    sk.sort_order = int(so)

                actif_raw = (row.get("actif") or "").strip().lower()
                if actif_raw in {"0", "false", "non", "n"}:
                    sk.actif = False
                elif actif_raw in {"1", "true", "oui", "o", "y", "yes"}:
                    sk.actif = True

        db.session.commit()
        flash(f"Import OK : {created} créées, {updated} mises à jour (framework {fw.code}).", "success")
        return redirect(url_for("admin.referentiels"))

    return render_template("admin_import_skills.html", preset_code=preset_code)


# Register advanced import routes on the existing, permission-guarded blueprint.
from app.admin import historical_routes  # noqa: E402, F401
