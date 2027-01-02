"""Sélecteur d'ateliers des statistiques (tableau de bord et page Exports).

Recette de décembre 2026 : le total d'un secteur comptait les séances
qu'un atelier d'un autre secteur lui impute (« Café familles »), mais cet
atelier n'apparaissait pas dans la liste, et un atelier inactif ne pouvait
pas être choisi. Ce qui est compté doit pouvoir être coché, et rien de plus.
"""
from __future__ import annotations

import re
import uuid
from datetime import date

import pytest

ANNEE = 2003  # année qu'aucune autre suite n'agrège


@pytest.fixture
def jeu(app, admin_client):
    from app.extensions import db
    from app.models import AtelierActivite, Participant, PresenceActivite, SessionActivite

    tag = uuid.uuid4().hex[:6]
    secteur, autre = "Selecteur-" + tag, "Voisin-" + tag
    with app.app_context():
        actif = AtelierActivite(nom="Actif " + tag, secteur=secteur)
        dormant = AtelierActivite(nom="Dormant " + tag, secteur=secteur, is_active=False)
        supprime = AtelierActivite(nom="Supprime " + tag, secteur=secteur, is_deleted=True)
        cafe = AtelierActivite(nom="Cafe " + tag, secteur=autre)
        lointain = AtelierActivite(nom="Lointain " + tag, secteur=autre)
        ancien = AtelierActivite(nom="Ancien " + tag, secteur=autre)
        p = Participant(nom="Selecteur", prenom="Personne " + tag)
        db.session.add_all([actif, dormant, supprime, cafe, lointain, ancien, p])
        db.session.flush()
        seances = [
            (actif, secteur, date(ANNEE, 3, 1)),
            (dormant, secteur, date(ANNEE, 3, 2)),
            (cafe, secteur, date(ANNEE, 3, 3)),          # imputée au secteur : comptée
            (lointain, autre, date(ANNEE, 3, 4)),        # reste chez le voisin
            (ancien, secteur, date(ANNEE - 1, 3, 4)),    # imputée, mais hors période
        ]
        for atelier, imputation, jour in seances:
            s = SessionActivite(atelier_id=atelier.id, secteur=imputation, date_session=jour,
                                statut="realisee", session_type="COLLECTIF")
            db.session.add(s)
            db.session.flush()
            db.session.add(PresenceActivite(participant_id=p.id, session_id=s.id, presence_type="present"))
        db.session.commit()
        ids = {"actif": actif.id, "dormant": dormant.id, "cafe": cafe.id, "lointain": lointain.id}
    args = {"secteur": secteur, "date_from": f"{ANNEE}-01-01", "date_to": f"{ANNEE}-12-31"}
    return {"client": admin_client, "tag": tag, "secteur": secteur, "args": args, "ids": ids}


def _noms(app, args, inclure_inactifs=False, email=None):
    from flask_login import login_user
    from werkzeug.datastructures import MultiDict
    from app.models import User
    from app.statsimpact.common import ateliers_selectionnables
    from app.statsimpact.engine import normalize_filters
    from tests.conftest import ADMIN_EMAIL

    with app.test_request_context():
        utilisateur = User.query.filter_by(email=email or ADMIN_EMAIL).one()
        login_user(utilisateur)
        flt = normalize_filters(MultiDict(args), user=utilisateur)
        return {a.nom.split(" ")[0] for a in ateliers_selectionnables(flt, inclure_inactifs)}


def _client_role(app, role, secteur):
    from app.extensions import db
    from app.models import Role, User
    # Des centaines de comptes par suite : six caractères ont fini par tomber deux fois sur le même.
    email = f"{role}-selecteur-{uuid.uuid4().hex}@example.invalid"
    with app.app_context():
        u = User(email=email, nom="Rôle test", secteur_assigne=secteur)
        u.set_password("test-selecteur-ateliers")
        u.roles.append(Role.query.filter_by(code=role).one())
        db.session.add(u)
        db.session.commit()
    c = app.test_client()
    assert c.post("/", data={"email": email, "password": "test-selecteur-ateliers"}).status_code == 302
    return c, email


def _label(html, nom):
    """Le <label> de la case d'un atelier, pour lire ses marqueurs."""
    m = re.search(r'<label class="atelier-check"[^>]*>(?:(?!</label>).)*?' + re.escape(nom) + r'.*?</label>',
                  html, re.S)
    assert m, f"atelier {nom} absent de la liste"
    return m.group(0)


def test_ce_qui_est_compte_peut_etre_coche(app, jeu):
    assert _noms(app, jeu["args"]) == {"Actif", "Cafe"}
    assert _noms(app, jeu["args"], inclure_inactifs=True) == {"Actif", "Cafe", "Dormant"}
    # Un atelier inactif déjà choisi reste dans la liste, sinon il disparaîtrait de la sélection.
    assert "Dormant" in _noms(app, {**jeu["args"], "atelier_ids": [jeu["ids"]["dormant"]]})


def test_les_seances_imputees_de_l_atelier_coche_sont_comptees(app, jeu):
    """Cocher « Café » donne exactement sa séance imputée au secteur."""
    from tests.test_dossier_bilan import _calculer
    d = _calculer(app, {**jeu["args"], "atelier_ids": [jeu["ids"]["cafe"]]}, aujourd_hui=date(ANNEE + 1, 1, 1))
    assert d["synthese"]["seances_tenues"] == 1
    d = _calculer(app, {**jeu["args"], "atelier_ids": [jeu["ids"]["dormant"]]}, aujourd_hui=date(ANNEE + 1, 1, 1))
    assert d["synthese"]["seances_tenues"] == 1


@pytest.mark.parametrize("page", ["/stats-impact", "/stats-impact/dashboard"])
def test_liste_et_marqueurs_a_l_ecran(jeu, page):
    tag, c = jeu["tag"], jeu["client"]
    html = c.get(page, query_string=jeu["args"]).get_data(as_text=True)
    assert "autre secteur, séances imputées ici" in _label(html, "Cafe " + tag)
    assert "autre secteur" not in _label(html, "Actif " + tag)
    dormant = _label(html, "Dormant " + tag)
    assert "arrêté" in dormant and " hidden" in dormant
    assert "Lointain " + tag not in html and "Supprime " + tag not in html and "Ancien " + tag not in html
    assert 'name="inclure_inactifs"' in html and "Montrer aussi les ateliers arrêtés (1)" in html
    assert "Aucun atelier coché" in html and "data-atelier-compteur" in html
    assert "js/selecteur-ateliers.js" in html
    # L'ancien gestionnaire en ligne doublait le nouveau script.
    assert "document.querySelectorAll('[name=\"atelier_ids\"]')" not in html

    html = c.get(page, query_string={**jeu["args"], "inclure_inactifs": "1"}).get_data(as_text=True)
    assert " hidden" not in _label(html, "Dormant " + tag)

    html = c.get(page, query_string={**jeu["args"], "atelier_ids": [jeu["ids"]["dormant"]]}).get_data(as_text=True)
    dormant = _label(html, "Dormant " + tag)
    assert " hidden" not in dormant and "checked" in dormant
    assert "1 atelier coché." in html


def test_cloisonnement_par_secteur(app, jeu):
    tag = jeu["tag"]
    # Animateur du secteur : il voit l'atelier voisin qui impute chez lui, pas les autres.
    c, email = _client_role(app, "animateur", jeu["secteur"])
    assert _noms(app, jeu["args"], email=email) == {"Actif", "Cafe"}
    html = c.get("/stats-impact", query_string=jeu["args"]).get_data(as_text=True)
    assert "Cafe " + tag in html and "Lointain " + tag not in html
    # Compte des statistiques sans secteur : aucun atelier, pas même leurs noms.
    c, email = _client_role(app, "animateur", None)
    assert _noms(app, jeu["args"], inclure_inactifs=True, email=email) == set()
    for page in ("/stats-impact", "/stats-impact/dashboard"):
        r = c.get(page, query_string=jeu["args"])
        html = r.get_data(as_text=True)
        for nom in ("Actif", "Cafe", "Lointain", "Dormant"):
            assert f"{nom} {tag}" not in html, (page, r.status_code)


def test_script_du_compteur_livre_sans_cdn():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "app/static/js/selecteur-ateliers.js").read_text(encoding="utf-8")
    assert "data-atelier-compteur" in js and "data-atelier-inactifs" in js
    assert "http" not in js
