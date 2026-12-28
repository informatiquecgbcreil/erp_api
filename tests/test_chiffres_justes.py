"""Quatre chiffres qui racontaient des histoires : les avis vides de la
tablette comptés comme des réponses, un même compte éparpillé sur plusieurs
lignes, un taux de remplissage calculé sur 12 places que personne n'avait
indiquées, et des absences excusées comptées comme des venues dans la fiche
complète d'une personne."""
import datetime as dt
import io
import re
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_questions_obligatoires import _envoyer, enquete  # noqa: F401
from test_recherche_doublons import _fiche, seance  # noqa: F401

from app.extensions import db
from app.models import (
    AtelierActivite,
    LigneBudget,
    Participant,
    PresenceActivite,
    Questionnaire,
    QuestionnaireResponseGroup,
    QuestionResponse,
    SessionActivite,
    Subvention,
)


# --------------------------------------------------------------- avis vides

@pytest.fixture()
def avis_vide(app, enquete, seance):  # noqa: F811
    """L'avis vide tel que l'ancienne tablette l'enregistrait, au nom de la personne."""
    with app.app_context():
        g = QuestionnaireResponseGroup(questionnaire_id=enquete["qid"], participant_id=enquete["pid"],
                                       session_id=seance["sid"], secteur="Numérique")
        db.session.add(g)
        db.session.flush()
        for kind, question in enquete["ids"].items():
            db.session.add(QuestionResponse(response_group_id=g.id, question_id=question,
                                            value_json="[]" if kind == "multi" else None))
        db.session.commit()
    return enquete


COMPLET = {"scale": "4", "yesno": "oui", "multi": ["Le café"], "text": "Bien"}


def _resultats(client, qid):
    return client.get(f"/questionnaires/{qid}/statistiques").get_data(as_text=True)


def _reponses_affichees(page):
    return int(re.search(r"Réponses</div><strong>(\d+)<", page).group(1))


def test_un_avis_vide_ne_compte_plus_mais_se_voit(admin_client, avis_vide):
    page = _resultats(admin_client, avis_vide["qid"])
    assert _reponses_affichees(page) == 0
    assert "1 envoi ne contient aucune réponse" in page


def test_l_avis_vide_ne_bloque_plus_le_vrai_avis(app, admin_client, avis_vide):
    r = _envoyer(app.test_client(), avis_vide, "tablette", **COMPLET)
    assert r.status_code == 302
    page = _resultats(admin_client, avis_vide["qid"])
    assert _reponses_affichees(page) == 1 and "Bien" in page
    # Un vrai avis, lui, bloque toujours le deuxième.
    _envoyer(app.test_client(), avis_vide, "tablette", **COMPLET)
    assert _reponses_affichees(_resultats(admin_client, avis_vide["qid"])) == 1


def test_les_exports_laissent_aussi_l_avis_vide_de_cote(app, admin_client, avis_vide):
    from openpyxl import load_workbook
    _envoyer(app.test_client(), avis_vide, "tablette", **COMPLET)
    brut = admin_client.get(f"/questionnaires/{avis_vide['qid']}/export.xlsx").data
    lignes = list(load_workbook(io.BytesIO(brut)).active.iter_rows(values_only=True))
    assert len(lignes) == 2 and "Bien" in lignes[1]                 # l'en-tête et le vrai avis
    texte = admin_client.get(f"/questionnaires/{avis_vide['qid']}/export.csv").get_data(as_text=True)
    assert len(texte.strip().splitlines()) == 1 + 5 and "Bien" in texte     # une ligne par question


def test_un_refus_partout_reste_un_avis(app, admin_client, enquete):  # noqa: F811
    r = _envoyer(app.test_client(), enquete, "tablette", scale="refus", yesno="refus",
                 refus_multi="1", refus_text="1")
    assert r.status_code == 302
    assert _reponses_affichees(_resultats(admin_client, enquete["qid"])) == 1


@pytest.mark.parametrize("ecran", ["equipe", "tablette"])
def test_envoyer_sans_rien_repondre_n_enregistre_rien(app, admin_client, enquete, ecran):  # noqa: F811
    from app.models import Question
    with app.app_context():
        Question.query.filter_by(questionnaire_id=enquete["qid"]).update({"is_required": False})
        db.session.commit()
    client = admin_client if ecran == "equipe" else app.test_client()
    r = _envoyer(client, enquete, ecran)
    assert r.status_code == 422 and "à au moins une question" in r.get_data(as_text=True)
    with app.app_context():
        assert QuestionnaireResponseGroup.query.filter_by(questionnaire_id=enquete["qid"]).count() == 0


def test_la_page_documents_compte_les_vrais_avis(app, admin_client, avis_vide):
    nom = f"!! {uuid4().hex[:6]}"        # en tête : la liste s'arrête à huit questionnaires
    with app.app_context():
        db.session.get(Questionnaire, avis_vide["qid"]).nom = nom
        db.session.commit()
    page = admin_client.get("/documents").get_data(as_text=True)
    assert re.search(r"(\d+) réponse\(s\)", page[page.index(nom):]).group(1) == "0"


# --------------------------------------------------------------- par compte

def _ligne(compte, reel):
    return SimpleNamespace(compte=compte, montant_reel=reel, engage=10, reste=reel - 10)


def test_un_meme_numero_fait_une_seule_ligne():
    from app.main.stats import regrouper_par_compte
    r = regrouper_par_compte([
        _ligne("62", 100), _ligne("62 - Autres services extérieurs", 200),
        _ligne("62 autres  services extérieurs", 5.5), _ligne("6251 - Déplacements", 50), _ligne("Divers", 20)])
    assert list(r) == ["62 - Autres services extérieurs", "6251 - Déplacements", "Divers"]
    assert r["62 - Autres services extérieurs"] == {"reel": 305.5, "engage": 30, "reste": 275.5, "autres_noms": []}


def test_un_nom_different_sous_le_meme_numero_se_voit():
    from app.main.stats import regrouper_par_compte
    r = regrouper_par_compte([_ligne("60 - Achats", 1), _ligne("60 - Achats", 1), _ligne("60 - Salaires", 1)])
    assert r["60 - Achats"]["autres_noms"] == ["60 - Salaires"]
    assert list(regrouper_par_compte([_ligne("", 1), _ligne(None, 1)])) == ["Compte non indiqué"]


def test_le_tableau_par_compte_a_l_ecran(app, admin_client):
    secteur = f"Compte{uuid4().hex[:6]}"
    with app.app_context():
        sub = Subvention(nom=f"Sub {secteur}", secteur=secteur, annee_exercice=2026)
        db.session.add(sub)
        db.session.flush()
        for compte, reel in (("62", 100), ("62 - Autres services", 250)):
            db.session.add(LigneBudget(subvention_id=sub.id, nature="charge", compte=compte, libelle="x",
                                       montant_base=reel, montant_reel=reel))
        db.session.commit()
    page = admin_client.get("/stats", query_string={"secteur": secteur}).get_data(as_text=True)
    tableau = page[page.index("Par compte"):]
    assert "350.00€" in tableau and "<strong>62</strong>" not in tableau


# --------------------------------------------------------------- remplissage

def _remplissage(app, secteur):
    from conftest import ADMIN_EMAIL
    from flask_login import login_user

    from app.models import User
    from app.statsimpact.engine import normalize_filters
    from app.statsimpact.occupancy import compute_occupancy_stats
    with app.test_request_context():
        admin = User.query.filter_by(email=ADMIN_EMAIL).one()
        login_user(admin)
        return compute_occupancy_stats(normalize_filters(
            {"secteur": secteur, "date_from": "2021-01-01", "date_to": "2021-12-31"}, user=admin))


@pytest.fixture()
def ateliers(app):
    """Un atelier de 4 places (2 venues), un autre sans nombre de places (1 venue)."""
    secteur = f"Rempl{uuid4().hex[:6]}"
    with app.app_context():
        for nom, places, venues in (("Connu", 4, 2), ("Inconnu", None, 1)):
            a = AtelierActivite(nom=f"{nom} {secteur}", secteur=secteur, type_atelier="COLLECTIF",
                                is_active=True, capacite_defaut=places)
            db.session.add(a)
            db.session.flush()
            s = SessionActivite(atelier_id=a.id, secteur=secteur, session_type="COLLECTIF",
                                date_session=dt.date(2021, 3, 3), statut="realisee")
            db.session.add(s)
            db.session.flush()
            for i in range(venues):
                p = Participant(nom=f"R{i}{uuid4().hex[:5]}", prenom="T", created_secteur=secteur)
                db.session.add(p)
                db.session.flush()
                db.session.add(PresenceActivite(session_id=s.id, participant_id=p.id))
        db.session.commit()
    return secteur


def test_sans_nombre_de_places_pas_de_taux_invente(app, ateliers):
    r = _remplissage(app, ateliers)
    assert r["avg_fill_rate_pct"] == 50.0            # l'ancien calcul mêlait 1 personne sur 12
    assert (r["collective_sessions"], r["collective_presences"], r["sessions_sans_places"]) == (2, 3, 1)
    assert sum(r["buckets"].values()) == 1
    assert [a["avg_fill_rate_pct"] for a in r["per_atelier"]] == [50.0, None]


def test_indiquer_les_places_de_l_atelier_suffit(app, ateliers):
    with app.app_context():
        AtelierActivite.query.filter_by(nom=f"Inconnu {ateliers}").one().capacite_defaut = 2
        db.session.commit()
    r = _remplissage(app, ateliers)
    assert r["sessions_sans_places"] == 0 and [a["avg_fill_rate_pct"] for a in r["per_atelier"]] == [50.0, 50.0]


def test_aucune_place_connue_aucun_taux(app, ateliers):
    with app.app_context():
        AtelierActivite.query.filter_by(nom=f"Connu {ateliers}").one().capacite_defaut = 0
        db.session.commit()
    r = _remplissage(app, ateliers)
    assert r["avg_fill_rate_pct"] is None and r["sessions_sans_places"] == 2


def test_l_ecran_et_l_excel_le_disent(admin_client, ateliers):
    from openpyxl import load_workbook
    filtres = {"secteur": ateliers, "date_from": "2021-01-01", "date_to": "2021-12-31"}
    page = admin_client.get("/stats-impact/dashboard", query_string={**filtres, "vue": "complete"}).get_data(as_text=True)
    assert "1 séance(s) sans nombre de places" in page and "places non indiquées" in page
    assert "Bucket" not in page
    r = admin_client.get("/stats-impact/export-fidele.xlsx", query_string=filtres)
    assert r.status_code == 200
    lignes = [tuple(l) for l in load_workbook(io.BytesIO(r.data))["Remplissage"].iter_rows(values_only=True)]
    assert any(l[:2] == ("Séances sans nombre de places (hors calcul)", 1) for l in lignes)
    inconnu = next(l for l in lignes if l[1] == f"Inconnu {ateliers}")
    assert inconnu[4:] == (None, None, 1)


# --------------------------------------------------------------- fiche complète

def test_la_fiche_complete_ne_compte_que_les_venues(app, admin_client):
    secteur = f"Fiche{uuid4().hex[:6]}"
    aujourd_hui = dt.date.today()
    with app.app_context():
        a = AtelierActivite(nom=f"Atelier {secteur}", secteur=secteur, type_atelier="COLLECTIF", is_active=True)
        p = Participant(nom=secteur, prenom="Ana", created_secteur=secteur)
        db.session.add_all([a, p])
        db.session.flush()
        for jours, statut, presence in ((-40, "realisee", "present"), (-30, "realisee", "retard"),
                                        (-20, "realisee", "absent_excuse"), (-10, "annulee", "present"),
                                        (15, "planifiee", "present")):
            s = SessionActivite(atelier_id=a.id, secteur=secteur, session_type="COLLECTIF", statut=statut,
                                date_session=aujourd_hui + dt.timedelta(days=jours))
            db.session.add(s)
            db.session.flush()
            db.session.add(PresenceActivite(session_id=s.id, participant_id=p.id, presence_type=presence))
        db.session.commit()
        pid = p.id
    page = admin_client.get(f"/participants/{pid}/synthese", query_string={"vue": "complete"}).get_data(as_text=True)
    assert re.search(r'Présences</div><div class="value">(\d+)<', page).group(1) == "2"
    assert "2 présence(s) · dernière" in page
    assert f"{secteur} · 2</span>" in page
    derniere = (aujourd_hui - dt.timedelta(days=30)).strftime("%d/%m/%Y")
    assert f"Dernière présence : {derniere}" in page
    # Rien ne disparaît : la liste nomme ce qui ne compte pas.
    for motif in ("Absence excusée", "Séance annulée", "Séance à venir"):
        assert f"<strong>{motif}</strong>, non comptée" in page
