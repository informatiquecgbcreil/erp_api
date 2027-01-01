"""Corriger les places d'une séance, et finir après minuit.

Constats 01 et 06 de la revue de code.
"""
import datetime as dt
import uuid

import pytest


def _seance(app, *, debut="14:00", fin="16:00", capacite=12, defaut=20, individuel=False):
    from app.extensions import db
    from app.models import AtelierActivite, SessionActivite

    with app.app_context():
        suf = uuid.uuid4().hex
        genre = "INDIVIDUEL_MENSUEL" if individuel else "COLLECTIF"
        a = AtelierActivite(nom=f"SA{suf}", secteur=f"SA{suf}", type_atelier=genre, capacite_defaut=defaut)
        db.session.add(a)
        db.session.flush()
        jour = dt.date.today()
        quand = (dict(rdv_date=jour, rdv_debut=debut, rdv_fin=fin) if individuel
                 else dict(date_session=jour, heure_debut=debut, heure_fin=fin, capacite=capacite))
        s = SessionActivite(atelier_id=a.id, secteur=a.secteur, session_type=genre, statut="realisee", **quand)
        db.session.add(s)
        db.session.commit()
        return s.id


def _corriger(client, sid, **champs):
    donnees = {"date_session": dt.date.today().isoformat(), "heure_debut": "14:00", "heure_fin": "16:00",
               "edit_reason": "Erreur de saisie", **champs}
    return client.post(f"/activite/session/{sid}/edit-schedule", data=donnees,
                       follow_redirects=True).get_data(as_text=True)


def _etat(app, sid):
    from app.extensions import db
    from app.models import SessionActivite, SessionScheduleEditLog

    with app.app_context():
        raisons = [e.reason for e in SessionScheduleEditLog.query.filter_by(session_id=sid)
                   .order_by(SessionScheduleEditLog.id)]
        return db.session.get(SessionActivite, sid).capacite, raisons


# -------------------------------------------------------------- les places

@pytest.mark.parametrize("avant, saisi, apres, trace", [
    (12, "8", 8, "[Places : 12 → 8] Erreur de saisie"),
    (None, "8", 8, "[Places : 20 → 8] Erreur de saisie"),
    (12, "", None, "[Places : 12 → 20] Erreur de saisie"),
    (12, "0", 0, "[Places : 12 → 0] Erreur de saisie"),
])
def test_corriger_les_places_seules(app, admin_client, avant, saisi, apres, trace):
    sid = _seance(app, capacite=avant)
    page = _corriger(admin_client, sid, capacite=saisi)
    assert "Séance corrigée" in page
    assert _etat(app, sid) == (apres, [trace])


@pytest.mark.parametrize("avant, saisi", [(12, "12"), (None, "20"), (None, "")])
def test_memes_places_aucun_changement(app, admin_client, avant, saisi):
    """Le formulaire affiche le nombre de l'atelier : le renvoyer n'est pas une correction."""
    sid = _seance(app, capacite=avant)
    assert "Aucun changement détecté" in _corriger(admin_client, sid, capacite=saisi)
    assert _etat(app, sid) == (avant, [])


def test_corriger_la_date_ne_fige_pas_les_places(app, admin_client):
    sid = _seance(app, capacite=None)
    _corriger(admin_client, sid, capacite="20", heure_fin="17:00")
    assert _etat(app, sid) == (None, ["Erreur de saisie"])
    _corriger(admin_client, sid, heure_fin="18:00")
    assert _etat(app, sid)[0] is None


# ---------------------------------------------------------- après minuit

CAS = [
    # début, fin saisie, jours d'écart, fin attendue
    ("23:30", None, 1, "00:30"),
    ("22:00", "00:30", 1, "00:30"),
    ("9:00", "10:00", 0, "10:00"),
    ("14:00", "16:00", 0, "16:00"),
    ("14:00", "14:00", 0, "14:00"),
]


@pytest.mark.parametrize("individuel", [False, True])
@pytest.mark.parametrize("debut, fin, ecart, attendu", CAS)
def test_fin_apres_minuit(app, debut, fin, ecart, attendu, individuel):
    from app.extensions import db
    from app.models import SessionActivite, User
    from app.services import calendrier, google_agenda

    sid = _seance(app, debut=debut, fin=fin, individuel=individuel)
    jour = dt.date.today()
    fin_le = jour + dt.timedelta(days=ecart)
    with app.app_context():
        s = db.session.get(SessionActivite, sid)
        corps = google_agenda.corps_evenement(s, {"titre_format": "{atelier}", "champs_description": []})
        assert corps["start"]["dateTime"].startswith(jour.isoformat())
        assert corps["end"]["dateTime"] == f"{fin_le.isoformat()}T{attendu}:00"

        moi = User(email=f"{uuid.uuid4().hex}@ex.org", nom="Agenda", secteur_assigne=s.secteur)
        moi.set_password("pw-test-123")
        from app.models import Role
        moi.roles.append(Role.query.filter_by(code="responsable_secteur").first())
        db.session.add(moi)
        db.session.commit()
        ics = calendrier.generer_ics(moi, base_url="https://erp.local", du=jour, au=jour)
    assert f"DTEND;TZID=Europe/Paris:{fin_le.strftime('%Y%m%d')}T{attendu.replace(':', '')}00" in ics


def test_creneau_personnel_apres_minuit():
    from app.services.google_agenda import _horaires

    jour = dt.date(2024, 12, 31)
    debut, fin = _horaires(jour, "21:00", "01:00")
    assert (debut["dateTime"], fin["dateTime"]) == ("2024-12-31T21:00:00", "2025-01-01T01:00:00")
    assert _horaires(jour, "21:00", "minuit")[1]["dateTime"] == "2024-12-31T21:00:00", "illisible : pas inventé"
