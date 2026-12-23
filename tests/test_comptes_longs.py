"""« 62 - Autres services extérieurs » : un compte garde son nom entier.

La colonne des lignes de subvention tenait 20 caractères. Choisir une ligne
type finissait en page d'erreur sur PostgreSQL pour 15 des 17 comptes livrés.
SQLite n'applique pas les longueurs : le défaut n'y paraissait jamais, d'où
la comparaison explicite à la largeur de la colonne dans chaque test.
"""
import importlib.util
import re
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa

LONG = "62 - Autres services extérieurs"
RACINE = Path(__file__).parents[1]
GABARITS = RACINE / "app/templates"
TABLES = ("ligne_budget", "budget_previsionnel_ligne")


@pytest.fixture()
def suf():
    return uuid.uuid4().hex[:8]


def _creer(app, modele, **valeurs):
    with app.app_context():
        from app import models
        from app.extensions import db
        objet = getattr(models, modele)(**valeurs)
        db.session.add(objet)
        db.session.commit()
        return objet.id


def _subvention(app, suf, annee=2072, **valeurs):
    return _creer(app, "Subvention", nom=f"Sub {suf}", secteur="Numérique", annee_exercice=annee, **valeurs)


def _categorie(app, suf, code="62", libelle="Autres services extérieurs", nature="charge"):
    """Une ligne type à soi, rangée sous un compte à soi."""
    with app.app_context():
        from app.extensions import db
        from app.previsionnel.referentiel import (
            BudgetCategorieReferentiel,
            BudgetCompteReferentiel,
        )
        compte = BudgetCompteReferentiel(nature=nature, code=code, libelle=libelle)
        db.session.add(compte)
        db.session.flush()
        categorie = BudgetCategorieReferentiel(compte_id=compte.id, nature=nature, libelle=f"Bus {suf}",
                                               montant_defaut=80.0, actif=True)
        db.session.add(categorie)
        db.session.commit()
        return categorie.id


def _comptes(app, subvention_id):
    """Les comptes enregistrés, dont aucun ne doit déborder de sa colonne."""
    with app.app_context():
        from app.models import LigneBudget
        largeur = LigneBudget.__table__.c.compte.type.length
        comptes = [l.compte for l in LigneBudget.query.filter_by(subvention_id=subvention_id)
                   .order_by(LigneBudget.id)]
        assert all(len(c) <= largeur for c in comptes), (largeur, comptes)
        return comptes


def _comptes_livres(app):
    with app.app_context():
        from app.previsionnel.referentiel import BudgetCompteReferentiel
        return sorted({f"{c.code} - {c.libelle}" for c in BudgetCompteReferentiel.query})


# ---------------------------------------------------------------------------
# La place
# ---------------------------------------------------------------------------

def test_la_colonne_contient_le_plus_long_compte_du_referentiel(app):
    from app.models import LONGUEUR_COMPTE, BudgetPrevisionnelLigne, LigneBudget
    from app.previsionnel.referentiel import BudgetCompteReferentiel
    ref = BudgetCompteReferentiel.__table__.c
    besoin = ref.code.type.length + len(" - ") + ref.libelle.type.length
    for modele in (LigneBudget, BudgetPrevisionnelLigne):
        assert modele.__table__.c.compte.type.length == LONGUEUR_COMPTE >= besoin


def test_la_base_migree_a_la_meme_largeur_que_le_modele(app):
    from app.extensions import db
    from app.models import LONGUEUR_COMPTE
    with app.app_context():
        if db.engine.dialect.name != "postgresql":
            pytest.skip("SQLite n'applique pas les longueurs")
        for table in TABLES:
            colonne = next(c for c in sa.inspect(db.engine).get_columns(table) if c["name"] == "compte")
            assert (colonne["type"].length, colonne["nullable"]) == (LONGUEUR_COMPTE, False), table


def test_les_ecrans_n_acceptent_pas_plus_que_la_base(app):
    """Au-delà, le navigateur arrête la frappe au lieu d'une page d'erreur."""
    from app.models import LONGUEUR_COMPTE
    from app.previsionnel.referentiel import BudgetCompteReferentiel
    vus = 0
    for gabarit in GABARITS.rglob("*.html"):
        for champ in re.findall(r'<input[^>]*\bname="compte"[^>]*>', gabarit.read_text(encoding="utf-8")):
            assert f'maxlength="{LONGUEUR_COMPTE}"' in champ, (gabarit.name, champ)
            vus += 1
    assert vus == 3
    page = (GABARITS / "previsionnel/referentiel.html").read_text(encoding="utf-8")
    ajout = page.split('value="create_compte"')[1].split("</form>")[0]
    ref = BudgetCompteReferentiel.__table__.c
    for nom in ("code", "libelle"):
        assert re.search(rf'name="{nom}" maxlength="{ref[nom].type.length}"', ajout), nom


# ---------------------------------------------------------------------------
# Chaque écran qui range un compte sur une subvention
# ---------------------------------------------------------------------------

def test_tous_les_comptes_livres_s_ajoutent(app, admin_client, suf):
    sid = _subvention(app, suf)
    livres = _comptes_livres(app)
    assert LONG in livres and len(livres) >= 17
    for i, compte in enumerate(livres):
        r = admin_client.post(f"/subvention/{sid}/pilotage", data={
            "action": "add_ligne", "nature": "charge", "compte": compte, "libelle": f"L{i}", "montant_base": "10"})
        assert r.status_code == 302, compte
    assert _comptes(app, sid) == livres
    page = admin_client.get(f"/subvention/{sid}/pilotage").get_data(as_text=True)
    assert LONG in page
    # La saisie d'une dépense filtre par compte : il doit se retrouver tel quel.
    assert LONG in admin_client.get(f"/api/subvention/{sid}/comptes?nature=charge").get_json()["comptes"]
    lignes = admin_client.get(f"/api/subvention/{sid}/lignes", query_string={"compte": LONG}).get_json()["lignes"]
    assert [l["compte"] for l in lignes] == [LONG]


def test_ligne_type_sans_toucher_a_la_case_compte(app, admin_client, suf):
    sid, cat = _subvention(app, suf), _categorie(app, suf)
    r = admin_client.post(f"/subvention/{sid}/pilotage", data={
        "action": "add_ligne", "categorie_ref_id": cat, "compte": ""})
    assert r.status_code == 302 and _comptes(app, sid) == [LONG]


def test_modifier_une_ligne(app, admin_client, suf):
    sid, cat = _subvention(app, suf), _categorie(app, suf)
    lid = _creer(app, "LigneBudget", subvention_id=sid, nature="charge", compte="62", libelle="Bus")
    for envoi in ({"compte": LONG}, {"compte": "62"}, {"compte": "", "categorie_ref_id": cat}):
        r = admin_client.post(f"/ligne/{lid}/edit", data={"nature": "charge", "libelle": "Bus", **envoi})
        assert r.status_code == 302, envoi
        assert _comptes(app, sid) == [envoi["compte"] or LONG]


def test_creer_une_subvention_avec_des_lignes_cochees(app, admin_client, suf):
    cat = _categorie(app, suf)
    r = admin_client.post("/subvention/nouvelle", data={
        "nom": f"Cochée {suf}", "secteur": "Numérique", "annee_exercice": "2072", "categorie_ref_id": [cat]})
    assert r.status_code == 302
    with app.app_context():
        from app.models import Subvention
        sid = Subvention.query.filter_by(nom=f"Cochée {suf}").one().id
    assert _comptes(app, sid) == [LONG]


def test_reconduire_garde_le_compte_entier(app, admin_client, suf):
    annee = 3000 + int(suf[:3], 16)  # exercice à soi : la reconduction prend toute l'année
    sid = _subvention(app, suf, annee=annee)
    _creer(app, "LigneBudget", subvention_id=sid, nature="charge", compte=LONG, libelle="Bus", montant_base=80.0)
    r = admin_client.post("/subventions/reconduire", data={"annee_source": annee, "annee_cible": annee + 1})
    assert r.status_code == 302
    with app.app_context():
        from app.models import Subvention
        copie = Subvention.query.filter_by(nom=f"Sub {suf}", annee_exercice=annee + 1).one().id
    assert _comptes(app, copie) == [LONG]


def test_creer_la_subvention_depuis_le_previsionnel(app, admin_client, suf):
    compte = "74 - Subventions d'exploitation"
    bid = _creer(app, "BudgetPrevisionnel", nom=f"Prév {suf}", annee=2072, secteur="Numérique", statut="brouillon")
    r = admin_client.post(f"/previsionnel/{bid}", data={
        "action": "add_line", "nature": "produit", "compte": compte, "libelle": f"CAF {suf}", "montant": "5000"})
    assert r.status_code == 302
    with app.app_context():
        from app.models import BudgetPrevisionnelLigne
        lid = BudgetPrevisionnelLigne.query.filter_by(budget_id=bid).one().id
    r = admin_client.post(f"/previsionnel/{bid}", data={
        "action": "create_subvention_from_line", "line_id": lid, "subvention_nom": f"Prév {suf}"})
    assert r.status_code == 302
    with app.app_context():
        from app.models import Subvention
        sid = Subvention.query.filter_by(nom=f"Prév {suf}").one().id
    assert _comptes(app, sid) == [compte]


def test_le_plus_long_compte_du_referentiel_passe_partout(app, admin_client, suf):
    """Un centre peut créer ses propres comptes, aux limites du référentiel."""
    code, libelle = (f"62{suf}" + "0" * 20)[:20], ("é" * 160)
    r = admin_client.post("/previsionnel/referentiel", data={
        "action": "create_compte", "nature": "charge", "code": code, "libelle": libelle})
    assert r.status_code == 302
    entier, sid = f"{code} - {libelle}", _subvention(app, suf)
    bid = _creer(app, "BudgetPrevisionnel", nom=f"Prév {suf}", annee=2072, secteur="Numérique", statut="brouillon")
    ligne = {"nature": "charge", "compte": entier, "libelle": "Bus"}
    for url, envoi in ((f"/subvention/{sid}/pilotage", {"action": "add_ligne", "montant_base": "1"}),
                       (f"/previsionnel/{bid}", {"action": "add_line", "montant": "1"})):
        assert admin_client.post(url, data={**ligne, **envoi}).status_code == 302, url
        assert admin_client.get(url).status_code == 200
    assert _comptes(app, sid) == [entier]
    with app.app_context():
        from app.extensions import db
        from app.previsionnel.referentiel import BudgetCompteReferentiel
        # Rangé, pour ne pas s'inviter dans les listes des autres tests.
        BudgetCompteReferentiel.query.filter_by(code=code).delete()
        db.session.commit()


# ---------------------------------------------------------------------------
# La mise à jour d'un centre
# ---------------------------------------------------------------------------

def _migration():
    chemin = RACINE / "migrations/versions/f5c9e3b7a2d4_compte_ligne_budget_long.py"
    spec = importlib.util.spec_from_file_location("revision_compte_long", chemin)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def test_migration_rejouable_et_sans_perte(app, suf):
    """Rejouée sur les tables d'un centre qui a déjà ses lignes, à part des vraies."""
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    from app.extensions import db
    from app.models import LONGUEUR_COMPTE
    migration = _migration()
    assert migration.LONGUEUR == LONGUEUR_COMPTE and migration.TABLES == TABLES
    with app.app_context():
        postgres = db.engine.dialect.name == "postgresql"
        moteur = sa.create_engine(db.engine.url) if postgres else sa.create_engine("sqlite://")
    try:
        with moteur.connect() as cnx, cnx.begin() as transaction:
            if postgres:
                cnx.exec_driver_sql(f'CREATE SCHEMA "essai_{suf}"')
                cnx.exec_driver_sql(f'SET LOCAL search_path TO "essai_{suf}"')

            def largeurs():
                return [next(c for c in sa.inspect(cnx).get_columns(t) if c["name"] == "compte")["type"].length
                        for t in TABLES]

            with Operations.context(MigrationContext.configure(cnx)):
                migration.upgrade()          # tables absentes : sans effet
                for table, largeur in zip(TABLES, (20, 120)):
                    cnx.exec_driver_sql(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, "
                                        f"compte VARCHAR({largeur}) DEFAULT '60' NOT NULL)")
                    cnx.exec_driver_sql(f"INSERT INTO {table} (id, compte) VALUES (1, '63 - Impôts et taxes')")
                migration.upgrade()
                migration.upgrade()          # rejouée au démarrage : sans effet
                assert largeurs() == ([LONGUEUR_COMPTE] * 2 if postgres else [20, 120])
                for table in TABLES:
                    cnx.execute(sa.text(f"INSERT INTO {table} (id, compte) VALUES (2, :c)"), {"c": LONG})
                    cnx.exec_driver_sql(f"INSERT INTO {table} (id) VALUES (3)")
                migration.downgrade()        # ne coupe aucun compte
                for table in TABLES:
                    assert cnx.exec_driver_sql(f"SELECT compte FROM {table} ORDER BY id").scalars().all() == [
                        "63 - Impôts et taxes", LONG, "60"]
                    with pytest.raises(sa.exc.IntegrityError), cnx.begin_nested():
                        cnx.exec_driver_sql(f"INSERT INTO {table} (id, compte) VALUES (4, NULL)")
            transaction.rollback()
    finally:
        moteur.dispose()
