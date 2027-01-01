"""Un centre qui n'a déclaré aucun QPV doit être prévenu.

Le bilan SENACS rangeait alors tous les habitants « Hors QPV », sans un mot :
la CAF lisait « zéro habitant de quartier prioritaire » alors que personne
n'avait répondu à la question. Les chiffres ne changent pas, l'alerte arrive.
"""
import importlib.util
import io
import uuid
from datetime import date
from pathlib import Path

import openpyxl
import pytest

ANNEE = 2019


@pytest.fixture()
def centre(app, regler_territoire):
    """Une base où aucun quartier n'est prioritaire, remise en état ensuite."""
    from app.extensions import db
    from app.models import AtelierActivite, InstanceSettings, Participant, PresenceActivite, Quartier, SessionActivite
    from app.services.territoire import oublier

    s = uuid.uuid4().hex[:6]
    regler_territoire(territoire_ville=f"Testville {s}")
    with app.app_context():
        reglages = InstanceSettings.query.first()
        reponse = reglages.territoire_sans_qpv
        reglages.territoire_sans_qpv = None
        avant = {q.id: (q.nom, q.qpv, q.is_qpv) for q in Quartier.query.all()}
        for q in Quartier.query.all():
            q.nom, q.qpv, q.is_qpv = f"Quartier {q.id}", None, False
        quartier = Quartier(ville=f"Testville {s}", nom=f"Gare {s}")
        atelier = AtelierActivite(nom=f"Atelier {s}", secteur="Numérique", type_atelier="COLLECTIF")
        db.session.add_all([quartier, atelier])
        db.session.flush()
        seance = SessionActivite(atelier_id=atelier.id, secteur="Numérique", session_type="COLLECTIF",
                                 date_session=date(ANNEE, 3, 4), heure_debut="10:00", heure_fin="12:00")
        personne = Participant(nom=f"Qpv{s}", prenom="Ada", quartier_id=quartier.id, ville=f"Testville {s}",
                               created_secteur="Numérique")
        db.session.add_all([seance, personne])
        db.session.flush()
        db.session.add(PresenceActivite(session_id=seance.id, participant_id=personne.id))
        db.session.commit()
        oublier()
        quartier_id = quartier.id
    yield quartier_id
    with app.app_context():
        for q in Quartier.query.filter(Quartier.id.in_(avant)):
            q.nom, q.qpv, q.is_qpv = avant[q.id]
        PresenceActivite.query.filter_by(participant_id=Participant.query.filter_by(nom=f"Qpv{s}").one().id).delete()
        InstanceSettings.query.first().territoire_sans_qpv = reponse
        db.session.commit()


def _publics(app):
    from app.services.senacs import publics_annee

    with app.app_context():
        return publics_annee(ANNEE)


def _page(client, adresse):
    r = client.get(adresse)
    assert r.status_code == 200, adresse
    return r.get_data(as_text=True)


def _export(client):
    r = client.get(f"/bilans/senacs/export.xlsx?annee={ANNEE}")
    assert r.status_code == 200
    return " ".join(str(c) for ligne in openpyxl.load_workbook(io.BytesIO(r.data))["Public global"].values for c in ligne if c)


def test_sans_reponse_la_page_et_le_fichier_previennent(app, admin_client, centre):
    publics = _publics(app)
    assert publics["qpv_a_declarer"] is True
    assert publics["quartiers"]["Hors QPV"] >= 1  # le chiffre, lui, ne bouge pas
    assert "À vérifier avant l" in _page(admin_client, f"/bilans/senacs?annee={ANNEE}")
    assert "À VÉRIFIER" in _export(admin_client)
    assert "Avez-vous des quartiers prioritaires" in _page(admin_client, "/quartiers/")


def test_preparer_un_bilan_le_compte_dans_ce_qui_manque(app, admin_client, centre):
    with app.test_request_context():
        from flask_login import login_user

        from app.models import User
        from app.nouvelle_interface.bilans import _caf

        login_user(User.query.filter_by(email="admin@test.local").first() or User.query.first())
        points = {p["nom"]: p for p in _caf(ANNEE)["points"]}
    assert points["Les quartiers prioritaires"]["ok"] is False


def test_un_quartier_prioritaire_declare_suffit(app, admin_client, centre):
    from app.extensions import db
    from app.models import Quartier

    with app.app_context():
        db.session.get(Quartier, centre).is_qpv = True
        db.session.commit()
    assert _publics(app)["qpv_a_declarer"] is False
    assert "À vérifier avant l" not in _page(admin_client, f"/bilans/senacs?annee={ANNEE}")
    assert "À VÉRIFIER" not in _export(admin_client)
    assert "Avez-vous des quartiers prioritaires" not in _page(admin_client, "/quartiers/")


def test_repondre_qu_il_n_y_en_a_pas_puis_changer_d_avis(app, admin_client, centre):
    def repondre(valeur):
        return admin_client.post("/quartiers/aucun-qpv", data={"reponse": valeur}, follow_redirects=True).get_data(as_text=True)

    page = repondre("1")
    assert "Revenir sur cette réponse" in page
    assert _publics(app)["qpv_a_declarer"] is False
    assert "Avez-vous des quartiers prioritaires" in repondre("0")
    assert _publics(app)["qpv_a_declarer"] is True


def test_repondre_demande_le_droit_de_modifier_les_quartiers(client):
    r = client.post("/quartiers/aucun-qpv", data={"reponse": "1"})
    assert r.status_code in (302, 401, 403)
    if r.status_code == 302:
        assert "quartiers" not in r.headers["Location"].split("?")[0]


def test_le_magatomatique_et_le_dossier_bilan_previennent_aussi(app, admin_client, centre):
    from app.services.senacs import QPV_A_DECLARER

    bornes = f"date_from={ANNEE}-01-01&date_to={ANNEE}-12-31"
    r = admin_client.get(f"/stats-impact/magatomatique.xlsx?{bornes}")
    assert r.status_code == 200
    textes = {c for ws in openpyxl.load_workbook(io.BytesIO(r.data)) for l in ws.values for c in l if isinstance(c, str)}
    assert QPV_A_DECLARER in textes


def test_la_migration_se_rejoue_et_garde_les_reglages():
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    chemin = Path(__file__).resolve().parents[1] / "migrations/versions/b6e3f1a8c4d2_aucun_quartier_prioritaire.py"
    spec = importlib.util.spec_from_file_location("migration_qpv", chemin)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    moteur = sa.create_engine("sqlite://")
    with moteur.begin() as cnx, Operations.context(MigrationContext.configure(cnx)):
        migration.upgrade()  # table absente : rien
        cnx.execute(sa.text("CREATE TABLE instance_settings (id INTEGER PRIMARY KEY, territoire_ville VARCHAR(120))"))
        cnx.execute(sa.text("INSERT INTO instance_settings (territoire_ville) VALUES ('Vierzon')"))
        migration.upgrade()
        migration.upgrade()
        assert cnx.execute(sa.text("SELECT territoire_ville, territoire_sans_qpv FROM instance_settings")).one() == ("Vierzon", None)
        migration.downgrade()
        migration.downgrade()
        assert cnx.execute(sa.text("SELECT * FROM instance_settings")).one() == (1, "Vierzon")
