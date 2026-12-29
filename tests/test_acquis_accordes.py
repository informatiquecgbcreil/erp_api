"""Un même acquis, un même chiffre : PDF personnel, rapport annuel, bilan.

Le PDF d'une personne oubliait ses compétences du dernier niveau, et le rapport
annuel comptait des évaluations là où le bilan compte des personnes : un
financeur pouvait recevoir deux chiffres pour la même question.
"""
import datetime as dt
import io
import re

import pytest
from docx import Document
from test_acquis import _creer, _lire, monde  # noqa: F401
from test_selecteur_ateliers import _client_role

FICHE = "/stats/pedagogie?tab=participant&participant_id={}"


def _seance(app, m, jour, *, secteur="Numérique", atelier=None):
    return _creer(app, "SessionActivite", atelier_id=atelier or m.atelier, secteur=secteur, date_session=jour)


def _noter(app, m, pid, comp, jour, etat, **autres):
    valeurs = {"session_id": _seance(app, m, jour), "user_id": m.uid, **autres}
    return _creer(app, "Evaluation", participant_id=pid, competence_id=comp, etat=etat, date_evaluation=jour, **valeurs)


def _personne(app, m, nom, secteur="Numérique"):
    return _creer(app, "Participant", nom=f"{nom}{m.suf}", prenom="Jeanne", created_secteur=secteur)


def _lignes_pdf(app, pid):
    """Le contenu du PDF, lu dans le document Word dont il est tiré."""
    with app.test_request_context():
        from flask_login import login_user
        from app.extensions import db
        from app.models import Participant, User
        from app.statsimpact.pedagogie import _build_bilan_rows
        login_user(User.query.filter_by(email="admin@example.org").one())
        return _build_bilan_rows(db.session.get(Participant, pid))


# ---------------- Le bilan d'une personne ----------------

def test_une_competence_expert_figure_au_bilan_de_la_personne(app, admin_client, monde):  # noqa: F811
    m = monde
    a = _personne(app, m, "Durand")
    _noter(app, m, a, m.c_mail, dt.date(2008, 1, 8), 3)
    assert [(m.mail in x["competence"], x["date"], x["niveau"]) for x in _lignes_pdf(app, a)] == [
        (True, "08/01/2008", "Peut l’expliquer")]
    assert m.mail in _lire(admin_client, FICHE.format(a))


def test_un_acquis_revu_dix_fois_reste_un_acquis(app, admin_client, monde):  # noqa: F811
    """Une ligne par compétence, datée du jour où elle a été acquise ; une
    compétence reperdue n'est plus annoncée comme acquise (comme au passeport)."""
    m = monde
    a = _personne(app, m, "Durand")
    for jour, etat in ((7, 1), (14, 2), (21, 2), (28, 3)):
        _noter(app, m, a, m.c_mail, dt.date(2008, 1, jour), etat)
    _noter(app, m, a, m.c_souris, dt.date(2008, 1, 7), 2)
    _noter(app, m, a, m.c_souris, dt.date(2008, 1, 28), 1)
    lignes = _lignes_pdf(app, a)
    assert [(x["date"], x["niveau"], x["atelier"]) for x in lignes] == [("14/01/2008", "Peut l’expliquer", f"Atelier-{m.suf}")]
    assert m.mail in lignes[0]["competence"]


def test_le_document_remis_dit_le_niveau(app, admin_client, monde, tmp_path):  # noqa: F811
    m = monde
    a = _personne(app, m, "Durand")
    _noter(app, m, a, m.c_mail, dt.date(2008, 1, 8), 3)
    lignes = _lignes_pdf(app, a)
    with app.app_context():
        from app.activite.services.docx_utils import generate_participant_bilan_docx
        from app.extensions import db
        from app.models import Participant
        chemin = generate_participant_bilan_docx(app, db.session.get(Participant, a), lignes, folder=str(tmp_path))
    tableau = Document(chemin).tables[0]
    assert [c.text for c in tableau.rows[0].cells] == ["Référentiel", "Compétence", "Niveau", "Date", "Atelier"]
    assert tableau.rows[1].cells[2].text == "Peut l’expliquer"


def test_la_fiche_suit_les_droits_du_passeport(app, monde):  # noqa: F811
    """L'adresse suffisait pour lire les acquis d'une personne d'un autre secteur."""
    m = monde
    ailleurs = _personne(app, m, "Ailleurs", "Familles")
    partage = _personne(app, m, "Partage", "Numérique")
    familles = _creer(app, "AtelierActivite", nom=f"Fam-{m.suf}", secteur="Familles")
    sid = _seance(app, m, dt.date(2008, 1, 8), secteur="Familles", atelier=familles)
    for pid in (ailleurs, partage):
        _noter(app, m, pid, m.c_souris, dt.date(2008, 1, 8), 2, session_id=sid)
    _noter(app, m, partage, m.c_mail, dt.date(2008, 1, 9), 2)
    client, _ = _client_role(app, "responsable_secteur", "Numérique")
    r = client.get(FICHE.format(ailleurs))
    assert r.status_code == 403 and f"Ailleurs{m.suf}" not in r.get_data(as_text=True)
    page = _lire(client, FICHE.format(partage))
    assert m.mail in page and m.souris not in page


# ---------------- Le rapport annuel ----------------

@pytest.fixture()
def annee_2009(app, monde):  # noqa: F811
    """Une personne progresse et est revue cinq fois ; une autre vue une fois."""
    m = monde
    a, b = _personne(app, m, "Durand"), _personne(app, m, "Benali")
    for mois, etat in ((1, 0), (2, 2), (3, 2), (4, 2), (5, 2), (6, 3)):
        sid = _seance(app, m, dt.date(2009, mois, 5))
        _creer(app, "PresenceActivite", session_id=sid, participant_id=a)
        _noter(app, m, a, m.c_mail, dt.date(2009, mois, 5), etat, session_id=sid)
    _noter(app, m, b, m.c_mail, dt.date(2009, 1, 6), 2)
    yield m
    # L'année entière est comptée : on ne laisse rien au test suivant.
    with app.app_context():
        from app.extensions import db
        from app.models import Evaluation
        Evaluation.query.filter(Evaluation.participant_id.in_([a, b])).delete()
        db.session.commit()


def _texte_du_bilan(client, **filtres):
    url = "/pedagogie/bilan?du=2009-01-01&au=2009-12-31" + "".join(f"&{k}={v}" for k, v in filtres.items())
    return re.search(r'id="texte-bilan"[^>]*>(.*?)</textarea>', _lire(client, url), re.S).group(1)


def test_le_rapport_annuel_dit_la_meme_chose_que_le_bilan(app, admin_client, annee_2009):
    texte = _texte_du_bilan(admin_client)
    assert "1 personne a été évaluée" in texte and "1 a acquis" in texte
    page = _lire(admin_client, "/bilans/lourds?year=2009")
    assert texte in page
    assert "/pedagogie/bilan?du=2009-01-01&au=2009-12-31" in page
    # Les sept évaluations restent affichées, mais nommées pour ce qu'elles sont.
    assert "7 évaluations enregistrées" in page and "compte plusieurs fois" in page
    assert "items d" not in page and "items comp" not in page
    assert "Petit groupe" in page

    r = admin_client.get("/bilans/lourds/export.docx?year=2009")
    word = "\n".join(p.text for p in Document(io.BytesIO(r.data)).paragraphs)
    assert texte in word and "Évaluations enregistrées : 7" in word and "tems d'éval" not in word


def test_le_rapport_d_un_secteur_suit_le_bilan_du_secteur(app, annee_2009):
    chef, _ = _client_role(app, "responsable_secteur", "Numérique")
    page = _lire(chef, "/bilans/lourds?year=2009")
    assert _texte_du_bilan(chef, secteur="Num%C3%A9rique") in page and "1 a acquis" in page
    voisin, _ = _client_role(app, "responsable_secteur", "Jeunesse")
    jeunes = _creer(app, "AtelierActivite", nom=f"Jeunes-{annee_2009.suf}", secteur="Jeunesse")
    _seance(app, annee_2009, dt.date(2009, 5, 4), secteur="Jeunesse", atelier=jeunes)
    page = _lire(voisin, "/bilans/lourds?year=2009")
    assert "1 a acquis" not in page and "pas encore mesurable" in page


def test_un_rapport_sans_point_de_depart_l_explique(app, admin_client, monde):  # noqa: F811
    _seance(app, monde, dt.date(2010, 5, 4))
    page = _lire(admin_client, "/bilans/lourds?year=2010")
    assert "Progression : pas encore mesurable" in page and "Petit groupe" not in page


# ---------------- « Observer une séance » ----------------

def test_l_accueil_ne_propose_plus_deux_saisies(app, admin_client):
    page = _lire(admin_client, "/pedagogie/")
    avant, avance = page.split("Configuration avancée")
    assert "/pedagogie/kiosk" not in avant and 'id="evaluer"' in avant
    assert "/pedagogie/kiosk" in avance     # rien n'est supprimé
    assert "avec de l’aide" in avant.lower() and "très à l’aise" not in avant


def test_les_anciens_ecrans_menent_a_l_evaluation(app, admin_client, monde):  # noqa: F811
    m = monde
    a = _personne(app, m, "Durand")
    sid = _seance(app, m, dt.date(2008, 3, 4))
    _creer(app, "PresenceActivite", session_id=sid, participant_id=a)
    oid = _creer(app, "Objectif", titre=f"Oser cliquer {m.suf}", type="operationnel", session_id=sid)
    _creer(app, "ObjectifSuivi", objectif_id=oid, session_id=sid, participant_id=a, etat=2,
           commentaire=f"Ancienne remarque {m.suf}", date_saisie=dt.date(2008, 3, 4), user_id=m.uid)
    evaluer = f"/activite/session/{sid}/evaluation_batch"
    parcours = _lire(admin_client, f"/pedagogie/parcours?session_id={sid}")
    assert evaluer in parcours and "encore évalué sur cette séance" in parcours
    ancien = _lire(admin_client, f"/pedagogie/kiosk?session_id={sid}")
    assert evaluer in ancien and "ne comptent pas dans le bilan des acquis" in ancien
    assert f"Ancienne remarque {m.suf}" in ancien       # l'historique reste lisible
    # La saisie reste possible, et l'ancienne observation n'est pas touchée.
    r = admin_client.post(f"/pedagogie/kiosk?session_id={sid}", data={
        "participant_id": a, "objectif_ids": oid, f"etat_{oid}": "3", "mode": "competence"})
    assert r.status_code == 302
    with app.app_context():
        from app.models import ObjectifSuivi
        assert sorted(o.etat for o in ObjectifSuivi.query.filter_by(objectif_id=oid)) == [2, 3]
    _noter(app, m, a, m.c_mail, dt.date(2008, 3, 4), 1, session_id=sid)
    assert "encore évalué sur cette séance" not in _lire(admin_client, f"/pedagogie/parcours?session_id={sid}")
