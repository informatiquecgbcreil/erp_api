from __future__ import annotations



import os

from flask import abort, has_request_context, render_template, request, redirect, url_for, flash, current_app, send_file
from flask_login import login_required, current_user
from app.rbac import can



from app.extensions import db
from app.services.recherche_texte import filtre_mots

from app.models import (
    AtelierActivite,
    Participant,
    Quartier,
    PresenceActivite,
    SessionActivite,
    Projet,
    Competence,
    Evaluation,
    Objectif,
)

from app.activite.services.docx_utils import generate_participant_bilan_pdf, message_pdf_absent


from .engine import (
    normalize_filters,
    _apply_common_filters,
    _session_date_expr,
    _resolve_secteur_scope,
)


from app.statsimpact.common import bp
from app.statsimpact.common import (
    _apply_atelier_lifecycle_filters,
    _can_view,
)

def _pedago_scope_secteur() -> str | None:
    if can("scope:all_secteurs"):
        return None
    return (getattr(current_user, "secteur_assigne", None) or "").strip() or None


def _build_bilan_rows(participant: Participant) -> list[dict]:
    """Une ligne par compétence acquise aujourd'hui, comme au passeport.

    La liste ne retenait que le niveau 2 : passer « Expert » faisait
    disparaître la compétence du bilan de la personne.
    """
    from app.pedagogie.services import progression_portail
    from app.services import acquis

    events = Evaluation.query.filter(Evaluation.participant_id == participant.id)
    if has_request_context():
        events = events.filter(acquis.evaluations_visibles())
    events = events.order_by(Evaluation.date_evaluation.asc(), Evaluation.id.asc()).all()
    portail = {cid: info["niveau"] for cid, info in progression_portail(participant.id).items() if info["niveau"] > 0}

    rows: list[dict] = []
    for ligne in acquis.progression_personne(events, portail):
        if ligne["actuel"] < acquis.ACQUIS:
            continue
        comp, preuve = ligne["competence"], ligne["acquis_par"]
        atelier = preuve.session.atelier.nom if preuve and preuve.session and preuve.session.atelier else ""
        rows.append(
            {
                "referentiel": comp.referentiel.nom,
                "competence": f"{comp.code} · {comp.nom}",
                "niveau": acquis.niveau(ligne["actuel"])["equipe"],
                "date": preuve.date_evaluation.strftime("%d/%m/%Y") if preuve else "",
                "atelier": atelier if preuve else "Portail",
            }
        )
    rows.sort(key=lambda r: (r["referentiel"], r["competence"]))
    return rows


def _participants_success_rate(session_id: int, competences: list[Competence]) -> dict:
    if not competences:
        return {"total": 0, "success": 0, "ratio": 0}
    presences = PresenceActivite.query.filter_by(session_id=session_id).all()
    total = len(presences)
    if total == 0:
        return {"total": 0, "success": 0, "ratio": 0}
    comp_ids = [c.id for c in competences]
    success_count = 0
    for pr in presences:
        evals = (
            Evaluation.query.filter(
                Evaluation.session_id == session_id,
                Evaluation.participant_id == pr.participant_id,
                Evaluation.competence_id.in_(comp_ids),
                Evaluation.etat >= 2,
            )
            .distinct()
            .count()
        )
        if evals == len(comp_ids):
            success_count += 1
    ratio = (success_count / total * 100) if total else 0
    return {"total": total, "success": success_count, "ratio": ratio}


def _objective_success(obj: Objectif) -> dict:
    if obj.type == "operationnel" and obj.session_id:
        stats = _participants_success_rate(obj.session_id, obj.competences)
        validated = stats["ratio"] >= (obj.seuil_validation or 0)
        return {"ratio": stats["ratio"], "validated": validated, "total": stats["total"], "success": stats["success"]}

    enfants = obj.enfants or []
    if not enfants:
        return {"ratio": 0, "validated": False, "total": 0, "success": 0}
    results = [ _objective_success(child) for child in enfants ]
    total = len(results)
    success = sum(1 for r in results if r["validated"])
    ratio = (success / total * 100) if total else 0
    validated = ratio >= (obj.seuil_validation or 0)
    return {"ratio": ratio, "validated": validated, "total": total, "success": success}


def _scoped_participants_query_for_stats(flt):
    eff_secteur = _resolve_secteur_scope(flt)
    q = db.session.query(Participant).distinct()
    if eff_secteur == "__restricted__":
        return q.filter(Participant.id == -1)
    if eff_secteur:
        q = (
            q.join(PresenceActivite, PresenceActivite.participant_id == Participant.id)
            .join(SessionActivite, PresenceActivite.session_id == SessionActivite.id)
            .join(AtelierActivite, SessionActivite.atelier_id == AtelierActivite.id)
            .filter(SessionActivite.is_deleted.is_(False))
            .filter(AtelierActivite.is_deleted.is_(False))
            .filter(SessionActivite.secteur == eff_secteur)
        )
    return q


def _query_presence_export(flt, participant_q: str | None = None):
    query = (
        db.session.query(
            PresenceActivite,
            Participant,
            SessionActivite,
            AtelierActivite,
            Quartier,
        )
        .join(Participant, PresenceActivite.participant_id == Participant.id)
        .join(SessionActivite, PresenceActivite.session_id == SessionActivite.id)
        .join(AtelierActivite, SessionActivite.atelier_id == AtelierActivite.id)
        .outerjoin(Quartier, Participant.quartier_id == Quartier.id)
    )
    query = _apply_common_filters(query, flt)
    # Une ligne = une venue : mêmes règles que SENACS et les bilans (audit
    # 5.3). Les absences excusées et les séances annulées ou à venir, qui
    # n'ont pas de colonne pour les distinguer, faussaient le décompte.
    from app.services.presences_comptees import seance_tenue, venue_reelle
    query = query.filter(venue_reelle(), seance_tenue())

    if participant_q:
        query = filtre_mots(query, participant_q, [Participant.nom, Participant.prenom])

    query = query.order_by(_session_date_expr().asc(), Participant.nom.asc(), Participant.prenom.asc())
    return query


@bp.route("/stats/pedagogie", methods=["GET"])
@login_required
def stats_pedagogie():
    if not _can_view():
        abort(403)

    secteur = _pedago_scope_secteur()
    
    flt = normalize_filters(request.args, user=current_user)

    projets_q = Projet.query
    ateliers_q = _apply_atelier_lifecycle_filters(AtelierActivite.query, flt)
    if secteur:
        projets_q = projets_q.filter(Projet.secteur == secteur)
        ateliers_q = ateliers_q.filter(AtelierActivite.secteur == secteur)

    projets = projets_q.order_by(Projet.secteur.asc(), Projet.nom.asc()).all()
    ateliers = ateliers_q.order_by(AtelierActivite.secteur.asc(), AtelierActivite.nom.asc()).all()
    participants = _scoped_participants_query_for_stats(flt).order_by(Participant.nom.asc(), Participant.prenom.asc()).all()

    projet_id = request.args.get("projet_id", type=int)
    atelier_id = request.args.get("atelier_id", type=int)
    participant_id = request.args.get("participant_id", type=int)
    participant_q = (request.args.get("participant_q") or "").strip()

    projet = db.session.get(Projet, projet_id) if projet_id else None
    if projet and secteur and projet.secteur != secteur:
        abort(403)

    atelier = db.session.get(AtelierActivite, atelier_id) if atelier_id else None
    if atelier and secteur and atelier.secteur != secteur:
        abort(403)

    participant = db.session.get(Participant, participant_id) if participant_id else None
    # Même contrôle que le PDF : le numéro dans l'adresse suffisait pour lire
    # les acquis d'une personne d'un autre secteur.
    from app.services.access_scope import participant_allowed
    if participant and not participant_allowed(participant):
        abort(403)

    participants_for_passport_q = _scoped_participants_query_for_stats(flt)
    if participant_q:
        participants_for_passport_q = filtre_mots(
            participants_for_passport_q, participant_q, [Participant.nom, Participant.prenom])
    participants_for_passport = participants_for_passport_q.order_by(Participant.nom.asc(), Participant.prenom.asc()).limit(200).all()

    projet_objectifs = []
    if projet:
        objectifs = Objectif.query.filter_by(projet_id=projet.id, type="general").order_by(Objectif.created_at.asc()).all()
        for obj in objectifs:
            stats = _objective_success(obj)
            projet_objectifs.append({"objectif": obj, **stats})

    atelier_stats = {}
    if atelier:
        objectifs = Objectif.query.filter_by(atelier_id=atelier.id, type="specifique").order_by(Objectif.created_at.asc()).all()
        objectifs_stats = []
        for obj in objectifs:
            stats = _objective_success(obj)
            objectifs_stats.append({"objectif": obj, **stats})
        atelier_stats = {"objectifs": objectifs_stats}

    participant_groups = []
    bilan_rows = []
    if participant:
        bilan_rows = _build_bilan_rows(participant)
        grouped: dict[str, list[dict]] = {}
        for row in bilan_rows:
            grouped.setdefault(row["referentiel"], []).append(row)
        participant_groups = [
            {"referentiel": ref, "rows": rows} for ref, rows in grouped.items()
        ]

    return render_template(
        "stats_pedagogie.html",
        projets=projets,
        ateliers=ateliers,
        participants=participants,
        projet=projet,
        atelier=atelier,
        participant=participant,
        participant_q=participant_q,
        participants_for_passport=participants_for_passport,
        projet_objectifs=projet_objectifs,
        atelier_stats=atelier_stats,
        participant_groups=participant_groups,
    )


@bp.route("/stats/pedagogie/participant/<int:participant_id>/bilan", methods=["GET"])
@login_required
def stats_pedagogie_bilan(participant_id: int):
    if not _can_view():
        abort(403)
    participant = db.get_or_404(Participant, participant_id)
    # Bilan nominatif : même périmètre de lecture que la fiche.
    from app.services.access_scope import participant_allowed
    if not participant_allowed(participant):
        abort(403)
    rows = _build_bilan_rows(participant)
    # Généré dans un dossier temporaire puis envoyé depuis la mémoire : rien
    # de nominatif ne reste sur le disque (audit 3.1).
    import io
    import tempfile
    with tempfile.TemporaryDirectory(prefix="bilan_") as dossier:
        pdf_path = generate_participant_bilan_pdf(current_app, participant, rows, folder=dossier)
        if pdf_path and os.path.exists(pdf_path):
            with open(pdf_path, "rb") as fichier:
                contenu = io.BytesIO(fichier.read())
            return send_file(contenu, as_attachment=True, mimetype="application/pdf",
                             download_name=f"bilan_{participant.id}.pdf")
        # Sans PDF, le bilan sort en Word plutôt que pas du tout : aucun autre
        # bouton ne permet de l'obtenir.
        flash(message_pdf_absent(), "warning")
        documents = [nom for nom in os.listdir(dossier) if nom.endswith(".docx")]
        if documents:
            with open(os.path.join(dossier, documents[0]), "rb") as fichier:
                contenu = io.BytesIO(fichier.read())
            return send_file(
                contenu, as_attachment=True, download_name=f"bilan_{participant.id}.docx",
                mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
    return redirect(url_for("statsimpact.stats_pedagogie", participant_id=participant_id))






