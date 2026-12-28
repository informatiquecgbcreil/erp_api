"""Le module Insertion et la fiche participant se partagent des informations.

Deux défauts rejoués ici : enregistrer la fiche (pour un numéro de téléphone)
effaçait le profil saisi dans le module, et la liste Insertion montrait le pays
d'origine à des comptes à qui la fiche était refusée.
"""
from datetime import date
from uuid import uuid4

import pytest
from test_selecteur_ateliers import _client_role

from app.extensions import db
from app.models import (
    InsertionTitreSejourTypeRef,
    Participant,
    ParticipantInsertionParcours,
    ParticipantInsertionProfile,
)


@pytest.fixture()
def personne(app):
    with app.app_context():
        p = Participant(nom=f"Insertion{uuid4().hex[:8]}", prenom="Zoé", created_secteur="Familles")
        db.session.add(p)
        db.session.commit()
        return {"id": p.id, "nom": p.nom, "prenom": p.prenom}


def _profil(app, pid):
    with app.app_context():
        profil = ParticipantInsertionProfile.query.filter_by(participant_id=pid).first()
        p = db.session.get(Participant, pid)
        return (profil and (profil.pays_origine, profil.cir_obtenu)), (p.pays_origine, p.cir_obtenu), p.telephone


def _parcours(app, pid):
    with app.app_context():
        return [(r.date_entree, r.date_sortie) for r in
                ParticipantInsertionParcours.query.filter_by(participant_id=pid)
                .order_by(ParticipantInsertionParcours.id)]


def _enregistrer(client, personne, **champs):
    r = client.post(f"/participants/{personne['id']}/edit",
                    data={"nom": personne["nom"], "prenom": personne["prenom"], **champs})
    assert r.status_code == 302


def test_corriger_un_telephone_garde_le_profil_insertion(app, admin_client, personne):
    pid = personne["id"]
    admin_client.post(f"/insertion/participants/{pid}/edit", data={"pays_origine": "Zembla", "cir_obtenu": "0"})
    # Les exports lisent la fiche : elle doit connaître la même réponse.
    assert _profil(app, pid)[:2] == (("Zembla", False), ("Zembla", False))
    # La fiche montre ce que le module sait, au lieu d'un champ vide.
    assert 'value="Zembla"' in admin_client.get(f"/participants/{pid}/edit").get_data(as_text=True)

    # Une collègue sans accès aux données sensibles : la section n'est pas dans son formulaire.
    _enregistrer(admin_client, personne, telephone="0102030405")
    # Une collègue qui y a accès : la section est renvoyée telle quelle.
    _enregistrer(admin_client, personne, telephone="0102030406", pays_origine="Zembla", cir_obtenu="0",
                 titre_sejour_type="", diplome_obtenu="", date_entree_dispositif="", date_sortie_dispositif="")
    assert _profil(app, pid) == (("Zembla", False), ("Zembla", False), "0102030406")


def test_un_profil_ancien_resiste_aussi(app, admin_client, personne):
    """Les centres ont des profils saisis avant ce correctif, inconnus de la fiche."""
    pid = personne["id"]
    with app.app_context():
        db.session.add(ParticipantInsertionProfile(participant_id=pid, pays_origine="Zembla", cir_obtenu=True))
        db.session.commit()
    _enregistrer(admin_client, personne, telephone="0102030405")
    assert _profil(app, pid)[0] == ("Zembla", True)


def test_la_fiche_peut_toujours_modifier_ou_vider(app, admin_client, personne):
    pid = personne["id"]
    _enregistrer(admin_client, personne, pays_origine="Zembla", cir_obtenu="1")
    assert _profil(app, pid)[0] == ("Zembla", True)
    _enregistrer(admin_client, personne, pays_origine="Syldavie", cir_obtenu="1")
    assert _profil(app, pid)[0] == ("Syldavie", True)
    _enregistrer(admin_client, personne, pays_origine="", cir_obtenu="")
    assert _profil(app, pid)[0] is None


def test_pas_de_parcours_en_double(app, admin_client, personne):
    """Parcours né sur la fiche, puis corrigé dans le module : l'enregistrement
    suivant de la fiche en recréait un second, avec les anciennes dates."""
    pid = personne["id"]
    _enregistrer(admin_client, personne, date_entree_dispositif="2026-01-10")
    with app.app_context():
        rid = ParticipantInsertionParcours.query.filter_by(participant_id=pid).one().id
    admin_client.post(f"/insertion/participants/{pid}/parcours/{rid}/edit",
                      data={"date_entree": "2026-01-10", "date_sortie": "2026-06-30"})
    attendu = [(date(2026, 1, 10), date(2026, 6, 30))]
    assert _parcours(app, pid) == attendu
    _enregistrer(admin_client, personne, telephone="0102030405", date_entree_dispositif="2026-01-10")
    assert _parcours(app, pid) == attendu


def test_creer_une_fiche_alimente_toujours_le_module(app, admin_client):
    nom, titre = f"Creee{uuid4().hex[:8]}", f"Titre {uuid4().hex[:6]}"
    with app.app_context():
        db.session.add(InsertionTitreSejourTypeRef(label=titre))
        db.session.commit()
    admin_client.post("/participants/new", data={
        "nom": nom, "prenom": "Zoé", "pays_origine": "Zembla", "titre_sejour_type": titre})
    with app.app_context():
        pid = Participant.query.filter_by(nom=nom).one().id
        assert ParticipantInsertionParcours.query.filter_by(participant_id=pid).one().titre_sejour_type.label == titre
    assert _profil(app, pid)[0] == ("Zembla", None)


def test_le_pays_d_origine_suit_le_droit_sensible(app, admin_client, personne):
    pid = personne["id"]
    admin_client.post(f"/insertion/participants/{pid}/edit", data={"pays_origine": "Zembla"})
    url, lien = f"/insertion/?q={personne['nom']}", f"/insertion/participants/{pid}"

    page = admin_client.get(url).get_data(as_text=True)
    assert "Zembla" in page and lien in page

    for role in ("responsable_secteur", "admin_tech"):
        client, _ = _client_role(app, role, "Numérique")
        page = client.get(url).get_data(as_text=True)
        assert personne["nom"] in page, role
        assert "Zembla" not in page and "Pays d&#39;origine" not in page and "Pays d'origine" not in page, role
        # Pas de bouton vers une page qui répondrait « accès refusé ».
        assert lien not in page, role
        assert client.get(lien).status_code == 403
