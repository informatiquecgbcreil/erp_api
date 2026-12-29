"""Vacances scolaires saisies par le centre, et séances en série qui les sautent."""
import re
import uuid
from datetime import date, timedelta

import pytest

from app.extensions import db
from app.models import AtelierActivite, InstanceSettings, Secteur, SessionActivite
from app.services import vacances

LUNDI = date(2027, 2, 1)


def regler(app, *periodes):
    with app.app_context():
        reglages = InstanceSettings.query.first() or InstanceSettings()
        reglages.vacances_scolaires_json = vacances.ecrire([vacances.Periode(*p) for p in periodes])
        db.session.add(reglages)
        db.session.commit()


@pytest.fixture
def conges(app):
    regler(app, ("Hiver", date(2027, 2, 13), date(2027, 2, 28)))
    yield
    regler(app)


@pytest.fixture
def atelier(app):
    with app.app_context():
        secteur = (Secteur.query.first() or Secteur(code="numerique", label="Numérique"))
        db.session.add(secteur)
        a = AtelierActivite(nom=f"Couture {uuid.uuid4().hex[:6]}", secteur=secteur.label, type_atelier="COLLECTIF")
        db.session.add(a)
        db.session.commit()
        return a.id


def test_lire_supporte_l_abime_et_range(app):
    assert vacances.lire(None) == vacances.lire("pas du json") == vacances.lire('{"a":1}') == vacances.lire('[{"du":"x"},3]') == []
    texte = vacances.ecrire([vacances.Periode("B", date(2027, 4, 1), date(2027, 4, 5)),
                             vacances.Periode("A", date(2027, 1, 1), date(2027, 1, 2))])
    assert [p.nom for p in vacances.lire(texte)] == ["A", "B"]


def test_sans_date_saisie_rien_n_est_saute(app):
    with app.app_context():
        assert vacances.vacances_du(date(2027, 2, 15)) is None
        assert vacances.dates_connues_jusqu_au() is None
        assert vacances.jours_a_sauter(LUNDI, LUNDI + timedelta(days=30), feries=True, vacances=True) == {}


def test_les_bornes_sont_comprises(app, conges):
    with app.app_context():
        assert [vacances.vacances_du(date(2027, 2, j)) for j in (12, 13, 28)] == [None, "Hiver", "Hiver"]
        assert vacances.vacances_du(date(2027, 3, 1)) is None


def _envoyer(client, *lignes, **autres):
    noms, dus, aus = zip(*lignes) if lignes else ((), (), ())
    return client.post("/admin/instance", data={"app_name": "", "organization_name": "", "vacances_nom": list(noms), "vacances_du": list(dus),
                                                "vacances_au": list(aus), **autres}, follow_redirects=True).get_data(as_text=True)


def test_le_reglage_se_saisit_se_relit_et_refuse_les_dates_fausses(app, admin_client):
    an = date.today().year + 1
    page = _envoyer(admin_client, ("Noël", f"{an}-12-18", f"{an + 1}-01-02"), ("", "", ""))
    assert "enregistrés" in page and re.search(rf'name="vacances_du" value="{an}-12-18"', page)
    for ligne, mot in ((("Hiver", f"{an}-02-20", ""), "deux dates"), (("Hiver", f"{an}-02-20", f"{an}-02-10"), "avant de commencer"),
                       (("Été", f"{an}-07-01", f"{an + 1}-08-31"), "plus de trois mois")):
        assert mot in _envoyer(admin_client, ligne)
    with app.app_context():
        assert [p.nom for p in vacances.lire(InstanceSettings.query.first().vacances_scolaires_json)] == ["Noël"]
    # Une page restée ouverte depuis l'ancienne version n'efface pas les dates.
    admin_client.post("/admin/instance", data={"app_name": ""})
    with app.app_context():
        assert InstanceSettings.query.first().vacances_scolaires_json
    assert 'name="vacances_du" value="20' not in _envoyer(admin_client, ("Noël", "", ""))


def test_l_exigence_d_assurance_se_regle(app, admin_client):
    for coche in (True, False):
        _envoyer(admin_client, ("", "", ""), **({"location_assurance_exigee": "1"} if coche else {}))
        with app.app_context():
            assert vacances.assurance_exigee() is coche


def test_la_serie_saute_vacances_et_feries(app, admin_client, atelier, conges):
    donnees = {"date_debut": "2027-02-01", "date_fin": "2027-05-31", "weekday": "0", "heure_debut": "10:00", "heure_fin": "12:00"}
    url = f"/activite/atelier/{atelier}/sessions/bulk"
    page = admin_client.get(url).get_data(as_text=True)
    assert "dates connues jusqu" in page and "28/02/2027" in page
    page = admin_client.post(url, data={**donnees, "sauter_feries": "1", "sauter_vacances": "1"}, follow_redirects=True).get_data(as_text=True)
    assert "4 date(s) sautée(s)" in page
    with app.app_context():
        jours = {s.date_session for s in SessionActivite.query.filter_by(atelier_id=atelier)}
        assert len(jours) == 14
        # 15 et 22 février : vacances. 29 mars et 17 mai 2027 : lundis de Pâques et de Pentecôte.
        assert not jours & {date(2027, 2, 15), date(2027, 2, 22), date(2027, 3, 29), date(2027, 5, 17)}
    # Un envoi sans les cases (ancien onglet) garde l'ancien comportement.
    admin_client.post(url, data={**donnees, "skip_existing": "1"})
    with app.app_context():
        assert SessionActivite.query.filter_by(atelier_id=atelier).count() == 18
