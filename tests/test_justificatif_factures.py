"""Ce que le budget compte comme dépensé, le justificatif du financeur le montre.

Une facture validée créait des dépenses sans écrire qui les paie : comptées
dans le budget, absentes du justificatif et du pilotage annuel.
"""
import importlib.util
import re
from pathlib import Path

import sqlalchemy as sa
from test_factures_lignes import _ajouter, facture  # noqa: F401

RACINE = Path(__file__).resolve().parent.parent


def _justificatif(client, sub_id):
    return client.get(f"/subvention/{sub_id}/justificatif").get_data(as_text=True)


def test_une_facture_validee_figure_au_justificatif(app, admin_client, facture):  # noqa: F811
    from app.extensions import db
    from app.models import Depense, LigneBudget, Subvention
    _ajouter(admin_client, facture, quantite="2", prix_unitaire="125")
    admin_client.post(facture["url"] + "/validate")
    article = f"Article {facture['suf']}"
    page = _justificatif(admin_client, facture["sub"])
    assert article in page and "cette subvention — 250.00 €" in page
    with app.app_context():
        depense = Depense.query.filter_by(libelle=article).one()
        assert (depense.statut_affectation, depense.reste_a_affecter) == ("ok", 0)
        # Une seule fois : ni le budget ni le pilotage ne la doublent.
        assert db.session.get(LigneBudget, facture["ligne"]).engage == 250
        assert db.session.get(Subvention, facture["sub"]).total_impute_affectations == 250
        depense_id = depense.id
        # Une dépense ancienne, sans aucune part : le budget la compte, le justificatif aussi.
        db.session.delete(depense.affectations[0])
        db.session.commit()
        assert db.session.get(LigneBudget, facture["ligne"]).engage == 250
    assert "cette subvention — 250.00 €" in _justificatif(admin_client, facture["sub"])
    # Supprimée, elle ne compte plus nulle part.
    with app.app_context():
        db.session.get(Depense, depense_id).est_supprimee = True
        db.session.commit()
    assert article not in _justificatif(admin_client, facture["sub"])


def test_une_part_seulement_ne_compte_que_pour_sa_part(app, admin_client, facture):  # noqa: F811
    from app.extensions import db
    from app.models import Depense, DepenseAffectation
    with app.app_context():
        db.session.add(Depense(ligne_budget_id=facture["ligne"], libelle="Partagée " + facture["suf"], montant=400, affectations=[
            DepenseAffectation(source_type="subvention", subvention_id=facture["sub"], ligne_budget_id=facture["ligne"], montant=300),
            DepenseAffectation(source_type="fonds_propres", libelle_source="Fonds propres", montant=100)]))
        db.session.commit()
    page = _justificatif(admin_client, facture["sub"])
    assert "Partagée " + facture["suf"] in page and "cette subvention — 300.00 €" in page


def test_les_depenses_deja_enregistrees_sont_reparees():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    spec = importlib.util.spec_from_file_location(
        "migration_parts", RACINE / "migrations/versions/c7d2f5a9e1b6_parts_des_factures.py")
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with sa.create_engine("sqlite://").begin() as c, Operations.context(MigrationContext.configure(c)):
        migration.upgrade()  # base sans les tables : ne plante pas
        for sql in re.split(r";\s*", """
            CREATE TABLE ligne_budget (id INTEGER, subvention_id INTEGER, nature TEXT);
            CREATE TABLE depense (id INTEGER, ligne_budget_id INTEGER, montant FLOAT, created_at TEXT);
            CREATE TABLE depense_affectation (id INTEGER PRIMARY KEY, depense_id INTEGER, source_type TEXT,
                subvention_id INTEGER, ligne_budget_id INTEGER, montant FLOAT, created_at TEXT);
            INSERT INTO ligne_budget VALUES (5, 9, 'charge'), (6, 9, 'produit');
            INSERT INTO depense VALUES (1, 5, 250, NULL), (2, 5, 400, NULL), (3, NULL, 80, NULL), (4, 6, 70, NULL);
            INSERT INTO depense_affectation (depense_id, source_type, montant) VALUES (2, 'fonds_propres', 100)"""):
            c.execute(sa.text(sql))
        migration.upgrade()
        migration.upgrade()
        parts = c.execute(sa.text("SELECT depense_id, source_type, subvention_id, ligne_budget_id, montant "
                                  "FROM depense_affectation ORDER BY depense_id")).all()
    # La facture reçoit sa part ; un partage incomplet reste à la personne ; sans ligne, on ne devine pas.
    assert parts == [(1, "subvention", 9, 5, 250), (2, "fonds_propres", None, None, 100)]
