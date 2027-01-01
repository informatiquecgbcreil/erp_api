"""« Commencez par ici » : un centre neuf choisit ses secteurs et avance pas à pas.

L'installateur Windows saute l'assistant : un centre recevait d'office les six
secteurs d'un autre, sans ville, et rien ne le lui disait. Et un centre déjà
en route ne doit, lui, rien voir changer.
"""
import html as h
import re
import uuid
from datetime import date, timedelta

import pytest

from test_nouvelle_interface_par_defaut import MDP, ROLES, _ouvrir, base_vierge, comptes_fermes_ensuite  # noqa: F401

pytestmark = pytest.mark.usefixtures("comptes_fermes_ensuite")
DIRECTION = "premiere@example.org"
REPONSES = {"ville": "Vierzon", "code_postal": "18100", "secteurs": ["Familles", "Jeunesse"], "qpv": "non"}


@pytest.fixture(autouse=True)
def sans_internet(monkeypatch):
    from app.services import territoire
    monkeypatch.setattr(territoire, "localiser_ville_siege", lambda ville, cp: {"lat": 47.22, "lon": 2.07})


@pytest.fixture()
def centre(base_vierge):  # noqa: F811
    """Un centre posé par l'installateur Windows, connecté en direction."""
    from app.services.modules import CATALOG
    from desktop.runtime import bootstrap_account
    bootstrap_account(base_vierge, {"admin_email": DIRECTION, "admin_name": "Nadia Test", "admin_password": MDP,
                                    "organization": "Centre neuf", "url": "http://127.0.0.1", "modules": list(CATALOG)})
    return base_vierge, _entrer(base_vierge, DIRECTION)


def _entrer(app, email):
    c = app.test_client()
    c.post("/", data={"email": email, "password": MDP})
    return c


def _lire(client, url="/aujourdhui"):
    r = client.get(url, follow_redirects=True)
    assert r.status_code == 200, url
    return h.unescape(r.get_data(as_text=True)).replace("\u00a0", " ")


def _message(app, filtre):
    from app.extensions import db
    with app.app_context():
        valeur = filtre()
        db.session.commit()
        return valeur


def _secteurs(app):
    from app.models import Secteur
    return _message(app, lambda: {s.label for s in Secteur.query})


def _un_atelier(jour):
    from app.extensions import db
    from app.models import AtelierActivite, SessionActivite
    a = AtelierActivite(nom="Cuisine du monde", secteur="Familles")
    db.session.add(a)
    db.session.flush()
    s = SessionActivite(atelier_id=a.id, secteur="Familles", date_session=jour, heure_debut="14:00", heure_fin="16:00")
    db.session.add(s)
    db.session.flush()
    return s.id


def _une_personne():
    from app.extensions import db
    from app.models import Participant
    p = Participant(nom="Petit", prenom="Lucienne", created_secteur="Familles")
    db.session.add(p)
    db.session.flush()
    return p.id


# ------------------------------------------------------------ le centre neuf

def test_un_centre_windows_choisit_ses_secteurs(centre):
    app, direction = centre
    from app.secteurs import bootstrap_secteurs_from_config
    _message(app, bootstrap_secteurs_from_config)  # ce que fait chaque démarrage du service
    assert _secteurs(app) == set()
    page = _lire(direction)
    assert "Bienvenue, Nadia" in page and "Étape 1 sur 5" in page and "S'entraîner d'abord" in page
    assert page.count("Choisissez d'abord vos secteurs.") == 2 and "Il faut d'abord un atelier" in page
    # Ouvert par le menu, le formulaire d'atelier ne laisse pas dans une impasse.
    assert "pas encore de secteur" in _lire(direction, "/activite/atelier/new")

    assert direction.post("/commencer/centre", data=REPONSES).status_code == 302
    _message(app, bootstrap_secteurs_from_config)
    assert _secteurs(app) == {"Familles", "Jeunesse"}
    page = _lire(direction)
    assert "Étape 2 sur 5" in page and "Vierzon, deux secteurs" in page and "Une étape faite" in page
    from app.models import InstanceSettings
    assert _message(app, lambda: InstanceSettings.query.one().territoire_sans_qpv) is True


@pytest.mark.parametrize("change,dit", [
    ({"ville": " "}, "Indiquez la ville"), ({"code_postal": "181"}, "cinq chiffres"),
    ({"secteurs": []}, "au moins un secteur"), ({"qpv": ""}, "Répondez à la question"),
])
def test_une_reponse_qui_manque_ne_garde_rien_et_ne_fait_rien_retaper(centre, change, dit):
    app, direction = centre
    r = direction.post("/commencer/centre", data={**REPONSES, "autres_secteurs": "Vie associative", **change})
    page = h.unescape(r.get_data(as_text=True))
    if change == {"secteurs": []}:  # le champ libre suffit
        assert r.status_code == 302 and _secteurs(app) == {"Vie associative"}
        return
    assert r.status_code == 400 and dit in page and "Vie associative" in page and _secteurs(app) == set()
    assert re.search(r'value="Jeunesse" checked', page) and not re.search(r'value="Animation globale" checked', page)


def test_sans_aucun_secteur_rien_n_est_enregistre(centre):
    app, direction = centre
    r = direction.post("/commencer/centre", data={**REPONSES, "secteurs": []})
    assert r.status_code == 400 and "au moins un secteur" in r.get_data(as_text=True)
    from app.models import InstanceSettings
    assert _message(app, lambda: InstanceSettings.query.one().territoire_ville) is None


def test_des_quartiers_prioritaires_menent_a_leur_liste(centre):
    _app, direction = centre
    r = direction.post("/commencer/centre", data={**REPONSES, "qpv": "oui"})
    assert r.headers["Location"].endswith("/quartiers/")
    # Le centre est présenté : ses secteurs se changent désormais là où les fiches suivent.
    assert direction.get("/commencer/centre").headers["Location"].endswith("/admin/instance")
    direction.post("/commencer/centre", data={**REPONSES, "secteurs": ["Santé"]})
    assert _secteurs(_app) == {"Familles", "Jeunesse"}


def test_du_premier_atelier_au_premier_appel(centre):
    app, direction = centre
    direction.post("/commencer/centre", data=REPONSES)
    direction.post("/commencer/equipe-plus-tard")
    page = _lire(direction)
    assert "Étape 3 sur 5" in page and "Passée. Vous pourrez y revenir." in page
    seance = _message(app, lambda: _un_atelier(date.today() + timedelta(days=3)))
    page = _lire(direction)
    assert "Étape 4 sur 5" in page and "Cuisine du monde" in page and "S'entraîner d'abord" not in page
    personne = _message(app, _une_personne)
    page = _lire(direction)
    assert "Étape 5 sur 5" in page and "Ouvrir la séance" in page and "L'appel se fait le jour même" in page

    from app.models import PresenceActivite, SessionActivite
    from app.extensions import db
    _message(app, lambda: setattr(db.session.get(SessionActivite, seance), "date_session", date.today()))
    assert "Faire l'appel" in _lire(direction)
    direction.post(f"/appel/{seance}/noter", data={"participant_id": personne, "etat": "present"})
    page = _lire(direction)
    assert "C'est parti" in page and "un présent" in page and "Retrouver l'accueil habituel" in page

    # Le lendemain, le guide s'en va tout seul ; il reste joignable.
    def hier():
        pr = PresenceActivite.query.one()
        pr.created_at -= timedelta(days=1)
    _message(app, hier)
    assert "ni-guide" not in _lire(direction)
    assert "Guide de démarrage" in _lire(direction, "/reglages")
    assert "Les cinq étapes" in _lire(direction, "/commencer")


def test_ranger_rend_l_accueil_et_previent_s_il_manque_un_secteur(centre):
    app, direction = centre
    page = h.unescape(direction.post("/commencer/ranger", follow_redirects=True).get_data(as_text=True))
    assert "ni-guide" not in page and "encore aucun secteur" in page
    from app.secteurs import bootstrap_secteurs_from_config
    _message(app, bootstrap_secteurs_from_config)
    assert _secteurs(app) == set()  # rangé ou non, rien n'est choisi à sa place
    page = _lire(direction, "/commencer")
    assert "Étape 1 sur 5" in page and "je connais déjà" not in page


def test_les_secteurs_d_office_d_une_ancienne_version_s_en_vont(centre):
    app, direction = centre
    from app.extensions import db
    from app.models import Secteur, User

    def comme_avant():
        for i, nom in enumerate(app.config["SECTEURS"]):
            db.session.add(Secteur(code=f"s{i}", label=nom, is_active=True))
        db.session.add(User(email="anim@example.org", nom="Anim", password_hash="x", secteur_assigne=app.config["SECTEURS"][0]))
    _message(app, comme_avant)
    page, garde = _lire(direction, "/commencer/centre"), app.config["SECTEURS"][0]
    assert re.search(rf'value="{garde}" checked disabled', page) and app.config["SECTEURS"][2] not in page
    direction.post("/commencer/centre", data={**REPONSES, "secteurs": ["Jeunesse"]})
    assert _secteurs(app) == {"Jeunesse", garde}  # celui qui sert reste, même décoché


def test_pendant_l_entrainement_les_etapes_attendent(centre):
    app, direction = centre
    direction.post("/commencer/centre", data=REPONSES)
    direction.post("/admin/entrainement", data={"action": "activer"})
    assert "ni-guide" not in _lire(direction) and "Guide de démarrage" not in _lire(direction, "/reglages")
    from app.services import mode_entrainement
    _message(app, lambda: setattr(mode_entrainement._reglages(), "entrainement_actif", False))


def test_un_outil_cache_n_est_pas_une_etape(centre):
    app, direction = centre
    import json
    from app.models import InstanceSettings
    from app.services.modules import module_enabled
    _message(app, lambda: setattr(InstanceSettings.query.one(), "enabled_modules_json", json.dumps(["presences"])))
    assert _message(app, lambda: module_enabled("presences"))
    page = _lire(direction)
    for lien in re.findall(r'<ol class="ni-guide__pas">(.*?)</ol>', page, re.S):
        for url in re.findall(r'href="([^"]+)"', lien):
            _lire(direction, url)


def test_l_assistant_coche_deja_la_premiere_etape(base_vierge):  # noqa: F811
    c = base_vierge.test_client()
    c.post("/setup/", data={"app_name": "Essai", "organization_name": "Essai", "admin_name": "Nadia", "admin_email": DIRECTION,
                            "admin_password": MDP, "territoire_ville": "Vierzon", "territoire_code_postal": "18100", "secteurs": "Familles"})
    page = _lire(_entrer(base_vierge, DIRECTION))
    assert "Étape 2 sur 5" in page and "Vierzon, un secteur" in page


# --------------------------------------------------- un centre déjà en route

def test_un_centre_en_route_ne_voit_rien(app, admin_client):
    admin_client.post("/nouvelle-interface", data={"choix": "nouvelle"})
    try:
        assert "ni-guide" not in _lire(admin_client)
        assert "Guide de démarrage" not in _lire(admin_client, "/reglages")
        assert admin_client.get("/commencer").headers["Location"].endswith("/dashboard")
        avant = _secteurs(app)
        admin_client.post("/commencer/centre", data={**REPONSES, "secteurs": ["Intrus"]})
        admin_client.post("/commencer/ranger")
        assert _secteurs(app) == avant
        from app.models import InstanceSettings
        assert _message(app, lambda: [r.guide_depart for r in InstanceSettings.query]) in ([], [None])
    finally:
        admin_client.post("/nouvelle-interface", data={"choix": "habituelle"})


def _migrer(installe, vide, entrainement=False):
    """La migration, sur une base d'avant réduite à ce qu'elle lit."""
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from importlib import util
    from pathlib import Path
    fichier = next((Path(__file__).parents[1] / "migrations/versions").glob("c8d2f5a7e1b4*.py"))
    spec = util.spec_from_file_location(f"m_{uuid.uuid4().hex}", fichier)
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    moteur = sa.create_engine("sqlite://")
    with moteur.begin() as cx:
        for sql in ('CREATE TABLE "user" (id INTEGER)', "CREATE TABLE participant (id INTEGER)",
                    "CREATE TABLE instance_settings (id INTEGER, entrainement_actif BOOLEAN)",
                    "CREATE TABLE user_dashboard_preference (id INTEGER)",
                    f"INSERT INTO instance_settings VALUES (1, {int(entrainement)})", "INSERT INTO user_dashboard_preference VALUES (1)"):
            cx.execute(sa.text(sql))
        if installe:
            cx.execute(sa.text('INSERT INTO "user" VALUES (1)'))
        if not vide:
            cx.execute(sa.text("INSERT INTO participant VALUES (1)"))
        with Operations.context(MigrationContext.configure(cx)):
            module.upgrade()
            etat = cx.execute(sa.text("SELECT guide_depart FROM instance_settings")).scalar()
            cx.execute(sa.text("UPDATE instance_settings SET guide_depart = NULL"))
            module.upgrade()  # rejouée, elle ne rouvre rien
            assert cx.execute(sa.text("SELECT guide_depart FROM instance_settings")).scalar() is None
            assert cx.execute(sa.text("SELECT guide FROM user_dashboard_preference")).scalar() is None
            module.downgrade()
            module.downgrade()
    return etat


@pytest.mark.parametrize("cas,attendu", [
    ({"installe": True, "vide": False}, None), ({"installe": False, "vide": True}, None),
    ({"installe": True, "vide": True}, "ouvert"), ({"installe": True, "vide": False, "entrainement": True}, "ouvert"),
])
def test_la_mise_a_jour_n_ouvre_le_guide_qu_a_un_centre_vide(cas, attendu):
    assert _migrer(**cas) == attendu


# ---------------------------------------------------- une personne qui arrive

@pytest.mark.parametrize("role", ROLES)
def test_chaque_metier_a_ses_gestes_et_ils_menent_quelque_part(app, admin_client, role):
    client, _email = _ouvrir(app, admin_client, role)
    page = _lire(client)
    assert "Bienvenue, Compte" in page and "Trois gestes pour commencer" in page
    gestes = re.findall(r'action="/commencer/geste/([a-z]+)"', page)
    for cle in dict.fromkeys(gestes):
        r = client.post(f"/commencer/geste/{cle}")
        assert r.status_code == 302, cle
        _lire(client, r.headers["Location"].split("#")[0])
    if role in ("responsable_secteur", "animateur", "accueil"):
        assert "Faire votre premier appel" in page and "Geste 3 sur 3" in _lire(client)
    else:  # l'appel n'est pas leur métier : il ne doit pas les retenir
        assert "Faire votre premier appel" not in page and "À vous de jouer" in _lire(client)
    client.post("/commencer/ranger")
    assert "ni-guide" not in _lire(client)
    client.post("/commencer/geste/confort")
    assert "ni-guide" not in _lire(client)  # rangé pour de bon


def test_l_appel_se_coche_quand_il_est_fait(app, admin_client):
    client, _email = _ouvrir(app, admin_client, "animateur")
    assert client.post("/commencer/geste/appel").status_code == 404
    assert client.post("/commencer/geste/inconnu").status_code == 404
    client.post("/commencer/geste/confort")
    client.post("/commencer/geste/ateliers")
    from app.extensions import db
    from app.models import AtelierActivite, Participant, SessionActivite

    def preparer():
        suffixe = uuid.uuid4().hex[:6]
        a, p = AtelierActivite(nom=f"Guide {suffixe}", secteur="Numérique"), Participant(nom=f"Guide{suffixe}", prenom="Ana", created_secteur="Numérique")
        db.session.add_all([a, p])
        db.session.flush()
        s = SessionActivite(atelier_id=a.id, secteur="Numérique", date_session=date.today(), heure_debut="09:00", heure_fin="10:00")
        db.session.add(s)
        db.session.flush()
        return s.id, p.id
    seance, personne = _message(app, preparer)
    client.post(f"/appel/{seance}/noter", data={"participant_id": personne, "etat": "present"})
    assert "À vous de jouer" in _lire(client)


def test_le_guide_du_centre_reste_a_la_direction(centre):
    app, direction = centre
    direction.post("/commencer/centre", data=REPONSES)
    animateur, _ = _ouvrir(app, direction, "animateur")
    assert "Trois gestes" in _lire(animateur) and "Les cinq étapes" not in _lire(animateur)
    assert animateur.get("/commencer").status_code == 403 and animateur.get("/commencer/centre").status_code == 403
    assert animateur.post("/commencer/equipe-plus-tard").status_code == 403
    animateur.post("/commencer/ranger")
    assert "Les cinq étapes" in _lire(direction)  # elle n'a rangé que le sien


def test_un_guide_en_panne_laisse_l_accueil(app, admin_client, monkeypatch):
    client, _email = _ouvrir(app, admin_client, "animateur")
    from app.nouvelle_interface import guide
    monkeypatch.setattr(guide, "_mes_gestes", lambda: 1 / 0)
    assert "ni-guide" not in _lire(client)
