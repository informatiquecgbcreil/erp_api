"""Le kiosque refait (janvier 2027) : un écran à la fois, et les règles validées.

Ce fichier vérifie ce que le serveur répond. Les gestes (chercher, signer,
réseau coupé, retour automatique) sont dans ``test_kiosque_ecrans_navigateur``.
"""
import re
import uuid
from datetime import date, timedelta

import pytest

from conftest import kiosque_emarger


@pytest.fixture()
def borne(app):
    """Un atelier ouvert au pointage, avec des motifs, et une personne connue."""
    from app.extensions import db
    from app.models import AtelierActivite, Participant, SessionActivite
    from app.utils.dates import utcnow
    suf = uuid.uuid4().hex[:8]
    with app.app_context():
        atelier = AtelierActivite(nom=f"Borne {suf}", secteur="Numérique")
        atelier.motifs_json = '["Un papier à remplir", "Autre"]'
        db.session.add(atelier)
        db.session.flush()
        s = SessionActivite(atelier_id=atelier.id, secteur="Numérique", session_type="COLLECTIF", date_session=date.today(),
                            heure_debut="09:30", heure_fin="12:00", kiosk_open=True, kiosk_opened_at=utcnow(),
                            kiosk_pin=f"{uuid.uuid4().int % 1000000:06d}", kiosk_token=f"borne{suf}")
        p = Participant(nom=f"Borne{suf}", prenom="Nadia", created_secteur="Numérique")
        db.session.add_all([s, p])
        db.session.commit()
        return {"sid": s.id, "token": s.kiosk_token, "pin": s.kiosk_pin, "atelier": atelier.nom, "aid": atelier.id,
                "pid": p.id, "nom": p.nom, "url": f"/kiosk/session/{s.kiosk_token}"}


def _fiches(app, nom):
    from app.models import Participant
    with app.app_context():
        return [(p.prenom, p.ville, p.telephone, p.email, p.genre, p.type_public, p.date_naissance)
                for p in Participant.query.filter_by(nom=nom).all()]


def _ecran(page):
    """L'écran montré à l'ouverture : il doit y en avoir exactement un."""
    montres = [nom for nom, reste in re.findall(r'data-k-ecran="(\w+)"([^>]*)>', page) if "hidden" not in reste]
    assert len(montres) == 1, montres
    return montres[0]


def test_heures_et_dates_comme_on_les_dit(app, client, borne):
    from app.kiosk.routes import _heure
    assert [_heure(h) for h in ("09:30", "14:00", "9:05", "", None, "midi")] == ["9\u00a0h\u00a030", "14\u00a0h", "9\u00a0h\u00a005", "", "", "midi"]
    page = client.get(borne["url"]).get_data(as_text=True).replace("\u00a0", " ")
    assert "Aujourd&#39;hui, de 9 h 30 à 12 h" in page
    assert "De 9 h 30 à 12 h, secteur Numérique" in client.get("/kiosk/").get_data(as_text=True).replace("\u00a0", " ")


def test_une_seance_de_la_veille_le_dit(app, client, borne):
    """Encore ouverte, elle se confondait avec celle du jour dans la liste."""
    from app.extensions import db
    from app.models import SessionActivite
    from app.services.programme_public import label_date_fr
    hier = date.today() - timedelta(days=1)
    with app.app_context():
        db.session.get(SessionActivite, borne["sid"]).date_session = hier
        db.session.commit()
    for adresse in ("/kiosk/", "/kiosk/programme", borne["url"]):
        assert label_date_fr(hier) in client.get(adresse).get_data(as_text=True), adresse


def test_le_code_a_son_ecran_et_l_erreur_y_ramene(client, borne):
    assert 'id="pin"' not in client.get("/kiosk/").get_data(as_text=True)
    assert 'id="pin"' in client.get("/kiosk/?code=1").get_data(as_text=True)
    r = client.post("/kiosk/", data={"pin": "000000"}, follow_redirects=True)
    page = r.get_data(as_text=True)
    assert "Code invalide" in page and 'id="pin"' in page


def test_le_premier_ecran_de_creation_ne_cree_rien(app, client, borne):
    nom = f"Nouveau{uuid.uuid4().hex[:6]}"
    page = client.post(borne["url"], data={"action": "add_participant", "etape": "nom", "nom": nom, "prenom": "Lea"}).get_data(as_text=True)
    assert _ecran(page) == "plus" and f'value="{nom}"' in page
    assert _fiches(app, nom) == []
    # Nom proche d'une fiche existante : on la propose d'abord.
    page = client.post(borne["url"], data={"action": "add_participant", "etape": "nom", "nom": borne["nom"], "prenom": "Nadya"}).get_data(as_text=True)
    assert _ecran(page) == "doublon" and f"Nadia {borne['nom']}" in page and 'name="force_creation"' in page
    assert len(_fiches(app, borne["nom"])) == 1
    # « C'est moi » mène à la suite, avec cette personne.
    page = client.get(f"{borne['url']}?highlight={borne['pid']}").get_data(as_text=True)
    assert _ecran(page) == "motif" and f"Nadia {borne['nom']}" in page


def test_regarder_si_l_on_est_connu_ne_mange_pas_les_inscriptions(app, client, borne, monkeypatch):
    """Une inscription passe par deux écrans : elle ne compte qu'une fois."""
    from app.kiosk import routes
    from app.utils.limiteur import Limiteur
    monkeypatch.setattr(routes, "_CREATIONS", Limiteur(maximum=1, fenetre_secondes=600))
    monkeypatch.setattr(routes, "_VERIFICATIONS", Limiteur(maximum=2, fenetre_secondes=600))
    nom = f"Compte{uuid.uuid4().hex[:6]}"
    etape = {"action": "add_participant", "etape": "nom", "nom": nom, "prenom": "Lea"}
    assert client.post(borne["url"], data=etape).status_code == 200
    assert client.post(borne["url"], data={"action": "add_participant", "nom": nom, "prenom": "Lea"}).status_code == 302
    assert client.post(borne["url"], data=etape).status_code == 200
    assert client.post(borne["url"], data=etape).status_code == 429, "mais un automate est arrêté ici aussi"


def test_passer_ne_garde_que_le_nom(app, client, borne):
    nom = f"Passe{uuid.uuid4().hex[:6]}"
    r = client.post(borne["url"], data={"action": "add_participant", "nom": nom, "prenom": "Lea", "ville": "Ailleurs",
                                        "telephone": "0102030405", "email": "pas fini", "genre": "femme", "type_public": "B",
                                        "date_naissance": "32/13/20", "passer": "1"})
    assert r.status_code == 302
    assert _fiches(app, nom) == [("Lea", None, None, None, None, "H", None)]


@pytest.mark.parametrize("tape, lue", [
    ("24/03/1962", date(1962, 3, 24)), ("24-3-1962", date(1962, 3, 24)), ("24 03 1962", date(1962, 3, 24)),
    ("1962-03-24", date(1962, 3, 24)), ("", None)])
def test_date_de_naissance_lue_comme_on_l_ecrit(app, client, borne, tape, lue):
    nom = f"Date{uuid.uuid4().hex[:6]}"
    assert client.post(borne["url"], data={"action": "add_participant", "nom": nom, "prenom": "Lea", "date_naissance": tape,
                                            "force_creation": "1"}).status_code == 302
    assert _fiches(app, nom)[0][-1] == lue


@pytest.mark.parametrize("tape", ["31/02/1990", "24/03/62", "hier", "24/03/1789", (date.today() + timedelta(days=2)).strftime("%d/%m/%Y")])
def test_date_incomprise_dite_sans_rien_perdre(app, client, borne, tape):
    """Avant, une date mal tapée était oubliée sans un mot."""
    nom = f"Flou{uuid.uuid4().hex[:6]}"
    page = client.post(borne["url"], data={"action": "add_participant", "nom": nom, "prenom": "Lea", "telephone": "0102030405",
                                           "type_public": "B", "date_naissance": tape, "force_creation": "1"}).get_data(as_text=True)
    assert "Nous ne comprenons pas la date de naissance" in page and _ecran(page) == "plus"
    assert 'value="0102030405"' in page and f'value="{tape}"' in page and re.search(r'value="B" checked', page)
    assert _fiches(app, nom) == []


def test_c_est_fait_puis_personne_suivante(client, borne):
    r = kiosque_emarger(client, borne["token"], borne["pid"], borne["nom"], motif="Un papier à remplir")
    page = r.get_data(as_text=True)
    assert "C'est fait, Nadia" in page and "Reçu n°" in page
    assert borne["nom"] not in page, "le prénom suffit : le nom de famille ne reste pas au mur"
    assert f'data-k-retour="{borne["url"]}" data-k-delai="20"' in page
    # Aucun questionnaire proposé ici : pas de bouton qui mène à une page vide (sauf
    # questionnaire ouvert à tous laissé par un autre test).
    page = kiosque_emarger(client, borne["token"], borne["pid"], borne["nom"]).get_data(as_text=True)
    assert "Votre présence est déjà notée" in page and borne["nom"] not in page and "Nadia" not in page


def test_un_nom_n_est_jamais_donne_a_lire_a_voix_haute(app, client, borne):
    """« Écouter » ne lit que les textes marqués data-k-dire."""
    pages = [client.post(borne["url"], data={"action": "add_participant", "etape": "nom", "nom": borne["nom"], "prenom": "Nadya"}),
             client.get(f"{borne['url']}?highlight={borne['pid']}"),
             kiosque_emarger(client, borne["token"], borne["pid"], borne["nom"]),
             client.get(f"{borne['url']}/feedback")]
    for r in pages:
        page = r.get_data(as_text=True)
        for valeur, contenu in re.findall(r'data-k-dire(?:="([^"]*)")?[^>]*>(.*?)</(?:h1|p|label|legend|span)>', page, re.S):
            lu = valeur or contenu
            assert borne["nom"] not in lu and "Nadia" not in lu and "Nadya" not in lu, lu


def test_apres_l_avis_on_revient_d_ou_l_on_vient(app, client, borne):
    from app.extensions import db
    from app.models import Question, Questionnaire, QuestionnaireAtelier, QuestionnaireResponseGroup
    with app.app_context():
        q = Questionnaire(nom=f"Avis {uuid.uuid4().hex[:6]}", type_questionnaire="satisfaction", is_active=True)
        db.session.add(q)
        db.session.flush()
        db.session.add(QuestionnaireAtelier(questionnaire_id=q.id, atelier_id=borne["aid"]))
        question = Question(questionnaire_id=q.id, label="Content ?", kind="yesno", is_required=False)
        db.session.add(question)
        db.session.commit()
        qid, champ = q.id, f"question_{question.id}"
    try:
        for suite, attendu, absent in (("pointage", "Personne suivante", "Répondre à mon tour"), ("", "Répondre à mon tour", "Personne suivante")):
            r = client.post(f"{borne['url']}/feedback", data={"questionnaire_id": qid, champ: "oui", "suite": suite}, follow_redirects=True)
            page = r.get_data(as_text=True)
            assert "Merci pour votre avis" in page and attendu in page and absent not in page
        with app.app_context():
            assert QuestionnaireResponseGroup.query.filter_by(questionnaire_id=qid).count() == 2
    finally:
        with app.app_context():
            # Rien ne reste : un questionnaire arrêté fausse les comptes d'autres tests.
            db.session.delete(db.session.get(Questionnaire, qid))
            db.session.commit()


def test_le_navigateur_ne_garde_aucune_page_du_kiosque(client, borne):
    """Les pages et la recherche portent des noms : rien sur le disque de la tablette."""
    for adresse in ("/kiosk/", "/kiosk/programme", borne["url"], f"{borne['url']}/search?q={borne['nom'][:6]}",
                    f"{borne['url']}/feedback", "/kiosk/session/inconnu"):
        assert "no-store" in client.get(adresse).headers["Cache-Control"], adresse
    r = kiosque_emarger(client, borne["token"], borne["pid"], borne["nom"])
    assert "no-store" in r.headers["Cache-Control"]


def test_un_seul_processus():
    """Les freins anti-automates comptent en mémoire : plusieurs processus les
    affaiblissent. Le modèle fourni pour Linux ne doit pas en lancer plusieurs."""
    from pathlib import Path
    service = (Path(__file__).parents[1] / "deploy/linux/systemd/app-gestion.service").read_text(encoding="utf-8")
    [demarrage] = [ligne for ligne in service.splitlines() if ligne.startswith("ExecStart=")]
    assert demarrage.endswith("run_waitress.py")
