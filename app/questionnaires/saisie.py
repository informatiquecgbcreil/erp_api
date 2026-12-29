"""Lecture des réponses à un questionnaire, commune aux deux écrans de saisie.

L'équipe saisit avec la personne (``questionnaires.respond``) ou la personne
répond seule sur la tablette (``kiosk.kiosk_feedback``). Les deux écrans
doivent appliquer la même règle sur les questions obligatoires.

La règle : une question obligatoire attend une réponse OU un refus assumé.
Obliger quelqu'un à répondre, surtout sur un sujet sensible, donne des
réponses au hasard, qui faussent le bilan. Le refus, lui, se compte.
"""
from __future__ import annotations

import json

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import aliased

from app.extensions import db
from app.models import Question, QuestionnaireResponseGroup, QuestionResponse
from app.utils.montants import nombre_fini

#: Valeur envoyée par le formulaire quand la personne refuse de répondre.
REFUS = "refus"
#: Ce qu'on enregistre et ce qui se lit dans les exports (CSV, Excel, RGPD).
TEXTE_REFUS = "Ne souhaite pas répondre"
MESSAGE_VIDE = ("Aucune question n'a reçu de réponse : rien n'est enregistré. "
                "Répondez à au moins une question, puis enregistrez.")


def questions_et_options(questionnaire) -> tuple[list[Question], dict[int, list[str]]]:
    questions = (
        Question.query.filter_by(questionnaire_id=questionnaire.id)
        .order_by(Question.position.asc(), Question.id.asc())
        .all()
    )
    return questions, {q.id: options_de(q) for q in questions}


def options_de(question: Question) -> list[str]:
    try:
        options = json.loads(question.options_json or "[]")
    except ValueError:
        return []
    return [str(o) for o in options] if isinstance(options, list) else []


def est_refus(reponse: QuestionResponse) -> bool:
    return reponse.value_text == TEXTE_REFUS


def avis_rempli():
    """Clause SQL : l'avis contient au moins une réponse (un refus en est une).

    La tablette a longtemps enregistré un avis vide quand on changeait de
    questionnaire dans le menu. Ces avis restent en base, mais ils gonflaient
    le nombre de réponses et empêchaient la personne nommée de donner son vrai
    avis (« déjà enregistré »).
    """
    # Un alias : l'export CSV interroge déjà les réponses de son côté.
    r = aliased(QuestionResponse)
    return (
        db.session.query(r.id)
        .filter(
            r.response_group_id == QuestionnaireResponseGroup.id,
            or_(
                r.value_number.isnot(None),
                func.trim(func.coalesce(r.value_text, "")) != "",
                # « multi » sans case cochée s'enregistre comme une liste vide.
                and_(r.value_json.isnot(None), r.value_json.notin_(("", "[]", "null"))),
            ),
        )
        .exists()
    )


def est_rempli(questionnaire_id) -> bool:
    """Quelqu'un a-t-il déjà répondu ? Tous secteurs confondus.

    Dès la première réponse, les questions ne bougent plus : en retirer une
    effaçait toutes ses réponses, en changer le texte fait dire aux gens autre
    chose que ce qu'on leur a demandé. Pour les changer, on repart d'une copie.
    """
    return bool(db.session.query(QuestionnaireResponseGroup.id)
                .filter(QuestionnaireResponseGroup.questionnaire_id == questionnaire_id, avis_rempli()).first())


def rien_de_rempli(saisies) -> bool:
    return not any(s["valeur"] or s["refus"] for s in saisies.values())


def est_sans_reponse(reponse: QuestionResponse) -> bool:
    """La question a été sautée : une ligne existe quand même (voir ``enregistrer_reponses``)."""
    return (reponse.value_number is None and not (reponse.value_text or "").strip()
            and (reponse.value_json or "") in ("", "[]", "null"))


def lire_reponses(questions, options_map, form) -> tuple[dict[int, dict], list[Question]]:
    """Lit le formulaire. Renvoie les saisies et les questions oubliées.

    Chaque saisie garde de quoi réafficher le formulaire tel que rempli : on
    ne fait pas tout recommencer à quelqu'un pour une question oubliée.
    """
    saisies, oubliees = {}, []
    for q in questions:
        cle = f"question_{q.id}"
        if q.kind == "multi":
            valeur = [v for v in form.getlist(cle) if v in options_map.get(q.id, [])]
        else:
            valeur = (form.get(cle) or "").strip()
        # Le refus l'emporte sur une réponse commencée : la personne a changé d'avis.
        refus = form.get(f"refus_{q.id}") == "1" or (q.kind in ("scale", "yesno") and valeur == REFUS)
        if refus:
            valeur = [] if q.kind == "multi" else ""
        elif q.kind == "scale":
            note = nombre_fini(valeur)
            valeur = str(int(note)) if note is not None and note in (1, 2, 3, 4, 5) else ""
        elif q.kind == "yesno" and valeur not in ("oui", "non"):
            valeur = ""
        saisies[q.id] = {"valeur": valeur, "refus": refus}
        if q.is_required and not valeur and not refus:
            oubliees.append(q)
    return saisies, oubliees


def enregistrer_reponses(groupe, questions, saisies) -> None:
    """Une ligne par question, même sans réponse (comme avant)."""
    for q in questions:
        saisie = saisies[q.id]
        reponse = QuestionResponse(response_group_id=groupe.id, question_id=q.id)
        if saisie["refus"]:
            reponse.value_text = TEXTE_REFUS
        elif q.kind == "scale":
            reponse.value_number = float(saisie["valeur"]) if saisie["valeur"] else None
        elif q.kind == "multi":
            reponse.value_json = json.dumps(saisie["valeur"], ensure_ascii=False)
        else:
            reponse.value_text = saisie["valeur"] or None
        db.session.add(reponse)


def message_oublis(oubliees) -> str:
    if len(oubliees) == 1:
        debut = "Il reste une question à compléter"
    else:
        debut = f"Il reste {len(oubliees)} questions à compléter"
    return (f"{debut}. Rien n'est encore enregistré, mais les réponses déjà données "
            "sont conservées ci-dessous.")
