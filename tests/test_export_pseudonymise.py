"""Export pseudonymisé du Magatomatique dynamique et journal des exports.

Décisions de l'architecte fonctionnelle : code aléatoire stable à la place
du nom, âge exact conservé (bilans), mêmes droits que le nominatif, code
effacé à l'anonymisation, chaque export journalisé sans aucun nom.
"""
import importlib.util
import json
import os
import shutil
import subprocess
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
import sqlalchemy as sa
from openpyxl import load_workbook

from tests.test_export_magatomatique_dynamique import scenario  # noqa: F401 (fixture)

IDENTITES = ("Aubin", "Alice", "Bernard", "Boris", "NOM_DE_TEST", "Célia")


def _toutes_les_valeurs(classeur):
    return [c.value for feuille in classeur for ligne in feuille.iter_rows() for c in ligne if c.value is not None]


def _pseudo(client, route, args):
    return client.get(route, query_string={**args, "pseudonymise": "1"})


def _codes(general):
    return [ligne[0] for ligne in general.iter_rows(min_row=8, max_col=1, values_only=True) if ligne[0]]


def _alice(client, general):
    """L'Alice de CE scénario : le jeu partagé en recrée une à chaque test."""
    from app.models import CodePseudonyme, Participant
    with client.application.app_context():
        alice = (Participant.query.join(CodePseudonyme, CodePseudonyme.participant_id == Participant.id)
                 .filter(CodePseudonyme.code.in_(_codes(general)), Participant.nom == "Aubin").one())
        return alice.id, alice.code_pseudonyme


def test_aucune_identite_dans_le_fichier(scenario):
    from app.services.code_pseudonyme import est_un_code
    c, route, args, *_ = scenario
    r = _pseudo(c, route, args)
    assert r.status_code == 200
    assert "pseudonymise" in r.headers["Content-Disposition"]
    assert "no-store" in r.headers["Cache-Control"]
    w = load_workbook(BytesIO(r.data))
    valeurs = _toutes_les_valeurs(w)
    textes = " ".join(str(v) for v in valeurs)
    for identite in IDENTITES:
        assert identite not in textes, identite
    # Ni la date de naissance d'Alice, même masquée dans une colonne cachée.
    assert not any(isinstance(v, date) and v.year == 1990 for v in valeurs)
    g = w["Général"]
    codes = _codes(g)
    assert len(codes) == 3 and all(est_un_code(code) for code in codes)
    # Trié par code : l'ordre ne trahit pas l'ordre alphabétique des noms.
    assert codes == sorted(codes)
    assert g["A7"].value == "Code personne"
    assert all(g.column_dimensions[col].hidden for col in "BDE")
    assert "pseudonymisé" in g["A1"].value and "données personnelles" in g["A6"].value


def test_age_exact_conserve(scenario):
    c, route, args, *_ = scenario
    g = load_workbook(BytesIO(_pseudo(c, route, args).data))["Général"]
    reference = date.fromisoformat(args["date_to"])
    attendu = reference.year - 1990 - ((reference.month, reference.day) < (5, 5))
    _, code_alice = _alice(c, g)
    ligne = next(l for l in g.iter_rows(min_row=8, max_col=6, values_only=True) if l[0] == code_alice)
    assert ligne[5] == attendu
    assert ligne[2] == "Femmes"


def test_regle_d_age_identique_a_la_formule():
    from types import SimpleNamespace as P
    from app.statsimpact.export_dynamique import age_au
    fin_juin, fin_annee = date(2026, 6, 30), date(2026, 12, 31)
    assert age_au(P(date_naissance=date(1990, 7, 1), annee_naissance=None), fin_juin) == 35
    assert age_au(P(date_naissance=date(1990, 6, 30), annee_naissance=None), fin_juin) == 36
    assert age_au(P(date_naissance=date(2027, 1, 1), annee_naissance=None), fin_juin) is None
    # Une année seule ne donne un âge exact qu'au 31 décembre.
    assert age_au(P(date_naissance=None, annee_naissance=1950), fin_annee) == 76
    assert age_au(P(date_naissance=None, annee_naissance=1950), fin_juin) is None
    assert age_au(P(date_naissance=None, annee_naissance=None), fin_annee) is None


def test_code_stable_d_un_export_a_l_autre(scenario):
    c, route, args, *_ = scenario
    premier = _codes(load_workbook(BytesIO(_pseudo(c, route, args).data))["Général"])
    second = _codes(load_workbook(BytesIO(_pseudo(c, route, args).data))["Général"])
    assert premier == second and len(set(premier)) == 3


def test_memes_chiffres_que_le_nominatif(scenario):
    c, route, args, *_ = scenario

    def venues(reponse):
        g = load_workbook(BytesIO(reponse.data))["Général"]
        fin = 9 + g["F4"].value
        return sorted(sum(1 for v in l if v in ("P", "R"))
                      for l in g.iter_rows(min_row=8, min_col=10, max_col=fin, values_only=True))

    assert venues(_pseudo(c, route, args)) == venues(c.get(route, query_string=args))


def test_codes_uniques_et_non_previsibles(app):
    from app.extensions import db
    from app.models import Participant
    from app.services.code_pseudonyme import assurer_codes, est_un_code
    import uuid
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        personnes = [Participant(nom=f"Code{tag}{i:03d}", prenom="X") for i in range(60)]
        db.session.add_all(personnes)
        db.session.commit()
        attribues = assurer_codes(personnes)
        codes = [attribues[p.id] for p in personnes]
        assert len(set(codes)) == 60 and all(est_un_code(code) for code in codes)
        assert [p.code_pseudonyme for p in personnes] == codes      # lu depuis la fiche
        # Distribués au hasard : l'ordre des noms ne se retrouve pas dans celui des codes.
        assert codes != sorted(codes)
        # Déjà attribués : ils ne changent plus.
        assert assurer_codes(personnes) == attribues


def test_chaque_export_est_journalise_sans_nom(scenario):
    from app.models import AuditLog
    c, route, args, *_ = scenario
    with c.application.app_context():
        avant = AuditLog.query.count()
    assert c.get(route, query_string=args).status_code == 200
    assert _pseudo(c, route, args).status_code == 200
    assert c.get("/stats-impact/magatomatique.xlsx", query_string={**args, "export_mode": "complete"}).status_code == 200
    assert c.get("/stats-impact/magatomatique.csv", query_string=args).status_code == 200
    assert c.get("/stats-impact/export-fidele.xlsx", query_string=args).status_code == 200
    with c.application.app_context():
        lignes = AuditLog.query.order_by(AuditLog.id).offset(avant).all()
        actions = [l.action for l in lignes]
        details = [json.loads(l.details) for l in lignes]
        from app.models import CodePseudonyme
        codes = [code for (code,) in CodePseudonyme.query.with_entities(CodePseudonyme.code).all()]
        assert codes
    assert actions == ["statsimpact.export_dynamique", "statsimpact.export_dynamique",
                       "statsimpact.export_magatomatique", "statsimpact.export_csv",
                       "statsimpact.export_fidele"]
    assert [d.get("mode") for d in details[:2]] == ["nominatif", "pseudonymisé"]
    assert details[0]["personnes"] == 3 and details[0]["secteur"] == args["secteur"]
    trace = json.dumps(details, ensure_ascii=False) + " ".join(l.cible or "" for l in lignes)
    for identite in IDENTITES:
        assert identite not in trace
    assert not any(code in trace for code in codes)


def test_anonymisation_efface_le_code(scenario):
    from app.extensions import db
    from app.models import Participant
    from app.services.purge_rgpd import anonymiser_participant
    c, route, args, *_ = scenario
    pid, code = _alice(c, load_workbook(BytesIO(_pseudo(c, route, args).data))["Général"])
    with c.application.app_context():
        alice = db.session.get(Participant, pid)
        assert alice.code_pseudonyme == code
        anonymiser_participant(alice)
        db.session.commit()
        assert db.session.get(Participant, alice.id).code_pseudonyme is None


def test_suppression_definitive_ne_laisse_pas_de_code_orphelin(scenario):
    # SQLite n'applique pas le ON DELETE CASCADE : sans ménage explicite, le
    # code resterait et pourrait échoir à une future fiche du même numéro.
    from app.extensions import db
    from app.models import CodePseudonyme, Participant
    from app.services.participant_suppression import supprimer_definitivement
    c, route, args, *_ = scenario
    pid, _ = _alice(c, load_workbook(BytesIO(_pseudo(c, route, args).data))["Général"])
    with c.application.app_context():
        supprimer_definitivement(db.session.get(Participant, pid))
        db.session.commit()
        assert CodePseudonyme.query.filter_by(participant_id=pid).count() == 0


def test_code_retrouve_par_la_recherche_et_sur_la_fiche(scenario):
    c, route, args, *_ = scenario
    pid, code = _alice(c, load_workbook(BytesIO(_pseudo(c, route, args).data))["Général"])
    page = c.get("/recherche", query_string={"q": code}).get_data(as_text=True)
    assert f"/participants/{pid}/" in page
    # Recherche sans tenir compte des majuscules.
    assert f"/participants/{pid}/" in c.get("/recherche", query_string={"q": code.lower()}).get_data(as_text=True)
    assert code in c.get(f"/participants/{pid}/edit").get_data(as_text=True)
    acces = load_workbook(BytesIO(c.get(f"/participants/{pid}/export-rgpd.xlsx").data))
    assert code in [str(v) for v in _toutes_les_valeurs(acces)]


def test_bouton_sur_la_page_des_exports(admin_client):
    page = admin_client.get("/stats-impact").get_data(as_text=True)
    assert "pseudonymise=1" in page and "Version pseudonymisée" in page


def test_migration_rejouable_et_sans_perte(tmp_path):
    chemin = Path(__file__).parents[1] / "migrations/versions/d7a3c5e9f1b2_code_pseudonyme_participant.py"
    spec = importlib.util.spec_from_file_location("revision_code_pseudonyme", chemin)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    moteur = sa.create_engine("sqlite:///" + (tmp_path / "schema.db").as_posix())
    try:
        with moteur.begin() as cnx:
            cnx.exec_driver_sql("CREATE TABLE participant (id INTEGER PRIMARY KEY, nom TEXT)")
            cnx.exec_driver_sql("INSERT INTO participant (id, nom) VALUES (1, 'préservé'), (2, 'autre')")
            with Operations.context(MigrationContext.configure(cnx)):
                migration.upgrade()
                migration.upgrade()          # rejouée au démarrage : sans effet
                # La table participant n'est pas touchée.
                assert {c["name"] for c in sa.inspect(cnx).get_columns("participant")} == {"id", "nom"}
                cnx.exec_driver_sql("INSERT INTO participant_code_pseudonyme (participant_id, code, created_at) "
                                    "VALUES (1, 'P-ABCDEF', '2026-12-03')")
                with pytest.raises(sa.exc.IntegrityError):
                    with cnx.begin_nested():
                        cnx.exec_driver_sql("INSERT INTO participant_code_pseudonyme (participant_id, code, "
                                            "created_at) VALUES (2, 'P-ABCDEF', '2026-12-03')")
                migration.downgrade()
                assert "participant_code_pseudonyme" not in sa.inspect(cnx).get_table_names()
                migration.upgrade()
                assert cnx.exec_driver_sql("SELECT nom FROM participant WHERE id = 1").scalar_one() == "préservé"
    finally:
        moteur.dispose()


@pytest.mark.skipif(not (os.getenv("MCS_TEST_RECALCUL_XLSX") == "1" and shutil.which("soffice")),
                    reason="LibO : activer MCS_TEST_RECALCUL_XLSX=1")
def test_recalcul_identique_au_nominatif(scenario, tmp_path):
    c, route, args, *_ = scenario
    resultats = {}
    for nom, reponse in (("nominatif", c.get(route, query_string=args)), ("pseudo", _pseudo(c, route, args))):
        source = tmp_path / f"{nom}.xlsx"
        source.write_bytes(reponse.data)
        sortie = tmp_path / ("rendu-" + nom)
        sortie.mkdir()
        subprocess.run([shutil.which("soffice"), "-env:UserInstallation=" + (tmp_path / ("profil-" + nom)).as_uri(),
                        "--headless", "--convert-to", "xlsx", "--outdir", str(sortie), str(source)],
                       check=True, timeout=60, capture_output=True)
        w = load_workbook(sortie / f"{nom}.xlsx", data_only=True)
        assert not [(f.title, x.coordinate) for f in w for l in f for x in l if x.data_type == "e"]
        s = w["Synthèse"]
        resultats[nom] = [[cel.value for cel in ligne] for ligne in s.iter_rows(min_row=5, max_col=4)]
    assert resultats["pseudo"] == resultats["nominatif"]
