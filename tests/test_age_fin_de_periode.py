"""Un bilan passé ne vieillit pas son public.

Le justificatif d'une subvention, le tableau des orientations, la liste des
participants des statistiques et l'export des inscriptions calculaient l'âge au
jour de l'impression : le même dossier, réimprimé deux ans plus tard, changeait
les tranches d'âge, et ne disait pas la même chose que le SENACS.
"""
import html
import re
import uuid
from datetime import date
from io import BytesIO

import pytest

from test_nouvelle_interface import _essayer

# Assez loin pour que chacun ait changé de tranche depuis.
AN = 2004
FIN = date(AN, 12, 31)


def _texte(reponse):
    assert reponse.status_code == 200
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", reponse.get_data(as_text=True))))


@pytest.fixture
def jeu(app):
    """Cinq personnes : 17 ans, 17 ans, 54 ans, 64 ans (année seule connue) et un âge inconnu."""
    from app.extensions import db
    from app.models import (AtelierActivite, OrientationAccesDroit, Participant, PresenceActivite, SessionActivite,
                            Subvention, SubventionAtelier)
    t = uuid.uuid4().hex[:6]
    secteur = "Num-" + t
    with app.app_context():
        a = AtelierActivite(nom="Atelier " + t, secteur=secteur)
        sub = Subvention(nom="Aide " + t, secteur=secteur, annee_exercice=AN, montant_attribue=1000, statut_cycle="accordee")
        naissances = ({"date_naissance": date(AN - 17, 6, 15), "genre": "F"}, {"date_naissance": date(AN - 17, 12, 31), "genre": "H"},
                      {"date_naissance": date(AN - 54, 2, 1), "genre": "F"}, {"annee_naissance": AN - 64, "genre": "F"}, {"genre": "H"})
        gens = [Participant(nom=f"Age{i}{t}", prenom="X", created_secteur=secteur, **n) for i, n in enumerate(naissances)]
        db.session.add_all([a, sub, *gens])
        db.session.flush()
        s = SessionActivite(atelier_id=a.id, secteur=secteur, date_session=date(AN, 3, 3), session_type="COLLECTIF", statut="realisee")
        db.session.add_all([s, SubventionAtelier(subvention_id=sub.id, atelier_id=a.id, poids_pct=100)])
        db.session.flush()
        db.session.add_all(PresenceActivite(session_id=s.id, participant_id=p.id) for p in gens)
        db.session.add_all(OrientationAccesDroit(date_orientation=date(AN, 3, 3), secteur=secteur, domaine="logement",
                                                 demande="Loyer", participant_id=p.id) for p in gens)
        db.session.commit()
        return {"tag": t, "secteur": secteur, "atelier": a.id, "sub": sub.id, "gens": [p.id for p in gens]}


def test_le_justificatif_prend_l_age_au_31_decembre_de_l_exercice(app, jeu):
    from app.services.publics_ateliers import demographie
    with app.app_context():
        d = demographie([jeu["atelier"]], date(AN, 1, 1), FIN)
    assert d["tranches"] == [("12-17 ans", 2), ("26-59 ans", 1), ("60 ans et +", 1), ("Âge inconnu", 1)]
    client, _ = _essayer(app, "direction")
    page = _texte(client.get(f"/subvention/{jeu['sub']}/justificatif"))
    assert f"Âges au 31 décembre {AN}." in page
    assert "60 ans et plus 1" in page and "De 26 à 59 ans 1" in page and "25 ans et moins 2" in page
    assert f"Âges au 31/12/{AN}" in _texte(client.get(f"/subvention/{jeu['sub']}/justificatif?vue=complete"))


def test_les_orientations_d_une_annee_passee_ne_vieillissent_pas(app, jeu):
    from openpyxl import load_workbook
    client, _ = _essayer(app, "direction")
    adresse = f"year={AN}&secteur_filter={jeu['secteur']}"
    page = _texte(client.get(f"/partenaires/orientations?{adresse}&vue=complete"))
    assert f"Âge au 31 décembre {AN}" in page
    assert re.search(r"Moins de 18 ans 2\b", page) and re.search(r"26-59 ans 1\b", page) and re.search(r"60 ans et plus 1\b", page)
    assert re.search(r"Filles 1\b", page) and re.search(r"Garçons 1\b", page) and re.search(r"Femmes 2\b", page)
    assert "Fille · 17 ans" in page and "Femme · 64 ans" in page and "Homme · Âge ?" in page
    classeur = load_workbook(BytesIO(client.get(f"/partenaires/orientations/export.xlsx?{adresse}").data))
    lignes = list(classeur["Détail orientations"].iter_rows(values_only=True))
    ages = {r[4].split()[0]: r[7] for r in lignes[1:]}
    assert [ages[f"Age{i}{jeu['tag']}"] for i in range(5)] == [17, 17, 54, 64, None]


def test_la_liste_des_participants_dit_l_age_de_la_periode(app, jeu):
    from flask_login import login_user
    from app.models import User
    from app.statsimpact.engine import StatsFilters, compute_participants_stats
    _, email = _essayer(app, "direction")
    with app.test_request_context():
        login_user(User.query.filter_by(email=email).one())
        flt = StatsFilters(secteur=jeu["secteur"])
        flt.date_from, flt.date_to = date(AN, 1, 1), FIN
        ages = {p["id"]: p["age"] for p in compute_participants_stats(flt)["participants"]}
    assert [ages[i] for i in jeu["gens"]] == [17, 17, 54, 64, None]


def test_les_foyers_d_une_campagne_finie_gardent_leur_age(app):
    from openpyxl import load_workbook
    from app.extensions import db
    from app.models import InscriptionAnnuelle, InscriptionAnnuelleMembre
    from app.services.inscriptions_annuelles import _date_des_ages, export_xlsx
    t = uuid.uuid4().hex[:6]
    with app.app_context():
        i = InscriptionAnnuelle(annee_scolaire=AN, nom="Foyer" + t, prenom="X", genre="F", date_naissance=date(AN - 10, 1, 1),
                                type_inscription="familiale")
        i.membres.append(InscriptionAnnuelleMembre(nom="Foyer" + t, prenom="Petit", date_naissance=date(AN - 4, 9, 1)))
        db.session.add(i)
        db.session.commit()
        classeur = load_workbook(export_xlsx(AN, [i]))
        lignes = list(classeur["Foyers"].iter_rows(values_only=True))
        assert lignes[2][7] == f"Âge au 31/08/{AN + 1}"
        assert lignes[4][7] == 4, "cinq ans le 1er septembre : encore quatre le 31 août"
        detail = list(classeur.worksheets[0].iter_rows(values_only=True))
        assert "Fille" in detail[4], "onze ans à la fin de la campagne"
        # Une campagne en cours se lit au jour même.
        assert _date_des_ages(date.today().year + 1) == date.today()


def test_un_29_fevrier_et_une_naissance_absente(app):
    from app.services.genre import age_au
    assert age_au(None) is None
    assert age_au(date(2004, 2, 29), date(2005, 2, 28)) == 0
    assert age_au(date(2004, 2, 29), date(2005, 3, 1)) == 1
