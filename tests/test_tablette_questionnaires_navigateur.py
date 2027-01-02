"""Sur la tablette, choisir un autre questionnaire ne doit RIEN envoyer.

Le menu déroulant envoyait le formulaire : un avis vide partait dans les
statistiques, et la personne s'entendait répondre qu'elle avait déjà donné son
avis. Seul un vrai navigateur le voit. Se saute sans Playwright ni Chromium.
"""
from uuid import uuid4

import pytest
from test_depense_navigateur import navigateur, page  # noqa: F401
from test_recherche_doublons import seance  # noqa: F401

from app.extensions import db
from app.models import Question, Questionnaire, QuestionnaireResponseGroup


def test_changer_de_questionnaire_n_envoie_rien(app, page, seance):  # noqa: F811
    jeton = uuid4().hex[:8]
    with app.app_context():
        ids = []
        for nom in ("Premier", "Second"):
            q = Questionnaire(nom=f"{nom} {jeton}", type_questionnaire="satisfaction", is_active=True)
            db.session.add(q)
            db.session.flush()
            db.session.add(Question(questionnaire_id=q.id, label=f"Avis {nom}", kind="scale", is_required=False))
            ids.append(q.id)
        db.session.commit()
    try:
        page.goto(f"http://erp.test/kiosk/session/{seance['token']}/feedback?questionnaire_id={ids[0]}")
        page.locator("text=Avis Premier").wait_for()
        page.select_option("#fb_questionnaire", str(ids[1]))
        page.locator("text=Avis Second").wait_for()
        assert page.envois == []
        with app.app_context():
            assert QuestionnaireResponseGroup.query.filter(
                QuestionnaireResponseGroup.questionnaire_id.in_(ids)).count() == 0

        # L'avis part bien dans le questionnaire affiché.
        page.locator(".k-choice", has_text="4").click()
        page.locator("text=Envoyer mon avis").click()
        page.locator("text=Merci pour votre avis").wait_for()
        with app.app_context():
            assert [g.questionnaire_id for g in QuestionnaireResponseGroup.query.filter(
                QuestionnaireResponseGroup.questionnaire_id.in_(ids))] == [ids[1]]
    finally:
        with app.app_context():
            for qid in ids:
                db.session.get(Questionnaire, qid).is_active = False
            db.session.commit()
