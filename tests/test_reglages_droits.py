"""Les droits en trois niveaux. Aucun droit ne doit bouger sans qu'on l'ait choisi."""
import uuid

import pytest
from test_nouvelle_interface import _client_droits, _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_finances import _lire, _vu
from test_verrou_comptes import _compte, _role

import app.nouvelle_interface.ateliers  # noqa: F401 — en premier, comme au démarrage : « accueil » et lui se citent
from app.nouvelle_interface import reglages_droits as rd
from app.rbac import DEFAULT_PERMS, HIDDEN_LEGACY_PERMS, PERM_EQUIVALENTS, ROLE_TEMPLATES

pytestmark = pytest.mark.usefixtures("comptes_fermes_ensuite")


@pytest.fixture(scope="module")
def direction(app):
    return _essayer(app, "direction")[0]


def _codes(app, code):
    from app.models import Role
    with app.app_context():
        return rd.codes_de(Role.query.filter_by(code=code).one())


# --------------------------------------------------------------- le classement

def test_chaque_droit_a_sa_place_une_seule_fois():
    """Un droit ajouté à l'application doit être rangé ici, sinon personne ne le verrait changer."""
    places = [c for d in rd.DOMAINES for part in (d.voir, d.modifier, d.voir_aussi, d.modifier_aussi, d.delicat, d.portee) for c in part]
    places += list(rd.A_PART)
    connus = {c for c, _ in DEFAULT_PERMS}
    assert len(places) == len(set(places)), sorted({c for c in places if places.count(c) > 1})
    oublies = connus - set(places) - set(HIDDEN_LEGACY_PERMS) - set(PERM_EQUIVALENTS)
    assert not oublies, f"À ranger dans reglages_droits.py : {sorted(oublies)}"
    assert not set(places) - connus, sorted(set(places) - connus)


@pytest.mark.parametrize("role", sorted(ROLE_TEMPLATES))
def test_remettre_le_meme_niveau_ne_change_rien(role):
    codes = set(ROLE_TEMPLATES[role]["perms"])
    for d in rd.DOMAINES:
        assert rd.poser(d, codes, rd.niveau(d, codes)) == codes, (role, d.cle)


@pytest.mark.parametrize("role", sorted(ROLE_TEMPLATES))
@pytest.mark.parametrize("d", rd.DOMAINES, ids=lambda d: d.cle)
def test_chaque_niveau_donne_ce_qu_il_annonce_et_rien_d_autre(role, d):
    codes = set(ROLE_TEMPLATES[role]["perms"])
    for choix in (rd.RIEN, rd.VOIR, rd.MODIFIER):
        apres = rd.poser(d, codes, choix)
        assert rd.niveau(d, apres) == choix, (role, d.cle, choix)
        assert apres - d.tout == codes - d.tout, "un autre domaine a bougé"
        # Les gestes délicats ne se donnent jamais d'ici.
        assert not (apres - codes) & (d.delicat | d.portee)
        if choix != rd.MODIFIER and choix != rd.niveau(d, codes):
            assert not apres & (d.modifier | d.modifier_aussi | d.delicat)


def test_modifier_garde_ce_qui_etait_deja_donne():
    d = rd.PAR_CLE["personnes"]
    codes = {"participants:view", "participants:delete"}
    assert rd.niveau(d, codes) == rd.MESURE
    assert rd.poser(d, codes, rd.MODIFIER) == codes | {"participants:edit"}
    assert "participants:delete" not in rd.poser(d, codes, rd.VOIR)


def test_un_droit_isole_est_sur_mesure_et_se_dit_en_clair():
    d = rd.PAR_CLE["partenaires"]
    codes = {"partenaires:view", "partenaires:orienter"}
    assert rd.niveau(d, codes) == rd.MESURE and rd.precisions(d, codes).startswith("Voir, et aussi : ")
    assert rd.poser(d, codes, rd.MESURE) == codes


# --------------------------------------------------------------------- l'écran

def _niveaux(app, code, **choix):
    codes = _codes(app, code)
    return {f"d_{d.cle}": choix.get(d.cle, rd.niveau(d, codes)) for d in rd.DOMAINES}


def test_changer_un_domaine_ne_touche_que_lui(app, direction):
    from app.models import AuditLog
    code = _role(app, "dashboard:view", "participants:view", "salles:view", "salles:reserver", "partenaires:view")
    part = _lire(direction.post(f"/reglages/droits/{code}/relire", data=_niveaux(app, code, personnes="modifier")))
    assert "pourra voir et modifier les fiches des personnes." in part and "Un changement à enregistrer" in part
    assert _codes(app, code) == {"dashboard:view", "participants:view", "salles:view", "salles:reserver", "partenaires:view"}
    assert direction.post(f"/reglages/droits/{code}/enregistrer", data=_niveaux(app, code, personnes="modifier")).status_code == 302
    assert _codes(app, code) == {"dashboard:view", "participants:view", "participants:edit", "salles:view", "salles:reserver", "partenaires:view"}
    with app.app_context():
        assert AuditLog.query.filter_by(action="role.perms", cible=code).count() == 1


def test_enregistrer_sans_rien_changer_ne_laisse_pas_de_trace(app, direction):
    from app.models import AuditLog
    code = _role(app, "participants:view", "partenaires:view", "partenaires:orienter", "depenses:view")
    avant = _codes(app, code)
    direction.post(f"/reglages/droits/{code}/enregistrer", data=_niveaux(app, code))
    assert _codes(app, code) == avant
    with app.app_context():
        assert AuditLog.query.filter_by(action="role.perms", cible=code).count() == 0


def test_un_formulaire_incomplet_ou_invente_ne_retire_rien(app, direction):
    code = _role(app, "participants:view", "salles:view")
    direction.post(f"/reglages/droits/{code}/enregistrer", data={"d_salles": "tout", "d_inconnu": "rien"})
    assert _codes(app, code) == {"participants:view", "salles:view"}


def test_le_menu_montre_est_celui_de_la_personne(app, direction):
    """« Son menu, avec ces droits » : le même que celui que verra vraiment cette personne."""
    import re

    from test_nouvelle_interface import _entrees, _texte
    codes = ("dashboard:view", "statsimpact:view", "salles:view", "partenaires:view")
    code = _role(app, *codes)
    page = _lire(direction.get(f"/admin/droits?metier={code}"))
    montre = re.findall(r"<li>(.*?)</li>", page.split('class="ni-son-menu"')[1].split("</ul>")[0])
    assert montre == _entrees(_texte(_client_droits(app, *codes).get("/aujourdhui")))


def test_les_salaires_et_les_acces_ne_bougent_pas_d_ici(app, direction):
    from app.models import Role
    with app.app_context():
        role = Role.query.filter_by(code="direction").one()
        a_part = rd.codes_de(role) & (rd.SALAIRES | rd.ACCES | rd.EQUIPE)
        tout_ferme = set(rd.voulus(role, {f"d_{d.cle}": "rien" for d in rd.DOMAINES}))
    assert tout_ferme & (rd.SALAIRES | rd.ACCES | rd.EQUIPE) == a_part and a_part


def test_revenir_aux_droits_de_depart_se_propose_avant_de_s_enregistrer(app, direction):
    from app.extensions import db
    from app.models import Permission, Role
    depart = set(ROLE_TEMPLATES["accueil"]["perms"])
    with app.app_context():
        role = Role.query.filter_by(code="accueil").one()
        avant = rd.codes_de(role)
        role.permissions = Permission.query.filter(Permission.code.in_({"dashboard:view"})).all()
        db.session.commit()
    try:
        page = _lire(direction.get("/admin/droits?metier=accueil&depart=1"))
        assert "Rien n'est encore enregistré." in _vu(page) and _codes(app, "accueil") == {"dashboard:view"}
        direction.post("/reglages/droits/accueil/enregistrer", data={"depart": "1"})
        assert _codes(app, "accueil") == depart
    finally:
        with app.app_context():
            Role.query.filter_by(code="accueil").one().permissions = Permission.query.filter(Permission.code.in_(avant)).all()
            db.session.commit()


def test_creer_un_metier_ne_copie_ni_les_acces_ni_les_salaires_verrouilles(app):
    client = _client_droits(app, "admin:rbac", "admin:users")
    _compte(app, "direction")  # quelqu'un gère déjà les salaires
    nom = f"Médiation {uuid.uuid4().hex[:6]}"
    r = client.post("/reglages/droits/creer", data={"nom": nom, "modele": "direction"})
    assert r.status_code == 302
    codes = _codes(app, r.headers["Location"].split("metier=")[1])
    assert "participants:view" in codes and not codes & (rd.ACCES | rd.SALAIRES)
    page = _lire(client.post("/reglages/droits/creer", data={"nom": nom.upper(), "modele": "accueil"}), 400)
    assert "Un métier porte déjà ce nom." in _vu(page)


def test_sans_script_on_voit_ce_qui_changerait_sans_enregistrer(app, direction):
    code = _role(app, "participants:view")
    page = _lire(direction.post(f"/reglages/droits/{code}/enregistrer", data=_niveaux(app, code, salles="voir") | {"voir_avant": "1"}))
    assert "pourra voir les salles, sans modifier." in _vu(page) and _codes(app, code) == {"participants:view"}


def test_reserve_a_qui_gere_les_droits(app):
    client = _client_droits(app, "admin:users")
    for url in ("/admin/droits", "/admin/instance", "/admin/sauvegardes", "/admin/notifications", "/admin/journal"):
        assert client.get(url).status_code == 403, url
    code = _role(app, "participants:view")
    assert client.post(f"/reglages/droits/{code}/enregistrer", data={"d_personnes": "modifier"}).status_code == 403
    for url in ("creer",):
        assert client.post(f"/reglages/droits/{url}", data={"nom": "x", "modele": "accueil"}).status_code == 403
