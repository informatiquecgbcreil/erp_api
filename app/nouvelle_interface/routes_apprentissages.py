"""Les gestes des écrans « Apprentissages » : tout ce qui s'enregistre au fur et à mesure."""
from __future__ import annotations

from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Competence, Evaluation, Participant, PasseportNote
from app.nouvelle_interface import apprentissages
from app.nouvelle_interface.appel import nom_de
from app.nouvelle_interface.routes import _seance_ou_refus, bp
from app.rbac import can, require_perm
from app.services import acquis
from app.services.access_scope import own_sector, require_participant


def _sur_place() -> bool:
    return bool(request.headers.get("X-Appel"))


# ------------------------------------------------------- évaluer un groupe

def _revenir(s, message: str, *, competence=None, ancre: str = "ni-groupe", couleur: str = "success"):
    flash(message, couleur)
    return redirect(url_for(apprentissages.EVALUER, session_id=s.id, competence=competence, _anchor=ancre))


@bp.post("/apprentissages/seance/<int:session_id>/niveau")
@login_required
@require_perm("pedagogie:edit")
def evaluer_niveau(session_id: int):
    """Un niveau pour une personne. L'état voulu est envoyé, jamais « l'inverse » :
    deux appuis trop rapides, ou deux tablettes, donnent le même résultat."""
    s = _seance_ou_refus(session_id)
    gens, competences = apprentissages.venus(s), apprentissages.travaillees(s)
    p = next((x for x in gens if x.id == request.form.get("participant_id", type=int)), None)
    c = next((x for x in competences if x.id == request.form.get("competence_id", type=int)), None)
    voulu = request.form.get("etat") or ""
    if voulu not in {"0", "1", "2", "3", "efface"}:
        abort(400)
    if p is None or c is None:
        message = "Cette personne ou cette compétence n'est plus dans la séance. Rechargez la page."
        return (jsonify(message=message, erreur=True), 200) if _sur_place() else _revenir(s, message, couleur="danger")
    if voulu == "efface":
        Evaluation.query.filter_by(participant_id=p.id, competence_id=c.id, session_id=s.id).delete(synchronize_session=False)
        message = f"{nom_de(p)} : niveau effacé."
    else:
        acquis.poser_evaluation(p.id, c.id, int(voulu), user_id=current_user.id, session=s)
        message = f"{nom_de(p)} : {acquis.niveau(int(voulu))['equipe'].lower()}."
    db.session.commit()
    if _sur_place():
        return jsonify(message=message, **apprentissages.suivi(s, c, gens, competences))
    return _revenir(s, message, competence=c.id, ancre=f"p-{p.id}")


@bp.post("/apprentissages/seance/<int:session_id>/phrase")
@login_required
@require_perm("pedagogie:edit")
def evaluer_phrase(session_id: int):
    from app.activite.sessions_gestion import LECTEURS

    s = _seance_ou_refus(session_id)
    p = next((x for x in apprentissages.venus(s) if x.id == request.form.get("participant_id", type=int)), None)
    contenu, competence = (request.form.get("contenu") or "").strip(), request.form.get("competence_id", type=int)
    probleme = "" if p and contenu else "Écrivez une phrase avant de la garder." if p else "Cette personne n'est plus dans la séance."
    if not probleme:
        categorie, partage = LECTEURS.get(request.form.get("lecteur") or "", LECTEURS["equipe"])
        db.session.add(PasseportNote(participant_id=p.id, session_id=s.id, secteur=s.secteur, categorie=categorie,
                                     contenu=contenu, partage_personne=partage, created_by=current_user.id))
        db.session.commit()
    message = probleme or f"{nom_de(p)} : phrase gardée dans le passeport."
    if _sur_place():
        phrases = apprentissages.phrases_de(s, [p.id]).get(p.id, []) if p else []
        return jsonify(message=message, erreur=bool(probleme), phrases=render_template("nouvelle/_phrases.html", phrases=phrases))
    return _revenir(s, message, competence=competence, ancre=f"p-{p.id}" if p else "ni-groupe", couleur="danger" if probleme else "success")


@bp.post("/apprentissages/seance/<int:session_id>/competence")
@login_required
@require_perm("pedagogie:edit")
def evaluer_competence(session_id: int):
    """« Qu'avez-vous travaillé ? » : prendre, retirer ou écrire une compétence."""
    s = _seance_ou_refus(session_id)
    nom = (request.form.get("nom") or "").strip()
    if request.form.get("geste") == "ajouter":
        if len(nom) < 3:
            return _revenir(s, "Écrivez ce que vous avez travaillé, puis « Ajouter ».", ancre="ni-travail", couleur="danger")
        c = apprentissages.competence_nommee(nom)
        garder = True
    else:
        c = db.get_or_404(Competence, request.form.get("competence_id", type=int) or 0)
        garder = request.args.get("garder") == "1"
    deja = c.id in {x.id for x in s.competences}
    if garder:
        if not deja:
            s.competences.append(c)
        db.session.commit()
        return _revenir(s, f"« {c.nom} » : vous pouvez évaluer le groupe.", competence=c.id)
    pourquoi = apprentissages.pourquoi_garder(s, c.id)
    if pourquoi:
        return _revenir(s, f"« {c.nom} » reste dans la séance : {pourquoi}", competence=c.id, ancre="ni-travail", couleur="warning")
    s.competences.remove(c)
    db.session.commit()
    return _revenir(s, f"« {c.nom} » : retirée de cette séance.", ancre="ni-travail")


# ----------------------------------------------------------- le passeport

@bp.get("/apprentissages/passeports")
@login_required
@require_perm("pedagogie:view")
def passeports_chercher():
    """La liste seule, à chaque lettre tapée ; ouverte directement, la page entière."""
    q = request.args.get("q") or ""
    if not _sur_place():
        return redirect(url_for(apprentissages.PAGE, q=q or None))
    return render_template("nouvelle/_passeports_liste.html", r=apprentissages.chercher(q))


def _passeport_ou_refus(participant_id: int) -> Participant:
    p = db.get_or_404(Participant, participant_id)
    require_participant(p)
    return p


def _secteur() -> str | None:
    """Même règle que le passeport : tout le centre, ou mon secteur."""
    return None if can("scope:all_secteurs") else own_sector()


@bp.post("/apprentissages/passeport/<int:participant_id>/phrase")
@login_required
@require_perm("pedagogie:edit")
def passeport_phrase(participant_id: int):
    p = _passeport_ou_refus(participant_id)
    contenu = (request.form.get("contenu") or "").strip()
    if contenu:
        categorie, partage = apprentissages.LECTEURS.get(request.form.get("lecteur") or "", apprentissages.LECTEURS["equipe"])
        db.session.add(PasseportNote(participant_id=p.id, secteur=_secteur(), categorie=categorie, contenu=contenu,
                                     partage_personne=partage, created_by=current_user.id))
        db.session.commit()
    flash("La phrase est dans son passeport." if contenu else "Écrivez une phrase avant de la garder.", "success" if contenu else "danger")
    return redirect(url_for(apprentissages.PASSEPORT, participant_id=p.id, _anchor="ni-parcours"))


@bp.post("/apprentissages/passeport/<int:participant_id>/suite")
@login_required
@require_perm("pedagogie:edit")
def passeport_suite(participant_id: int):
    """La prochaine étape. Un texte neuf s'ajoute : les étapes passées restent au parcours."""
    p = _passeport_ou_refus(participant_id)
    contenu, partage = " ".join((request.form.get("contenu") or "").split()), request.form.get("partage") == "1"
    q = PasseportNote.query.filter_by(participant_id=p.id, categorie="suite")
    if not can("scope:all_secteurs"):
        q = q.filter(PasseportNote.secteur == own_sector())
    derniere = q.order_by(PasseportNote.created_at.desc(), PasseportNote.id.desc()).first()
    if not contenu:
        flash("Écrivez la prochaine étape avant de l'enregistrer.", "danger")
    elif derniere and " ".join(derniere.contenu.split()) == contenu:
        derniere.partage_personne = partage
        db.session.commit()
        flash("La suite figurera sur sa feuille." if partage else "La suite reste entre vous : elle n'est pas sur sa feuille.", "success")
    else:
        db.session.add(PasseportNote(participant_id=p.id, secteur=_secteur(), categorie="suite", contenu=contenu,
                                     partage_personne=partage, created_by=current_user.id))
        db.session.commit()
        flash("La suite est notée.", "success")
    return redirect(url_for(apprentissages.PASSEPORT, participant_id=p.id, _anchor="ni-la-suite"))
