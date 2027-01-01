"""Les adresses du dossier des moins de 18 ans (``mineurs``)."""
from __future__ import annotations

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.nouvelle_interface import mineurs as ecrans
from app.nouvelle_interface import personnes
from app.nouvelle_interface.routes import _personne_ou_refus, bp
from app.nouvelle_interface.routes_coups_de_pouce import _ailleurs
from app.rbac import require_perm
from app.services import mineurs as regles
from app.services.audit import journaliser


def _enfant_ou_refus(participant_id: int, *, ecrire: bool = False):
    p = _personne_ou_refus(participant_id)
    if ecrire and not personnes.peut_modifier(p):
        abort(403)
    if not regles.mineur(p):
        abort(404)
    return p


def _sans_trace(reponse):
    """Numéros et consigne : rien dans le cache du navigateur d'un poste partagé."""
    from flask import make_response

    reponse = make_response(reponse)
    reponse.headers["Cache-Control"] = "no-store"
    return reponse


@bp.route("/personnes/<int:participant_id>/dossier", methods=["GET", "POST"])
@login_required
@require_perm("participants:edit")
def mineur_dossier(participant_id: int):
    p, annee = _enfant_ou_refus(participant_id, ecrire=True), ecrans.annee_demandee()
    if _ailleurs():
        return _ailleurs()
    form, probleme = None, ""
    if request.method == "POST":
        form = request.form
        if "ajouter" not in form:  # « Ajouter une personne », quand le script n'est pas là
            try:
                probleme = ecrans.enregistrer(p, annee, form)
            except IntegrityError:  # deux postes ont ouvert le même dossier vide au même instant
                db.session.rollback()
                probleme = "Quelqu'un vient d'enregistrer ce dossier. Vérifiez, puis enregistrez à nouveau."
            if not probleme:
                journaliser("mineur.dossier", cible=f"participant #{p.id}")
                flash("Le dossier est enregistré.", "success")
                return redirect(url_for(personnes.FICHE, participant_id=p.id))
            db.session.rollback()
    page = ecrans.page_dossier(p, annee, form, probleme)
    return _sans_trace((render_template("nouvelle/mineur_dossier.html", page=page),
                        400 if probleme else 200))


@bp.get("/personnes/<int:participant_id>/papier-des-parents")
@login_required
@require_perm("participants:view")
def mineur_papier(participant_id: int):
    p = _enfant_ou_refus(participant_id)
    return _ailleurs() or _sans_trace(render_template(
        "nouvelle/mineur_papier.html", page=ecrans.page_papier(p, ecrans.annee_demandee())))


@bp.post("/personnes/<int:participant_id>/papier-revenu")
@login_required
@require_perm("participants:edit")
def mineur_papier_revenu(participant_id: int):
    p, annee = _enfant_ou_refus(participant_id, ecrire=True), ecrans.annee_demandee()
    revenu = request.form.get("geste") != "annuler"
    ecrans.noter_papier(p, annee, revenu)
    if revenu:
        journaliser("mineur.papier", cible=f"participant #{p.id}")
    flash("C'est noté. Il reste à reporter ses réponses dans le dossier." if revenu else "C'est annulé.", "success")
    return redirect(url_for("nouvelle.mineur_papier", participant_id=p.id, annee=annee))


@bp.get("/moins-de-18-ans")
@login_required
@require_perm("participants:view")
def mineurs():
    return _ailleurs() or _sans_trace(render_template(
        "nouvelle/mineurs.html", page=ecrans.page_liste(ecrans.annee_demandee())))


@bp.get("/moins-de-18-ans/papiers")
@login_required
@require_perm("participants:view")
def mineurs_papiers():
    return _ailleurs() or _sans_trace(render_template(
        "nouvelle/mineur_papier.html", page=ecrans.page_papiers(ecrans.annee_demandee())))
