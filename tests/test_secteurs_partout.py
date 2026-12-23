"""Un secteur créé dans l'administration se propose sur tous les écrans.

Treize écrans lisaient la liste écrite dans config.py (les six secteurs du
centre d'origine) : ailleurs, impossible de créer un projet ou une subvention
sur ses propres secteurs. Et l'inverse : un secteur désactivé, ou renommé, ne
se propose plus à la saisie mais doit rester dans les filtres, sinon ses
anciennes fiches deviennent introuvables.
"""
import datetime as dt
import re
import uuid
from pathlib import Path

import pytest
from test_selecteur_ateliers import _client_role

APP = Path(__file__).parents[1] / "app"
VIDE = {"", "Tous", "Global"}


@pytest.fixture()
def secteurs(app, request):
    """Un secteur actif, un désactivé, un renommé, avec ce qui en reste en base."""
    suf = uuid.uuid4().hex[:6]
    noms = {"neuf": f"Couture {suf}", "ferme": f"Ludothèque {suf}", "ancien": f"Jeunes {suf}",
            "renomme": f"Jeunesse {suf}", "jamais": f"Jamais servi {suf}"}
    with app.app_context():
        from app.extensions import db
        from app.models import Secteur
        db.session.add_all([Secteur(code=f"{cle}_{suf}", label=noms[cle], is_active=cle in ("neuf", "renomme"))
                            for cle in ("neuf", "ferme", "renomme", "jamais")])
        db.session.commit()

    def _ranger():
        # Les listes sont communes à toute la session de tests.
        with app.app_context():
            from app.extensions import db
            from app.models import Secteur
            Secteur.query.filter(Secteur.label.in_(noms.values())).delete()
            db.session.commit()
    request.addfinalizer(_ranger)
    return noms


def _creer(app, modele, **valeurs):
    with app.app_context():
        from app import models
        from app.extensions import db
        objet = getattr(models, modele)(**valeurs)
        db.session.add(objet)
        db.session.commit()
        return objet.id


def _garnir(app, secteur):
    """Une fiche de chaque sorte au nom de ce secteur, pour nourrir les filtres."""
    suf = uuid.uuid4().hex[:6]
    _creer(app, "Subvention", nom=f"Sub {suf}", secteur=secteur, annee_exercice=dt.date.today().year)
    _creer(app, "Projet", nom=f"Projet {suf}", secteur=secteur)
    atelier = _creer(app, "AtelierActivite", nom=f"Atelier {suf}", secteur=secteur)
    _creer(app, "SessionActivite", atelier_id=atelier, secteur=secteur, date_session=dt.date.today())
    pid = _creer(app, "Participant", nom=f"Nom {suf}", prenom="Ada", created_secteur=secteur)
    _creer(app, "BenevoleHeures", participant_id=pid, heures=2.0, secteur=secteur)
    _creer(app, "SuiviRappel", titre=f"Rappel {suf}", secteur=secteur)


def _listes(client, url):
    """Les listes déroulantes de secteurs de la page : (obligatoire ou non, choix)."""
    r = client.get(url)
    assert r.status_code == 200, url
    page = r.get_data(as_text=True)
    listes = [[o.strip() for o in re.findall(r"<option[^>]*>([^<]*)", bloc)]
              for bloc in re.findall(r"<select[^>]*>.*?</select>", page, re.S)]
    return [liste for liste in listes if "Numérique" in liste]


# ---------------------------------------------------------------------------
# Le secteur neuf est partout
# ---------------------------------------------------------------------------

ECRANS_CORRIGES = [
    "/benevolat", "/bilan", "/direction/pilotage", "/documents", "/hart", "/inventaire/new", "/projets/new",
    "/qualite-donnees", "/rh", "/stats", "/stats-bilans", "/subventions", "/suivi-rappels"]


@pytest.mark.parametrize("url", ECRANS_CORRIGES)
def test_un_secteur_cree_est_propose(app, admin_client, secteurs, url):
    listes = _listes(admin_client, url)
    assert listes and all(secteurs["neuf"] in liste for liste in listes), url


def test_aucune_page_n_affiche_la_liste_de_depart(app, admin_client, monkeypatch):
    """Toutes les pages sans paramètre : un écran ajouté demain est couvert.

    Un secteur témoin, présent dans la seule liste de départ, ne doit
    apparaître nulle part. (Comparer les listes entre elles ne marche pas :
    des filtres ne montrent, à raison, que les secteurs qui ont des données.)
    """
    temoin = f"Témoin {uuid.uuid4().hex[:6]}"
    monkeypatch.setitem(app.config, "SECTEURS", [*app.config["SECTEURS"], temoin])
    vues, fautives = 0, []
    for regle in sorted({r.rule for r in app.url_map.iter_rules() if "GET" in r.methods and not r.arguments}):
        if any(mot in regle for mot in ("logout", "export", "kiosk", "static", ".")):
            continue
        r = admin_client.get(regle)
        if r.status_code == 200 and (r.content_type or "").startswith("text/html"):
            vues += 1
            if temoin in r.get_data(as_text=True):
                fautives.append(regle)
    assert fautives == [] and vues > 50


def test_on_travaille_sur_son_secteur(app, admin_client, secteurs):
    neuf = secteurs["neuf"]
    r = admin_client.post("/projets/new", data={"nom": f"Projet {neuf}", "secteur": neuf})
    assert r.status_code == 302 and "/projets/new" not in r.headers["Location"]
    r = admin_client.post("/subvention/nouvelle", data={
        "nom": f"Sub {neuf}", "secteur": neuf, "annee_exercice": dt.date.today().year})
    assert r.status_code == 302
    with app.app_context():
        from app.models import Projet, Subvention
        assert Projet.query.filter_by(nom=f"Projet {neuf}").one().secteur == neuf
        assert Subvention.query.filter_by(nom=f"Sub {neuf}").one().secteur == neuf


def test_plus_aucun_ecran_ne_lit_la_liste_de_depart():
    """config.SECTEURS ne sert qu'à remplir une base vide."""
    fautifs = [str(f.relative_to(APP)) for f in APP.rglob("*.py")
               if f.name != "secteurs.py" and re.search(r"config(\.get\(|\[)\s*[\"']SECTEURS", f.read_text("utf-8"))]
    assert fautifs == []


# ---------------------------------------------------------------------------
# Désactivé ou renommé : plus à la saisie, toujours dans les filtres
# ---------------------------------------------------------------------------

FILTRES = ["/stats", "/stats-bilans", "/bilan", "/documents", "/direction/pilotage", "/hart", "/benevolat",
           "/suivi-rappels", "/subventions"]


@pytest.mark.parametrize("url", FILTRES)
def test_le_filtre_garde_ce_que_les_fiches_portent(app, admin_client, secteurs, url):
    for cle in ("ferme", "ancien"):
        _garnir(app, secteurs[cle])
    # « Subventions » s'ouvre sur l'année la plus récente en base.
    listes = _listes(admin_client, f"{url}?annee={dt.date.today().year}" if url == "/subventions" else url)
    assert any(secteurs["ferme"] in l and secteurs["ancien"] in l for l in listes), url
    for liste in listes:
        assert secteurs["neuf"] in liste and secteurs["renomme"] in liste, url
        assert secteurs["jamais"] not in liste, url  # désactivé sans rien dedans : plus de raison d'être
        choix = [c for c in liste if c not in VIDE]
        assert len(choix) == len(set(choix)), url


@pytest.mark.parametrize("url", ["/projets/new", "/inventaire/new", "/benevolat", "/suivi-rappels", "/subventions"])
def test_la_saisie_ne_propose_plus_un_secteur_ferme(app, admin_client, secteurs, url):
    _garnir(app, secteurs["ferme"])
    assert any(secteurs["ferme"] not in l and secteurs["neuf"] in l for l in _listes(admin_client, url)), url


def test_filtrer_un_secteur_ferme_montre_ses_heures(app, admin_client, secteurs):
    _garnir(app, secteurs["ferme"])
    page = admin_client.get("/benevolat", query_string={"secteur": secteurs["ferme"]}).get_data(as_text=True)
    assert re.search(rf'<option value="{secteurs["ferme"]}" selected>', page)


def test_modifier_un_salarie_ne_perd_pas_son_secteur_ferme(app, admin_client, secteurs):
    nom = f"Salarié {uuid.uuid4().hex[:6]}"
    sid = _creer(app, "Salarie", nom=nom, secteur=secteurs["ferme"], type_contrat="cdi", etp=1.0)
    page = admin_client.get("/rh").get_data(as_text=True)
    formulaire = re.search(rf'<form method="post" action="/rh/salaries/{sid}".*?</form>', page, re.S).group(0)
    assert re.search(rf'<option value="{secteurs["ferme"]}" selected>', formulaire)
    assert formulaire.count(" selected>") == 2  # le secteur et le contrat, pas « Non affecté »
    with app.app_context():
        from app.extensions import db
        from app.models import Salarie
        db.session.delete(db.session.get(Salarie, sid))
        db.session.commit()


# ---------------------------------------------------------------------------
# Créer une subvention : jamais dans un secteur choisi par l'ordre alphabétique
# ---------------------------------------------------------------------------

def _choix_subvention(client):
    page = client.get("/subventions").get_data(as_text=True)
    formulaire = page.split('action="/subvention/nouvelle"')[1].split("</form>")[0]
    return formulaire, re.findall(r'<option value="([^"]*)" selected>', formulaire)


def test_subvention_le_secteur_se_choisit(app, admin_client, secteurs):
    formulaire, choisis = _choix_subvention(admin_client)
    assert choisis == [] and "Choisir un secteur" in formulaire
    assert re.search(r'<select[^>]*name="secteur" required', formulaire)


def test_subvention_le_secteur_de_la_personne_est_propose(app, secteurs):
    client, _ = _client_role(app, "direction", secteurs["neuf"])
    assert _choix_subvention(client)[1] == [secteurs["neuf"]]


def test_subvention_un_responsable_reste_dans_le_sien(app, secteurs):
    client, _ = _client_role(app, "responsable_secteur", secteurs["ferme"])
    formulaire, choisis = _choix_subvention(client)
    assert choisis == [] and '<select class="in" name="secteur"' not in formulaire
    assert f'name="secteur" value="{secteurs["ferme"]}"' in formulaire
    page = client.get("/subventions").get_data(as_text=True)
    assert secteurs["neuf"] not in page.split('action="/subvention/nouvelle"')[1]


def test_un_nom_de_secteur_tient_dans_toutes_les_tables(app):
    """L'administration accepte ce que chaque fiche peut enregistrer."""
    from app.extensions import db
    largeurs = {c.type.length for t in db.metadata.tables.values() for c in t.columns
                if c.name.startswith("secteur") and isinstance(c.type, db.String) and c.type.length}
    page = (APP / "templates/admin_secteurs.html").read_text("utf-8")
    champs = re.findall(r'<input[^>]*name="label"[^>]*>', page)
    assert len(champs) == 3 and all(f'maxlength="{min(largeurs)}"' in c for c in champs)
