"""« 5.000 » dans un vrai navigateur (Playwright) : la question avant l'envoi.

Les champs « nombre » laissaient passer « 5.000 » ET « 5.000,00 », lus 5 :
le serveur recevait « 5 » et ne pouvait plus rien voir. Se saute sans
Playwright ni Chromium.
"""
import datetime as dt
import uuid

import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import SCRIPT, navigateur, page  # noqa: F401  (fixtures)
from test_lecture_milliers import _budget, _creer, _projet, _subvention
from test_saisies_strictes import _lire


def _refus(page, champ, bouton):
    """Clique, attend le retour sur le champ fautif, rend le message du navigateur."""
    page.evaluate("document.activeElement.blur()")
    page.click(bouton)
    page.wait_for_function("s => document.activeElement === document.querySelector(s)", arg=champ)
    return page.eval_on_selector(champ, "c => c.validationMessage")


def test_montants_globaux_d_une_subvention(app, page):
    suf = uuid.uuid4().hex[:8]
    sid = _subvention(app, suf, montant_demande=5000.5)
    page.goto(f"http://erp.test/subvention/{sid}/pilotage")
    form = "form:has(input[value=update_montants])"
    champ, bouton = f"{form} [name=montant_attribue]", f"{form} button"
    assert page.input_value(f"{form} [name=montant_demande]") == "5000.50"
    page.fill(champ, "5.000")
    assert "écrivez 5000 ou 5,00" in _refus(page, champ, bouton)
    assert page.envois == []
    page.fill(champ, "5.000,00")
    with page.expect_navigation():
        page.click(bouton)
    assert _lire(app, "Subvention", "montant_attribue", id=sid) == [5000.0]
    assert _lire(app, "Subvention", "montant_demande", id=sid) == [5000.5]  # l'autre champ n'a pas bougé


def test_la_ligne_type_remplit_toujours_le_montant(app, page):
    """Le champ a changé de nature : le remplissage automatique doit survivre."""
    suf = uuid.uuid4().hex[:8]
    with app.app_context():
        from app.extensions import db
        from app.previsionnel.referentiel import BudgetCategorieReferentiel, BudgetCompteReferentiel
        compte = BudgetCompteReferentiel(nature="charge", code=f"6{suf[:4]}",
                                         libelle="Autres services extérieurs")
        db.session.add(compte)
        db.session.flush()
        categorie = BudgetCategorieReferentiel(compte_id=compte.id, nature="charge", libelle=f"Goûters {suf}",
                                               montant_defaut=1250.5, actif=True)
        db.session.add(categorie)
        db.session.commit()
        cat = categorie.id
    sid = _subvention(app, suf)
    page.goto(f"http://erp.test/subvention/{sid}/pilotage")
    form = "form:has(input[value=add_ligne])"
    page.select_option(f"{form} [name=categorie_ref_id]", str(cat))
    assert page.input_value(f"{form} [name=montant_base]") == "1250.5"
    with page.expect_navigation():
        page.click(f"{form} button")
    assert _lire(app, "LigneBudget", "montant_base", subvention_id=sid) == [1250.5]
    assert _lire(app, "LigneBudget", "compte", subvention_id=sid) == [f"6{suf[:4]} - Autres services extérieurs"]


@pytest.mark.parametrize("largeur", [1280, 1024, 390])
def test_enregistrer_une_ligne_sans_faire_defiler(app, page, largeur):
    """Le bouton sortait du tableau : il fallait deviner qu'on pouvait défiler."""
    suf = uuid.uuid4().hex[:8]
    sid = _subvention(app, suf)
    lid = _creer(app, "LigneBudget", subvention_id=sid, nature="charge", compte="65 - Autres charges de gestion courante",
                 libelle="Droits d'auteur du spectacle de fin d'année", montant_base=100.0, montant_reel=50.0)
    page.set_viewport_size({"width": largeur, "height": 900})
    page.goto(f"http://erp.test/subvention/{sid}/pilotage")
    form = f"form[action='/ligne/{lid}/edit']"
    cadre = page.locator(".finance-scroll-guard", has=page.locator(form)).bounding_box()
    for element in ("[name=compte]", "[name=montant_reel]", "button:has-text('Enregistrer')", "button.danger"):
        boite = page.locator(f"{form} {element}").bounding_box()
        assert cadre["x"] <= boite["x"] and boite["x"] + boite["width"] <= cadre["x"] + cadre["width"] + 1, element
    page.fill(f"{form} [name=montant_reel]", "75,50")
    with page.expect_navigation():
        page.click(f"{form} button:has-text('Enregistrer')")
    assert _lire(app, "LigneBudget", "montant_reel", id=lid) == [75.5]
    assert _lire(app, "LigneBudget", "montant_base", id=lid) == [100.0]


def test_repartition_des_financeurs(app, page):
    suf = uuid.uuid4().hex[:8]
    pid = _projet(app, suf)
    cid = _creer(app, "ChargeProjet", projet_id=pid, libelle="Goûters", montant_previsionnel=9000.0)
    fid = _creer(app, "ProduitProjet", projet_id=pid, financeur="CAF", montant_demande=9000.0)
    page.goto(f"http://erp.test/projets/{pid}/budget/ventilation")
    champ, bouton = f"[name=v_{cid}_{fid}]", "button:has-text('Enregistrer la répartition')"
    page.fill(champ, "5.000")
    assert "deux façons" in _refus(page, champ, bouton) and page.envois == []
    page.fill(champ, "5 000,50")
    with page.expect_navigation():
        page.click(bouton)
    assert _lire(app, "VentilationProjet", "montant_ventile", charge_id=cid) == [5000.5]
    assert page.input_value(champ) == "5000.50"


def test_montant_retenu_borne_par_le_reste_disponible(app, page):
    """Il reste 3 000 € : « 5.000 » n'y veut pas dire cinq euros pour autant."""
    suf = uuid.uuid4().hex[:8]
    bid = _budget(app, suf)
    lid = _creer(app, "BudgetPrevisionnelLigne", budget_id=bid, nature="charge", compte="60",
                 libelle="Fournitures", montant=3000.0)
    page.goto(f"http://erp.test/previsionnel/{bid}?tab=appels")
    champ = f"[name=montant_{lid}]"
    message = "([c, v]) => { const e = document.querySelector(c); e.value = v; " \
              "e.dispatchEvent(new Event('input', {bubbles: true})); return e.validationMessage; }"
    assert "deux façons" in page.evaluate(message, [champ, "5.000"])
    assert "dépasse 3 000 €" in page.evaluate(message, [champ, "3500"])
    assert "négatif" in page.evaluate(message, [champ, "-5"])
    assert page.evaluate(message, [champ, "2.500,50"]) == ""
    assert "entre 0 et 100" in page.evaluate(message, [f"[name=pct_{lid}]", "150"])


def test_generateur_de_budget(page):
    """L'éditeur lisait « 5.000 » comme 5 et « 1.255,50 » comme 0, jusque dans l'Excel."""
    page.goto("http://erp.test/previsionnel/generateur")
    champ, total = ".gen-amt >> nth=0", "#tCharges"
    page.wait_for_selector(champ)
    for saisie, attendu in (("1.255,50", "1 255,50"), ("5 000", "5 000,00"), ("220+144,5", "364,50"), ("", "0,00")):
        page.fill(champ, saisie)
        assert page.inner_text(total).replace("\u202f", " ").replace("\xa0", " ") == attendu, saisie
    page.fill(champ, "220+1.500")
    page.click("button:has-text('Exporter en Excel')")
    page.wait_for_function("document.activeElement.classList.contains('gen-amt')")
    assert "deux façons" in page.eval_on_selector(champ, "c => c.validationMessage")
    assert page.envois == []
    page.wait_for_function("(localStorage.getItem('budget_generateur_structure_v1') || '').includes('220+1.500')")
    page.reload()
    assert page.input_value(champ) == "220+1.500"  # rien à retaper après un rechargement
    page.evaluate("localStorage.clear()")


def test_don_et_versement(app, page):
    suf = uuid.uuid4().hex[:8]
    page.goto("http://erp.test/dons")
    form = "form:has([name=donateur_nom]):has([name=montant])"
    page.fill(f"{form} [name=donateur_nom]", f"Don {suf}")
    champ = f"{form} [name=montant]"
    page.fill(champ, "5.000")
    assert "deux façons" in _refus(page, champ, f"{form} button[type=submit]")
    assert page.envois == [] and _lire(app, "Don", "id", donateur_nom=f"Don {suf}") == []

    from app.services.cotisations import annee_scolaire_courante
    pid = _creer(app, "Participant", nom=f"Milliers{suf}", prenom="Test")
    _creer(app, "Cotisation", annee_scolaire=annee_scolaire_courante(), type_cotisation="participation",
           participant_id=pid, montant_du=20.0, date_reference=dt.date.today())
    page.goto(f"http://erp.test/participants/{pid}/synthese")
    assert page.locator("[name=montant][data-money-input]").count() >= 1
    assert page.evaluate("typeof window.Montants") == "object"


def test_script_charge_deux_fois_sans_effet(page):
    """Un gabarit inclus et sa page peuvent le charger tous les deux."""
    page.set_content("<form></form>")
    page.add_script_tag(path=str(SCRIPT))
    page.evaluate("window.premier = window.Montants")
    page.add_script_tag(path=str(SCRIPT))
    assert page.evaluate("window.premier === window.Montants")
