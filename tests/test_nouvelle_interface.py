"""Nouvelle interface.

Trois promesses : l'ancienne interface ne bouge pas tant qu'on ne demande rien ;
le menu ne propose que des pages ouvertes ; et rien de l'ancien menu ne se perd.
"""
import html as h
import re
import uuid
from datetime import date, timedelta
from pathlib import Path

import pytest
from test_selecteur_ateliers import _client_role

ROLES = ["animateur", "responsable_secteur", "accueil", "finance", "direction", "assistant_direction", "admin_tech"]
CSS = Path(__file__).resolve().parents[1] / "app" / "static" / "nouvelle" / "nouvelle.css"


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


def _texte(reponse):
    return h.unescape(reponse.get_data(as_text=True))


def _essayer(app, role, secteur="Numérique"):
    client, email = _client_role(app, role, secteur)
    assert client.post("/nouvelle-interface", data={"choix": "nouvelle"}).status_code == 302
    return client, email


def _menu(page):
    return page.split('<nav class="ni-menu"')[1].split("</nav>")[0]


def _entrees(page):
    bloc = _menu(page).split('<ul class="ni-menu__entrees">')[1].split("</ul>")[0]
    return re.findall(r"<span>(.*?)</span>", bloc)


def _liens(bloc):
    return list(dict.fromkeys(re.findall(r'href="(/[^"]*)"', bloc)))


# ------------------------------------------------------- l'essai, et le retour

def test_rien_ne_change_sans_l_avoir_demande(app):
    client, _ = _client_role(app, "animateur", "Numérique")
    page = _texte(client.get("/dashboard"))
    assert '<html lang="fr" data-theme="light">' in page
    assert '<header class="topbar">' in page
    assert "ni-menu" not in page and "nouvelle/nouvelle.css" not in page
    assert "Passer à la nouvelle interface" in page
    # Une seule invitation, sur l'accueil : pas de réclame sur chaque page.
    assert "Passer à la nouvelle interface" not in _texte(client.get("/activite/"))


def test_essayer_puis_revenir(app):
    client, email = _essayer(app, "animateur")
    r = client.get("/dashboard")
    assert r.status_code == 302 and r.headers["Location"].endswith("/aujourdhui")
    page = _texte(client.get("/aujourdhui"))
    assert 'data-interface="nouvelle"' in page and '<header class="topbar">' not in page
    # Le choix suit la personne sur un autre poste…
    autre = app.test_client()
    autre.post("/", data={"email": email, "password": "test-selecteur-ateliers"})
    assert 'data-interface="nouvelle"' in _texte(autre.get("/aujourdhui"))
    # … et ne touche personne d'autre.
    voisin, _ = _client_role(app, "animateur", "Numérique")
    assert 'data-interface="nouvelle"' not in _texte(voisin.get("/dashboard"))
    assert "Ancienne interface" in _menu(page)
    client.post("/nouvelle-interface", data={"choix": "habituelle"})
    r = client.get("/dashboard")
    assert r.status_code == 200 and '<header class="topbar">' in _texte(r)
    assert client.get("/aujourdhui").status_code == 302


def test_remettre_l_accueil_a_zero_garde_l_interface_choisie(app):
    client, _ = _essayer(app, "animateur")
    client.post("/dashboard/reinitialiser")
    assert client.get("/aujourdhui").status_code == 200


def test_l_ancien_tableau_de_bord_reste_ouvert(app):
    client, _ = _essayer(app, "direction")
    for url in ("/dashboard?vue=complete&espace=activites", "/dashboard?period=30", "/dashboard?budget_year=2025"):
        assert client.get(url).status_code == 200, url
    assert client.get("/dashboard?espace=salarie").status_code == 200
    # L'espace salarié est mémorisé : l'accueil ne doit pas y rester coincé.
    assert client.get("/dashboard").headers["Location"].endswith("/aujourdhui")


def test_les_pages_neuves_refusent_les_anonymes(client):
    for url in ("/aujourdhui", "/toutes-les-pages"):
        assert client.get(url).status_code == 302
    assert client.post("/nouvelle-interface", data={"choix": "nouvelle"}).status_code == 302


# ----------------------------------------------------------------------- menu

@pytest.mark.parametrize("role, attendu", [
    ("animateur", "Aujourd'hui, Statistiques, Séances, Personnes, Apprentissages, Salles, Bilans"),
    ("responsable_secteur", "Aujourd'hui, Statistiques, Séances, Personnes, Inscriptions, Finances, Bilans"),
    ("accueil", "Aujourd'hui, Statistiques, Personnes, Inscriptions, Séances, Salles, Paiements"),
    ("finance", "Aujourd'hui, Statistiques, Dépenses, Subventions, Projets, Paiements, Bilans"),
    ("direction", "Aujourd'hui, Statistiques, Activité, Finances, Équipe, Bilans, Réglages"),
])
def test_le_menu_de_chaque_metier(app, role, attendu):
    client, _ = _essayer(app, role)
    assert ", ".join(_entrees(_texte(client.get("/aujourdhui")))) == attendu


@pytest.mark.parametrize("role", ROLES)
def test_chaque_lien_s_ouvre(app, role):
    """Menu, accueil et « Toutes les pages » : aucun « accès refusé »."""
    client, _ = _essayer(app, role)
    pages = _texte(client.get("/toutes-les-pages")).split('id="ni-themes"')[1].split('class="ni-aide')[0]
    accueil = _texte(client.get("/aujourdhui"))
    liens = _liens(_menu(accueil)) + _liens(pages) + _liens(accueil.split('<div class="ni-page">')[1])
    assert len(liens) > 15
    for url in dict.fromkeys(liens):
        r = client.get(url, follow_redirects=True)
        assert r.status_code == 200, (role, url, r.status_code)
        if "text/html" in (r.content_type or ""):
            page = _texte(r)
            assert "Accès réservé" not in page and "Accès refusé" not in page, (role, url)
            assert 'data-interface="nouvelle"' in page, (role, url)


@pytest.mark.parametrize("role", ROLES)
def test_rien_de_l_ancien_menu_ne_se_perd(app, role):
    client, _ = _client_role(app, role, "Numérique")
    client.post("/ui-mode", data={"mode": "expert"})
    ancien = _texte(client.get("/dashboard?period=90"))
    ancien = ancien.split('<nav class="nav-category-row')[1].split("</nav>")[0] + ancien.split('id="shellOutils"')[1].split("</header>")[0]
    client.post("/nouvelle-interface", data={"choix": "nouvelle"})
    nouveau = _texte(client.get("/toutes-les-pages"))
    offertes = {u.split("?")[0] for u in _liens(nouveau)}
    perdues = []
    for url in _liens(ancien):
        # L'ancien menu montrait parfois des pages interdites : celles-là, on les laisse.
        if url.split("?")[0] not in offertes and client.get(url, follow_redirects=True).status_code == 200:
            perdues.append(url)
    assert not perdues, (role, perdues)


def _client_droits(app, *codes):
    from app.extensions import db
    from app.models import Permission, Role
    code = "ni-" + uuid.uuid4().hex[:8]
    with app.app_context():
        role = Role(code=code, label="Rôle du centre " + code)
        role.permissions = Permission.query.filter(Permission.code.in_(codes)).all()
        assert len(role.permissions) == len(codes)
        db.session.add(role)
        db.session.commit()
    return _essayer(app, code)[0]


def test_un_role_cree_par_le_centre_a_un_menu_selon_ses_droits(app):
    client = _client_droits(app, "dashboard:view", "statsimpact:view", "salles:view", "partenaires:view")
    page = _texte(client.get("/aujourdhui"))
    assert _entrees(page) == ["Aujourd'hui", "Statistiques", "Salles", "Partenaires", "Bilans"]
    for url in _liens(_menu(page)):
        assert client.get(url, follow_redirects=True).status_code == 200, url


@pytest.mark.parametrize("droit", ["dashboard:view", "statsimpact:view", "participants:view", "salles:view",
                                   "locations:view", "partenaires:view", "quartiers:view", "projets:view",
                                   "subventions:view", "depenses:view", "cotisations:view", "caisse:view",
                                   "pedagogie:view", "emargement:view", "bilans:view", "salarie:espace",
                                   "questionnaires:view", "insertion:view", "veille:view"])
def test_un_seul_droit_ne_montre_aucun_lien_refuse(app, droit):
    client = _client_droits(app, droit)
    for url in _liens(_texte(client.get("/toutes-les-pages")).split('id="ni-themes"')[1].split("</main>")[0]):
        # Un compte sans « Voir l'accueil » n'ouvre aucune page d'accueil, espace
        # salarié compris : c'est le cas dans les deux interfaces.
        if "/dashboard?espace=salarie" in url:
            continue
        assert client.get(url, follow_redirects=True).status_code == 200, (droit, url)


def test_le_menu_expert_reste_cache_puis_s_active(app):
    client, _ = _essayer(app, "animateur")
    assert "ni-expert" not in _menu(_texte(client.get("/aujourdhui")))
    r = client.post("/ui-mode", data={"mode": "expert", "next": "/pedagogie/"})
    assert r.headers["Location"].endswith("/pedagogie/")
    menu = _menu(_texte(client.get("/pedagogie/")))
    assert "Menu expert" in menu and "Suivi pédagogique" in menu
    # Adapté au métier : un animateur n'y trouve ni salaires, ni droits d'accès.
    assert "Profils salariaux" not in menu and "Droits d'accès" not in menu
    # Le thème de la page en cours est ouvert, et lui seul.
    ouverts = re.findall(r'<details name="ni-themes" open>\s*<summary>(.*?)</summary>', menu)
    assert ouverts == ["Séances et acquis"]
    assert menu.count('aria-current="page"') == 2  # l'entrée et la page


def test_un_module_desactive_quitte_le_menu(app, monkeypatch):
    client, _ = _essayer(app, "animateur")
    from app.services import modules
    tous = set(modules.CATALOG)
    monkeypatch.setattr(modules, "enabled_modules", lambda: tous - {"ressources", "statistiques"})
    page = _texte(client.get("/aujourdhui"))
    assert "Salles" not in _entrees(page) and "Statistiques" not in _entrees(page)
    assert '<dl class="ni-chiffres">' not in page
    assert "/salles" not in _texte(client.get("/toutes-les-pages")).split('id="ni-themes"')[1]


# ---------------------------------------------------------------- Aujourd'hui

MIDI = 12 * 60


@pytest.fixture
def jeu(app):
    """Une journée d'un secteur inventé, loin des autres suites (année 2004)."""
    from app.extensions import db
    from app.models import (AtelierActivite, Espace, InscriptionActivite, Participant, PresenceActivite,
                            SessionActivite, Site)
    tag = uuid.uuid4().hex[:6]
    secteur, jour = "Accueil-" + tag, date(2004, 11, 16)
    with app.app_context():
        site = Site(nom="Site " + tag, code="ni-" + tag)
        db.session.add(site)
        db.session.flush()
        salle = Espace(nom="Salle " + tag, site_id=site.id)
        atelier = AtelierActivite(nom="Ordi " + tag, secteur=secteur, capacite_defaut=10)
        autre = AtelierActivite(nom="Couture " + tag, secteur=secteur)
        voisin = AtelierActivite(nom="Voisin " + tag, secteur="Voisin-" + tag)
        ana, rosa = (Participant(nom="Test" + tag, prenom=p, created_secteur=secteur) for p in ("Ana", "Rosa"))
        db.session.add_all([salle, atelier, autre, voisin, ana, rosa])
        db.session.flush()

        def seance(a, quand, debut=None, fin=None, statut="realisee", presents=(), espace=None):
            s = SessionActivite(atelier_id=a.id, secteur=a.secteur, date_session=quand, heure_debut=debut,
                                heure_fin=fin, statut=statut, session_type="COLLECTIF", espace_id=espace)
            db.session.add(s)
            db.session.flush()
            db.session.add_all(PresenceActivite(session_id=s.id, participant_id=p.id, presence_type=t)
                               for p, t in presents)
            return s

        # Un historique assez long pour comparer les nouvelles personnes.
        seance(voisin, date(2001, 10, 2), presents=[(rosa, "present")])
        seance(atelier, date(2003, 10, 7), "09:00", "10:00", presents=[(rosa, "present")])
        seance(atelier, date(2004, 10, 5), "09:00", "10:00", presents=[(rosa, "present"), (ana, "excuse")])
        seance(atelier, date(2004, 10, 12), "09:00", "10:00", presents=[(rosa, "retard")])
        matin = seance(atelier, jour, "09h30", "11h30", espace=salle.id)
        apres = seance(atelier, jour, "14:00", "16:00", espace=salle.id)
        seance(autre, jour, "15:00", "17:00")
        seance(autre, jour, "10:00", "11:00", statut="annulee")
        seance(voisin, jour, "14:00", "15:00")
        db.session.add_all(InscriptionActivite(atelier_id=atelier.id, participant_id=p.id) for p in (ana, rosa))
        db.session.commit()
        ids = {"matin": matin.id, "apres": apres.id}
    return {"tag": tag, "secteur": secteur, "jour": jour, "ids": ids}


def _construire(app, email, jour, maintenant):
    from flask_login import login_user
    from app.models import User
    from app.nouvelle_interface.accueil import construire
    with app.test_request_context():
        login_user(User.query.filter_by(email=email).one())
        return construire(jour, maintenant)


def test_les_seances_du_jour(app, jeu):
    _, email = _client_role(app, "animateur", jeu["secteur"])
    vue = _construire(app, email, jeu["jour"], MIDI)
    assert vue["titre"] == "Mardi 16 novembre"
    journee = vue["journee"]
    # Ni la séance annulée, ni celle du voisin.
    assert [s["nom"].split()[0] for s in journee["seances"]] == ["Ordi", "Ordi", "Couture"]
    assert journee["phrase"] == "Trois séances, deux personnes attendues."
    assert journee["seances"][0]["horaire"] == "9 h 30 à 11 h 30"
    # 14 h - 16 h et 15 h - 17 h se chevauchent : deux lignes.
    assert [s["rang"] for s in journee["seances"]] == [0, 0, 1] and journee["frise"]["lignes"] == 2
    suite = journee["prochaine"]
    assert suite["id"] == jeu["ids"]["apres"] and suite["quand"] == "Aujourd'hui à 14 h"
    assert suite["salle"] == "Salle " + jeu["tag"]
    assert suite["prenoms"] == ["Ana", "Rosa"]
    # Une absence excusée n'est pas une venue : c'est bien la première fois d'Ana.
    assert suite["nouveaux"] == ["Ana"]


@pytest.mark.parametrize("maintenant, quand", [(9 * 60, "Dans 30 minutes"), (9 * 60 + 29, "Dans 1 minute"),
                                               (10 * 60, "En ce moment"), (7 * 60, "Aujourd'hui à 9 h 30")])
def test_le_delai_avant_la_seance(app, jeu, maintenant, quand):
    _, email = _client_role(app, "animateur", jeu["secteur"])
    suite = _construire(app, email, jeu["jour"], maintenant)["journee"]["prochaine"]
    assert (suite["id"], suite["quand"]) == (jeu["ids"]["matin"], quand)


def test_sans_seance_aujourd_hui_on_annonce_la_suivante(app, jeu):
    _, email = _client_role(app, "animateur", jeu["secteur"])
    journee = _construire(app, email, jeu["jour"] - timedelta(days=1), MIDI)["journee"]
    assert journee["phrase"] == "Aucune séance aujourd'hui." and journee["frise"] is None
    assert journee["prochaine"]["quand"] == "Mardi 16 novembre" and not journee["prochaine"]["jour_meme"]


def test_les_chiffres_depuis_la_rentree(app, jeu):
    _, email = _client_role(app, "animateur", jeu["secteur"])
    chiffres = _construire(app, email, jeu["jour"], MIDI)["chiffres"]
    assert chiffres["titre"] == jeu["secteur"] + " depuis la rentrée"
    cartes = {c["nom"]: (c["valeur"], c["texte"]) for c in chiffres["cartes"]}
    assert cartes["Présences"] == ("2", "1 de plus que l'an dernier")
    assert cartes["Personnes différentes"] == ("1", "Comme l'an dernier")
    # Rosa venait déjà en 2001, dans un autre atelier ; Ana n'est jamais venue.
    assert cartes["Nouvelles au centre"] == ("0", "Comme l'an dernier")
    # 2 venues pour 4 séances de 10 places ; l'atelier sans jauge ne compte pas.
    assert cartes["Places occupées"] == ("5 %", "5 points de moins que l'an dernier")


def test_les_memes_chiffres_que_la_page_statistiques(app, jeu):
    """Deux écrans qui se contredisent, et plus personne ne croit l'un ni l'autre."""
    from flask_login import login_user
    from app.models import User
    from app.nouvelle_interface.accueil import _periode, mesurer
    from app.statsimpact.engine import compute_volume_activity_stats, normalize_filters
    _, email = _client_role(app, "animateur", jeu["secteur"])
    with app.test_request_context():
        login_user(User.query.filter_by(email=email).one())
        d = mesurer(_periode(date(2004, 9, 1), jeu["jour"]))
        stats = compute_volume_activity_stats(normalize_filters(date_from="2004-09-01", date_to=jeu["jour"].isoformat()))
    assert (d["presences"], d["personnes"]) == (stats["kpi"]["presences"], stats["kpi"]["uniques"]) == (2, 1)


def test_sans_annee_precedente_pas_de_faux_progres(app, jeu):
    _, email = _client_role(app, "animateur", jeu["secteur"])
    chiffres = _construire(app, email, date(2004, 6, 1), MIDI)["chiffres"]
    assert {c["texte"] for c in chiffres["cartes"]} == {"Pas de chiffre l'an dernier"}


def test_l_appel_oublie_est_a_finir(app):
    from app.extensions import db
    from app.models import AtelierActivite, SessionActivite
    tag = uuid.uuid4().hex[:6]
    hier = date.today() - timedelta(days=1)
    with app.app_context():
        a = AtelierActivite(nom="Oubli " + tag, secteur="Oubli-" + tag)
        db.session.add(a)
        db.session.flush()
        seances = [SessionActivite(atelier_id=a.id, secteur=a.secteur, date_session=hier - timedelta(days=10 * i))
                   for i in range(4)]
        db.session.add_all(seances)
        db.session.commit()
        premiere = seances[0].id
    client, _ = _essayer(app, "animateur", "Oubli-" + tag)
    page = _texte(client.get("/aujourdhui"))
    jours = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    assert f"L'appel de {jours[hier.weekday()]} n'est pas fait" in page
    assert f'href="/activite/session/{premiere}/emargement"' in page
    assert "Deux autres appels à rattraper" in page


def test_un_compte_sans_secteur_ne_voit_pas_les_chiffres_du_centre(app, jeu):
    client, email = _essayer(app, "animateur", None)
    vue = _construire(app, email, jeu["jour"], MIDI)
    assert vue["chiffres"] is None and vue["sans_secteur"]
    assert not [s for s in vue["journee"]["seances"] if jeu["tag"] in s["nom"]]
    assert "pas encore de secteur" in _texte(client.get("/aujourdhui"))


def test_un_bloc_en_panne_ne_casse_pas_l_accueil(app, monkeypatch):
    from app.nouvelle_interface import accueil
    client, _ = _essayer(app, "animateur")

    def panne(*_a, **_k):
        raise RuntimeError("panne")

    for bloc in ("journee", "chiffres", "_appels_oublies", "_rappels"):
        monkeypatch.setattr(accueil, bloc, panne)
    r = client.get("/aujourdhui")
    assert r.status_code == 200 and "À finir" in _texte(r)


def test_les_prenoms_demandent_le_droit_de_voir_les_personnes(app, jeu):
    from app.models import User
    client = _client_droits(app, "dashboard:view", "emargement:view")
    with app.app_context():
        from app.extensions import db
        compte = User.query.order_by(User.id.desc()).first()
        compte.secteur_assigne, email = jeu["secteur"], compte.email
        db.session.commit()
    suite = _construire(app, email, jeu["jour"], MIDI)["journee"]["prochaine"]
    assert suite["prenoms"] == [] and suite["personnes"] == "deux personnes"
    assert client.get("/aujourdhui").status_code == 200


@pytest.mark.parametrize("jour, attendu", [(date(2028, 2, 29), date(2027, 2, 28)), (date(2027, 1, 12), date(2026, 1, 12))])
def test_un_an_avant(jour, attendu):
    from app.nouvelle_interface.accueil import _un_an_avant, rentree
    assert _un_an_avant(jour) == attendu
    assert rentree(jour) == date(jour.year - 1, 9, 1)


# ------------------------------------------------------------------- couleurs

def _luminance(couleur):
    v = [int(couleur[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in v)
    return .2126 * r + .7152 * g + .0722 * b


def _contraste(a, b):
    clair, fonce = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (clair + .05) / (fonce + .05)


@pytest.mark.parametrize("ambiance", ["clair", "doux", "sombre", "contraste"])
def test_les_contrastes(ambiance):
    """6 pour 1 au moins : au-dessus du minimum légal (4,5), pour les yeux fatigués."""
    bloc = CSS.read_text(encoding="utf-8").split(f'[data-ambiance="{ambiance}"]{{')[1].split("}")[0]
    c = dict(re.findall(r"--ni-([a-z-]+):(#[0-9A-Fa-f]{6});", bloc))
    couples = [(t, f) for t in ("encre", "gris", "accent", "alerte", "ok", "attention") for f in ("page", "carte", "zone")]
    couples += [(x + "-encre", x) for x in ("barre", "vif", "vif-btn", "actif", "pale", "bloc")]
    faibles = {f"{t} sur {f}": round(_contraste(c[t], c[f]), 2) for t, f in couples if _contraste(c[t], c[f]) < 6}
    assert not faibles


def test_les_polices_sont_livrees_avec_leur_licence():
    dossier = CSS.parent / "polices"
    citees = set(re.findall(r'url\("polices/([^"]+)"\)', CSS.read_text(encoding="utf-8")))
    assert citees and citees == {f.name for f in dossier.glob("*.woff2")}
    assert len(list(dossier.glob("LICENCE-*.txt"))) == 2
    assert "http" not in CSS.read_text(encoding="utf-8")


# ------------------------------------------------------------------ migration

def test_la_migration_se_rejoue(app):
    import importlib.util
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    import sqlalchemy as sa
    chemin = next((CSS.parents[3] / "migrations" / "versions").glob("d9a3c7f1e5b8_*.py"))
    spec = importlib.util.spec_from_file_location("migration_interface", chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    moteur = sa.create_engine("sqlite://")
    with moteur.begin() as cx, Operations.context(MigrationContext.configure(cx)):
        module.upgrade()  # table absente : rien à faire, et surtout pas de plantage
        cx.execute(sa.text("CREATE TABLE user_dashboard_preference (id INTEGER PRIMARY KEY, ui_mode VARCHAR(20))"))
        cx.execute(sa.text("INSERT INTO user_dashboard_preference (ui_mode) VALUES ('expert')"))
        module.upgrade()
        module.upgrade()
        assert cx.execute(sa.text("SELECT ui_mode, interface FROM user_dashboard_preference")).one() == ("expert", None)
        module.downgrade()
        module.downgrade()


def test_une_seance_courte_garde_la_place_de_son_nom():
    from app.nouvelle_interface.accueil import frise
    seances = [{"debut": 600, "fin": 630}, {"debut": 630, "fin": 700}, {"debut": 1425, "fin": 1440}]
    f = frise(seances, MIDI)
    assert [s["rang"] for s in seances] == [0, 1, 0] and f["lignes"] == 2
    heure = 100 / len(f["heures"])
    assert seances[0]["largeur"] == pytest.approx(heure, abs=.02)
    assert all(s["gauche"] + s["largeur"] <= 100.02 for s in seances)
