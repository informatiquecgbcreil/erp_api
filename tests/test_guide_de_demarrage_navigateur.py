"""Le guide dans un vrai navigateur. Se saute sans Playwright ni Chromium."""
import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_guide_de_demarrage import _secteurs, centre, sans_internet  # noqa: F401
from test_nouvelle_interface_equipe_navigateur import ouvrir  # noqa: F401
from test_nouvelle_interface_guichet_navigateur import _dit
from test_nouvelle_interface_par_defaut import _ouvrir, base_vierge, comptes_fermes_ensuite  # noqa: F401

pytestmark = pytest.mark.usefixtures("comptes_fermes_ensuite")


def test_le_confort_s_ouvre_une_seule_fois(app, admin_client, ouvrir):  # noqa: F811
    client, _email = _ouvrir(app, admin_client, "animateur")
    # L'adresse où mène le bouton « Régler » (le navigateur d'essai perd l'ancre d'une redirection).
    page = ouvrir(client, client.post("/commencer/geste/confort").headers["Location"], largeur=390)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#ni-confort[open]").wait_for()
    page.reload()
    page.locator("text=Geste 2 sur 3").wait_for()
    assert page.locator("#ni-confort[open]").count() == 0 and page.erreurs == []


def test_ajouter_un_secteur_et_presenter_le_centre(centre, ouvrir):  # noqa: F811
    app, direction = centre
    page = ouvrir(direction, "/commencer/centre", largeur=390)
    _dit(page, "[data-ni-bilan]", "Ville à indiquer, 1 secteur")
    page.fill("[name=ville]", "Vierzon")
    page.fill("[name=code_postal]", "18100")
    page.fill("[data-ni-autre]", "Vie associative")
    page.keyboard.press("Enter")  # ajoute, sans envoyer
    page.fill("[data-ni-autre]", "familles")  # déjà proposé : se coche, sans doublon
    page.click("[data-ni-ajouter]")
    _dit(page, "[data-ni-bilan]", "Vierzon, 3 secteurs")
    assert page.envois == [] and page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("label:has([name=qpv][value=inconnu])")
    page.click("text=C'est bon")
    page.locator("text=Étape 2 sur 5").wait_for()
    assert _secteurs(app) == {"Animation globale", "Familles", "Vie associative"} and page.erreurs == []
