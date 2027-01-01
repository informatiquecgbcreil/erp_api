"""La base retrouve vite ce qu'on lui demande, et survit à un redémarrage."""
import importlib.util
import uuid
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]


def _charger(chemin):
    spec = importlib.util.spec_from_file_location("charge_" + uuid.uuid4().hex, RACINE / chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _charger("migrations/versions/a4c7e2b9d1f5_index_de_rapidite.py")


@pytest.mark.parametrize("table, colonne", MIGRATION.LIENS)
def test_le_lien_a_son_index_dans_la_base_et_dans_le_modele(app, table, colonne):
    import sqlalchemy as sa

    from app.extensions import db

    with app.app_context():
        index = [i["column_names"] for i in sa.inspect(db.engine).get_indexes(table)]
        assert index.count([colonne]) == 1, index
        assert db.metadata.tables[table].c[colonne].index


def test_la_migration_se_rejoue_sans_rien_perdre():
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    def noms(c, table):
        return {i["name"] for i in sa.inspect(c).get_indexes(table)}

    with sa.create_engine("sqlite://").begin() as c, Operations.context(MigrationContext.configure(c)):
        MIGRATION.upgrade()  # base sans les tables : ne plante pas
        c.execute(sa.text("CREATE TABLE presence_activite (id INTEGER, session_id INTEGER, participant_id INTEGER)"))
        c.execute(sa.text("CREATE TABLE depense (id INTEGER, ligne_budget_id INTEGER)"))  # colonne manquante
        # Posé à la main par un informaticien : on ne le double pas.
        c.execute(sa.text("CREATE INDEX a_la_main ON depense (ligne_budget_id)"))
        c.execute(sa.text("INSERT INTO presence_activite VALUES (1, 2, 3)"))
        MIGRATION.upgrade()
        MIGRATION.upgrade()
        assert noms(c, "presence_activite") == {"ix_presence_activite_participant_id"}
        assert noms(c, "depense") == {"a_la_main"}
        MIGRATION.downgrade()
        MIGRATION.downgrade()
        assert noms(c, "presence_activite") == set() and noms(c, "depense") == {"a_la_main"}
        assert c.execute(sa.text("SELECT * FROM presence_activite")).all() == [(1, 2, 3)]


def test_un_redemarrage_de_la_base_ne_se_voit_pas(app, admin_client, dialecte):
    """Connexions coupées par PostgreSQL : la page suivante s'affiche quand même."""
    import sqlalchemy as sa

    from app.extensions import db

    if dialecte != "postgresql":
        pytest.skip("Seul PostgreSQL coupe des connexions")
    assert admin_client.get("/participants/").status_code == 200
    with app.app_context():
        adresse = db.engine.url
    a_part = sa.create_engine(adresse, poolclass=sa.pool.NullPool)  # hors de la réserve de l'application
    with a_part.connect() as c:
        coupees = c.execute(sa.text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                                    "WHERE datname = current_database() AND pid <> pg_backend_pid()")).all()
    assert coupees
    assert admin_client.get("/participants/").status_code == 200


def test_la_verification_des_connexions_est_active(app):
    from config import Config

    assert Config.SQLALCHEMY_ENGINE_OPTIONS["pool_pre_ping"] is True
    # Les valeurs saisies restent absentes des messages d'erreur (RGPD).
    assert Config.SQLALCHEMY_ENGINE_OPTIONS["hide_parameters"] is True


@pytest.mark.parametrize("adresse, attendu", [
    ("postgresql+psycopg://erp:erp@localhost/erp", "postgresql+psycopg://erp:***@localhost/erp"),
    ("postgresql://mcs:S3cret@db:5432/mcs", "postgresql://mcs:***@db:5432/mcs"),
    ("postgresql://mcs:a%40b@db/mcs", "postgresql://mcs:***@db/mcs"),
    ("postgresql://mcs:a@b@db/mcs", "postgresql://mcs:***@db/mcs"),
    ("postgresql://mcs@db/mcs", "postgresql://mcs@db/mcs"),
    ("sqlite:///base.db", "sqlite:///base.db"),
    ("postgresql://mcs:S3cret@[db/mcs", "(adresse illisible, masquée)"),
])
def test_le_diagnostic_ne_montre_jamais_le_mot_de_passe(adresse, attendu):
    assert _charger("tools/preflight_deploy.py")._mask_db_url(adresse) == attendu
