"""Un champ vide s'affiche vide, et les choix multiples se voient.

« None » s'écrivait dans les champs non remplis : enregistrer la fiche en
faisait une donnée, et le navigateur refusait la fiche d'un partenaire sans
e-mail (« None » n'est pas une adresse).
"""
import importlib.util
import re
import uuid
from pathlib import Path

import pytest
from test_depense_navigateur import SCRIPT, navigateur, page  # noqa: F401
from test_secteurs_partout import _creer

RACINE = Path(__file__).parents[1]


def _nones(html):
    """Les endroits de la page où un « None » s'affiche ou serait envoyé."""
    return re.findall(r'(?:value|placeholder|title)="None"|>\s*None\s*<', html)


def test_une_donnee_absente_s_affiche_vide(app):
    gabarit = app.jinja_env.from_string("[{{ x }}][{{ 0 }}][{{ False }}][{{ x|tojson }}]")
    assert gabarit.render(x=None) == "[][0][False][null]"


@pytest.mark.parametrize("modele,url,valeurs", [
    ("Partenaire", "/partenaires/{}/edit", {}),
    ("AtelierActivite", "/activite/atelier/{}/edit", {"secteur": "Numérique"}),
    ("Questionnaire", "/questionnaires/{}/edit", {}),
    ("Participant", "/participants/{}/edit", {"prenom": "Ada"}),
])
def test_les_formulaires_n_affichent_pas_none(app, admin_client, modele, url, valeurs):
    ident = _creer(app, modele, nom=f"Vide {uuid.uuid4().hex[:6]}", **valeurs)
    r = admin_client.get(url.format(ident))
    assert r.status_code == 200
    assert _nones(r.get_data(as_text=True)) == []


def test_un_partenaire_sans_mail_s_enregistre(app, page):  # noqa: F811
    """Dans un vrai navigateur : c'est lui qui bloquait l'envoi."""
    pid = _creer(app, "Partenaire", nom=f"Asso {uuid.uuid4().hex[:6]}")
    aid = _creer(app, "AtelierActivite", nom=f"Atelier {uuid.uuid4().hex[:6]}", secteur="Numérique")
    page.goto(f"http://erp.test/partenaires/{pid}/edit")
    page.locator("#part_tel_general").fill("0102030405")
    page.locator("#part_tel_general").press("Enter")
    page.get_by_text("Partenaire mis à jour").first.wait_for()
    page.goto(f"http://erp.test/activite/atelier/{aid}/edit")
    page.locator("#atelier-nom").press("Enter")
    page.wait_for_function("!document.querySelector('#atelier-nom')")
    with app.app_context():
        from app.extensions import db
        from app.models import AtelierActivite, Partenaire
        p = db.session.get(Partenaire, pid)
        assert p.tel_general == "0102030405"
        assert {p.contact_nom, p.contact_prenom, p.adresse, p.description, p.email_general} == {None}
        assert db.session.get(AtelierActivite, aid).description is None


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_les_choix_multiples_sont_surlignes(app, page, theme):  # noqa: F811
    pid = _creer(app, "Partenaire", nom=f"Asso {uuid.uuid4().hex[:6]}")
    _creer(app, "PartenaireSecteur", partenaire_id=pid, secteur="Numérique")
    page.goto(f"http://erp.test/partenaires/{pid}/edit")
    page.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
    fonds = page.evaluate("""() => {
        const options = [...document.querySelector('#part_secteur').options];
        const fond = o => getComputedStyle(o).backgroundColor;
        return [options.filter(o => o.selected).map(fond), options.filter(o => !o.selected).map(fond)];
    }""")
    choisis, autres = map(set, fonds)
    assert len(choisis) == 1 and autres and not choisis & autres


def test_la_migration_efface_les_none_et_rien_d_autre():
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    spec = importlib.util.spec_from_file_location(
        "migration_none", RACINE / "migrations/versions/b7e1a5d9c4f6_efface_les_none.py")
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with sa.create_engine("sqlite://").begin() as c, Operations.context(MigrationContext.configure(c)):
        migration.upgrade()  # base sans les tables : ne plante pas
        c.execute(sa.text("CREATE TABLE partenaire (id INTEGER, nom TEXT, contact_nom TEXT, adresse TEXT)"))
        c.execute(sa.text("INSERT INTO partenaire VALUES (1, 'None', 'None', '3 rue des Lilas'), "
                          "(2, 'Asso', 'Nonette', 'None'), (3, 'Club', '', NULL)"))
        migration.upgrade()
        migration.upgrade()
        assert c.execute(sa.text("SELECT * FROM partenaire ORDER BY id")).all() == [
            (1, "None", None, "3 rue des Lilas"), (2, "Asso", "Nonette", None), (3, "Club", "", None)]
