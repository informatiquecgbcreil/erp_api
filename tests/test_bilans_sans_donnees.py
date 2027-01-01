"""« Préparer un bilan » ne rassure plus à tort.

Sur une année sans personne, l'écran cochait « Tous les âges sont connus » et
« Toutes les heures sont comptées ». Et le 1er janvier, il s'ouvrait sur
l'année qui commence alors que c'est celle d'avant qu'on prépare.
"""
import re
import uuid
from datetime import date, timedelta

import pytest

from tests.test_nouvelle_interface import _essayer

#: Aucune venue ne peut être notée dans le futur : cette année reste vide
#: quel que soit l'ordre des tests, qui partagent la même base.
VIDE = 2071
PLEINE = 2013


@pytest.fixture(autouse=True)
def annees_pour_ce_fichier(app):
    """Met de côté les séances que d'autres tests ont datées de ces années-là."""
    from app.extensions import db
    from app.models import SessionActivite

    def des_annees():
        return SessionActivite.query.filter(SessionActivite.date_session >= date(PLEINE, 1, 1),
                                            SessionActivite.date_session <= date(PLEINE + 1, 12, 31),
                                            SessionActivite.is_deleted.is_(False))

    with app.app_context():
        ailleurs = [s.id for s in des_annees()]
        for s in des_annees():
            s.is_deleted = True
        db.session.commit()
    yield
    with app.app_context():
        for s in des_annees():          # celles de ce fichier partent à leur tour
            s.is_deleted = True
        for s in SessionActivite.query.filter(SessionActivite.id.in_(ailleurs)):
            s.is_deleted = False
        db.session.commit()


def _page(client, adresse):
    r = client.get(adresse)
    assert r.status_code == 200, adresse
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.get_data(as_text=True).replace("&#39;", "'")))


def _venue(app, jour):
    from app.extensions import db
    from app.models import AtelierActivite, Participant, PresenceActivite, SessionActivite

    s = uuid.uuid4().hex[:6]
    with app.app_context():
        atelier = AtelierActivite(nom=f"Bilan {s}", secteur="Numérique", type_atelier="COLLECTIF")
        personne = Participant(nom=f"Bilan{s}", prenom="Ada", created_secteur="Numérique", date_naissance=date(1980, 1, 1))
        db.session.add_all([atelier, personne])
        db.session.flush()
        seance = SessionActivite(atelier_id=atelier.id, secteur="Numérique", session_type="COLLECTIF",
                                 date_session=jour, heure_debut="10:00", heure_fin="12:00")
        db.session.add(seance)
        db.session.flush()
        db.session.add(PresenceActivite(session_id=seance.id, participant_id=personne.id))
        db.session.commit()
        return atelier.id


@pytest.fixture()
def direction(app):
    return _essayer(app, "direction", None)[0]


@pytest.mark.parametrize("pour", ["caf", "ca", "equipe"])
def test_une_annee_vide_ne_dit_jamais_que_tout_va_bien(direction, pour):
    page = _page(direction, f"/bilans-hub?pour={pour}&year={VIDE}")
    assert f"Aucune présence notée en {VIDE}" in page
    for faux in ("Tous les âges sont connus", "Toutes les heures sont comptées", "Chaque atelier a la sienne",
                 "Toutes les séances sont remplies", "Toutes les dépenses sont rattachées", "Tout est prêt"):
        assert faux not in page, faux


def test_une_annee_remplie_garde_ses_coches(app, direction):
    _venue(app, date(PLEINE, 3, 4))
    page = _page(direction, f"/bilans-hub?pour=caf&year={PLEINE}")
    assert "Tous les âges sont connus" in page and "Toutes les heures sont comptées" in page
    assert "Aucune présence notée" not in page
    # L'année d'après, vide, propose de revenir à celle-ci.
    assert f"Préparer {PLEINE}" in _page(direction, f"/bilans-hub?pour=caf&year={PLEINE + 1}")


def test_un_appel_oublie_il_y_a_plus_d_un_an_reste_signale(app, direction):
    from app.extensions import db
    from app.models import SessionActivite

    jour = date(PLEINE, 1, 9)
    atelier = _venue(app, jour)
    with app.app_context():
        db.session.add(SessionActivite(atelier_id=atelier, secteur="Numérique", session_type="COLLECTIF",
                                       date_session=jour + timedelta(days=7), heure_debut="10:00", heure_fin="12:00"))
        db.session.commit()
    page = _page(direction, f"/bilans-hub?pour=equipe&year={PLEINE}")
    assert re.search(r"[1-9]\d* séances? sans appel", page)


def test_l_annee_proposee(app, monkeypatch):
    from app.services import senacs
    from app.services.contexte import annee_du_bilan

    with app.app_context():
        monkeypatch.setattr(senacs, "annee_avec_presences", lambda annee: True)
        assert annee_du_bilan(date(2027, 1, 1)) == 2026
        assert annee_du_bilan(date(2027, 6, 30)) == 2026
        assert annee_du_bilan(date(2027, 7, 1)) == 2027
        # Un centre qui démarre n'a rien à raconter de l'an dernier.
        monkeypatch.setattr(senacs, "annee_avec_presences", lambda annee: False)
        assert annee_du_bilan(date(2027, 1, 1)) == 2027


def test_les_deux_ecrans_ouvrent_sur_cette_annee(app, direction, monkeypatch):
    from app.main import hubs
    from app.services import contexte

    _venue(app, date(PLEINE, 3, 4))
    monkeypatch.setattr(contexte, "annee_du_bilan", lambda: PLEINE)
    monkeypatch.setattr(hubs, "annee_du_bilan", lambda: PLEINE)
    with direction.session_transaction() as s:
        s.pop("annee_travail", None)
    assert re.search(rf'aria-current="true">{PLEINE}<', direction.get("/bilans-hub").get_data(as_text=True))
    assert f"données {PLEINE}" in _page(direction, "/bilans/senacs")
    # Une année choisie, ici ou ailleurs, gagne toujours.
    assert f"Aucune présence notée en {VIDE}" in _page(direction, f"/bilans-hub?pour=caf&year={VIDE}")
    assert f"Aucune présence notée en {VIDE}" in _page(direction, "/bilans-hub?pour=caf")
