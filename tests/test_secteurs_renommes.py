"""Renommer un secteur renomme ses fiches ; modifier un compte garde son secteur.

Les fiches portent le NOM du secteur. Le renommer n'y touchait pas : les
bilans comptaient deux secteurs, et le responsable, resté à l'ancien nom, ne
voyait pas les nouvelles fiches. Et modifier le compte d'une personne dont le
secteur était désactivé effaçait ce secteur : ses écrans lui étaient refusés.
"""
import datetime as dt
import importlib.util
import json
import re
import uuid
from pathlib import Path

import pytest
from test_secteurs_partout import _creer, _garnir
from test_selecteur_ateliers import _client_role

RACINE = Path(__file__).parents[1]


@pytest.fixture()
def secteur(app, request):
    """Fabrique de secteurs, retirés à la fin : la liste est commune à la session."""
    crees = []

    def _secteur(debut="Jeunes", actif=True):
        suf = uuid.uuid4().hex[:6]
        nom = f"{debut} {suf}"
        crees.append(_creer(app, "Secteur", code=f"s_{suf}", label=nom, is_active=actif))
        return crees[-1], nom

    def _ranger():
        with app.app_context():
            from app.extensions import db
            from app.models import Secteur
            Secteur.query.filter(Secteur.id.in_(crees)).delete()
            db.session.commit()
    request.addfinalizer(_ranger)
    return _secteur


@pytest.fixture()
def sauvegardes(monkeypatch):
    """Compte les sauvegardes au lieu de les faire (elles ont leurs propres tests)."""
    faites = []
    from app.services import imports_lots
    monkeypatch.setattr(imports_lots, "sauvegarder_avant_import", lambda: faites.append(1) or "lot")
    return faites


def _renommer(client, sid, nom):
    r = client.post(f"/admin/secteurs/{sid}/rename", data={"label": nom})
    assert r.status_code == 302
    return _messages(client)


def _rattacher(client, ancien, sid):
    assert client.post("/admin/secteurs/rattacher", data={"ancien": ancien, "secteur_id": sid}).status_code == 302
    return _messages(client)


def _messages(client):
    with client.session_transaction() as s:
        return " | ".join(m for _c, m in s.pop("_flashes", []))


def _nb(app, nom):
    with app.app_context():
        from app.secteurs import nb_fiches
        return nb_fiches(nom)


def _lire(app, modele, champ, **filtre):
    with app.app_context():
        from app import models
        return [getattr(o, champ) for o in getattr(models, modele).query.filter_by(**filtre).order_by("id")]


# ---------------------------------------------------------------------------
# Renommer
# ---------------------------------------------------------------------------

def test_tout_ce_qui_porte_le_nom_suit(app, admin_client, secteur, sauvegardes):
    sid, ancien = secteur()
    nouveau = ancien.replace("Jeunes", "Jeunesse")
    _garnir(app, ancien)
    responsable, email = _client_role(app, "responsable_secteur", ancien)
    salarie = _creer(app, "Salarie", nom="Test", secteur=ancien, type_contrat="cdi", etp=1.0)
    avant = _nb(app, ancien)
    assert avant >= 9

    message = _renommer(admin_client, sid, nouveau)
    assert f"{avant} fiches" in message
    assert (_nb(app, ancien), _nb(app, nouveau)) == (0, avant)
    assert _lire(app, "User", "secteur_assigne", email=email) == [nouveau]
    assert _lire(app, "Salarie", "secteur", id=salarie) == [nouveau]
    assert sauvegardes == []  # renommer se défait en renommant : inutile d'attendre une sauvegarde
    # Un seul secteur dans les filtres, et le responsable voit toujours ses subventions.
    page = admin_client.get("/stats-bilans").get_data(as_text=True)
    assert nouveau in page and f">{ancien}<" not in page
    page = responsable.get("/subventions").get_data(as_text=True)
    assert f'name="secteur" value="{nouveau}"' in page and ancien not in page

    _renommer(admin_client, sid, ancien)
    assert (_nb(app, ancien), _nb(app, nouveau)) == (avant, 0)
    with app.app_context():
        from app.extensions import db
        from app.models import Salarie
        db.session.delete(db.session.get(Salarie, salarie))
        db.session.commit()


def test_les_autres_secteurs_ne_bougent_pas(app, admin_client, secteur):
    sid, ancien = secteur()
    _, voisin = secteur("Jeunes et familles")
    for nom in (ancien, voisin):
        _garnir(app, nom)
    avant = _nb(app, voisin)
    _renommer(admin_client, sid, ancien + " bis")
    assert _nb(app, voisin) == avant


def test_les_fiches_ne_se_disent_pas_modifiees(app, admin_client, secteur):
    sid, ancien = secteur()
    hier = dt.datetime(2024, 5, 6, 7, 8)
    pid = _creer(app, "Participant", nom="Date", prenom="Ada", created_secteur=ancien, updated_at=hier)
    _renommer(admin_client, sid, ancien + " bis")
    assert _lire(app, "Participant", "updated_at", id=pid) == [hier]
    assert _lire(app, "Participant", "created_secteur", id=pid) == [ancien + " bis"]


@pytest.mark.parametrize("saisie", ["", "   ", "x" * 81, "__ALL__"])
def test_un_nom_impossible_ne_change_rien(app, admin_client, secteur, saisie):
    sid, ancien = secteur()
    _renommer(admin_client, sid, saisie)
    assert _lire(app, "Secteur", "label", id=sid) == [ancien]


def test_prendre_le_nom_d_un_autre_secteur_est_refuse(app, admin_client, secteur, sauvegardes):
    """Même à un accent ou une majuscule près : la répartition les confondrait."""
    sid, ancien = secteur("Jeunes")
    _, voisin = secteur("Santé")
    _garnir(app, ancien)
    avant = _nb(app, ancien)
    for nom in (voisin, voisin.replace("Santé", "SANTE")):
        assert "Un autre secteur" in _renommer(admin_client, sid, nom)
    assert _nb(app, ancien) == avant and sauvegardes == []


def test_la_base_refuse_tout_revient(app, secteur, monkeypatch):
    """Fiches, nom et fichier des modèles d'émargement : tout ou rien."""
    sid, ancien = secteur()
    _garnir(app, ancien)
    avant = _nb(app, ancien)
    with app.app_context():
        from app.activite.services.emargement_models import get_model, upsert_model
        from app.extensions import db
        from app.models import Secteur
        from app.secteurs import renommer_secteur
        cle = upsert_model({"label": f"Feuille {ancien}", "secteur": ancien, "is_active": True})["key"]

        def _panne():
            raise RuntimeError("panne")
        with monkeypatch.context() as m:
            m.setattr(db.session, "commit", _panne)
            with pytest.raises(RuntimeError):
                renommer_secteur(db.session.get(Secteur, sid), ancien + " bis")
        assert get_model(cle)["secteur"] == ancien
        assert _nb(app, ancien) == avant
        renommer_secteur(db.session.get(Secteur, sid), ancien + " bis")
        assert get_model(cle)["secteur"] == ancien + " bis"


def test_les_photos_du_bilan_restent_visibles(app, admin_client, secteur):
    """Leur dossier garde l'ancien nom."""
    sid, ancien = secteur()
    chemin = f"bilans_lourds/2026/{ancien.replace(' ', '_')}/{uuid.uuid4().hex[:8]}.jpg"
    _creer(app, "BilanLourdNarratif", annee=2026, secteur=ancien, photos_json=json.dumps([{"path": chemin}]))
    fichier = Path(app.config["APP_UPLOAD_DIR"]) / chemin
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_bytes(b"photo")
    responsable, _ = _client_role(app, "responsable_secteur", ancien)
    voisin, _ = _client_role(app, "responsable_secteur", secteur("Voisin")[1])
    assert responsable.get(f"/media/{chemin}").status_code == 200
    _renommer(admin_client, sid, ancien + " bis")
    assert responsable.get(f"/media/{chemin}").status_code == 200
    assert voisin.get(f"/media/{chemin}").status_code == 404


def test_un_arrete_garde_son_nom_et_son_secteur_le_retrouve(app, admin_client, secteur):
    """« Il ne bougera plus » : c'est une pièce justificative."""
    sid, ancien = secteur()
    _, voisin = secteur("Voisin")
    annee = 2300 + int(uuid.uuid4().hex[:3], 16)  # un seul arrêté par date
    arrete = _creer(app, "RepartitionArretee", annee_scolaire=annee, date_arrete=dt.date(2026, 6, 30),
                    total_du=100.0, total_regle=100.0)
    for nom, montant in ((ancien, 60.0), (voisin, 40.0)):
        _creer(app, "RepartitionArreteeLigne", arrete_id=arrete, secteur=nom, participant_nom=f"Ada {nom}",
               venues=3, montant_du=montant, montant_regle=montant)
    responsable, _ = _client_role(app, "responsable_secteur", ancien)
    _renommer(admin_client, sid, ancien + " bis")
    assert _lire(app, "RepartitionArreteeLigne", "secteur", arrete_id=arrete) == [ancien, voisin]
    page = responsable.get(f"/repartition-participation?annee={annee}&arrete={arrete}").get_data(as_text=True)
    assert f"Ada {ancien}" in page and "60.00" in page
    assert f"Ada {voisin}" not in page
    with app.app_context():
        from app.extensions import db
        from app.models import RepartitionArretee
        db.session.delete(db.session.get(RepartitionArretee, arrete))
        db.session.commit()


def test_un_ancien_nom_redonne_n_ouvre_rien(app, admin_client, secteur):
    sid, ancien = secteur()
    _renommer(admin_client, sid, ancien + " bis")
    with app.app_context():
        from app.secteurs import noms_du_secteur
        assert noms_du_secteur(ancien + " bis") == {ancien, ancien + " bis"}
    repris = _creer(app, "Secteur", code=uuid.uuid4().hex[:8], label=ancien)
    with app.app_context():
        from app.extensions import db
        from app.models import Secteur
        from app.secteurs import noms_du_secteur
        assert noms_du_secteur(ancien + " bis") == {ancien + " bis"}
        db.session.delete(db.session.get(Secteur, repris))
        db.session.commit()


# ---------------------------------------------------------------------------
# Rattacher les fiches des renommages d'autrefois
# ---------------------------------------------------------------------------

def test_les_anciens_noms_se_rattachent(app, admin_client, secteur, sauvegardes):
    sid, nom = secteur("Jeunesse")
    perdu = f"Jeunes d'avant {uuid.uuid4().hex[:6]}"
    for n in (perdu, nom):
        _garnir(app, n)
    _, email = _client_role(app, "responsable_secteur", perdu)
    # Ce qui n'accepte un secteur qu'une fois : lien en double, notes de la même année.
    part = _creer(app, "Partenaire", nom=f"Partenaire {perdu}")
    for n in (perdu, nom):
        _creer(app, "PartenaireSecteur", partenaire_id=part, secteur=n)
        _creer(app, "BilanLourdNarratif", annee=2025, secteur=n, faits_marquants=f"Texte de {n}",
               photos_json=json.dumps([{"path": n}]))
    page = admin_client.get("/admin/secteurs").get_data(as_text=True)
    bloc = page.split('id="anciens-noms"')[1].split("Créer un secteur")[0]
    assert perdu.replace("'", "&#39;") in bloc and "1 compte utilisateur" in bloc

    total = _nb(app, perdu) + _nb(app, nom)
    assert "rejoint" in _rattacher(admin_client, perdu, sid)
    assert sauvegardes == [1]
    assert _nb(app, perdu) == 0 and _nb(app, nom) == total - 2  # le lien et la note en double
    assert _lire(app, "User", "secteur_assigne", email=email) == [nom]
    assert _lire(app, "PartenaireSecteur", "secteur", partenaire_id=part) == [nom]
    (texte,) = _lire(app, "BilanLourdNarratif", "faits_marquants", secteur=nom)
    assert f"Texte de {nom}" in texte and f"Texte de {perdu}" in texte
    (photos,) = _lire(app, "BilanLourdNarratif", "photos_json", secteur=nom)
    assert [p["path"] for p in json.loads(photos)] == [nom, perdu]
    page = admin_client.get("/admin/secteurs").get_data(as_text=True)
    assert perdu.replace("'", "&#39;") not in page


def test_sans_sauvegarde_pas_de_fusion(app, admin_client, secteur, monkeypatch):
    from app.services import imports_lots

    def _panne():
        raise imports_lots.SauvegardeImpossible("disque plein")
    monkeypatch.setattr(imports_lots, "sauvegarder_avant_import", _panne)
    sid, nom = secteur()
    perdu = f"Perdu {uuid.uuid4().hex[:6]}"
    _garnir(app, perdu)
    avant = _nb(app, perdu)
    assert "sauvegarde" in _rattacher(admin_client, perdu, sid)
    # Prendre un nom que d'autres fiches portent déjà, c'est aussi une fusion.
    assert "sauvegarde" in _renommer(admin_client, sid, perdu)
    assert _nb(app, perdu) == avant and _lire(app, "Secteur", "label", id=sid) == [nom]


def test_un_secteur_de_la_liste_ne_se_rattache_pas(app, admin_client, secteur, sauvegardes):
    sid, nom = secteur()
    _, voisin = secteur("Voisin", actif=False)
    _garnir(app, voisin)
    avant = _nb(app, voisin)
    _rattacher(admin_client, voisin, sid)
    _rattacher(admin_client, "__ALL__", sid)
    assert "Choisissez" in _rattacher(admin_client, voisin, "")
    assert _nb(app, voisin) == avant


def test_ces_pages_demandent_le_droit(app, secteur):
    sid, nom = secteur()
    client, _ = _client_role(app, "responsable_secteur", nom)
    assert client.post("/admin/secteurs/rattacher", data={"ancien": "x", "secteur_id": sid}).status_code == 403
    assert client.post(f"/admin/secteurs/{sid}/rename", data={"label": "x"}).status_code == 403


# ---------------------------------------------------------------------------
# Créer un secteur n'en débaptise plus un autre
# ---------------------------------------------------------------------------

def test_recreer_l_ancien_nom_ne_touche_pas_au_secteur_renomme(app, admin_client):
    suf = uuid.uuid4().hex[:6]
    noms = [f"Jeunes {suf}", f"Jeunesse {suf}"]
    try:
        admin_client.post("/admin/secteurs", data={"label": noms[0]})
        (sid,) = _lire(app, "Secteur", "id", label=noms[0])
        _renommer(admin_client, sid, noms[1])
        admin_client.post("/admin/secteurs", data={"label": noms[0]})
        assert _lire(app, "Secteur", "label", id=sid) == [noms[1]]
        assert len(_lire(app, "Secteur", "id", label=noms[0])) == 1
        # Le même nom sans accent ni majuscule n'en crée pas un second.
        admin_client.post("/admin/secteurs", data={"label": noms[1].upper()})
        assert _lire(app, "Secteur", "label", id=sid) == [noms[1]]
        assert _lire(app, "Secteur", "id", label=noms[1].upper()) == []
    finally:
        with app.app_context():
            from app.extensions import db
            from app.models import Secteur
            Secteur.query.filter(Secteur.label.like(f"%{suf}%")).delete(synchronize_session=False)
            db.session.commit()


# ---------------------------------------------------------------------------
# Modifier un compte
# ---------------------------------------------------------------------------

def test_modifier_un_compte_garde_son_secteur_desactive(app, admin_client, secteur):
    _, ferme = secteur("Fermé", actif=False)
    personne, email = _client_role(app, "responsable_secteur", ferme)
    (uid,) = _lire(app, "User", "id", email=email)
    url = f"/admin/users/{uid}/edit"
    page = admin_client.get(url).get_data(as_text=True)
    liste = re.search(r'<select id="compte_secteur".*?</select>', page, re.S).group(0)
    assert re.findall(r'<option value="([^"]*)" selected>', liste) == [ferme]

    admin_client.post(url, data={"nom": "Nouveau nom", "secteur_assigne": ferme})
    assert _lire(app, "User", "secteur_assigne", id=uid) == [ferme]
    assert _lire(app, "User", "nom", id=uid) == ["Nouveau nom"]
    assert personne.get("/subventions").status_code == 200

    # Un autre secteur fermé, lui, ne se choisit pas ; un actif oui ; vider reste possible.
    _, autre = secteur("Autre fermé", actif=False)
    _, actif = secteur("Actif")
    for envoye, attendu in ((autre, ferme), (actif, actif), (ferme, actif), ("", None)):
        admin_client.post(url, data={"nom": "Nouveau nom", "secteur_assigne": envoye})
        assert _lire(app, "User", "secteur_assigne", id=uid) == [attendu], envoye


# ---------------------------------------------------------------------------
# Garde-barrières
# ---------------------------------------------------------------------------

def test_toute_colonne_secteur_suit_ou_est_figee_expres(app):
    from app.extensions import db
    from app.secteurs import COLONNES_FIGEES, LONGUEUR_NOM, colonnes_de_secteur
    suivies = {(c.table.name, c.name) for c in colonnes_de_secteur()}
    toutes = {(t.name, c.name) for t in db.metadata.tables.values() for c in t.columns if "secteur" in c.name}
    assert toutes - suivies == COLONNES_FIGEES | {("atelier_activite", "est_intersecteur")}
    assert len(suivies) >= 34 and ("user", "secteur_assigne") in suivies
    assert min(c.type.length for c in colonnes_de_secteur()) == LONGUEUR_NOM


def test_les_tables_a_secteur_unique_sont_toutes_prevues(app):
    """Une nouvelle contrainte ferait échouer la fusion : elle doit s'y préparer."""
    from sqlalchemy import UniqueConstraint

    from app.secteurs import colonnes_de_secteur
    uniques = {c.table.name for c in colonnes_de_secteur()
               if c.unique or any(c.name in {x.name for x in k.columns} for k in c.table.constraints
                                  if isinstance(k, UniqueConstraint))
               or any(i.unique and c.name in i.columns for i in c.table.indexes)}
    assert uniques == {"partenaire_secteur", "questionnaire_secteur", "bilan_lourd_narratif"}


def test_la_migration_conserve_et_se_rejoue():
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    chemin = RACINE / "migrations/versions/a6d0f4c8b3e5_secteur_anciens_noms.py"
    spec = importlib.util.spec_from_file_location("migration_secteur", chemin)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    moteur = sa.create_engine("sqlite://")
    with moteur.begin() as c:
        with Operations.context(MigrationContext.configure(c)):
            migration.upgrade()  # base sans la table : ne plante pas
            c.execute(sa.text("CREATE TABLE secteur (id INTEGER PRIMARY KEY, label VARCHAR(120))"))
            c.execute(sa.text("INSERT INTO secteur (label) VALUES ('Santé')"))
            migration.upgrade()
            migration.upgrade()
            assert c.execute(sa.text("SELECT label, anciens_noms FROM secteur")).all() == [("Santé", None)]
            migration.downgrade()
            migration.downgrade()
            assert c.execute(sa.text("SELECT * FROM secteur")).all() == [(1, "Santé")]
