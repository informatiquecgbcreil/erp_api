from __future__ import annotations

from app.utils import spreadsheet_csv as csv
import json
from io import StringIO, BytesIO

from flask import render_template, request, redirect, url_for, flash, Response, abort, send_file
from flask_login import login_required, current_user

from app.extensions import db
from app.services.recherche_texte import filtre_mots
from app.models import (
    Questionnaire,
    QUESTIONNAIRE_TYPES,
    QUESTIONNAIRE_TYPES_DICT,
    QuestionnaireSecteur,
    QuestionnaireAtelier,
    Question,
    QuestionnaireResponseGroup,
    QuestionResponse,
    AtelierActivite,
    SessionActivite,
    PresenceActivite,
    Participant,
    Projet,
)
from app.questionnaires.saisie import (
    MESSAGE_VIDE,
    REFUS,
    avis_rempli,
    enregistrer_reponses,
    est_rempli,
    lire_reponses,
    message_oublis,
    options_de,
    questions_et_options,
    rien_de_rempli,
)
from app.questionnaires.stats import compute_questionnaire_stats, compute_projet_comparison
from app.utils.delete_guard import commit_delete
from app.rbac import require_perm, can
from app.secteurs import get_secteur_labels, get_secteurs_filtre
from app.services.access_scope import require_sector, effective_sector, sector_filter

from . import bp


@bp.before_request
def _questionnaire_scope():
    if not current_user.is_authenticated or can("scope:all_secteurs"):
        return
    sector = effective_sector()
    args = request.view_args or {}
    if "session_id" in args:
        require_sector(db.get_or_404(SessionActivite, args["session_id"]).secteur)
    questionnaire_id = args.get("questionnaire_id")
    if "question_id" in args:
        questionnaire_id = db.get_or_404(Question, args["question_id"]).questionnaire_id
    if questionnaire_id:
        questionnaire = db.get_or_404(Questionnaire, questionnaire_id)
        sectors = {s.secteur for s in questionnaire.secteurs}
        if sectors and sector not in sectors:
            abort(403)
        if request.method == "POST" and request.endpoint != "questionnaires.duplicate" and sectors != {sector}:
            abort(403)
        for link in questionnaire.ateliers:
            require_sector(db.get_or_404(AtelierActivite, link.atelier_id).secteur)


def _selected_type() -> str:
    t = (request.values.get("type_questionnaire") or "autre").strip()
    return t if t in QUESTIONNAIRE_TYPES_DICT else "autre"


def _selected_projet_id():
    raw = (request.values.get("projet_id") or "").strip()
    if not raw:
        return None
    try:
        projet_id = int(raw)
    except ValueError:
        return None
    require_sector(db.get_or_404(Projet, projet_id).secteur)
    return projet_id


def _projets_for_select():
    return Projet.query.filter(sector_filter(Projet.secteur)).order_by(Projet.secteur.asc(), Projet.nom.asc()).all()


QUESTION_TYPES = [
    ("scale", "Échelle 1-5"),
    ("yesno", "Oui / Non"),
    ("multi", "Choix multiple"),
    ("text", "Texte libre"),
]


QUESTIONS_VERROUILLEES = ("Des personnes ont déjà répondu : ces questions ne changent plus, sinon leurs réponses "
                          "seraient perdues. Pour changer les questions, faites une copie.")


def _selected_secteurs() -> list[str]:
    if not can("scope:all_secteurs"):
        return [effective_sector()]
    secteurs = request.values.getlist("secteur")
    cleaned = [s.strip() for s in secteurs if s and s.strip()]
    return list(dict.fromkeys(cleaned))


def _selected_ateliers() -> list[int]:
    ids = []
    for value in request.values.getlist("atelier_id"):
        try:
            ids.append(int(value))
        except Exception:
            continue
    for atelier_id in ids:
        require_sector(db.get_or_404(AtelierActivite, atelier_id).secteur)
    return list(dict.fromkeys(ids))


def _questionnaires_for_session(session: SessionActivite) -> list[Questionnaire]:
    q = Questionnaire.query.filter_by(is_active=True).order_by(Questionnaire.nom.asc()).all()
    result = []
    for questionnaire in q:
        secteurs = {s.secteur for s in questionnaire.secteurs}
        ateliers = {a.atelier_id for a in questionnaire.ateliers}
        if secteurs and session.secteur not in secteurs:
            continue
        if ateliers and session.atelier_id not in ateliers:
            continue
        result.append(questionnaire)
    return result


@bp.route("/")
@login_required
@require_perm("questionnaires:view")
def index():
    from app.nouvelle_interface import apprentissages, questionnaires as nouvelle
    if apprentissages.demandee() and not request.args.get("q"):
        return nouvelle.repondre_liste()
    q = (request.args.get("q") or "").strip()
    questionnaires = Questionnaire.query
    if q:
        questionnaires = filtre_mots(questionnaires, q, [Questionnaire.nom], max_mots=8)
    questionnaires = questionnaires.order_by(Questionnaire.nom.asc()).all()
    ateliers = AtelierActivite.query.filter_by(is_deleted=False).all()
    if not can("scope:all_secteurs"):
        # Mineur sécurité de l'audit : la liste montrait les titres des
        # questionnaires de tous les secteurs. Restent les questionnaires
        # communs et ceux ouverts à son secteur (même règle que leurs pages).
        secteur = effective_sector()
        questionnaires = [q for q in questionnaires
                          if not q.secteurs or secteur in {s.secteur for s in q.secteurs}]
        ateliers = [a for a in ateliers if a.secteur == secteur]
    ateliers_map = {a.id: f"{a.secteur} — {a.nom}" for a in ateliers}
    return render_template(
        "questionnaires/index.html",
        questionnaires=questionnaires,
        q=q,
        ateliers_map=ateliers_map,
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
@require_perm("questionnaires:edit")
def create():
    from app.nouvelle_interface import apprentissages, questionnaires as nouvelle
    if request.method == "GET" and apprentissages.demandee():
        return nouvelle.repondre_preparer()
    ateliers = AtelierActivite.query.filter_by(is_deleted=False).order_by(AtelierActivite.nom.asc()).all()
    if request.method == "POST":
        nom = (request.form.get("nom") or "").strip()
        if not nom:
            flash("Le nom du questionnaire est obligatoire.", "danger")
            return redirect(url_for("questionnaires.create"))

        questionnaire = Questionnaire(
            nom=nom,
            description=(request.form.get("description") or "").strip() or None,
            is_active=request.form.get("is_active") == "1",
            type_questionnaire=_selected_type(),
            projet_id=_selected_projet_id(),
        )
        db.session.add(questionnaire)
        db.session.flush()

        for secteur in _selected_secteurs():
            db.session.add(QuestionnaireSecteur(questionnaire_id=questionnaire.id, secteur=secteur))
        for atelier_id in _selected_ateliers():
            db.session.add(QuestionnaireAtelier(questionnaire_id=questionnaire.id, atelier_id=atelier_id))

        db.session.commit()
        flash("Questionnaire créé.", "success")
        return redirect(url_for("questionnaires.edit", questionnaire_id=questionnaire.id))

    return render_template(
        "questionnaires/form.html",
        questionnaire=None,
        secteurs=[],
        secteurs_proposes=get_secteur_labels(active_only=True),
        ateliers=ateliers,
        ateliers_selected=[],
        questions=[],
        question_types=QUESTION_TYPES,
        questionnaire_types=QUESTIONNAIRE_TYPES,
        projets=_projets_for_select(),
    )


@bp.route("/<int:questionnaire_id>/edit", methods=["GET", "POST"])
@login_required
@require_perm("questionnaires:edit")
def edit(questionnaire_id: int):
    questionnaire = db.get_or_404(Questionnaire, questionnaire_id)
    from app.nouvelle_interface import apprentissages, questionnaires as nouvelle
    if request.method == "GET" and apprentissages.demandee():
        # Un questionnaire commun se lit, mais ne se change pas, depuis un seul secteur.
        nouvelle.ou_refus(questionnaire_id, modifier=True)
        return nouvelle.repondre_preparer(questionnaire)
    ateliers = AtelierActivite.query.filter_by(is_deleted=False).order_by(AtelierActivite.nom.asc()).all()

    if request.method == "POST":
        nom = (request.form.get("nom") or "").strip()
        if not nom:
            flash("Le nom du questionnaire est obligatoire.", "danger")
            return redirect(url_for("questionnaires.edit", questionnaire_id=questionnaire.id))

        questionnaire.nom = nom
        questionnaire.description = (request.form.get("description") or "").strip() or None
        questionnaire.is_active = request.form.get("is_active") == "1"
        questionnaire.type_questionnaire = _selected_type()
        questionnaire.projet_id = _selected_projet_id()

        QuestionnaireSecteur.query.filter_by(questionnaire_id=questionnaire.id).delete()
        QuestionnaireAtelier.query.filter_by(questionnaire_id=questionnaire.id).delete()

        for secteur in _selected_secteurs():
            db.session.add(QuestionnaireSecteur(questionnaire_id=questionnaire.id, secteur=secteur))
        for atelier_id in _selected_ateliers():
            db.session.add(QuestionnaireAtelier(questionnaire_id=questionnaire.id, atelier_id=atelier_id))

        db.session.commit()
        flash("Questionnaire mis à jour.", "success")
        return redirect(url_for("questionnaires.edit", questionnaire_id=questionnaire.id))

    secteurs = [s.secteur for s in questionnaire.secteurs]
    ateliers_selected = [a.atelier_id for a in questionnaire.ateliers]
    questions = (
        Question.query.filter_by(questionnaire_id=questionnaire.id)
        .order_by(Question.position.asc(), Question.id.asc())
        .all()
    )
    return render_template(
        "questionnaires/form.html",
        questionnaire=questionnaire,
        secteurs=secteurs,
        # Un secteur désactivé reste coché : sans aucun secteur, le
        # questionnaire s'ouvrirait à tout le centre.
        secteurs_proposes=get_secteurs_filtre(presents=secteurs),
        ateliers=ateliers,
        ateliers_selected=ateliers_selected,
        questions=questions,
        options_map={q.id: options_de(q) for q in questions},
        verrouille=est_rempli(questionnaire.id),
        question_types=QUESTION_TYPES,
        questionnaire_types=QUESTIONNAIRE_TYPES,
        projets=_projets_for_select(),
    )


@bp.route("/<int:questionnaire_id>/delete", methods=["POST"])
@login_required
@require_perm("questionnaires:delete")
def delete(questionnaire_id: int):
    questionnaire = db.get_or_404(Questionnaire, questionnaire_id)
    nom = questionnaire.nom
    db.session.delete(questionnaire)
    commit_delete(
        f"le questionnaire « {nom} »",
        "Questionnaire supprimé.",
        blocked_message=f"Impossible de supprimer le questionnaire « {nom} » : il est encore utilisé ailleurs.",
    )
    return redirect(url_for("questionnaires.index"))


@bp.route("/<int:questionnaire_id>/questions/new", methods=["POST"])
@login_required
@require_perm("questionnaires:edit")
def add_question(questionnaire_id: int):
    questionnaire = db.get_or_404(Questionnaire, questionnaire_id)
    if est_rempli(questionnaire.id):
        flash(QUESTIONS_VERROUILLEES, "warning")
        return redirect(url_for("questionnaires.edit", questionnaire_id=questionnaire.id))
    label = (request.form.get("label") or "").strip()
    if not label:
        flash("Le libellé de la question est obligatoire.", "danger")
        return redirect(url_for("questionnaires.edit", questionnaire_id=questionnaire.id))

    kind = (request.form.get("kind") or "text").strip()
    is_required = request.form.get("is_required") == "1"
    position = request.form.get("position")
    try:
        position_value = int(position) if position else 0
    except Exception:
        position_value = 0

    options_raw = (request.form.get("options") or "").strip()
    options_json = None
    if options_raw:
        options = [o.strip() for o in options_raw.split("\n") if o.strip()]
        options_json = json.dumps(options, ensure_ascii=False)

    db.session.add(
        Question(
            questionnaire_id=questionnaire.id,
            label=label,
            kind=kind,
            is_required=is_required,
            position=position_value,
            options_json=options_json,
        )
    )
    db.session.commit()
    flash("Question ajoutée.", "success")
    return redirect(url_for("questionnaires.edit", questionnaire_id=questionnaire.id))


@bp.route("/questions/<int:question_id>/delete", methods=["POST"])
@login_required
@require_perm("questionnaires:edit")
def delete_question(question_id: int):
    question = db.get_or_404(Question, question_id)
    questionnaire_id = question.questionnaire_id
    # Supprimer la question supprimait aussi toutes ses réponses.
    if est_rempli(questionnaire_id):
        flash(QUESTIONS_VERROUILLEES, "warning")
        return redirect(url_for("questionnaires.edit", questionnaire_id=questionnaire_id))
    db.session.delete(question)
    db.session.commit()
    flash("Question supprimée.", "success")
    return redirect(url_for("questionnaires.edit", questionnaire_id=questionnaire_id))


@bp.route("/session/<int:session_id>", methods=["GET", "POST"])
@login_required
@require_perm("questionnaires:respond")
def respond(session_id: int):
    session = db.get_or_404(SessionActivite, session_id)
    atelier = db.session.get(AtelierActivite, session.atelier_id)
    questionnaires = _questionnaires_for_session(session)
    presences = (
        db.session.query(Participant)
        .join(PresenceActivite, PresenceActivite.participant_id == Participant.id)
        .filter(PresenceActivite.session_id == session.id)
        .order_by(Participant.nom.asc(), Participant.prenom.asc())
        .all()
    )

    selected_questionnaire_id = request.args.get("questionnaire_id")
    selected_participant_id = request.args.get("participant_id")
    selected_questionnaire = None
    if selected_questionnaire_id:
        try:
            selected_id = int(selected_questionnaire_id)
        except Exception:
            selected_id = None
        if selected_id:
            selected_questionnaire = next((q for q in questionnaires if q.id == selected_id), None)

    questions = []
    options_map: dict[int, list[str]] = {}

    def _page(participant_id, saisies=None, oubliees=()):
        return render_template(
            "questionnaires/respond.html",
            session=session,
            atelier=atelier,
            questionnaires=questionnaires,
            selected_questionnaire=selected_questionnaire,
            questions=questions,
            presences=presences,
            options_map=options_map,
            selected_participant_id=participant_id,
            saisies=saisies or {},
            oubliees=[q.id for q in oubliees],
            refus=REFUS,
        )

    if selected_questionnaire:
        questions, options_map = questions_et_options(selected_questionnaire)

    if request.method == "POST":
        questionnaire_id_raw = request.form.get("questionnaire_id")
        try:
            questionnaire_id = int(questionnaire_id_raw) if questionnaire_id_raw else None
        except Exception:
            questionnaire_id = None
        selected_questionnaire = next((q for q in questionnaires if q.id == questionnaire_id), None)
        if not selected_questionnaire:
            flash("Questionnaire invalide.", "danger")
            return redirect(url_for("questionnaires.respond", session_id=session.id))

        questions, options_map = questions_et_options(selected_questionnaire)
        participant_id_raw = request.form.get("participant_id")
        try:
            participant_id = int(participant_id_raw) if participant_id_raw else None
        except Exception:
            participant_id = None

        if participant_id is not None and participant_id not in {p.id for p in presences}:
            abort(403)

        saisies, oubliees = lire_reponses(questions, options_map, request.form)
        if oubliees:
            flash(message_oublis(oubliees), "warning")
            return _page(participant_id, saisies, oubliees), 422
        if rien_de_rempli(saisies):
            flash(MESSAGE_VIDE, "warning")
            return _page(participant_id, saisies), 422

        group = QuestionnaireResponseGroup(
            questionnaire_id=selected_questionnaire.id,
            participant_id=participant_id,
            session_id=session.id,
            atelier_id=session.atelier_id,
            secteur=session.secteur,
            created_by_user_id=getattr(current_user, "id", None),
        )
        db.session.add(group)
        db.session.flush()

        enregistrer_reponses(group, questions, saisies)
        db.session.commit()
        flash("Réponses enregistrées.", "success")
        return redirect(
            url_for(
                "questionnaires.respond",
                session_id=session.id,
                questionnaire_id=selected_questionnaire.id,
                participant_id=participant_id or "",
            )
        )

    return _page(selected_participant_id)


@bp.route("/<int:questionnaire_id>/export.csv")
@login_required
@require_perm("questionnaires:export")
def export_csv(questionnaire_id: int):
    questionnaire = db.get_or_404(Questionnaire, questionnaire_id)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["questionnaire", "question", "participant_id", "session_id", "atelier_id", "secteur", "valeur", "date"])

    rows = (
        db.session.query(QuestionResponse, QuestionnaireResponseGroup, Question)
        .join(QuestionnaireResponseGroup, QuestionResponse.response_group_id == QuestionnaireResponseGroup.id)
        .join(Question, QuestionResponse.question_id == Question.id)
        .filter(QuestionnaireResponseGroup.questionnaire_id == questionnaire.id)
        .filter(sector_filter(QuestionnaireResponseGroup.secteur), avis_rempli())
        .order_by(QuestionnaireResponseGroup.created_at.asc())
        .all()
    )

    for response, group, question in rows:
        if response.value_number is not None:
            value = response.value_number
        elif response.value_json:
            value = response.value_json
        else:
            value = response.value_text or ""
        writer.writerow(
            [
                questionnaire.nom,
                question.label,
                group.participant_id or "",
                group.session_id or "",
                group.atelier_id or "",
                group.secteur or "",
                value,
                group.created_at.strftime("%Y-%m-%d %H:%M") if group.created_at else "",
            ]
        )

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=questionnaire_{questionnaire.id}.csv"},
    )


@bp.route("/<int:questionnaire_id>/statistiques")
@login_required
@require_perm("questionnaires:view")
def statistiques(questionnaire_id: int):
    questionnaire = db.get_or_404(Questionnaire, questionnaire_id)
    from app.nouvelle_interface import apprentissages, questionnaires as nouvelle
    if apprentissages.demandee():
        return nouvelle.repondre_liste(questionnaire)
    stats = compute_questionnaire_stats(questionnaire)
    comparaison = compute_projet_comparison(questionnaire.projet) if questionnaire.projet_id else None
    return render_template(
        "questionnaires/stats.html",
        questionnaire=questionnaire,
        stats=stats,
        comparaison=comparaison,
    )


@bp.route("/<int:questionnaire_id>/export.xlsx")
@login_required
@require_perm("questionnaires:export")
def export_xlsx(questionnaire_id: int):
    """Export pivot : une ligne par réponse, une colonne par question."""
    from openpyxl import Workbook

    questionnaire = db.get_or_404(Questionnaire, questionnaire_id)
    questions = (
        Question.query.filter_by(questionnaire_id=questionnaire.id)
        .order_by(Question.position.asc(), Question.id.asc())
        .all()
    )

    groups = (
        QuestionnaireResponseGroup.query
        .filter_by(questionnaire_id=questionnaire.id)
        .filter(sector_filter(QuestionnaireResponseGroup.secteur), avis_rempli())
        .order_by(QuestionnaireResponseGroup.created_at.asc())
        .all()
    )
    group_ids = [g.id for g in groups]
    # Index réponses : (group_id, question_id) -> valeur lisible
    valeurs = {}
    if group_ids:
        for r in (QuestionResponse.query
                  .filter(QuestionResponse.response_group_id.in_(group_ids)).all()):
            if r.value_number is not None:
                v = r.value_number
            elif r.value_json:
                try:
                    v = ", ".join(str(x) for x in json.loads(r.value_json))
                except Exception:
                    v = r.value_json
            else:
                v = r.value_text or ""
            valeurs[(r.response_group_id, r.question_id)] = v

    wb = Workbook()
    ws = wb.active
    ws.title = "Réponses"
    entetes = ["Date", "Participant", "Séance", "Secteur"] + [q.label for q in questions]
    ws.append(entetes)
    for g in groups:
        ligne = [
            g.created_at.strftime("%d/%m/%Y %H:%M") if g.created_at else "",
            g.participant_id or "Anonyme",
            g.session_id or "",
            g.secteur or "",
        ]
        for q in questions:
            ligne.append(valeurs.get((g.id, q.id), ""))
        ws.append(ligne)
    for row in ws:
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"questionnaire_{questionnaire.id}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@bp.route("/<int:questionnaire_id>/dupliquer", methods=["POST"])
@login_required
@require_perm("questionnaires:edit")
def duplicate(questionnaire_id: int):
    """Duplique un questionnaire (structure + questions + ciblage), sans les réponses."""
    src = db.get_or_404(Questionnaire, questionnaire_id)
    copie = Questionnaire(
        nom=f"{src.nom} (copie)",
        description=src.description,
        is_active=False,
        type_questionnaire=src.type_questionnaire,
        projet_id=src.projet_id,
    )
    db.session.add(copie)
    db.session.flush()

    copy_sectors = [s.secteur for s in src.secteurs] if can("scope:all_secteurs") else [effective_sector()]
    for sector in copy_sectors:
        db.session.add(QuestionnaireSecteur(questionnaire_id=copie.id, secteur=sector))
    for a in src.ateliers:
        db.session.add(QuestionnaireAtelier(questionnaire_id=copie.id, atelier_id=a.atelier_id))
    for q in src.questions:
        db.session.add(Question(
            questionnaire_id=copie.id,
            label=q.label,
            kind=q.kind,
            is_required=q.is_required,
            position=q.position,
            options_json=q.options_json,
        ))

    db.session.commit()
    if request.form.get("ecran") == "simple":
        flash("Voici la copie. Changez ce que vous voulez : elle ne sera proposée qu'une fois activée.", "success")
    else:
        flash("Questionnaire dupliqué (désactivé par défaut).", "success")
    return redirect(url_for("questionnaires.edit", questionnaire_id=copie.id))
