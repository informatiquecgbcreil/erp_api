"""« Pour qui est ce bilan ? » : une porte, et derrière elle que des pages ouvertes.

L'ancien sommaire proposait des liens selon un droit voisin : on cliquait, on
tombait sur « accès refusé ».
"""
import html as h
import re
import uuid

import pytest
from test_selecteur_ateliers import _client_role

PORTE = "/bilans-hub"
ROLES = ["animateur", "responsable_secteur", "direction", "finance"]
#: Tout ce que l'ancien sommaire permettait d'ouvrir : rien ne doit disparaître.
ANCIENS = ["/direction/pilotage", "/direction/comite-pilotage", "/journal-metier", "/documents", "/qualite/bilans",
           "/bilans/assistant-financeur", "/qualite-donnees", "/stats-impact/dashboard", "/bilans/senacs", "/bilan",
           "/bilan/export.xlsx", "/bilans/lourds", "/bilans/financeurs", "/bilans/secteur", "/bilans/subvention",
           "/bilans/qualite", "/suivi-rappels", "/questionnaires", "/transitions"]


@pytest.fixture(scope="module", autouse=True)
def comptes_fermes_ensuite(app):
    """Un compte « direction » oublié actif compte comme administrateur : le
    garde-fou du « dernier administrateur », testé ailleurs, ne jouerait plus."""
    from app.extensions import db
    from app.models import User
    with app.app_context():
        avant = {i for (i,) in db.session.query(User.id)}
    yield
    with app.app_context():
        for u in User.query.filter(User.id.notin_(avant)):
            u.actif = False
        db.session.commit()


def _page(client, url=PORTE):
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code)
    return h.unescape(r.get_data(as_text=True)).split('<div class="porte">')[1]


def _liens(page):
    return list(dict.fromkeys(re.findall(r'href="(/[^"]*)"', page.split("Code source")[0])))


@pytest.mark.parametrize("role", ROLES)
def test_aucun_lien_ne_repond_acces_refuse(app, role):
    client, _ = _client_role(app, role, "Numérique")
    r = client.get(PORTE)
    if r.status_code == 403:
        pytest.skip(f"{role} n'a aucun bilan")
    liens = _liens(_page(client))
    assert liens
    for url in liens:
        rep = client.get(url, follow_redirects=True)
        assert rep.status_code == 200, (role, url, rep.status_code)
        if "text/html" in (rep.content_type or ""):
            assert "Accès réservé" not in rep.get_data(as_text=True), (role, url)


DROITS_SEULS = ["stats:view", "statsimpact:view", "bilans:view", "subventions:view", "dashboard:view",
                "questionnaires:view", "transitions:view", "pedagogie:view", "participants:view", "partenaires:view",
                "quartiers:view", "rh:view"]


def _client_droits(app, *codes):
    suf = uuid.uuid4().hex[:8]
    with app.app_context():
        from app.extensions import db
        from app.models import Permission, Role, User
        role = Role(code=f"porte_{suf}", label=f"Porte {suf}")
        role.permissions = Permission.query.filter(Permission.code.in_(codes)).all()
        assert len(role.permissions) == len(codes)
        u = User(email=f"porte-{suf}@example.invalid", nom="Porte", secteur_assigne="Numérique")
        u.set_password("test-porte-bilans")
        u.roles = [role]
        db.session.add_all([role, u])
        db.session.commit()
    c = app.test_client()
    c.post("/", data={"email": f"porte-{suf}@example.invalid", "password": "test-porte-bilans"})
    return c


@pytest.mark.parametrize("droit", DROITS_SEULS)
def test_un_seul_droit_ouvre_la_porte_sans_lien_refuse(app, droit):
    """Un rôle sur mesure n'a parfois qu'un droit : c'est là que les liens cassaient."""
    client = _client_droits(app, droit)
    liens = _liens(_page(client))
    assert liens
    refus = [(u, r.status_code) for u in liens
             for r in [client.get(u, follow_redirects=True)]
             if r.status_code != 200 or ("text/html" in (r.content_type or "") and "Accès réservé" in r.get_data(as_text=True))]
    assert refus == []


def test_les_raccourcis_de_l_accueil_menent_a_la_porte(app):
    """« Voir les bilans » et le parcours exigeaient en réalité le droit subventions."""
    from app.services import dashboard_customization, guides, poste_travail
    for module in (dashboard_customization, guides, poste_travail):
        source = open(module.__file__, encoding="utf-8").read()
        assert "main.stats_bilans" not in source and "main.hub_bilans" in source
    accueil = _client_droits(app, "dashboard:view", "stats:view", "bilans:view").get("/dashboard").get_data(as_text=True)
    assert 'href="/stats-bilans"' not in accueil


def test_rien_ne_disparait_de_l_ancien_sommaire(admin_client):
    chemins = {u.split("?")[0].rstrip("/") for u in _liens(_page(admin_client))}
    assert [a for a in ANCIENS if a not in chemins] == []


def test_les_destinataires_dans_l_ordre(admin_client):
    page = _page(admin_client)
    assert re.findall(r'<section class="card" id="(\w+)"', page) == ["caf", "financeur", "ca", "equipe", "verifier"]
    assert "/bilans/senacs?annee=" in page.split('id="financeur"')[0]


def test_un_animateur_trouve_la_porte_et_pas_de_carte_vide(app):
    client, _ = _client_role(app, "animateur", "Numérique")
    menu = client.get("/dashboard").get_data(as_text=True).split("<main")[0]
    assert 'href="/bilans-hub"' in menu
    page = _page(client)
    # Il n'a aucun bilan pour la CAF : la carte n'est pas proposée, mais ses
    # liens utiles restent, plus bas.
    assert 'id="caf"' not in page and 'id="financeur"' in page
    assert "/orientations" in page.split("<details")[1]


def test_l_annee_choisie_suit_partout(app, admin_client):
    page = _page(admin_client, f"{PORTE}?year=2024")
    assert '<option value="2024" selected>' in page
    dates = {m for u in _liens(page) for m in re.findall(r"(?:year|annee|du|au|date_from|date_to)=(\d{4})", u)}
    assert dates == {"2024"}
    # Une année illisible ne casse rien.
    assert admin_client.get(f"{PORTE}?year=bientot").status_code == 200


def test_le_menu_n_est_plus_bloque_sur_une_annee(admin_client):
    page = admin_client.get(PORTE).get_data(as_text=True)
    assert "/bilans/lourds?year=2026" not in page.split('<div class="porte">')[0]


def test_sans_aucun_droit_la_porte_reste_fermee(app, client):
    assert client.get(PORTE).status_code in (302, 401)
    suf = uuid.uuid4().hex[:6]
    with app.app_context():
        from app.extensions import db
        from app.models import User
        u = User(email=f"vide-{suf}@example.invalid", nom="Sans droit")
        u.set_password("test-porte-bilans")
        db.session.add(u)
        db.session.commit()
    c = app.test_client()
    c.post("/", data={"email": f"vide-{suf}@example.invalid", "password": "test-porte-bilans"})
    assert c.get(PORTE).status_code == 403


def test_un_module_desactive_retire_ses_documents(app, admin_client, monkeypatch):
    from app.services import bilans_destinataires as bd
    monkeypatch.setattr(bd, "url_enabled", lambda url: "/pedagogie/" not in url)
    assert "/pedagogie/bilan" not in _page(admin_client)
