"""« Travailler hors du centre » : reconnaître le VPN sans rien ouvrir, et fermer
un compte quand un portable disparaît.

Deux règles du centre : un portable personnel est déconseillé, jamais refusé ;
l'administrateur technique s'occupe des portables volés, même celui de la
direction, sans rien gagner sur les salaires ni sur les mots de passe.
"""
import datetime as dt
import re
import uuid

import pytest
from test_nouvelle_interface import _client_droits, _essayer, _texte, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_finances import _lire, _vu
from test_verrou_comptes import MDP, _client, _compte

pytestmark = pytest.mark.usefixtures("comptes_fermes_ensuite", "reseau")
MOT_DE_PASSE = re.compile(r'ni-carton__mdp">([a-z]+-[a-z]+-[a-z]+-\d\d)<')
ICI, WIREGUARD, TAILSCALE = "192.168.1.20", "10.8.0.1", "100.101.102.103"


@pytest.fixture()
def reseau(app, monkeypatch):
    """Un serveur du centre, joignable aussi par WireGuard et par Tailscale."""
    from app.extensions import db
    from app.models import InstanceSettings
    from app.services import acces_dehors

    def regler(*hotes):
        monkeypatch.setitem(app.config, "TRUSTED_HOSTS", ["127.0.0.1", "localhost", "serveur", ICI, *hotes])
    monkeypatch.setitem(app.config, "PUBLIC_BASE_URL", f"https://{ICI}:8443")
    monkeypatch.setitem(app.config, "ADRESSE_LOCALE", ICI)
    monkeypatch.setattr(acces_dehors, "de_la_machine", lambda: {ICI})
    regler(WIREGUARD, TAILSCALE)
    with app.app_context():
        ligne = InstanceSettings.query.first()
        avant = ligne.adresse_vpn if ligne else None
    yield regler
    with app.app_context():
        ligne = InstanceSettings.query.first()
        if ligne:
            ligne.adresse_vpn = avant
            db.session.commit()


@pytest.fixture(scope="module")
def technique(app):
    return _essayer(app, "admin_tech")[0]


@pytest.fixture(autouse=True)
def memoire_vide():
    from app.services import acces_dehors
    acces_dehors._vues.clear()


def _choisir(app, adresse):
    from app.extensions import db
    from app.models import InstanceSettings
    with app.app_context():
        ligne = InstanceSettings.query.first()
        if ligne is None:
            ligne = InstanceSettings()
            db.session.add(ligne)
        ligne.adresse_vpn = adresse
        db.session.commit()


def _ligne(app, uid):
    from app.extensions import db
    from app.models import AccesDehors
    with app.app_context():
        e = db.session.get(AccesDehors, uid)
        return e and (e.premiere_le, e.derniere_le, e.perdu_le)


def _u(app, uid):
    from app.extensions import db
    from app.models import User
    with app.app_context():
        u = db.session.get(User, uid)
        return {"actif": u.actif, "ancien_mdp": u.check_password(MDP), "provisoire": u.mdp_provisoire, "nom": u.nom}


def _entrer(client, ip, chemin="/mon-mot-de-passe"):
    return client.get(chemin, environ_overrides={"REMOTE_ADDR": ip})


def _ouverte_ce_matin(client):
    """La session du portable date d'avant le vol : les tests vont plus vite qu'une seconde."""
    from app.services.sessions_securite import CLE_DEBUT
    with client.session_transaction() as s:
        s[CLE_DEBUT] -= 3600


def _une_minute_plus_tard(app, uid):
    from app.extensions import db
    from app.models import User
    with app.app_context():
        db.session.get(User, uid).sessions_coupees_le -= dt.timedelta(minutes=1)
        db.session.commit()


# ------------------------------------------------- juger une adresse, sans deviner

@pytest.mark.parametrize("texte, attendu", [
    ("10.8.0.1", "10.8.0.1"), (" https://10.8.0.1:8443/ ", "10.8.0.1"), ("172.20.0.4", "172.20.0.4"),
    ("100.101.102.103", "100.101.102.103"), ("192.168.27.64", "192.168.27.64")])
def test_une_adresse_privee_convient(app, texte, attendu):
    from app.services import acces_dehors
    with app.test_request_context("/"):
        assert acces_dehors.juger(texte) == (attendu, "")


@pytest.mark.parametrize("texte, mot", [
    ("86.12.4.9", "visible depuis Internet"), ("172.32.0.1", "visible depuis Internet"), ("100.128.0.1", "visible depuis Internet"),
    ("10.8.0", "quatre nombres"), ("", "quatre nombres"), ("serveur", "quatre nombres"), ("10.8.0.300", "quatre nombres"),
    ("127.0.0.1", "ne désigne pas"), ("0.0.0.0", "ne désigne pas"), ("169.254.3.3", "ne désigne pas"),
    (ICI, "pas seulement sur la box"), ("192.168.1.77", "dans le réseau du centre")])
def test_les_autres_sont_refusees_avec_la_raison(app, texte, mot):
    from app.services import acces_dehors
    with app.test_request_context("/"):
        adresse, pourquoi = acces_dehors.juger(texte)
    assert adresse is None and mot in pourquoi


def test_l_adresse_publique_peut_etre_celle_du_vpn(app, monkeypatch):
    from app.services import acces_dehors
    monkeypatch.setitem(app.config, "PUBLIC_BASE_URL", f"https://{WIREGUARD}:8443")
    with app.test_request_context("/"):
        assert acces_dehors.juger(WIREGUARD) == (WIREGUARD, "")


# ------------------------------------------------- qui est entré par le VPN

def test_un_portable_entre_par_tailscale(app):
    uid, email = _compte(app, "animateur")
    _entrer(_client(app, email), "100.90.1.2")
    premiere, derniere, perdu = _ligne(app, uid)
    assert premiere == derniere and perdu is None


def test_wireguard_compte_une_fois_l_adresse_indiquee(app):
    """Un « autre réseau » déclaré (une annexe câblée) n'est pas forcément un VPN :
    tant que personne ne l'a dit, toute l'annexe ne passe pas pour des portables."""
    uid, email = _compte(app, "animateur")
    client = _client(app, email)
    _choisir(app, None)
    _entrer(client, "10.8.0.2")
    assert _ligne(app, uid) is None
    from app.services import acces_dehors
    acces_dehors._vues.clear()
    _choisir(app, WIREGUARD)
    _entrer(client, "10.8.0.2")
    assert _ligne(app, uid) is not None


@pytest.mark.parametrize("ip", ["192.168.1.30", "127.0.0.1", TAILSCALE, WIREGUARD, ICI, "10.44.0.2", "86.12.4.9"])
def test_le_centre_et_le_serveur_ne_sont_pas_des_portables(app, ip):
    _choisir(app, WIREGUARD)
    uid, email = _compte(app, "animateur")
    _entrer(_client(app, email), ip)
    assert _ligne(app, uid) is None


def test_une_adresse_retiree_du_serveur_ne_compte_plus(app, reseau):
    _choisir(app, WIREGUARD)
    reseau()
    uid, email = _compte(app, "animateur")
    for ip in ("100.90.1.2", "10.8.0.2"):
        _entrer(_client(app, email), ip)
    assert _ligne(app, uid) is None


def test_on_ne_garde_ni_l_adresse_ni_la_liste_des_visites():
    from app.models import AccesDehors
    assert {c.name for c in AccesDehors.__table__.columns} == {"user_id", "premiere_le", "derniere_le", "perdu_le"}


def test_une_base_sans_la_table_laisse_travailler(app, monkeypatch):
    from app.services import acces_dehors

    def casse():
        raise RuntimeError("table absente")
    monkeypatch.setattr(acces_dehors, "par_le_vpn", casse)
    _uid, email = _compte(app, "animateur")
    assert _entrer(_client(app, email), "100.90.1.2").status_code == 200


# ------------------------------------------------- les écrans

def test_d_abord_dire_quand_une_feuille_suffit(technique):
    page = _vu(_lire(technique.get("/reglages/dehors")))
    assert "Une feuille suffit" in page and "Préparer l'accès, pas à pas" not in page
    page = _vu(_lire(technique.get("/reglages/dehors?besoin=annexe")))
    assert "Un tunnel privé, réservé à vos portables" in page and "J'ai déjà un VPN" in page


def test_un_portable_personnel_est_deconseille_pas_refuse(technique):
    suite = technique.get("/reglages/dehors/preparer?etape=2&pret=1&a_qui=personne&chiffre=1&verrou=1")
    assert suite.status_code == 200 and "Sur l'ordinateur serveur" in _vu(_lire(suite))
    assert "mieux vaut un portable du centre" in _vu(_lire(technique.get("/reglages/dehors/preparer")))
    refus = technique.get("/reglages/dehors/preparer?etape=2&pret=1&a_qui=centre&verrou=1")
    assert refus.status_code == 400 and "Il manque encore : son disque est chiffré." in _vu(_texte(refus))


def test_l_adresse_trouvee_se_copie_puis_se_constate(technique, reseau, monkeypatch):
    from app.services import acces_dehors
    reseau()
    monkeypatch.setattr(acces_dehors, "de_la_machine", lambda: {ICI, TAILSCALE})
    page = _vu(_lire(technique.get("/reglages/dehors/preparer?etape=2")))
    assert "Nouvelle adresse trouvée" in page and TAILSCALE in page and "Continuer" not in page
    refus = technique.post("/reglages/dehors/preparer")
    assert refus.status_code == 400 and "Autorisez d'abord l'adresse" in _vu(_texte(refus))
    avant = technique.get("/reglages/dehors/etat").get_json()["signature"]
    reseau(TAILSCALE)
    assert technique.get("/reglages/dehors/etat").get_json()["signature"] != avant
    assert "Adresse autorisée" in _vu(_lire(technique.get("/reglages/dehors/preparer?etape=2")))
    assert technique.post("/reglages/dehors/preparer").headers["Location"].endswith("etape=3")
    assert f"https://{TAILSCALE}:8443" in _vu(_lire(technique.get("/reglages/dehors/preparer?etape=3")))


def test_sous_windows_la_page_montre_la_fenetre_du_serveur(technique, reseau, monkeypatch, tmp_path):
    from app.services import acces_dehors
    reseau()
    monkeypatch.setattr(acces_dehors, "de_la_machine", lambda: {TAILSCALE})
    monkeypatch.delenv("APP_DATA_DIR", raising=False)
    assert "ERP_LAN_HOSTS" in _lire(technique.get("/reglages/dehors/preparer?etape=2"))
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    page = _vu(_lire(technique.get("/reglages/dehors/preparer?etape=2")))
    assert "« Adresses d'accès au serveur »" in page and "« Enregistrer et redémarrer »" in page and "ERP_LAN_HOSTS" not in page


def test_les_mots_de_la_page_sont_ceux_du_programme_windows():
    """La page envoie vers une fenêtre écrite en C# : si elle change de nom, le guide ment."""
    from pathlib import Path
    code = "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in (Path(__file__).parents[1] / "desktop").glob("*.cs"))
    assert "Enregistrer et redémarrer" in code and "Adresses d'accès au serveur" in code


def test_le_vpn_deja_en_place(technique, reseau):
    refus = technique.post("/reglages/dehors/vpn", data={"adresse": "86.12.4.9"})
    assert refus.status_code == 400 and "visible depuis Internet" in _vu(_texte(refus)) and "86.12.4.9" in _texte(refus)
    technique.post("/reglages/dehors/vpn", data={"adresse": "10.9.0.1"})
    # Tailscale marche déjà : la page parle quand même de l'adresse qu'on vient d'écrire.
    page = _vu(_lire(technique.get("/reglages/dehors/vpn")))
    assert "Il reste à l'autoriser" in page and "10.9.0.1" in page and "port 8443" in page
    reseau("10.9.0.1")
    assert "Adresse autorisée" in _vu(_lire(technique.get("/reglages/dehors/vpn")))


def test_verifier_dit_qui_est_arrive_puis_l_oublie(app, technique):
    from app.extensions import db
    from app.models import AccesDehors
    with app.app_context():
        AccesDehors.query.delete()
        db.session.commit()
    page = _vu(_lire(technique.get("/reglages/dehors/verifier?vu=inaccessible")))
    assert "Aucun portable n'est encore arrivé" in page and f"Le portable ne joint pas {TAILSCALE}, port 8443." in page
    avant = technique.get("/reglages/dehors/etat").get_json()["signature"]
    uid, email = _compte(app, "animateur")
    _entrer(_client(app, email), "100.90.1.2")
    assert technique.get("/reglages/dehors/etat").get_json()["signature"] != avant
    nom = _u(app, uid)["nom"]
    assert f"le portable de {nom} est entré" in _vu(_lire(technique.get("/reglages/dehors/verifier")))
    with app.app_context():
        db.session.get(AccesDehors, uid).derniere_le -= dt.timedelta(minutes=20)
        db.session.commit()
    assert "Aucun portable" in _vu(_lire(technique.get("/reglages/dehors/verifier")))


def test_sans_adresse_connue_verifier_renvoie_a_la_preparation(technique, reseau):
    reseau()
    _choisir(technique.application, None)
    assert "L'accès n'est pas encore préparé" in _vu(_lire(technique.get("/reglages/dehors/verifier")))


def test_un_portable_qui_dort_se_signale_et_se_retire(app, technique):
    from app.extensions import db
    from app.models import AccesDehors, AuditLog
    uid, email = _compte(app, "animateur")
    nom, vieux = _u(app, uid)["nom"], dt.datetime(2026, 1, 5, 9)
    with app.app_context():
        db.session.add(AccesDehors(user_id=uid, premiere_le=vieux, derniere_le=vieux))
        db.session.commit()
    page = _vu(_lire(technique.get("/reglages/dehors/portables")))
    assert f"Portable de {nom}" in page and "Sert-il encore ?" in page
    assert technique.post(f"/reglages/dehors/portables/{uid}/retirer").status_code == 302
    assert _ligne(app, uid) is None and _u(app, uid)["actif"] is True
    with app.app_context():
        assert AuditLog.query.filter_by(action="portable.retirer", cible=email).count() == 1


@pytest.mark.parametrize("adresse", ["", "/preparer", "/vpn", "/verifier", "/portables", "/perdu", "/etat"])
def test_ces_pages_sont_reservees(app, adresse):
    accueil = _client_droits(app, "dashboard:view", "admin:users")
    assert accueil.get("/reglages/dehors" + adresse).status_code == 403


def test_l_ancienne_interface_ouvre_les_memes_ecrans(app):
    _uid, email = _compte(app, "admin_tech")
    client = _client(app, email)
    assert "/reglages/dehors" in _lire(client.get("/admin/appareils")) and "/reglages/dehors" in _lire(client.get("/admin/sante"))
    page = _lire(client.get("/reglages/dehors/perdu"))
    assert "data-sans-cadre" in page and 'class="ni-menu"' not in page and "nouvelle.css" in page


# ------------------------------------------------- perdu ou volé

def test_fermer_coupe_la_page_ouverte_et_rouvrir_ne_la_ranime_pas(app, technique):
    uid, email = _compte(app, "animateur")
    vole = _client(app, email)
    assert _entrer(vole, "100.90.1.2").status_code == 200
    _ouverte_ce_matin(vole)
    assert technique.post(f"/reglages/dehors/perdu/{uid}/fermer").status_code == 302
    assert _u(app, uid)["actif"] is False and _ligne(app, uid)[2] is not None
    assert vole.get("/dashboard").status_code == 302
    rendu = technique.post(f"/reglages/dehors/perdu/{uid}/rouvrir")
    assert "no-store" in rendu.headers["Cache-Control"]
    nouveau = MOT_DE_PASSE.search(_lire(rendu)).group(1)
    u = _u(app, uid)
    assert u["actif"] and u["provisoire"] and not u["ancien_mdp"]
    assert vole.get("/mon-mot-de-passe").status_code == 302, "la page restée ouverte sur le portable est repartie"
    assert app.test_client().post("/", data={"email": email, "password": nouveau}).status_code == 302
    assert nouveau not in _lire(technique.get(f"/reglages/dehors/perdu?qui={uid}"))


def test_un_portable_jamais_vu_se_ferme_aussi(app, technique):
    uid, _email = _compte(app, "animateur")
    nom = _u(app, uid)["nom"]
    assert nom in _vu(_lire(technique.get("/reglages/dehors/perdu")))
    assert f"Fermer le compte de {nom}" in _vu(_lire(technique.get(f"/reglages/dehors/perdu?qui={uid}")))
    technique.post(f"/reglages/dehors/perdu/{uid}/fermer")
    assert f"Le compte de {nom} est fermé" in _vu(_lire(technique.get(f"/reglages/dehors/perdu?qui={uid}")))


def test_la_direction_volee_l_administrateur_technique_ferme_sans_rien_gagner(app, technique):
    """La règle du centre, et sa limite : il ferme et rouvre. Il ne choisit pas
    le mot de passe, et les salaires lui restent fermés pendant ce temps."""
    from app.extensions import db
    from app.models import AuditLog, Role, User
    uid, email = _compte(app, "direction")
    vole = _client(app, email)
    assert vole.get("/mon-mot-de-passe").status_code == 200
    _ouverte_ce_matin(vole)
    with app.app_context():
        # Le cas dangereux : une seule direction dans le centre.
        autres = [u for u in User.query.filter(User.id != uid, User.actif.is_(True)) if u.has_perm("salaires:gerer")]
        ids = [u.id for u in autres]
        for u in autres:
            u.actif = False
        db.session.commit()
        codes = {p.code for p in Role.query.filter_by(code="admin_tech").one().permissions}
    try:
        assert technique.post(f"/reglages/comptes/{uid}/fermer").status_code == 400
        assert technique.post(f"/reglages/dehors/perdu/{uid}/fermer").status_code == 302
        assert _u(app, uid)["actif"] is False and vole.get("/mon-mot-de-passe").status_code == 302

        # Plus aucune direction ouverte : le verrou des salaires doit tenir.
        for geste in (f"/reglages/comptes/{uid}/mot-de-passe", f"/reglages/comptes/{uid}/rouvrir"):
            assert technique.post(geste).status_code == 400, geste
        technique.post(f"/admin/delete/{uid}")
        neuf = f"espion.{uuid.uuid4().hex[:8]}@ex.org"
        technique.post("/reglages/comptes/ouvrir", data={"nom": "Espion", "email": neuf, "metier": "direction"})
        with app.app_context():
            assert User.query.filter_by(email=neuf).count() == 0
            assert db.session.get(User, uid) is not None
            assert "salaires:gerer" not in codes

        rendu = technique.post(f"/reglages/dehors/perdu/{uid}/rouvrir", follow_redirects=True)
        assert MOT_DE_PASSE.search(_lire(rendu)) is None
        u = _u(app, uid)
        assert u["actif"] and u["ancien_mdp"] and u["provisoire"], "le mot de passe d'avant sert une fois, puis il en faut un autre"
        assert vole.get("/mon-mot-de-passe").status_code == 302, "sinon le voleur choisirait le nouveau mot de passe"
        _une_minute_plus_tard(app, uid)
        assert vole.get("/mon-mot-de-passe").status_code == 302
        revenue = _client(app, email)
        assert revenue.get("/dashboard").headers["Location"].endswith("/mon-mot-de-passe")
        with app.app_context():
            assert {a.action for a in AuditLog.query.filter_by(cible=email)} >= {"portable.perdu", "portable.rouvrir"}
    finally:
        with app.app_context():
            for u in User.query.filter(User.id.in_(ids)):
                u.actif = True
            db.session.commit()


def test_rouvrir_ici_ne_sert_pas_a_contourner_un_depart(app, technique):
    uid, _email = _compte(app, "direction", actif=False)
    refus = technique.post(f"/reglages/dehors/perdu/{uid}/rouvrir")
    assert refus.status_code == 400 and _u(app, uid)["actif"] is False


def test_son_propre_portable(app):
    uid, email = _compte(app, "admin_tech")
    client = _client(app, email)
    page = _vu(_lire(client.get(f"/reglages/dehors/perdu?qui={uid}")))
    assert "C'est votre compte" in page and "Changer mon mot de passe" in page
    assert client.post(f"/reglages/dehors/perdu/{uid}/fermer").status_code == 400 and _u(app, uid)["actif"]


def test_rouvrir_par_les_comptes_efface_la_marque(app, technique):
    uid, _email = _compte(app, "animateur")
    technique.post(f"/reglages/dehors/perdu/{uid}/fermer")
    technique.post(f"/reglages/comptes/{uid}/rouvrir")
    assert _u(app, uid)["actif"] and _ligne(app, uid)[2] is None


def test_la_fiche_a_imprimer_ne_porte_aucun_nom(app, technique):
    uid, email = _compte(app, "animateur")
    page = _lire(technique.get(f"/reglages/dehors/perdu?qui={uid}"))
    fiche = page.split("ni-dehors__fiche")[1].split("</article>")[0]
    assert "Quatre gestes" in fiche and "72 heures" in fiche
    assert _u(app, uid)["nom"] not in fiche and email not in fiche


def test_supprimer_ou_anonymiser_un_compte_efface_son_portable(app, technique):
    uid, _email = _compte(app, "animateur")
    _entrer(_client(app, _email), "100.90.1.2")
    assert _ligne(app, uid)
    technique.post(f"/admin/delete/{uid}")
    assert _ligne(app, uid) is None


def test_la_migration_se_rejoue_sans_rien_perdre(tmp_path):
    import importlib.util
    from pathlib import Path

    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    fichier = next((Path(__file__).parents[1] / "migrations/versions").glob("e5b8d3f7a2c6*.py"))
    spec = importlib.util.spec_from_file_location("m_dehors", fichier)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    moteur = sa.create_engine(f"sqlite:///{tmp_path / 'b.db'}")
    with moteur.begin() as c:
        c.execute(sa.text('CREATE TABLE "user" (id INTEGER PRIMARY KEY, email TEXT)'))
        c.execute(sa.text("CREATE TABLE instance_settings (id INTEGER PRIMARY KEY)"))
        c.execute(sa.text("INSERT INTO \"user\" VALUES (1, 'a@ex.org')"))
        with Operations.context(MigrationContext.configure(c)):
            module.upgrade()
            module.upgrade()
        insp = sa.inspect(c)
        assert insp.has_table("acces_dehors") and "adresse_vpn" in {x["name"] for x in insp.get_columns("instance_settings")}
        assert c.execute(sa.text('SELECT email, sessions_coupees_le FROM "user"')).all() == [("a@ex.org", None)]


# ------------------------------------------------- dans un vrai navigateur

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: E402,F401


def test_la_page_du_centre_voit_arriver_le_portable(app, technique, navigateur):  # noqa: F811
    from app.extensions import db
    from app.models import AccesDehors
    with app.app_context():
        AccesDehors.query.delete()
        db.session.commit()
    contexte = navigateur.new_context()
    page = contexte.new_page()
    page.set_default_timeout(8000)
    erreurs = []
    page.on("pageerror", lambda e: erreurs.append(str(e)))

    def servir(route):
        r = technique.get(route.request.url.split("http://erp.test", 1)[-1])
        route.fulfill(status=r.status_code, body=r.data, headers={"content-type": r.content_type or "text/plain"})
    page.route("http://erp.test/**", servir)
    page.clock.install()
    page.goto("http://erp.test/reglages/dehors/verifier")
    assert page.locator("h2", has_text="Aucun portable").is_visible()
    uid, email = _compte(app, "animateur")
    _entrer(_client(app, email), "100.90.1.2")
    page.clock.run_for(6000)
    page.locator("h2", has_text=f"le portable de {_u(app, uid)['nom']} est entré").wait_for()

    page.goto("http://erp.test/reglages/dehors/preparer")
    conseil = page.locator(".ni-dehors__perso")
    assert conseil.is_hidden()
    page.locator("label", has_text="À la personne").click()
    assert conseil.is_visible()
    page.goto("http://erp.test/reglages/dehors/perdu")
    assert page.locator('[data-si="inconnu"]').is_visible() and page.locator('[data-si="oui"]').is_hidden()
    page.locator(".ni-dehors__disque label", has_text="Oui").click()
    assert page.locator('[data-si="oui"]').is_visible() and page.locator('[data-si="inconnu"]').is_hidden()
    assert page.locator(".ni-dehors__fiche").is_hidden()
    page.emulate_media(media="print")
    assert page.locator(".ni-dehors__fiche").is_visible() and page.locator(".ni-dehors__gestes").is_hidden()
    assert not erreurs
    contexte.close()
