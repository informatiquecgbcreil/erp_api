"""L'analyse détaillée des statistiques reste légère quand le centre grossit.

Sur 3 000 personnes, elle envoyait 17 Mo et posait plus de 8 000 questions à
la base à chaque affichage : la liste des personnes, avec un formulaire
complet chacune, partait même quand on venait lire un seul chiffre.
"""
from __future__ import annotations

import re
import uuid
from datetime import date

import pytest

from test_depense_navigateur import navigateur, page  # noqa: F401

ANNEE = 2004  # année qu'aucune autre suite n'agrège
ADRESSE = "/stats-impact/dashboard"


def _centre(app, personnes, seances):
    """Un secteur neuf : tout le monde vient à chaque séance, avec du matériel."""
    from app.extensions import db
    from app.models import (AtelierActivite, MaterielType, Participant, PresenceActivite,
                            SessionActivite, SessionMateriel)

    tag = uuid.uuid4().hex[:6]
    secteur = "Leger-" + tag
    with app.app_context():
        materiel = MaterielType(nom="Poste " + tag)
        atelier = AtelierActivite(nom="Atelier " + tag, secteur=secteur)
        ps = [Participant(nom=nom + tag, prenom=prenom) for nom, prenom in personnes]
        db.session.add_all([materiel, atelier, *ps])
        db.session.flush()
        for i in range(seances):
            s = SessionActivite(atelier_id=atelier.id, secteur=secteur, session_type="COLLECTIF", statut="realisee",
                                date_session=date(ANNEE, 1 + i % 12, 1 + i % 28), heure_debut="14:00", heure_fin="16:00")
            db.session.add(s)
            db.session.flush()
            db.session.add(SessionMateriel(session_id=s.id, materiel_id=materiel.id, quantite=2))
            db.session.add_all(PresenceActivite(session_id=s.id, participant_id=p.id) for p in ps)
        db.session.commit()
        ids = [p.id for p in ps]
    return {"tag": tag, "ids": ids,
            "args": {"vue": "complete", "secteur": secteur, "date_from": f"{ANNEE}-01-01", "date_to": f"{ANNEE}-12-31"}}


@pytest.fixture
def foule(app):
    """120 personnes, dont Éloi, qu'un tri ordinaire rejetait après Z."""
    noms = [(f"Nom{i:03d}-", "Prénom") for i in range(119)]
    return _centre(app, [*noms, ("Éloi-", "Zoé")], 1)


def _html(client, args, **plus):
    r = client.get(ADRESSE, query_string={**args, **plus})
    assert r.status_code == 200
    return r.get_data(as_text=True)


def _fiches(html):
    return [int(i) for i in re.findall(r'data-toggle-detail="(\d+)"', html)]


def test_la_vue_d_ensemble_n_envoie_pas_la_liste_des_personnes(admin_client, foule):
    html = _html(admin_client, foule["args"])
    assert _fiches(html) == [] and "Nom000-" + foule["tag"] not in html
    # Sans JavaScript, un lien y mène, filtres conservés.
    lien = re.search(r'href="([^"]+)">Afficher la liste des participants', html).group(1)
    assert "tab=participants" in lien and foule["args"]["secteur"] in lien and str(ANNEE) in lien


def test_les_pages_montrent_tout_le_monde_une_seule_fois(admin_client, foule):
    vus = []
    for n in (1, 2, 3):
        html = _html(admin_client, foule["args"], tab="participants", page_personnes=n)
        assert f"Page {n} sur 3" in html and "Total : 120" in html
        assert html.count('id="villes-saisies"') == 1
        vus += _fiches(html)
    assert len(vus) == 120 and set(vus) == set(foule["ids"])
    # Rangé par nom, sans tenir compte des accents : Éloi avant Nom000.
    assert vus[0] == foule["ids"][-1]
    # Une page qui n'existe pas (ou plus) ramène à la dernière.
    assert "Page 3 sur 3" in _html(admin_client, foule["args"], tab="participants", page_personnes=99)


def test_chercher_une_personne_sans_accent(admin_client, foule):
    html = _html(admin_client, foule["args"], tab="participants", personne="zoe ELOI")
    assert _fiches(html) == [foule["ids"][-1]]
    assert "1 personne trouvée" in html and "Total : 120" in html
    vide = _html(admin_client, foule["args"], tab="participants", personne="introuvable")
    assert _fiches(vide) == [] and "Personne ne porte ce nom" in vide


def test_enregistrer_une_fiche_ramene_a_la_meme_recherche(app, admin_client, foule):
    from app.extensions import db
    from app.models import Participant
    pid = foule["ids"][-1]
    r = admin_client.post(ADRESSE, query_string={**foule["args"], "tab": "participants", "personne": "eloi"},
                          data={"action": "update_participant", "participant_id": pid, "nom": "Éloi", "prenom": "Zélie"})
    assert r.status_code == 302 and "personne=eloi" in r.headers["Location"]
    with app.app_context():
        assert db.session.get(Participant, pid).prenom == "Zélie"


def test_le_nombre_de_requetes_ne_suit_pas_le_nombre_de_seances(app, admin_client):
    """Il en fallait plusieurs par séance : 8 000 pour une année chargée."""
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    def compter(args):
        requetes = []

        def noter(conn, cursor, statement, *reste):
            requetes.append(statement)
        event.listen(Engine, "before_cursor_execute", noter)
        try:
            _html(admin_client, args)
        finally:
            event.remove(Engine, "before_cursor_execute", noter)
        return len(requetes)

    petit = _centre(app, [("Un-", "A"), ("Deux-", "B")], 3)
    grand = _centre(app, [(f"P{i}-", "A") for i in range(20)], 40)
    compter(petit["args"])  # premier affichage : réglages lus une fois pour toutes
    assert compter(grand["args"]) <= compter(petit["args"]) + 2


def test_lecture_partagee_ou_non_les_chiffres_sont_les_memes(app, foule):
    from flask_login import login_user
    from werkzeug.datastructures import MultiDict
    from app.models import User
    from app.statsimpact import common, engine
    from tests.conftest import ADMIN_EMAIL

    with app.test_request_context():
        u = User.query.filter_by(email=ADMIN_EMAIL).one()
        login_user(u)
        flt = engine.normalize_filters(MultiDict(foule["args"]), user=u)
        donnees, calculs = engine.seances_et_venues(flt), common.consommations_par_seance(flt)
        for calcul in (engine.compute_participation_frequency_stats, engine.compute_transversalite_stats,
                       engine.compute_demography_stats, engine.compute_participants_stats):
            assert calcul(flt, donnees) == calcul(flt)
        assert common._consumption_stats_for_filter(flt, calculs) == common._consumption_stats_for_filter(flt)
        assert engine.compute_demography_stats(flt, donnees)["genre"] == {"Inconnu": 120}


def test_la_consommation_groupee_vaut_celle_de_chaque_seance(app, foule):
    """Le barème est désormais cherché dans une liste lue une fois : il doit
    rester celui de la date de la séance, le plus récent en cas de doublon."""
    from datetime import timedelta
    from app.extensions import db
    from app.models import MaterielConsommationConfig
    from app.services.consumption import _config_en_vigueur, active_config_for_date, configs_actives

    with app.app_context():
        debut = date(1903, 1, 1)
        db.session.add_all([
            MaterielConsommationConfig(label="ancien", date_debut=debut, date_fin=date(1903, 6, 30)),
            MaterielConsommationConfig(label="doublon", date_debut=debut, date_fin=date(1903, 3, 31)),
            MaterielConsommationConfig(label="récent", date_debut=date(1903, 6, 1), date_fin=date(1903, 9, 30)),
            MaterielConsommationConfig(label="éteint", date_debut=date(1903, 6, 2), date_fin=date(1903, 12, 31), actif=False),
        ])
        db.session.flush()
        configs = configs_actives()
        for semaine in range(-2, 60):
            jour = debut + timedelta(days=7 * semaine)
            assert _config_en_vigueur(jour, configs) is active_config_for_date(jour), jour
        assert _config_en_vigueur(None, configs) is None
        db.session.rollback()


def test_un_clic_sur_l_onglet_ouvre_la_liste(page, foule):  # noqa: F811
    from urllib.parse import urlencode
    page.goto("http://erp.test" + ADRESSE + "?" + urlencode(foule["args"]))
    page.click('[data-tab-btn="participants"]')
    page.wait_for_selector("text=Page 1 sur 3")
    page.click(f'[data-toggle-detail="{foule["ids"][-1]}"]')
    assert page.locator(f'#si-p{foule["ids"][-1]}-prenom').input_value() == "Zoé"
    page.click("text=Page suivante")
    page.wait_for_selector("text=Page 2 sur 3")
    page.fill("#si-personne", "eloi")
    page.press("#si-personne", "Enter")
    page.wait_for_selector("text=1 personne trouvée")
    assert foule["args"]["secteur"] in page.url  # les filtres ont suivi
