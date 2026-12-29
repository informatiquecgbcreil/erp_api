"""Les réglages dans un vrai navigateur : ce qui se redessine en direct. Se saute sans Playwright ni Chromium."""
import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_nouvelle_interface import _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_equipe_navigateur import ouvrir  # noqa: F401
from test_nouvelle_interface_guichet_navigateur import _dit
from test_verrou_comptes import _role

pytestmark = pytest.mark.usefixtures("comptes_fermes_ensuite")


def _codes(app, code):
    from app.models import Role
    with app.app_context():
        return {p.code for p in Role.query.filter_by(code=code).one().permissions}


def test_toucher_un_niveau_dit_ce_qui_change_et_revenir_l_annule(app, ouvrir):  # noqa: F811
    client, _ = _essayer(app, "direction", None)
    code = _role(app, "dashboard:view", "participants:view")
    page = ouvrir(client, f"/admin/droits?metier={code}")
    fin = page.locator("[data-ni-valider]")
    assert fin.is_disabled() and page.locator("[name=voir_avant]").is_hidden()
    page.click("label:has([name=d_salles][value=voir])")
    _dit(page, "[data-ni-dire]", "Un changement à enregistrer")
    _dit(page, ".ni-son-menu", "Salles")
    page.click("label:has([name=d_salles][value=rien])")
    _dit(page, "[data-ni-dire]", "Aucun changement en attente")
    assert fin.is_disabled()
    page.click("label:has([name=d_personnes][value=modifier])")
    _dit(page, "[data-ni-dire]", "Un changement à enregistrer")
    fin.click()
    page.locator("text=Les menus changent tout de suite").first.wait_for()
    assert _codes(app, code) == {"dashboard:view", "participants:view", "participants:edit"} and page.erreurs == []


def test_le_secteur_se_demande_selon_le_metier(app, ouvrir):  # noqa: F811
    client, _ = _essayer(app, "direction", None)
    page = ouvrir(client, "/admin/users?nouveau=1", largeur=390)
    page.click("label:has([name=metier][value=animateur])")
    page.locator("[name=secteur]").first.wait_for(state="attached")
    page.click("label:has([name=metier][value=direction])")
    page.locator("text=Ce métier voit tous les secteurs.").wait_for()
    assert page.locator("[name=secteur]").count() == 0 and page.erreurs == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_la_recherche_trouve_avec_les_mots_de_tous_les_jours(app, ouvrir):  # noqa: F811
    client, _ = _essayer(app, "direction", None)
    page = ouvrir(client, "/reglages")
    page.fill("#ni-quoi", "embauche")
    _dit(page, "[data-ni-compte]", "1 geste trouvé")
    page.click("#ni-gestes li:not([hidden]) a")
    page.locator("h2:has-text(\"Quelqu'un arrive\")").wait_for()
    assert page.erreurs == []


def test_l_apercu_du_papier_suit_la_saisie(app, ouvrir):  # noqa: F811
    client, _ = _essayer(app, "direction", None)
    page = ouvrir(client, "/admin/instance")
    page.fill("[name=nom]", "Centre des Tilleuls")
    _dit(page, "[data-ni-colle=nom]", "Centre des Tilleuls")
    assert page.erreurs == []
