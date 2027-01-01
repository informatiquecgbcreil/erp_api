"""Un compte neuf arrive dans la nouvelle interface ; les autres gardent la leur.

Un centre qui installe l'application tombait sur l'ancienne, avec ses dizaines
de menus. Mais une équipe en place ne doit pas changer d'écran à une mise à jour.
"""
import html as h
import re
import uuid
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
MDP = "un-mot-de-passe-solide-42"
ROLES = ["direction", "finance", "responsable_secteur", "animateur", "accueil", "assistant_direction", "admin_tech"]


@pytest.fixture(scope="module", autouse=True)
def comptes_fermes_ensuite(app):
    """Un compte « direction » oublié actif fausserait le garde-fou du dernier administrateur."""
    from app.extensions import db
    from app.models import User
    with app.app_context():
        avant = {i for (i,) in db.session.query(User.id)}
    yield
    with app.app_context():
        for u in User.query.filter(User.id.notin_(avant)):
            u.actif = False
        db.session.commit()


@pytest.fixture()
def base_vierge():
    """Une base à soi : « fresh_app » garde les comptes des tests précédents."""
    import conftest
    nom = f"defaut_{uuid.uuid4().hex[:8]}.db"
    app = conftest._create_app(nom)
    yield app
    with app.app_context():
        from app.extensions import db
        db.session.remove()
        db.engine.dispose()
    if conftest._SUR_POSTGRES:
        conftest._supprimer_base(nom.removesuffix(".db"))


def _interface(app, email):
    from app.models import User
    with app.app_context():
        pref = User.query.filter_by(email=email).one().dashboard_pref
        return pref.interface if pref else None


def _ouvrir(app, admin_client, role):
    """La direction ouvre un compte depuis l'écran ; la personne s'y connecte."""
    email = f"{role}-{uuid.uuid4().hex[:8]}@example.org"
    admin_client.post("/admin/users", data={"email": email, "nom": "Compte neuf", "password": MDP, "role": role,
                                           "secteur_assigne": "Numérique"})
    c = app.test_client()
    c.post("/", data={"email": email, "password": MDP})
    return c, email


def _page(client, url):
    r = client.get(url, follow_redirects=True)
    assert r.status_code == 200, url
    return h.unescape(r.get_data(as_text=True))


@pytest.mark.parametrize("role", ROLES)
def test_le_premier_ecran_est_celui_de_son_metier(app, admin_client, role):
    client, email = _ouvrir(app, admin_client, role)
    assert _interface(app, email) == "nouvelle"
    page = _page(client, "/dashboard")
    assert 'data-interface="nouvelle"' in page and '<header class="topbar">' not in page
    # Chaque entrée de son menu s'ouvre : c'est tout ce qu'un nouveau voit.
    menu = re.search(r'<ul class="ni-menu__entrees">(.*?)</ul>', page, re.S)[1]
    liens = re.findall(r'href="([^"]+)"', menu)
    assert liens
    for lien in liens:
        assert 'data-interface="nouvelle"' in _page(client, lien)


def test_il_peut_prendre_l_ancienne_et_la_garder(app, admin_client):
    client, email = _ouvrir(app, admin_client, "animateur")
    client.post("/nouvelle-interface", data={"choix": "habituelle"})
    assert _interface(app, email) is None
    assert '<header class="topbar">' in _page(client, "/dashboard")
    # Se reconnecter ne le ramène pas de force dans la nouvelle.
    encore = app.test_client()
    encore.post("/", data={"email": email, "password": MDP})
    assert '<header class="topbar">' in _page(encore, "/dashboard")


def test_un_compte_d_avant_garde_son_ecran(app, admin_client):
    """Comptes d'avant la mise à jour : sans préférence, ou avec une préférence vide."""
    from app.extensions import db
    from app.models import Role, User, UserDashboardPreference
    for avec_preference in (False, True):
        email = f"ancien-{uuid.uuid4().hex[:8]}@example.org"
        with app.app_context():
            u = User(email=email, nom="Compte ancien")
            u.set_password(MDP)
            u.roles.append(Role.query.filter_by(code="animateur").one())
            if avec_preference:
                u.dashboard_pref = UserDashboardPreference(ui_mode="expert")
            db.session.add(u)
            db.session.commit()
            uid = u.id
        # Ni une connexion, ni une modification de sa fiche n'y changent rien.
        admin_client.post(f"/reglages/comptes/{uid}/enregistrer", data={"nom": "Renommé", "metier": "accueil", "secteur": "Numérique"})
        client = app.test_client()
        client.post("/", data={"email": email, "password": MDP})
        page = _page(client, "/dashboard")
        assert '<header class="topbar">' in page and "Passer à la nouvelle interface" in page
        assert _interface(app, email) is None


def test_l_assistant_de_premier_demarrage(base_vierge, monkeypatch):
    from app.services import territoire
    monkeypatch.setattr(territoire, "localiser_ville_siege", lambda ville, cp: None)
    c = base_vierge.test_client()
    c.post("/setup/", data={"app_name": "App", "organization_name": "Centre", "admin_name": "Premier", "admin_email": "premier@example.org",
                            "admin_password": MDP, "territoire_ville": "Vierzon", "territoire_code_postal": "18100",
                            "secteurs": "Animation globale"})
    c.post("/", data={"email": "premier@example.org", "password": MDP})
    assert 'data-interface="nouvelle"' in _page(c, "/dashboard")


def test_l_installateur_windows(base_vierge):
    from desktop.runtime import bootstrap_account
    c = {"admin_email": "poste@example.org", "admin_name": "Poste", "admin_password": MDP, "organization": "Centre",
         "url": "https://centre.local", "modules": []}
    bootstrap_account(base_vierge, c)
    assert _interface(base_vierge, "poste@example.org") == "nouvelle"
    # Une mise à jour repasse par ici : elle ne touche à aucun compte en place.
    client = base_vierge.test_client()
    client.post("/", data={"email": "poste@example.org", "password": MDP})
    client.post("/nouvelle-interface", data={"choix": "habituelle"})
    bootstrap_account(base_vierge, c)
    assert _interface(base_vierge, "poste@example.org") is None


def test_aucune_creation_de_compte_n_est_oubliee():
    """Un cinquième endroit qui créerait un compte l'ouvrirait sur l'ancienne."""
    oublis = []
    for dossier in ("app", "desktop", "bootstrap_user.py"):
        chemin = RACINE / dossier
        for f in ([chemin] if chemin.is_file() else chemin.rglob("*.py")):
            code = f.read_text(encoding="utf-8")
            if re.search(r"(?<![\w.])User\(\s*email=", code) and "pour_un_nouveau_compte" not in code:
                oublis.append(str(f.relative_to(RACINE)))
    assert not oublis, oublis
