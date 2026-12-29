"""L'animateur crée et modifie les questionnaires de son secteur, et seulement ceux-là."""
import importlib.util
import uuid
from pathlib import Path

import sqlalchemy as sa
from test_selecteur_ateliers import _client_role

RACINE = Path(__file__).resolve().parent.parent


def _creer(client, nom, **plus):
    return client.post("/questionnaires/new", data={"nom": nom, "is_active": "1", **plus})


def test_dans_l_interface_habituelle_aussi(app):
    from app.extensions import db
    from app.models import Questionnaire
    tag = uuid.uuid4().hex[:6]
    anim = _client_role(app, "animateur", "Anim-" + tag)[0]
    # Un autre secteur demandé en douce est ignoré : le sien est imposé.
    assert _creer(anim, "Mien " + tag, secteur="Ailleurs-" + tag).status_code == 302
    voisin = _client_role(app, "animateur", "Ailleurs-" + tag)[0]
    _creer(voisin, "Voisin " + tag)
    with app.app_context():
        mien, autre = (Questionnaire.query.filter_by(nom=f"{n} {tag}").one() for n in ("Mien", "Voisin"))
        commun = Questionnaire(nom="Commun " + tag, is_active=True)
        db.session.add(commun)
        db.session.commit()
        assert [s.secteur for s in mien.secteurs] == ["Anim-" + tag]
        mien, autre, commun = mien.id, autre.id, commun.id
    assert anim.post(f"/questionnaires/{mien}/edit", data={"nom": "Renommé " + tag}).status_code == 302
    for interdit in (autre, commun):
        assert anim.post(f"/questionnaires/{interdit}/edit", data={"nom": "x"}).status_code == 403
    # Supprimer et exporter restent réservés.
    assert anim.post(f"/questionnaires/{mien}/delete").status_code == 403
    assert anim.get(f"/questionnaires/{mien}/export.xlsx").status_code == 403
    with app.app_context():
        noms = {i: db.session.get(Questionnaire, i).nom for i in (mien, autre, commun)}
    assert noms == {mien: "Renommé " + tag, autre: "Voisin " + tag, commun: "Commun " + tag}


def test_les_centres_deja_installes_recoivent_le_droit():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    spec = importlib.util.spec_from_file_location(
        "migration_animateur", RACINE / "migrations/versions/b4e9a2d7f3c8_animateur_questionnaires.py")
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with sa.create_engine("sqlite://").begin() as c, Operations.context(MigrationContext.configure(c)):
        migration.upgrade()  # base sans les tables : ne plante pas
        for sql in ("CREATE TABLE role (id INTEGER, code TEXT)", "CREATE TABLE permission (id INTEGER, code TEXT)",
                    "CREATE TABLE role_permissions (role_id INTEGER, permission_id INTEGER)"):
            c.execute(sa.text(sql))
        migration.upgrade()  # base neuve, sans rôle : rien à faire
        c.execute(sa.text("INSERT INTO role VALUES (1, 'animateur'), (2, 'accueil'), (3, 'finance')"))
        c.execute(sa.text("INSERT INTO permission VALUES (7, 'questionnaires:edit'), (8, 'questionnaires:delete')"))
        c.execute(sa.text("INSERT INTO role_permissions VALUES (1, 9)"))
        migration.upgrade()
        migration.upgrade()
        assert c.execute(sa.text("SELECT role_id, permission_id FROM role_permissions ORDER BY 1, 2")).all() == [(1, 7), (1, 9)]
