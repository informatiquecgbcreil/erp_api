"""Un émargement qui échoue dit que rien n'est enregistré, sans page d'erreur.

Le message existait, mais le nom de l'erreur à attraper n'était pas importé :
au premier conflit en base, la personne voyait « Erreur interne » et ne savait
pas si la présence était notée.
"""
import datetime as dt
import html
import uuid

from sqlalchemy.exc import IntegrityError
from test_secteurs_partout import _creer


def test_un_emargement_qui_echoue_le_dit(app, admin_client, monkeypatch):
    from app.models import PresenceActivite
    from app.services import pointage

    tag = uuid.uuid4().hex[:6]
    atelier = _creer(app, "AtelierActivite", nom=f"Atelier {tag}", secteur="Numérique")
    seance = _creer(app, "SessionActivite", atelier_id=atelier, secteur="Numérique", date_session=dt.date.today())
    personne = _creer(app, "Participant", nom=f"Durand{tag}", prenom="Jeanne", created_secteur="Numérique")

    def noter():
        r = admin_client.post(f"/activite/session/{seance}/emargement", follow_redirects=True,
                              data={"action": "emarger", "participant_id": personne})
        with app.app_context():
            return r.status_code, html.unescape(r.get_data(as_text=True)), PresenceActivite.query.filter_by(session_id=seance).count()

    def conflit(*args, **kwargs):
        raise IntegrityError("INSERT INTO presence_activite", {}, Exception("conflit"))

    with monkeypatch.context() as m:
        m.setattr(pointage, "enregistrer_presence", conflit)
        code, page, presences = noter()
    assert code == 200 and "Impossible d'enregistrer l'émargement" in page and "Émargement enregistré." not in page
    assert presences == 0

    # Le conflit passé, on recommence et c'est noté.
    code, page, presences = noter()
    assert code == 200 and "Émargement enregistré." in page and presences == 1
