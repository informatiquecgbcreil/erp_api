"""La pédagogie suit les séances du secteur, jamais le secteur des personnes.

Un animateur du Numérique voyait les présents de toutes les séances du centre
et pouvait y ajouter des apprentissages. Mais beaucoup de participants
fréquentent plusieurs secteurs : dans ses propres séances, il doit voir tout
le monde, d'où que vienne la fiche.
"""
import datetime as dt
import uuid

import pytest
from test_secteurs_partout import _creer
from test_selecteur_ateliers import _client_role

PARCOURS, KIOSQUE = "/pedagogie/parcours?session_id={}", "/pedagogie/kiosk?session_id={}"


@pytest.fixture()
def centre(app):
    """Quatre séances, chacune avec un présent dont la fiche vient des Familles."""
    suf = uuid.uuid4().hex[:6]
    seances, noms = {}, {}
    uid = _creer(app, "User", email=f"suivi_{suf}@test.local", nom="Suivi", password_hash="x")
    for cle, atelier, inter, seance in (("mienne", "Numérique", False, "Numérique"),
                                        ("autre", "Familles", False, "Familles"),
                                        ("inter", "Familles", True, "Familles"),
                                        ("pour_moi", "Familles", False, "Numérique")):
        aid = _creer(app, "AtelierActivite", nom=f"At-{cle}-{suf}", secteur=atelier, est_intersecteur=inter)
        seances[cle] = _creer(app, "SessionActivite", atelier_id=aid, secteur=seance,
                              date_session=dt.date(2026, 3, 4))
        noms[cle] = f"Zoe{cle}{suf}"
        pid = _creer(app, "Participant", nom=noms[cle], prenom="Ada", created_secteur="Familles")
        _creer(app, "PresenceActivite", session_id=seances[cle], participant_id=pid)
        oid = _creer(app, "Objectif", titre=f"Savoir-{cle}-{suf}", type="operationnel",
                     session_id=seances[cle], atelier_id=aid)
        _creer(app, "ObjectifSuivi", objectif_id=oid, session_id=seances[cle], participant_id=pid,
               etat=1, commentaire=f"Remarque-{cle}-{suf}", date_saisie=dt.date.today(), user_id=uid)
    return seances, noms, suf


def _titres(app, sid):
    with app.app_context():
        from app.models import Objectif
        return [o.titre for o in Objectif.query.filter_by(session_id=sid)]


def _ajouter(client, sid, titre="Envoyer un mail"):
    return client.post("/pedagogie/parcours",
                       data={"session_id": sid, "action": "add_apprentissage", "titre": titre}).status_code


@pytest.mark.parametrize("cle", ["mienne", "inter", "pour_moi"])
def test_l_animateur_voit_tous_les_presents_de_ses_seances(app, centre, cle):
    """La fiche vient d'un autre secteur : la personne est là, elle s'affiche."""
    seances, noms, _ = centre
    client, _ = _client_role(app, "animateur", "Numérique")
    for url in (PARCOURS, KIOSQUE):
        r = client.get(url.format(seances[cle]))
        assert r.status_code == 200 and noms[cle] in r.get_data(as_text=True)
    assert _ajouter(client, seances[cle]) == 302
    assert "Envoyer un mail" in _titres(app, seances[cle])


def test_la_seance_d_un_autre_secteur_lui_est_fermee(app, centre):
    seances, noms, suf = centre
    client, _ = _client_role(app, "animateur", "Numérique")
    sid = seances["autre"]
    for url in (PARCOURS, KIOSQUE):
        r = client.get(url.format(sid))
        html = r.get_data(as_text=True)
        assert r.status_code == 403 and noms["autre"] not in html
        assert "appartient à un autre secteur" in html
    assert _ajouter(client, sid) == 403
    assert client.post(KIOSQUE.format(sid), data={}).status_code == 403
    assert client.post("/pedagogie/objectifs", data={
        "action": "create_objectif", "type": "operationnel", "titre": "Intrus", "session_id": sid}).status_code == 403
    with app.app_context():
        from app.models import Objectif
        oid = Objectif.query.filter_by(session_id=sid).one().id
    assert client.post("/pedagogie/objectifs", data={"action": "delete_objectif", "objectif_id": oid}).status_code == 403
    assert _titres(app, sid) == [f"Savoir-autre-{suf}"]
    # Ni dans les listes, ni dans les dernières observations de l'accueil.
    for url in ("/pedagogie/parcours", "/pedagogie/kiosk"):
        html = client.get(url).get_data(as_text=True)
        assert f"At-autre-{suf}" not in html
        assert all(f"At-{cle}-{suf}" in html for cle in ("mienne", "inter", "pour_moi"))
    accueil = client.get("/pedagogie/").get_data(as_text=True)
    assert noms["mienne"] in accueil and noms["autre"] not in accueil


def test_voir_tous_les_participants_ouvre_la_consultation(app, centre):
    """La case de l'écran des droits : voir tout le monde, sans agir ailleurs."""
    seances, noms, suf = centre
    code = f"anim_{suf}"
    with app.app_context():
        from app.extensions import db
        from app.models import Permission, Role
        modele = Role.query.filter_by(code="animateur").one()
        role = Role(code=code, label=code)
        role.permissions = [*modele.permissions, Permission.query.filter_by(code="participants:view_all").one()]
        db.session.add(role)
        db.session.commit()
    client, _ = _client_role(app, code, "Numérique")
    r = client.get(PARCOURS.format(seances["autre"]))
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and noms["autre"] in html
    assert "add_apprentissage" not in html and "pas la modifier" in html
    assert "add_apprentissage" in client.get(PARCOURS.format(seances["mienne"])).get_data(as_text=True)
    assert _ajouter(client, seances["autre"]) == 403
    # Les commentaires individuels restent au secteur qui suit la personne.
    assert client.get(KIOSQUE.format(seances["autre"])).status_code == 403
    # Et l'annuaire s'ouvre : c'est ce droit-là que la fiche regarde.
    with app.app_context():
        from app.models import Participant
        pid = Participant.query.filter_by(nom=noms["autre"]).one().id
    assert client.get(f"/participants/{pid}/synthese").status_code == 200


def test_pointer_quelqu_un_d_un_autre_secteur_reste_possible(app, centre):
    _, noms, _ = centre
    client, _ = _client_role(app, "animateur", "Numérique")
    trouves = client.get(f"/participants/search?q={noms['autre']}").get_json()["items"]
    assert [p["nom"] for p in trouves] == [noms["autre"]]


def test_la_direction_garde_toute_la_pedagogie(app, centre, admin_client):
    seances, noms, _ = centre
    for cle, sid in seances.items():
        for url in (PARCOURS, KIOSQUE):
            assert noms[cle] in admin_client.get(url.format(sid)).get_data(as_text=True)
        assert _ajouter(admin_client, sid) == 302


def test_meme_regle_que_l_emargement(app, centre):
    """Deux écrans, une seule définition de « mes séances »."""
    seances, _, _ = centre
    _, mail = _client_role(app, "animateur", "Numérique")
    with app.test_request_context():
        from flask_login import login_user
        from app.activite.helpers import _session_est_accessible
        from app.extensions import db
        from app.models import SessionActivite, User
        from app.services.access_scope import seance_accessible
        login_user(User.query.filter_by(email=mail).one())
        vues = {cle: db.session.get(SessionActivite, sid) for cle, sid in seances.items()}
        assert {c: seance_accessible(s) for c, s in vues.items()} == {
            c: _session_est_accessible(s) for c, s in vues.items()} == {
            "mienne": True, "autre": False, "inter": True, "pour_moi": True}
