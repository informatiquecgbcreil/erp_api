"""Dépouillement et restitution des questionnaires d'impact.

Calcule, pour un questionnaire donné, la synthèse exploitable par un chef de
projet : nombre de réponses, taux de réponse sur les séances enquêtées, et par
question la distribution / moyenne adaptée au type de question.

Aucune écriture en base : ces fonctions sont purement lecture.
"""
from __future__ import annotations

import json
from datetime import date

from flask import has_request_context

from app.extensions import db
from app.models import (
    Question,
    QuestionnaireResponseGroup,
    QuestionResponse,
    PresenceActivite,
)
from app.questionnaires.saisie import avis_rempli, est_refus, est_sans_reponse, options_de
from app.services.presences_comptees import venue_reelle


def compute_questionnaire_stats(questionnaire) -> dict:
    """Synthèse complète d'un questionnaire (KPIs + dépouillement par question)."""
    query = QuestionnaireResponseGroup.query.filter_by(questionnaire_id=questionnaire.id)
    from flask import has_request_context
    if has_request_context():
        from app.services.access_scope import sector_filter
        query = query.filter(sector_filter(QuestionnaireResponseGroup.secteur))
    groups = query.filter(avis_rempli()).all()
    nb_vides = query.filter(~avis_rempli()).count()
    group_ids = [g.id for g in groups]
    nb_reponses = len(groups)
    nb_identifies = sum(1 for g in groups if g.participant_id)
    nb_anonymes = nb_reponses - nb_identifies

    # Taux de réponse sur les séances réellement enquêtées.
    session_ids = {g.session_id for g in groups if g.session_id}
    presences_total = 0
    if session_ids:
        presences_total = (
            PresenceActivite.query
            # Une personne excusée n'était pas là pour répondre.
            .filter(PresenceActivite.session_id.in_(session_ids), venue_reelle())
            .count()
        )
    taux_reponse = round(nb_reponses / presences_total * 100, 1) if presences_total else None

    questions = (
        Question.query.filter_by(questionnaire_id=questionnaire.id)
        .order_by(Question.position.asc(), Question.id.asc())
        .all()
    )

    # Réponses regroupées par question (une seule requête).
    responses_by_q: dict[int, list[QuestionResponse]] = {}
    if group_ids:
        for r in (QuestionResponse.query
                  .filter(QuestionResponse.response_group_id.in_(group_ids))
                  .all()):
            responses_by_q.setdefault(r.question_id, []).append(r)

    q_stats = []
    for q in questions:
        # Une question facultative sautée laisse une ligne vide : ce n'est pas
        # une réponse, et elle tirait vers le bas les pourcentages.
        toutes = [r for r in responses_by_q.get(q.id, []) if not est_sans_reponse(r)]
        # Un refus de répondre se compte à part : mêlé aux réponses, il
        # diluerait les pourcentages.
        rs = [r for r in toutes if not est_refus(r)]
        nb = len(rs)
        item = {"question": q, "kind": q.kind, "nb": nb, "refus": len(toutes) - nb, "distribution": [], "moyenne": None, "textes": []}

        if q.kind == "scale":
            valeurs = [r.value_number for r in rs if r.value_number is not None]
            if valeurs:
                item["moyenne"] = round(sum(valeurs) / len(valeurs), 2)
            buckets: dict[int, int] = {}
            for v in valeurs:
                buckets[int(round(v))] = buckets.get(int(round(v)), 0) + 1
            total = len(valeurs)
            for note in range(1, 6):
                c = buckets.get(note, 0)
                item["distribution"].append({"label": str(note), "count": c,
                                             "pct": round(c / total * 100, 1) if total else 0})
        elif q.kind == "yesno":
            buckets = {}
            for r in rs:
                key = (r.value_text or "").strip() or "—"
                buckets[key] = buckets.get(key, 0) + 1
            total = sum(buckets.values())
            for label, c in sorted(buckets.items(), key=lambda kv: -kv[1]):
                item["distribution"].append({"label": label, "count": c,
                                             "pct": round(c / total * 100, 1) if total else 0})
        elif q.kind == "multi":
            buckets = {opt: 0 for opt in options_de(q)}
            for r in rs:
                vals = []
                if r.value_json:
                    try:
                        vals = json.loads(r.value_json)
                    except Exception:
                        vals = []
                for v in vals:
                    buckets[str(v)] = buckets.get(str(v), 0) + 1
            for label, c in sorted(buckets.items(), key=lambda kv: -kv[1]):
                item["distribution"].append({"label": label, "count": c,
                                             "pct": round(c / nb * 100, 1) if nb else 0})
        else:  # text
            item["textes"] = [(r.value_text or "").strip() for r in rs if (r.value_text or "").strip()]

        q_stats.append(item)

    return {
        "nb_reponses": nb_reponses,
        "nb_vides": nb_vides,
        "nb_identifies": nb_identifies,
        "nb_anonymes": nb_anonymes,
        "taux_reponse": taux_reponse,
        "presences_total": presences_total,
        "questions": q_stats,
    }


def comparer_avant_apres(*filtres) -> list[dict]:
    """La même question, avant puis après, par les mêmes personnes.

    Seules comptent les personnes qui ont répondu les deux fois. Faire la
    moyenne de tout le monde montrait un progrès (ou une chute) quand les
    premiers répondants n'étaient simplement pas les derniers. Un avis sans nom
    ne se rattache à personne : il n'entre pas dans la comparaison.

    « Même question » : même libellé, aux majuscules et aux espaces près. Pour
    un questionnaire rempli deux fois, l'« après » est un autre jour que l'« avant ».
    Le jour est celui de la séance : des feuilles papier du début et de la fin se
    recopient souvent le même après-midi.
    """
    from app.models import Questionnaire, SessionActivite
    from app.services.presences_comptees import date_seance

    q = (db.session.query(QuestionnaireResponseGroup.participant_id, Questionnaire.type_questionnaire, Question.label,
                          QuestionResponse.value_number, QuestionnaireResponseGroup.created_at, date_seance())
         .join(Questionnaire, QuestionnaireResponseGroup.questionnaire_id == Questionnaire.id)
         .outerjoin(SessionActivite, QuestionnaireResponseGroup.session_id == SessionActivite.id)
         .join(QuestionResponse, QuestionResponse.response_group_id == QuestionnaireResponseGroup.id)
         .join(Question, QuestionResponse.question_id == Question.id)
         .filter(QuestionnaireResponseGroup.participant_id.isnot(None),
                 Questionnaire.type_questionnaire.in_(("avant", "apres", "avant_apres")),
                 Question.kind == "scale", QuestionResponse.value_number.isnot(None), *filtres))
    if has_request_context():
        from app.services.access_scope import sector_filter
        q = q.filter(sector_filter(QuestionnaireResponseGroup.secteur))
    avant, apres, libelles = {}, {}, {}
    avis = [(seance or (quand.date() if quand else date.min), pid, genre, libelle, note) for pid, genre, libelle, note, quand, seance
            in q.order_by(QuestionnaireResponseGroup.created_at, QuestionnaireResponseGroup.id)]
    for jour, pid, genre, libelle, note in sorted(avis, key=lambda a: a[0]):
        cle = " ".join((libelle or "").split()).casefold()
        libelles.setdefault(cle, libelle)
        if genre != "apres":
            avant.setdefault((cle, pid), (note, jour))      # la première réponse « avant »
        if genre == "apres" or (genre == "avant_apres" and avant[cle, pid][1] != jour):
            apres[cle, pid] = note                          # la dernière réponse « après »
    resultat = []
    for cle, libelle in libelles.items():
        paires = [(avant[c][0], note, c[1]) for c, note in apres.items() if c[0] == cle and c in avant]
        if paires:
            n = len(paires)
            resultat.append({"label": libelle, "nb": n, "personnes": {p for _a, _b, p in paires},
                             "avant": round(sum(a for a, _b, _p in paires) / n, 1),
                             "apres": round(sum(b for _a, b, _p in paires) / n, 1),
                             "somme_avant": sum(a for a, _b, _p in paires), "somme_apres": sum(b for _a, b, _p in paires)})
    return sorted(resultat, key=lambda r: (-r["nb"], r["label"]))


def bilan_avant_apres(*filtres) -> dict:
    """Les moyennes toutes questions confondues, et combien de personnes elles portent."""
    lignes = comparer_avant_apres(*filtres)
    n = sum(r["nb"] for r in lignes)
    avant, apres = (round(sum(r[c] for r in lignes) / n, 2) if n else None for c in ("somme_avant", "somme_apres"))
    return {"questions": lignes, "nb_personnes": len(set().union(*(r["personnes"] for r in lignes))) if lignes else 0,
            "moy_avant": avant, "moy_apres": apres, "evolution": round(apres - avant, 2) if n else None}


def compute_projet_comparison(projet) -> dict | None:
    """Avant et après pour un projet. ``None`` : le projet n'a pas de quoi comparer.

    Avec les bons questionnaires mais personne qui ait répondu aux deux, les
    moyennes sont vides et ``nb_personnes`` vaut 0 : l'écran l'explique.
    """
    if projet is None:
        return None
    from app.models import Questionnaire

    genres = {g for (g,) in db.session.query(Questionnaire.type_questionnaire).filter_by(projet_id=projet.id)}
    if "avant_apres" not in genres and not {"avant", "apres"} <= genres:
        return None
    return bilan_avant_apres(Questionnaire.projet_id == projet.id)
