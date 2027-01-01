"""Les gestes du guide de démarrage (``guide``)."""
from __future__ import annotations

from flask import abort, flash, redirect, request, url_for
from flask_login import login_required

from app.models import Secteur
from app.nouvelle_interface import active, guide
from app.nouvelle_interface.routes import bp
from app.rbac import can, require_perm
from app.services.audit import journaliser

ACCUEIL = "nouvelle.accueil"


@bp.get("/commencer")
@login_required
@require_perm("admin:rbac")
def depart():
    """Le guide du centre, même rangé : on y revient depuis les réglages."""
    if not active() or not guide.concerne():
        return redirect(url_for("main.dashboard"))
    return guide.afficher(guide.page_centre())


@bp.route("/commencer/centre", methods=["GET", "POST"])
@login_required
@require_perm("admin:rbac")
def depart_centre():
    if not can("secteurs:edit"):
        abort(403)
    # Centre déjà présenté : secteurs et ville se changent dans « Le centre »,
    # où renommer un secteur emmène ses fiches.
    if not active() or not guide.concerne() or guide._centre(guide._reglages())["fait"]:
        return redirect(url_for("admin.instance_settings"))
    if request.method == "GET":
        return guide.afficher_presentation()
    probleme, alerte = guide.presenter(request.form)
    if probleme:
        return guide.afficher_presentation(request.form, probleme)
    journaliser("instance.presentation", cible="structure")
    if alerte:
        flash(alerte, "warning")
    if request.form["qpv"] == "oui" and guide._permise("quartiers.index", "quartiers:edit"):
        flash("C'est noté. Écrivez maintenant vos quartiers prioritaires, puis touchez « Aujourd'hui » pour la suite.", "success")
        return redirect(url_for("quartiers.index"))
    flash("C'est noté. Les bilans vous rappelleront de vérifier les quartiers prioritaires\u00a0: la mairie a la liste."
          if request.form["qpv"] == "inconnu" else "C'est noté.", "success")
    return redirect(url_for(ACCUEIL))


@bp.post("/commencer/equipe-plus-tard")
@login_required
@require_perm("admin:rbac")
def depart_passer():
    if guide.concerne():
        guide.passer_l_equipe()
    return redirect(url_for(ACCUEIL))


@bp.post("/commencer/ranger")
@login_required
def depart_ranger():
    du_centre = guide.concerne()
    guide.ranger()
    if du_centre:
        flash("Le guide est rangé. Vous le retrouverez en bas des réglages.", "success")
        if not Secteur.query.filter(Secteur.is_active.is_(True)).first():
            flash("Votre centre n'a encore aucun secteur. Sans lui, on ne peut pas créer d'atelier\u00a0: "
                  "ajoutez-en un dans Réglages, Le centre.", "warning")
    return redirect(url_for(ACCUEIL))


@bp.post("/commencer/geste/<cle>")
@login_required
def depart_geste(cle: str):
    """Un premier geste : on le coche et on y va. L'appel, lui, se coche quand il est fait."""
    geste = guide.geste_connu(cle)
    if geste is None or cle == "appel":
        abort(404)
    guide.noter(cle)
    return redirect(url_for(ACCUEIL) + "#ni-confort" if cle == "confort" else geste["lien"])
