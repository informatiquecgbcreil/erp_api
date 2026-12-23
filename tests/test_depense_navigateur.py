"""Saisie d'une dépense ou d'une ligne de facture dans un vrai navigateur (Playwright).

Le serveur refuse les montants illisibles ; ces tests couvrent ce qu'il ne
voit pas : le formulaire doit s'arrêter AVANT l'envoi, sinon une faute de
frappe fait perdre toute la saisie. Se saute sans Playwright ni Chromium.
"""
import re
import uuid
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")

from app.utils.montants import MontantIllisible, lire_montant_strict, lire_nombre_strict
from test_depense_montants import ILLISIBLES, LISIBLES
from test_generateur_browser import _launch

SCRIPT = Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "montants.js"


@pytest.fixture(scope="module")
def navigateur():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        nav = _launch(p)
        if nav is None:
            pytest.skip("Chromium indisponible")
        yield nav
        nav.close()


@pytest.fixture()
def page(navigateur, admin_client):
    """Une page dont chaque requête est servie par le client de test Flask."""
    contexte = navigateur.new_context()
    page = contexte.new_page()
    page.set_default_timeout(8000)
    page.envois = []

    def servir(route):
        requete = route.request
        chemin = requete.url.split("http://erp.test", 1)[-1]
        if requete.method == "POST":
            page.envois.append(requete.post_data)
            r = admin_client.post(chemin, data=requete.post_data_buffer,
                                  content_type=requete.headers["content-type"])
        else:
            r = admin_client.get(chemin)
        # Playwright ne suit pas les redirections servies à la main.
        while r.status_code in (301, 302):
            r = admin_client.get(r.headers["Location"].replace("http://localhost", ""))
        route.fulfill(status=r.status_code, body=r.data, headers={"content-type": r.content_type or "text/plain"})

    page.route("http://erp.test/**", servir)
    yield page
    contexte.close()


@pytest.fixture()
def lignes(app):
    suf = uuid.uuid4().hex[:6]
    with app.app_context():
        from app.extensions import db
        from app.models import LigneBudget, Subvention
        sub = Subvention(nom=f"Nav {suf}", secteur="Numérique", annee_exercice=2026)
        db.session.add(sub)
        db.session.flush()
        objets = [LigneBudget(subvention_id=sub.id, nature="charge", compte="60", libelle=f"L{i} {suf}",
                              montant_base=1000, montant_reel=1000) for i in range(2)]
        db.session.add_all(objets)
        db.session.commit()
        return sub.id, [l.id for l in objets]


def _depense(app, libelle):
    with app.app_context():
        from app.models import Depense
        dep = Depense.query.filter_by(libelle=libelle).one_or_none()
        return (dep.id, dep.montant, sorted(a.montant for a in dep.affectations)) if dep else None


def _remplir(page, lignes, libelle, montant):
    sub_id, ids = lignes
    page.goto("http://erp.test/depense/nouvelle")
    page.select_option("#subSelect", str(sub_id))
    page.select_option("#compteSelect", "60")
    page.wait_for_selector(f"#ligneSelect option[value='{ids[0]}']", state="attached")
    page.select_option("#ligneSelect", str(ids[0]))
    page.fill("#dep-libelle", libelle)
    page.fill("#dep-montant", montant)


def _enregistrer(page):
    page.click("button:has-text('Enregistrer la dépense')")


def test_le_navigateur_lit_comme_le_serveur(page):
    """Une saisie acceptée d'un côté et refusée de l'autre perdrait le formulaire."""
    page.set_content("<form></form>")
    page.add_script_tag(path=str(SCRIPT))
    for brut in [b for b, _ in LISIBLES] + ILLISIBLES:
        try:
            attendu = lire_montant_strict(brut)
        except MontantIllisible:
            attendu = None
        lu = page.evaluate("b => Montants.lire(b)", brut)
        assert lu["valeur"] == attendu, brut
        assert bool(lu["erreur"]) == (attendu is None), brut


def test_le_navigateur_lit_les_nombres_comme_le_serveur(page):
    page.set_content("<form></form>")
    page.add_script_tag(path=str(SCRIPT))
    saisies = [b for b, _ in LISIBLES] + ILLISIBLES + ["0,5", "2", "2,01", "33,333", "100", "-0,1", "1.250.000", "2000000000"]
    for mini, maxi in ((None, None), (0, None), (0, 2), (0, 100)):
        for brut in saisies:
            try:
                attendu = lire_nombre_strict(brut, nom="Le nombre", mini=mini, maxi=maxi, decimales=None)
            except MontantIllisible:
                attendu = None
            lu = page.evaluate("([b, mini, maxi]) => Montants.lire(b, {argent: false, mini, maxi})", [brut, mini, maxi])
            assert lu["valeur"] == attendu, (brut, mini, maxi)
            assert bool(lu["erreur"]) == (attendu is None), (brut, mini, maxi)


def test_faute_de_frappe_arretee_sans_perdre_la_saisie(app, page, lignes):
    libelle = f"Nav {uuid.uuid4().hex[:8]}"
    _remplir(page, lignes, libelle, "12o")
    _enregistrer(page)
    assert page.envois == [] and _depense(app, libelle) is None
    assert "lisible" in page.eval_on_selector("#dep-montant", "e => e.validationMessage")
    assert page.input_value("#dep-libelle") == libelle

    page.fill("#dep-montant", "1.255,50")
    with page.expect_navigation():
        _enregistrer(page)
    assert _depense(app, libelle)[1:] == (1255.5, [1255.5])


def test_avoir_la_case_apparait_et_bloque_tant_qu_elle_est_vide(app, page, lignes):
    libelle = f"Nav {uuid.uuid4().hex[:8]}"
    _remplir(page, lignes, libelle, "50")
    assert not page.is_visible("[data-avoir-bloc]")
    page.fill("#dep-montant", "-50")
    assert page.is_visible("[data-avoir-bloc]")
    _enregistrer(page)
    assert page.envois == []
    page.check("input[name=avoir_confirme]")
    with page.expect_navigation():
        _enregistrer(page)
    assert _depense(app, libelle)[1] == -50.0


def test_part_illisible_dans_un_bloc_replie_puis_retiree(app, page, lignes):
    """Le bloc « répartition » est replié : l'erreur doit s'y montrer, et
    « Retirer » doit lever le blocage."""
    libelle = f"Nav {uuid.uuid4().hex[:8]}"
    _remplir(page, lignes, libelle, "100")
    page.evaluate("""() => {
        const c = document.querySelector('[data-aff-montant]');
        c.value = '6o'; c.dispatchEvent(new Event('input', {bubbles: true}));
        c.closest('details').open = false; }""")
    _enregistrer(page)
    assert page.envois == []
    assert page.eval_on_selector("[data-aff-montant]", "e => e.closest('details').open")
    page.click("[data-remove-aff]")
    with page.expect_navigation():
        _enregistrer(page)
    assert _depense(app, libelle)[1:] == (100.0, [100.0])


def test_correction_d_une_depense_partagee_de_bout_en_bout(app, page, lignes):
    sub_id, ids = lignes
    libelle = f"Nav {uuid.uuid4().hex[:8]}"
    with app.app_context():
        from app.extensions import db
        from app.models import Depense, DepenseAffectation
        dep = Depense(ligne_budget_id=ids[0], libelle=libelle, montant=100)
        db.session.add(dep)
        db.session.flush()
        db.session.add_all([DepenseAffectation(depense_id=dep.id, subvention_id=sub_id, ligne_budget_id=i, montant=m)
                            for i, m in zip(ids, (70, 30))])
        db.session.commit()
        ident = dep.id
    page.goto(f"http://erp.test/depense/{ident}/edit")
    page.fill("#dep-montant", "50")
    with page.expect_navigation():
        page.click("button:has-text('Enregistrer les modifications')")
    assert _depense(app, libelle)[1] == 100.0
    assert "Le compte est bon" in page.inner_text("#repartitionBilan")
    page.locator("[data-part]").first.fill("40")
    assert re.search(r"5\.00 € de trop", page.inner_text("#repartitionBilan"))
    page.locator("[data-part]").first.fill("20")
    page.locator("[data-part]").nth(1).fill("30")
    with page.expect_navigation():
        page.click("button:has-text('Enregistrer le montant et la répartition')")
    assert _depense(app, libelle)[1:] == (50.0, [20.0, 30.0])


def test_ligne_de_facture_du_calcul_a_l_avoir(app, page, lignes):
    """La page de la facture tombait en erreur dès sa première ligne : on
    enchaîne donc plusieurs lignes sur le même écran."""
    sub_id, ids = lignes
    with app.app_context():
        from app.extensions import db
        from app.models import FactureAchat
        facture = FactureAchat(secteur_principal="Numérique", fournisseur="Nav", statut="brouillon")
        db.session.add(facture)
        db.session.commit()
        ident = facture.id

    def montants():
        with app.app_context():
            from app.models import FactureLigne
            return [l.montant_ligne for l in FactureLigne.query.filter_by(facture_id=ident).order_by(FactureLigne.id)]

    def remplir():
        page.select_option("#subSelect", str(sub_id))
        page.select_option("#ligneSelect", str(ids[0]))
        page.fill("#fac-ligne-libelle", "Écran")

    def ajouter():
        page.click("button:has-text('Ajouter')")

    page.goto(f"http://erp.test/factures/{ident}")
    remplir()
    ajouter()  # ni montant ni prix : la ligne partait à 0 €
    # Le navigateur ramène le curseur sur le champ refusé, un instant plus
    # tard : sans attendre, la frappe suivante tomberait dans ce champ.
    page.wait_for_function("document.activeElement.id === 'fac-ligne-montant'")
    assert page.envois == []

    page.fill("#fac-ligne-quantite", "3")
    page.fill("#fac-ligne-pu", "1.255,50")  # un champ « nombre » refusait cette écriture
    assert "3 × 1255.50 € = 3766.50 €" in page.inner_text("#fac-ligne-calcul")
    with page.expect_navigation():
        ajouter()
    assert montants() == [3766.5]

    remplir()
    page.fill("#fac-ligne-montant", "12o")
    ajouter()
    assert montants() == [3766.5]
    page.fill("#fac-ligne-montant", "-50")
    assert page.is_visible("[data-avoir-bloc]")
    ajouter()
    assert montants() == [3766.5]
    page.check("input[name=avoir_confirme]")
    with page.expect_navigation():
        ajouter()
    assert montants() == [3766.5, -50.0]


def test_subvention_liee_au_projet(app, page):
    """« 5.000,00 » y devenait 0 €, avec un message de réussite."""
    nom = f"Nav {uuid.uuid4().hex[:8]}"
    with app.app_context():
        from app.extensions import db
        from app.models import Projet
        projet = Projet(nom=nom, secteur="Numérique")
        db.session.add(projet)
        db.session.commit()
        ident = projet.id
    page.goto(f"http://erp.test/projets/{ident}/finance?year=2026&tab=financements")
    page.fill("input[name=nom]", nom)
    page.fill("input[name=montant_demande]", "5.000")
    page.click("button:has-text('Créer et rattacher')")
    page.wait_for_function("document.activeElement.name === 'montant_demande'")
    assert page.envois == [] and page.input_value("input[name=nom]") == nom  # rien à retaper

    page.fill("input[name=montant_demande]", "5.000,00")
    with page.expect_navigation():
        page.click("button:has-text('Créer et rattacher')")
    with app.app_context():
        from app.models import Subvention
        sub = Subvention.query.filter_by(nom=nom).one()
        assert (sub.montant_demande, sub.montant_attribue, sub.montant_recu) == (5000.0, 0.0, 0.0)


def test_fiche_salarie_controlee_dans_son_volet(app, page):
    """La fiche se modifie dans un volet replié : le refus doit s'y voir."""
    nom = f"Nav{uuid.uuid4().hex[:8]}"
    with app.app_context():
        from app.extensions import db
        from app.models import Salarie
        salarie = Salarie(nom=nom, etp=0.5, salaire_brut_charge=32450.75, type_contrat="cdi")
        db.session.add(salarie)
        db.session.commit()
        ident = salarie.id

    def fiche():
        with app.app_context():
            s = db.session.get(Salarie, ident)
            return s.etp, s.salaire_brut_charge
    page.goto("http://erp.test/rh")
    volet = f"form[action$='/rh/salaries/{ident}']"
    page.eval_on_selector(volet, "f => { f.closest('details').open = true; }")
    page.fill(f"{volet} [name=etp]", "35")
    page.click(f"{volet} button")
    page.wait_for_function("document.activeElement.name === 'etp'")
    assert "entre 0 et 2" in page.eval_on_selector(f"{volet} [name=etp]", "c => c.validationMessage")
    assert page.envois == []
    page.fill(f"{volet} [name=etp]", "0,8")
    page.fill(f"{volet} [name=salaire_brut_charge]", "32.500,00")
    with page.expect_navigation():
        page.click(f"{volet} button")
    assert fiche() == (0.8, 32500.0)
    with app.app_context():  # d'autres tests comptent l'effectif total
        db.session.delete(db.session.get(Salarie, ident))
        db.session.commit()
