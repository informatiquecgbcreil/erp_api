"""Les gestes des écrans « Questionnaires » : faire répondre, préparer, arrêter."""
from __future__ import annotations

from flask import flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.extensions import db
from app.nouvelle_interface import questionnaires
from app.nouvelle_interface.routes import _seance_ou_refus, bp
from app.questionnaires.saisie import est_rempli
from app.rbac import require_perm


def _seance_et_questionnaire(questionnaire_id: int, session_id: int | None):
    """La séance choisie, ou None si ce questionnaire n'y est pas (ou plus) proposé."""
    q = questionnaires.ou_refus(questionnaire_id)
    s = _seance_ou_refus(session_id) if session_id else None
    return q, s if s is not None and questionnaires.convient(q, s) else None


@bp.post("/questionnaires/<int:questionnaire_id>/faire-repondre")
@login_required
@require_perm("questionnaires:view")
@require_perm("ateliers:edit")
def questionnaire_faire_repondre(questionnaire_id: int):
    """Ouvre la tablette de la séance si besoin, puis va droit au questionnaire."""
    from app.activite.emargement import ouvrir_tablette

    q, s = _seance_et_questionnaire(questionnaire_id, request.form.get("session_id", type=int))
    if s is None:
        flash("Choisissez la séance où faire répondre.", "warning")
        return redirect(url_for(questionnaires.RESULTATS, questionnaire_id=q.id))
    if s.kiosk_etat != "ouvert" or not s.kiosk_token:
        ouvrir_tablette(s)
    if request.form.get("moyen") == "code":
        return redirect(url_for("nouvelle.questionnaire_code", questionnaire_id=q.id, session_id=s.id))
    return redirect(url_for("kiosk.kiosk_feedback", token=s.kiosk_token, questionnaire_id=q.id))


@bp.get("/questionnaires/<int:questionnaire_id>/code/<int:session_id>")
@login_required
@require_perm("questionnaires:view")
@require_perm("ateliers:edit")
def questionnaire_code(questionnaire_id: int, session_id: int):
    """Le code en grand, à montrer au groupe."""
    from app.services.public_urls import kiosk_public_base_url

    q, s = _seance_et_questionnaire(questionnaire_id, session_id)
    if s is None or s.kiosk_etat != "ouvert" or not s.kiosk_token:
        flash("Ce code ne marche plus. Affichez-en un nouveau.", "warning")
        return redirect(url_for(questionnaires.RESULTATS, questionnaire_id=q.id))
    base = kiosk_public_base_url()
    adresse = base + url_for("kiosk.kiosk_feedback", token=s.kiosk_token, questionnaire_id=q.id)
    return render_template("nouvelle/questionnaire_code.html", q=q, s=s, seance=questionnaires._seance_dite(s), adresse=adresse,
                           borne=base + url_for("kiosk.kiosk_home"),
                           retour=url_for(questionnaires.RESULTATS, questionnaire_id=q.id))


@bp.post("/questionnaires/enregistrer")
@bp.post("/questionnaires/<int:questionnaire_id>/enregistrer")
@login_required
@require_perm("questionnaires:edit")
def questionnaire_enregistrer(questionnaire_id: int | None = None):
    """Un seul formulaire : aperçu (X-Appel), geste sur une question, ou enregistrement."""
    q = questionnaires.ou_refus(questionnaire_id, modifier=True) if questionnaire_id else None
    v, verrouille = questionnaires.lire(request.form, q), bool(q and est_rempli(q.id))
    geste = request.form.get("geste") or ""
    if geste and not verrouille:
        questionnaires.appliquer(v, geste)
    if request.headers.get("X-Appel"):
        return render_template("nouvelle/_questionnaire_questions.html", page=questionnaires.page_preparer(v, verrouille=verrouille),
                               questions_aussi=bool(geste))
    if verrouille:
        v["questions"] = questionnaires._depuis(q)["questions"]
    if geste and not verrouille:
        return questionnaires.repondre_preparer(q, v)
    souci = questionnaires.probleme(v, verrouille)
    if souci:
        return questionnaires.repondre_preparer(q, v, souci), 422
    neuf = q is None
    q = questionnaires.enregistrer(v, q, verrouille)
    flash(f"« {q.nom} » est prêt. Choisissez la séance où faire répondre." if neuf and q.is_active else f"« {q.nom} » est enregistré.", "success")
    return redirect(url_for(questionnaires.RESULTATS, questionnaire_id=q.id))


@bp.post("/questionnaires/<int:questionnaire_id>/supprimer")
@login_required
@require_perm("questionnaires:delete")
def questionnaire_supprimer(questionnaire_id: int):
    """Le nombre de réponses annoncé est renvoyé : s'il a bougé depuis, on redemande."""
    from app.models import QuestionnaireResponseGroup
    from app.questionnaires.saisie import avis_rempli
    from app.utils.delete_guard import commit_delete

    q = questionnaires.ou_refus(questionnaire_id, modifier=True)
    n = QuestionnaireResponseGroup.query.filter_by(questionnaire_id=q.id).filter(avis_rempli()).count()
    if request.form.get("nb", type=int) != n:
        flash(f"Rien n'est supprimé : ce questionnaire a maintenant {questionnaires.compter(n, 'réponse')}. Vérifiez, puis recommencez.", "warning")
        return redirect(url_for(questionnaires.RESULTATS, questionnaire_id=q.id))
    nom = q.nom
    db.session.delete(q)
    commit_delete(f"le questionnaire « {nom} »", f"« {nom} » est supprimé.",
                  blocked_message=f"Impossible de supprimer « {nom} » : il est encore utilisé ailleurs.")
    return redirect(url_for(questionnaires.PAGE))


@bp.post("/questionnaires/<int:questionnaire_id>/<any(arreter,reprendre):quoi>")
@login_required
@require_perm("questionnaires:edit")
def questionnaire_arreter(questionnaire_id: int, quoi: str):
    q = questionnaires.ou_refus(questionnaire_id, modifier=True)
    q.is_active = quoi == "reprendre"
    db.session.commit()
    flash(f"« {q.nom} » est de nouveau proposé." if q.is_active else f"« {q.nom} » n'est plus proposé. Ses réponses sont gardées.", "success")
    return redirect(url_for(questionnaires.RESULTATS, questionnaire_id=q.id))
