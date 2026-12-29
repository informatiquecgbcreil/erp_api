"""Les gestes des réglages. Les garde-fous et la trace vivent dans ``app/admin/routes.py``."""
from __future__ import annotations

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.admin import routes as admin
from app.extensions import db
from app.models import InstanceSettings, Role, User
from app.nouvelle_interface import reglages, reglages_centre, reglages_comptes, reglages_droits, reglages_suivi
from app.nouvelle_interface.routes import bp
from app.rbac import can, require_perm
from app.services.audit import journaliser
from app.utils.passwords import mot_de_passe_provisoire

RIEN = " Rien n'a été enregistré."


def _avec_un_droit_de_reglage() -> None:
    if not (can("admin:users") or can("admin:rbac")):
        abort(403)


@bp.get("/reglages")
@login_required
def reglages_vue():
    _avec_un_droit_de_reglage()
    return reglages.repondre()


# ---------------------------------------------------------------- comptes

def _compte(user_id: int) -> User:
    return db.get_or_404(User, user_id)


def _refaire(u, message: str, saisie=None):
    db.session.rollback()
    return reglages_comptes.afficher(400, choisi=u.id, saisie=saisie, probleme=message.rstrip() + RIEN)


@bp.post("/reglages/comptes/relire")
@login_required
@require_perm("admin:users")
def reglages_compte_relire():
    """Le secteur et les trois phrases, quand on change de métier."""
    lu = reglages_comptes.lire(request.form)
    role = Role.query.filter_by(code=lu["metier"]).first()
    return render_template("nouvelle/_reglages_metier.html", p=reglages_comptes.partie(role, lu["secteur"]))


@bp.post("/reglages/comptes/ouvrir")
@login_required
@require_perm("admin:users")
def reglages_compte_ouvrir():
    lu = reglages_comptes.lire(request.form)
    role = Role.query.filter_by(code=lu["metier"]).first()
    probleme = ("Indiquez le prénom et le nom." if len(lu["nom"]) < 2
                else "Vérifiez l'adresse de courriel." if not reglages_comptes.COURRIEL.match(lu["email"])
                else "Choisissez son métier." if role is None
                else "Cette adresse a déjà un accès." if User.query.filter(db.func.lower(User.email) == lu["email"]).first()
                else reglages_comptes.verifier_secteur(role, lu["secteur"]))
    mot_de_passe = mot_de_passe_provisoire()
    if not probleme:
        try:
            u = admin.ouvrir_compte(email=lu["email"], nom=lu["nom"], password=mot_de_passe, role_code=role.code,
                                    secteur=lu["secteur"] or None, provisoire=True)
        except admin.GesteRefuse as refus:
            probleme = str(refus)
    if probleme:
        db.session.rollback()
        return reglages_comptes.afficher(400, neuf=lu, probleme=probleme + RIEN)
    from app.services.espace_salarie import salarie_de

    salarie_de(u)  # relie le compte à sa fiche de l'équipe si le nom ne laisse aucun doute
    # Pas de redirection : le mot de passe ne vit que dans cette page-ci.
    return reglages_comptes.afficher(choisi=u.id, papier=reglages_comptes.papier(u, mot_de_passe))


@bp.post("/reglages/comptes/<int:user_id>/enregistrer")
@login_required
@require_perm("admin:users")
def reglages_compte_enregistrer(user_id: int):
    u, lu = _compte(user_id), reglages_comptes.lire(request.form)
    if admin._compte_hors_de_portee(u):
        return _refaire(u, admin.MESSAGE_HORS_DE_PORTEE)
    if len(lu["nom"]) < 2:
        return _refaire(u, "Indiquez le prénom et le nom.", lu)
    role, ancien = reglages_comptes.role_de(u), u.secteur_assigne or ""
    change = False
    if lu["metier"] and can("admin:rbac") and (role is None or lu["metier"] != role.code):
        nouveau = Role.query.filter_by(code=lu["metier"]).first()
        if nouveau is None:
            return _refaire(u, "Ce métier n'existe plus.", lu)
        try:
            admin.verifier_role(u, nouveau)
        except admin.GesteRefuse as refus:
            return _refaire(u, str(refus), lu)
        role, change = nouveau, True
    # Le secteur ne se demande qu'à qui en a besoin ; sinon, il ne bouge pas.
    if lu["secteur"] is not None:
        probleme = reglages_comptes.verifier_secteur(role, lu["secteur"], ancien)
        if probleme:
            return _refaire(u, probleme, lu)
        u.secteur_assigne = lu["secteur"] or None
    elif change and not ancien:
        probleme = reglages_comptes.verifier_secteur(role, None)
        if probleme:
            return _refaire(u, probleme, lu)
    if change:
        u.roles = [role]
    u.nom = lu["nom"]
    db.session.commit()
    journaliser("user.edit", cible=u.email, details={"role_change": change, "password_reset": False})
    flash(f"C'est enregistré pour {u.nom}.", "success")
    return redirect(url_for(reglages_comptes.PAGE, i=u.id))


@bp.post("/reglages/comptes/<int:user_id>/mot-de-passe")
@login_required
@require_perm("admin:users")
def reglages_compte_mot_de_passe(user_id: int):
    u = _compte(user_id)
    if admin._compte_hors_de_portee(u):
        return _refaire(u, admin.MESSAGE_HORS_DE_PORTEE)
    if u.id == current_user.id or not u.actif:
        return _refaire(u, "Ce geste sert à dépanner quelqu'un d'autre, dont l'accès est ouvert.")
    mot_de_passe = mot_de_passe_provisoire()
    u.set_password(mot_de_passe)
    u.mdp_provisoire = True
    db.session.commit()
    journaliser("user.password", cible=u.email)
    return reglages_comptes.afficher(choisi=u.id, papier=reglages_comptes.papier(u, mot_de_passe))


@bp.post("/reglages/comptes/<int:user_id>/fermer")
@login_required
@require_perm("admin:users")
def reglages_compte_fermer(user_id: int):
    from app.services.notifications import retirer_destinataire

    u = _compte(user_id)
    try:
        admin.fermer_ou_rouvrir(u, False)
    except admin.GesteRefuse as refus:
        return _refaire(u, str(refus))
    # Les récapitulatifs peuvent citer des noms : ils ne suivent pas quelqu'un qui part.
    retires = retirer_destinataire(u.email)
    flash(f"L'accès de {u.nom} est fermé. Ses séances, ses heures et ses fiches restent."
          + (" Les messages automatiques ne lui seront plus envoyés." if retires else ""), "success")
    return redirect(url_for(reglages_comptes.PAGE, i=u.id))


@bp.post("/reglages/comptes/<int:user_id>/rouvrir")
@login_required
@require_perm("admin:users")
def reglages_compte_rouvrir(user_id: int):
    u = _compte(user_id)
    try:
        admin.fermer_ou_rouvrir(u, True)
    except admin.GesteRefuse as refus:
        return _refaire(u, str(refus))
    flash(f"L'accès de {u.nom} est rouvert, avec son mot de passe d'avant.", "success")
    return redirect(url_for(reglages_comptes.PAGE, i=u.id))


# ----------------------------------------------------------------- droits

def _role(code: str) -> Role:
    return Role.query.filter_by(code=code).first_or_404()


@bp.post("/reglages/droits/<code>/relire")
@login_required
@require_perm("admin:rbac")
def reglages_droits_relire(code: str):
    role = _role(code)
    return render_template("nouvelle/_reglages_droits_part.html", p=reglages_droits.partie(role, reglages_droits.voulus(role, request.form)))


@bp.post("/reglages/droits/<code>/enregistrer")
@login_required
@require_perm("admin:rbac")
def reglages_droits_enregistrer(code: str):
    role = _role(code)
    avant, apres = reglages_droits.codes_de(role), reglages_droits.voulus(role, request.form)
    if request.form.get("voir_avant"):  # sans script : montrer ce qui changerait
        return reglages_droits.afficher(role, apres, depart=request.form.get("depart") == "1")
    if avant == apres:
        flash("Rien n'a changé.", "info")
        return redirect(url_for(reglages_droits.PAGE, metier=code))
    try:
        admin.appliquer_droits(role, apres)
    except admin.GesteRefuse as refus:
        db.session.rollback()
        return reglages_droits.afficher(role, apres, probleme=f"{refus}{RIEN}", depart=request.form.get("depart") == "1"), 400
    flash(f"C'est enregistré pour « {reglages_droits.nom_du_metier(role)} ». Les menus changent tout de suite.", "success")
    return redirect(url_for(reglages_droits.PAGE, metier=code))


@bp.post("/reglages/droits/creer")
@login_required
@require_perm("admin:rbac")
def reglages_metier_creer():
    from app.admin.routes import _role_donne_salaires, _salaires_verrouilles
    from app.secteurs import _slugify

    nom = " ".join((request.form.get("nom") or "").split())[:80]
    modele = _role(request.form.get("modele") or "")
    code = _slugify(nom).replace("-", "_")[:50]
    probleme = ("Donnez un nom à ce métier." if len(nom) < 2 or not code
                else "Un métier porte déjà ce nom." if any(r.code == code or reglages_droits.nom_du_metier(r).lower() == nom.lower()
                                                         for r in Role.query.all()) else "")
    if probleme:
        return reglages_droits.afficher(modele, reglages_droits.codes_de(modele), probleme=probleme + RIEN), 400
    # Copier un métier ne donne jamais ni les salaires ni la gestion des accès sans l'avoir voulu.
    codes = reglages_droits.codes_de(modele) - reglages_droits.ACCES
    if _role_donne_salaires(modele) and _salaires_verrouilles():
        codes -= reglages_droits.SALAIRES
    from app.models import Permission

    role = Role(code=code, label=nom)
    role.permissions = Permission.query.filter(Permission.code.in_(codes)).all()
    db.session.add(role)
    db.session.commit()
    journaliser("role.create", cible=code, details={"modele": modele.code})
    flash(f"« {nom} » est créé, avec les droits de « {reglages_droits.nom_du_metier(modele)} ». Réglez-les, puis donnez ce métier dans Comptes.", "success")
    return redirect(url_for(reglages_droits.PAGE, metier=code))


# -------------------------------------------------------------- le centre

def _ligne() -> InstanceSettings:
    ligne = InstanceSettings.query.first()
    if ligne is None:
        ligne = InstanceSettings()
        db.session.add(ligne)
    return ligne


@bp.post("/reglages/centre/identite")
@login_required
@require_perm("admin:rbac")
def reglages_identite():
    from app.services import territoire

    lu = {"nom": " ".join((request.form.get("nom") or "").split())[:120], "ville": " ".join((request.form.get("ville") or "").split())[:120],
          "code_postal": "".join((request.form.get("code_postal") or "").split())[:10]}
    probleme = ("Indiquez le nom du centre." if not lu["nom"]
                else "Le code postal a cinq chiffres." if lu["code_postal"] and not (lu["code_postal"].isdigit() and len(lu["code_postal"]) == 5) else "")
    if not probleme:
        ligne = _ligne()
        ligne.organization_name = lu["nom"]
        if not admin.enregistrer_logo(ligne, "organization_logo"):
            probleme = "Le logo doit être une image : PNG, JPG, WEBP ou SVG."
    if probleme:
        db.session.rollback()
        return reglages_centre.afficher(400, identite=lu, probleme=probleme + RIEN)
    alerte = territoire.enregistrer(ligne, ville=lu["ville"], code_postal=lu["code_postal"])
    db.session.commit()
    territoire.oublier()
    journaliser("instance.identite", cible="structure")
    flash("Le nom et le logo sont enregistrés.", "success")
    if alerte:
        flash(alerte, "warning")
    return redirect(url_for(reglages_centre.PAGE))


@bp.post("/reglages/centre/vacances/chercher")
@login_required
@require_perm("admin:rbac")
def reglages_vacances_chercher():
    """Propose les dates officielles. N'enregistre rien."""
    from app.services import vacances_officielles

    annee, zone = reglages_centre.annee_demandee(request.form.get("annee")), request.form.get("zone") or ""
    try:
        proposees = vacances_officielles.chercher(zone, annee)
    except vacances_officielles.DatesIndisponibles as absence:
        return reglages_centre.afficher(400, annee=annee, zone=zone, probleme_vacances=str(absence))
    return reglages_centre.afficher(annee=annee, zone=zone, proposees=proposees)


@bp.post("/reglages/centre/vacances/garder")
@login_required
@require_perm("admin:rbac")
def reglages_vacances_garder():
    from app.services import vacances, vacances_officielles

    annee, lignes = reglages_centre.annee_demandee(request.form.get("annee")), reglages_centre.lire_lignes(request.form)
    ligne = _ligne()
    probleme = reglages_centre.garder_vacances(ligne, annee, lignes)
    if probleme:
        db.session.rollback()
        return reglages_centre.afficher(400, annee=annee, zone=request.form.get("zone") or "", saisie=lignes, probleme_vacances=probleme + RIEN)
    if request.form.get("zone") in vacances_officielles.ZONES:
        ligne.vacances_zone = request.form["zone"]
    db.session.commit()
    vacances.oublier()
    journaliser("instance.vacances", cible=f"{annee}-{annee + 1}")
    flash(f"Les vacances {annee}-{annee + 1} sont notées. Les prochaines séances que vous poserez sauteront ces jours.", "success")
    deja = reglages_centre.seances_pendant()
    if deja:
        flash(f"{'Une séance est déjà posée' if deja == 1 else f'{deja} séances sont déjà posées'} un jour de vacances. "
              "Rien n'a été annulé : à vous de voir.", "warning")
    return redirect(url_for(reglages_centre.PAGE, annee=annee) + "#vacances")


@bp.post("/reglages/centre/outils")
@login_required
@require_perm("admin:rbac")
def reglages_outils():
    from app.services.modules import can_manage_modules, normalize

    if not can_manage_modules(current_user):
        abort(403)
    try:
        choisis = normalize(request.form.getlist("outils"))
    except ValueError:
        abort(400)
    admin.enregistrer_outils(choisis)
    flash("Les outils sont enregistrés. Les données d'un outil caché restent.", "success")
    return redirect(url_for(reglages_centre.PAGE) + "#outils")


# ------------------------------------------------------ sauvegardes, messages

@bp.post("/reglages/sauvegardes/revenir")
@login_required
@require_perm("admin:rbac")
def reglages_sauvegarde_revenir():
    if (request.form.get("mot") or "").strip().upper() != reglages_suivi.MOT:
        return reglages_suivi.afficher_sauvegardes(f"Écrivez {reglages_suivi.MOT} pour confirmer. Rien n'a changé.", 400)
    current_app.logger.warning("Retour en arrière confirmé depuis les réglages")
    return admin.sauvegarde_restaurer()


@bp.post("/reglages/messages")
@login_required
@require_perm("admin:rbac")
def reglages_messages():
    reglages_suivi.enregistrer_messages(request.form)
    journaliser("notifications.reglages")
    flash("C'est enregistré.", "success")
    reglages_suivi.prevenir_sans_boite()
    return redirect(url_for(reglages_suivi.MESSAGES))
