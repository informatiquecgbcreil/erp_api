"""« Changer mon mot de passe » : pour tout le monde, sans passer par « oublié »."""
import pytest
from test_verrou_comptes import MDP, _client, _compte, _lire, _role

NOUVEAU = "tilleul-guitare-samedi"


@pytest.fixture()
def personne(app):
    """Un compte sans aucun droit particulier : le bouton vaut pour tous."""
    from app.auth.routes import _limiteur_changement
    _limiteur_changement().reinitialiser()
    uid, email = _compte(app, _role(app, "dashboard:view"))
    return _client(app, email), uid, email


def _changer(client, actuel=MDP, nouveau=NOUVEAU, encore=None):
    return client.post("/mon-mot-de-passe", data={"password_actuel": actuel, "password": nouveau,
                                                  "password_confirm": nouveau if encore is None else encore})


def test_changer_garde_la_session_et_ferme_les_autres(app, personne):
    client, uid, email = personne
    ailleurs = _client(app, email)
    assert ailleurs.get("/dashboard").status_code == 200
    page = client.get("/mon-mot-de-passe").get_data(as_text=True)
    assert "Votre mot de passe actuel" in page and "provisoire. Choisissez" not in page
    assert _changer(client).status_code == 302
    assert _lire(app, uid)[1] is False
    assert client.get("/dashboard").status_code == 200
    # Un téléphone perdu ou un poste resté ouvert n'a plus accès.
    assert ailleurs.get("/dashboard").status_code == 302
    c = app.test_client()
    assert c.post("/", data={"email": email, "password": NOUVEAU}).status_code == 302


@pytest.mark.parametrize("champs, dit", [
    ({"actuel": "pas-le-bon-du-tout"}, "pas votre mot de passe actuel"),
    ({"actuel": ""}, "pas votre mot de passe actuel"),
    ({"nouveau": "court"}, "12"),
    ({"encore": "autre-chose-encore"}, "ne sont pas identiques"),
    ({"nouveau": MDP}, "votre mot de passe : choisissez-en un autre"),
])
def test_un_refus_le_dit_et_ne_change_rien(app, personne, champs, dit):
    client, uid, _ = personne
    reponse = _changer(client, **champs)
    assert reponse.status_code == 400
    page = reponse.get_data(as_text=True)
    assert dit in page and "Rien n'a été enregistré" in page and NOUVEAU not in page
    assert _lire(app, uid)[1] is True


def test_on_ne_devine_pas_le_mot_de_passe_sur_un_poste_ouvert(app, personne):
    client, uid, _ = personne
    for _ in range(5):
        _changer(client, actuel="au-hasard-encore")
    reponse = _changer(client)  # le bon, trop tard
    assert reponse.status_code == 400 and "Trop d" in reponse.get_data(as_text=True)
    assert _lire(app, uid)[1] is True
    # Le frein ne vaut que pour ce compte.
    autre, email = _compte(app, _role(app, "dashboard:view"))
    assert _changer(_client(app, email)).status_code == 302


def test_l_historique_le_note_sans_le_mot_de_passe(app, personne):
    from app.models import AuditLog
    client, _, email = personne
    _changer(client)
    with app.app_context():
        ligne = AuditLog.query.filter_by(action="user.password_self", cible=email).one()
        assert NOUVEAU not in (ligne.details or "")


def test_le_lien_est_dans_les_deux_interfaces(app, personne):
    client, _, _ = personne
    lien = 'href="/mon-mot-de-passe"'
    assert lien in client.get("/dashboard").get_data(as_text=True)
    client.post("/nouvelle-interface", data={"choix": "nouvelle"})
    assert lien in client.get("/toutes-les-pages").get_data(as_text=True)


def test_sans_etre_connecte_on_passe_par_la_connexion(app):
    assert app.test_client().get("/mon-mot-de-passe").status_code == 302
