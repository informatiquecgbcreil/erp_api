"""Les adresses de « Travailler hors du centre ». Ce qu'elles montrent se décide dans ``dehors``.

Le droit « admin:rbac » : l'administrateur technique, et la direction. C'est
lui qui prépare l'accès et qui ferme un compte après un vol, y compris celui de
la direction (les garde-fous sont dans ``app/admin/routes.py``).
"""
from __future__ import annotations

from flask import abort, flash, jsonify, make_response, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.admin import routes as admin
from app.aide.contenu import AIDE_PAGES
from app.extensions import db
from app.models import InstanceSettings, User
from app.nouvelle_interface import active, dehors, reglages_comptes
from app.nouvelle_interface.routes import bp
from app.rbac import require_perm
from app.services import acces_dehors
from app.services.audit import journaliser


def _montrer(gabarit: str, page: dict, code: int = 200):
    # La fiche d'aide est donnée ici : après un refus, l'adresse n'est plus celle de la page.
    # L'administrateur technique d'un centre ancien a souvent gardé l'interface
    # habituelle : un portable volé n'attend pas qu'il en change. Il voit les
    # mêmes écrans, sans le menu, avec un lien de retour.
    nom = gabarit.removeprefix("nouvelle/").removesuffix(".html")
    return make_response(render_template(gabarit, page=page, AIDE_PAGE=AIDE_PAGES[f"nouvelle.reglages_{nom}"],
                                         NI=True, SANS_CADRE=not active()), code)


def _retenir(adresse: str) -> None:
    """Garde l'adresse du serveur dans le VPN. N'ouvre rien : voir acces_dehors."""
    ligne = InstanceSettings.query.first()
    if ligne is None:
        ligne = InstanceSettings()
        db.session.add(ligne)
    if ligne.adresse_vpn != adresse:
        ligne.adresse_vpn = adresse
        db.session.commit()
        journaliser("portable.adresse", cible="serveur")


@bp.get("/reglages/dehors")
@login_required
@require_perm("admin:rbac")
def reglages_dehors():
    return _montrer("nouvelle/dehors.html", dehors.page_besoin())


@bp.get("/reglages/dehors/preparer")
@login_required
@require_perm("admin:rbac")
def reglages_dehors_preparer():
    etape = request.args.get("etape", 1, type=int)
    if request.args.get("pret") is not None:
        # Le portable personnel est déconseillé, jamais refusé. Le disque et le
        # mot de passe, si : sans eux, un vol livre les fichiers téléchargés.
        manque = [nom for cle, nom in (("chiffre", "son disque est chiffré"), ("verrou", "il demande un mot de passe à l'ouverture"))
                  if not request.args.get(cle)]
        if manque:
            return _montrer("nouvelle/dehors_preparer.html", dehors.page_preparer(1, f"Il manque encore : {' ; '.join(manque)}."), 400)
    return _montrer("nouvelle/dehors_preparer.html", dehors.page_preparer(etape))


@bp.post("/reglages/dehors/preparer")
@login_required
@require_perm("admin:rbac")
def reglages_dehors_serveur_pret():
    page = dehors.page_preparer(2)
    if not page["autoriser"] or not page["autoriser"]["faite"]:
        page["manque"] = "Autorisez d'abord l'adresse, sinon le portable sera refusé."
        return _montrer("nouvelle/dehors_preparer.html", page, 400)
    _retenir(page["autoriser"]["adresse"])
    return redirect(url_for("nouvelle.reglages_dehors_preparer", etape=3))


@bp.route("/reglages/dehors/vpn", methods=["GET", "POST"])
@login_required
@require_perm("admin:rbac")
def reglages_dehors_vpn():
    if request.method == "GET":
        return _montrer("nouvelle/dehors_vpn.html", dehors.page_vpn())
    saisie = (request.form.get("adresse") or "").strip()[:80]
    adresse, probleme = acces_dehors.juger(saisie)
    if probleme:
        return _montrer("nouvelle/dehors_vpn.html", dehors.page_vpn(saisie, probleme), 400)
    _retenir(adresse)
    return redirect(url_for("nouvelle.reglages_dehors_vpn", _anchor="autoriser"))


@bp.get("/reglages/dehors/verifier")
@login_required
@require_perm("admin:rbac")
def reglages_dehors_verifier():
    return _montrer("nouvelle/dehors_verifier.html", dehors.page_verifier())


@bp.get("/reglages/dehors/etat")
@login_required
@require_perm("admin:rbac")
def reglages_dehors_etat():
    """Ce que surveille la page ouverte au centre pendant l'essai."""
    return jsonify(signature=dehors.signature())


@bp.get("/reglages/dehors/portables")
@login_required
@require_perm("admin:rbac")
def reglages_dehors_portables():
    return _montrer("nouvelle/dehors_portables.html", dehors.page_portables())


@bp.post("/reglages/dehors/portables/<int:user_id>/retirer")
@login_required
@require_perm("admin:rbac")
def reglages_dehors_retirer(user_id: int):
    u = db.get_or_404(User, user_id)
    if u.acces_dehors is None:
        abort(404)
    acces_dehors.oublier(u.id)
    journaliser("portable.retirer", cible=u.email)
    flash(f"Le portable de {u.nom} n'est plus dans la liste. Retirez-le aussi du VPN : sans cela, il peut encore entrer.", "success")
    return redirect(url_for("nouvelle.reglages_dehors_portables"))


@bp.get("/reglages/dehors/perdu")
@login_required
@require_perm("admin:rbac")
def reglages_dehors_perdu():
    return _montrer("nouvelle/dehors_perdu.html", dehors.page_perdu(request.args.get("qui", type=int), moi=current_user.id))


@bp.post("/reglages/dehors/perdu/<int:user_id>/fermer")
@login_required
@require_perm("admin:rbac")
def reglages_dehors_fermer(user_id: int):
    u = db.get_or_404(User, user_id)
    try:
        admin.fermer_portable_perdu(u)
    except admin.GesteRefuse as refus:
        return _montrer("nouvelle/dehors_perdu.html", dehors.page_perdu(u.id, str(refus), current_user.id), 400)
    flash(f"Le compte de {u.nom} est fermé. La page restée ouverte sur le portable se ferme au prochain clic.", "success")
    return redirect(url_for("nouvelle.reglages_dehors_perdu", qui=u.id))


@bp.post("/reglages/dehors/perdu/<int:user_id>/rouvrir")
@login_required
@require_perm("admin:rbac")
def reglages_dehors_rouvrir(user_id: int):
    u = db.get_or_404(User, user_id)
    try:
        mot_de_passe = admin.rouvrir_apres_perte(u)
    except admin.GesteRefuse as refus:
        return _montrer("nouvelle/dehors_perdu.html", dehors.page_perdu(u.id, str(refus), current_user.id), 400)
    if mot_de_passe:
        # Affiché une fois, jamais gardé : ni par le navigateur, ni par un relais.
        papier = reglages_comptes.papier(u, mot_de_passe)
        reponse = _montrer("nouvelle/dehors_perdu.html", dehors.page_perdu(u.id, moi=current_user.id, papier=papier))
        reponse.headers["Cache-Control"] = "private, no-store"
        return reponse
    flash(f"Le compte de {u.nom} est rouvert. À la prochaine connexion, son mot de passe d'avant marchera une fois : "
          "l'application en demandera aussitôt un autre.", "success")
    return redirect(url_for("nouvelle.reglages_dehors_perdu", qui=u.id))
