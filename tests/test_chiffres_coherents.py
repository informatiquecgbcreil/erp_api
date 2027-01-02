"""Une même question, une même réponse sur tous les écrans.

Contrôle extérieur de janvier 2027 : arrêter un atelier retirait ses venues
passées des statistiques et de l'accueil mais pas du SENACS ni des projets, et
le taux QPV valait 50 % d'un côté, 67 % de l'autre, pour les mêmes personnes.
"""
import html
import re
import uuid
from datetime import date, timedelta
from io import BytesIO

import pytest

from test_nouvelle_interface import _essayer

# Année à part : les bases de test sont partagées entre les fichiers.
AN = 1987


@pytest.fixture
def jeu(app):
    """Un secteur, un atelier qui vit et un autre qu'on vient d'arrêter."""
    from app.extensions import db
    from app.models import (AtelierActivite, Participant, PresenceActivite, Projet, ProjetAtelier, ProjetIndicateur,
                            Quartier, SessionActivite)
    import json
    t = uuid.uuid4().hex[:6]
    secteur, voisin, ville = "Num-" + t, "Fam-" + t, "Ville" + t
    with app.app_context():
        cite, centre = Quartier(nom="Cite " + t, ville=ville, is_qpv=True, qpv="QPV " + t), Quartier(nom="Centre " + t, ville=ville)
        vivant, arrete = AtelierActivite(nom="Vivant " + t, secteur=secteur), AtelierActivite(nom="Arrete " + t, secteur=secteur, is_active=False)
        dormant = AtelierActivite(nom="Dormant " + t, secteur=secteur, is_active=False)
        famille = AtelierActivite(nom="Famille " + t, secteur=voisin)
        db.session.add_all([cite, centre, vivant, arrete, dormant, famille])
        db.session.flush()
        gens = [Participant(nom=f"P{i}{t}", prenom="X", ville=ville, quartier_id=q and q.id, created_secteur=secteur)
                for i, q in enumerate((cite, cite, centre, None))]
        db.session.add_all(gens)
        db.session.flush()

        def seance(atelier, jour, *presents, statut="realisee"):
            s = SessionActivite(atelier_id=atelier.id, secteur=atelier.secteur, date_session=jour,
                                session_type="COLLECTIF", statut=statut)
            db.session.add(s)
            db.session.flush()
            db.session.add_all(PresenceActivite(session_id=s.id, participant_id=p.id) for p in presents)

        seance(famille, date(AN - 1, 3, 3), gens[0])  # connue du centre, pas de ce secteur
        seance(vivant, date(AN, 3, 3), *gens)
        seance(arrete, date(AN, 3, 10), *gens[:3])
        seance(arrete, date.today() + timedelta(days=30), statut="planifiee")
        projet = Projet(nom="Projet " + t, secteur=secteur)
        db.session.add(projet)
        db.session.flush()
        db.session.add_all([ProjetAtelier(projet_id=projet.id, atelier_id=a.id) for a in (vivant, arrete)])
        db.session.add(ProjetIndicateur(projet_id=projet.id, code="qpv-" + t, label="Part QPV", is_active=True, params_json=json.dumps(
            {"source": "stats", "metric_code": "taux_qpv", "period": "custom", "start": f"{AN}-01-01", "end": f"{AN}-12-31"})))
        db.session.commit()
        return {"tag": t, "secteur": secteur, "ville": ville, "projet": projet.id,
                "ateliers": [vivant.id, arrete.id], "gens": [p.id for p in gens]}


def _texte(reponse):
    assert reponse.status_code == 200
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", reponse.get_data(as_text=True))))


PERIODE = f"date_from={AN}-01-01&date_to={AN}-12-31"


def test_l_atelier_arrete_compte_partout(app, jeu):
    from app.services.indicators import _participants_metrics
    from app.services.senacs import publics_annee
    client, _ = _essayer(app, "responsable_secteur", secteur=jeu["secteur"])
    page = _texte(client.get(f"/stats-impact/dashboard?{PERIODE}"))
    assert "Présences 7" in page and "pas compté ici" not in page
    assert re.search(f"Arrete {jeu['tag']} Arrêté 3 présences", page)
    detail = _texte(client.get(f"/stats-impact/dashboard?{PERIODE}&vue=complete"))
    assert "Montrer aussi les ateliers arrêtés (2)" in detail
    with app.app_context():
        projet = _participants_metrics(jeu["ateliers"], date(AN, 1, 1), date(AN, 12, 31))
        assert projet["presences_totales"] == 7
        # Le SENACS compte tout le centre : ici, ce secteur seul cette année-là.
        assert publics_annee(AN)["participations"] >= 7


def test_un_atelier_arrete_n_annonce_plus_de_seance(app, jeu):
    """Son passé reste ; ses séances encore prévues, elles, sortent du décompte."""
    from flask_login import login_user
    from app.models import User
    from app.statsimpact.engine import _query_sessions_for_period, normalize_filters
    _, email = _essayer(app, "responsable_secteur", secteur=jeu["secteur"])
    with app.test_request_context():
        login_user(User.query.filter_by(email=email).one())
        flt = normalize_filters()
        jours = {s.date_session for s, _a in _query_sessions_for_period(flt, None, None)}
    assert jours == {date(AN, 3, 3), date(AN, 3, 10)}


def test_l_export_garde_l_arrete_venu_et_ecarte_le_dormant(app, jeu):
    from openpyxl import load_workbook
    client, _ = _essayer(app, "responsable_secteur", secteur=jeu["secteur"])
    r = client.get(f"/stats-impact/magatomatique.xlsx?{PERIODE}")
    assert r.status_code == 200
    textes = {str(c) for f in load_workbook(BytesIO(r.data)) for ligne in f.iter_rows(values_only=True) for c in ligne if c}
    assert any("Arrete " + jeu["tag"] in x for x in textes)
    assert not any("Dormant " + jeu["tag"] in x for x in textes)


def test_le_meme_taux_qpv_partout(app, jeu):
    """4 personnes, 2 en QPV, 1 dont on ignore le quartier : 2 sur 3, jamais 2 sur 4."""
    from app.services.publics_ateliers import demographie
    client, _ = _essayer(app, "responsable_secteur", secteur=jeu["secteur"])
    page = _texte(client.get(f"/stats-impact/dashboard?{PERIODE}"))
    assert "67 % 2 personnes sur 3 Sans compter 1 personne dont la situation est inconnue" in page
    assert "2 QPV — 1 hors — 1 inc." in _texte(client.get(f"/stats-impact/dashboard?{PERIODE}&vue=complete"))
    dit = "2 personnes sur 3, situation inconnue pour 1 autre"
    with app.app_context():
        d = demographie(jeu["ateliers"], date(AN, 1, 1), date(AN, 12, 31))
        assert (d["total"], d["qpv"], d["qpv_pct"], d["qpv_dit"]) == (4, 2, 67, dit)
    projet = _texte(client.get(f"/projets/{jeu['projet']}?annee={AN}"))
    synthese = _texte(client.get(f"/projets/{jeu['projet']}/synthese?year={AN}"))
    assert dit in projet and "66,7" in projet
    assert dit in synthese and "66.7%" in synthese
    from openpyxl import load_workbook
    r = client.get(f"/projets/{jeu['projet']}/indicateurs.xlsx?year={AN}")
    assert r.status_code == 200
    lignes = list(load_workbook(BytesIO(r.data)).active.iter_rows(values_only=True))
    assert (lignes[1][2], lignes[1][-1]) == (66.7, dit)


def test_l_habitant_d_une_ville_sans_qpv_est_hors_qpv(app, jeu):
    """Même règle que SENACS : sans quartier, mais sa ville n'a aucun QPV."""
    from app.extensions import db
    from app.models import Participant
    from app.services.qpv import compter_qpv, taux_qpv
    with app.app_context():
        gens = [db.session.get(Participant, i) for i in jeu["gens"]]
        gens.append(Participant(nom="Loin", prenom="X", ville="Sansqpv" + jeu["tag"]))
        gens.append(Participant(nom="Nulle part", prenom="X"))
        compte = compter_qpv(gens)
        db.session.rollback()
    assert compte == {"qpv": 2, "hors_qpv": 2, "inconnu": 2} and taux_qpv(compte) == 50


def test_dire_les_effectifs():
    from app.services.qpv import compter_qpv, dire_effectifs, taux_qpv
    vide = compter_qpv([])
    assert taux_qpv(vide) is None and dire_effectifs(vide) == ""
    inconnus = {"qpv": 0, "hors_qpv": 0, "inconnu": 3}
    assert taux_qpv(inconnus) is None and dire_effectifs(inconnus) == "Situation inconnue pour 3 personnes"
    assert dire_effectifs({"qpv": 1, "hors_qpv": 4, "inconnu": 0}) == "1 personne sur 5"


def test_nouvelles_au_centre_et_dans_le_secteur(app, jeu):
    """La première personne venait déjà aux Familles : nouvelle ici, pas au centre."""
    client, _ = _essayer(app, "responsable_secteur", secteur=jeu["secteur"])
    page = _texte(client.get(f"/stats-impact/dashboard?{PERIODE}"))
    assert re.search(rf"Nouvelles au centre 3 .{{0,60}}4 dans le secteur {jeu['secteur']}, dont 1 déjà venue ailleurs au centre", page)
    page = _texte(client.get(f"/stats-impact/dashboard?{PERIODE}&atelier_ids={jeu['ateliers'][0]}"))
    assert "dont 1 déjà venue ailleurs" in page
    client, _ = _essayer(app, "responsable_secteur", secteur=jeu["secteur"].replace("Num", "Fam"))
    page = _texte(client.get(f"/stats-impact/dashboard?date_from={AN - 1}-01-01&date_to={AN - 1}-12-31"))
    assert f"Et autant dans le secteur {jeu['secteur'].replace('Num', 'Fam')}" in page
    client, _ = _essayer(app, "direction", secteur=None)
    page = _texte(client.get(f"/stats-impact/dashboard?{PERIODE}"))
    assert "Leur toute première venue" in page and "dans le secteur" not in page
