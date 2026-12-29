"""Ateliers, salles et locations dans un vrai navigateur : ce qui se relit au
fil des clics mène bien à l'enregistrement. Se saute sans Playwright ni Chromium."""
import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_nouvelle_interface import _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_ateliers import _atelier, _seances, jeu, prochain, salles  # noqa: F401
from test_nouvelle_interface_guichet_navigateur import _dit, ouvrir  # noqa: F401
from test_nouvelle_interface_locations import _lire, loc  # noqa: F401
from test_nouvelle_interface_salles import _occupations


@pytest.fixture
def accueil(app, jeu):  # noqa: F811
    return _essayer(app, "responsable_secteur", jeu["secteur"])[0]


def test_creer_un_atelier(app, jeu, ouvrir):  # noqa: F811
    page, nom = ouvrir("/activite/atelier/new"), "Couture " + jeu["tag"]
    assert page.is_disabled("[data-ni-valider]") and page.is_hidden("[data-ni-sans-js]")
    page.fill("[name=nom]", nom)
    page.click("label:has([name=weekday][value='0'])")
    page.fill("[name=date_debut]", prochain(0, 7).isoformat())
    page.fill("[name=heure_debut]", "10:00")
    page.fill("[name=heure_fin]", "12:00")
    page.click("label:has([name=fin][value=date])")
    from datetime import timedelta
    page.fill("[name=date_fin]", (prochain(0, 7) + timedelta(weeks=3)).isoformat())
    _dit(page, ".ni-total-seances", "4 séances")
    page.locator(".ni-calendrier label").first.click()
    _dit(page, ".ni-total-seances", "3 séances")
    page.click(f"label:has([name=espace_id][value='{jeu['cuisine']}'])")
    page.wait_for_function("!document.querySelector('[data-ni-valider]').disabled")
    page.click("[data-ni-valider]")
    page.wait_for_function("!document.querySelector('[data-ni-suivi]')")
    assert len(_seances(app, _atelier(app, nom).id)) == 3 and page.erreurs == []


def test_reserver_une_salle(app, jeu, ouvrir):  # noqa: F811
    page = ouvrir(f"/salles/planning?site_id={jeu['site']}&semaine={jeu['mardi']}")
    page.click(f"label:has([name=jour][value='{jeu['mardi']}'])")
    page.fill("[name=heure_debut]", "14:00")
    page.fill("[name=heure_fin]", "16:00")
    page.fill("[name=effectif_prevu]", "20")
    _dit(page, "#ni-trouver", "trop petite")
    page.click(f"[name=prendre][value='{jeu['grande']}']")
    page.fill("[name=titre]", "Bénévoles")
    page.click("text=Réserver la salle")
    page.wait_for_selector("text=C'est réservé")
    assert _occupations(app, jeu["grande"], jeu["mardi"]) == [("Bénévoles", "reunion", 840, 960, 20)] and page.erreurs == []


def test_louer_puis_avancer(app, loc, ouvrir):  # noqa: F811
    page = ouvrir("/salles/reservation/nouvelle")
    page.type("[name=qui]", "Chorale " + loc["tag"], delay=5)
    page.click(f"label:has([name=preneur_id][value='{loc['chorale']}'])")
    page.fill("[name=date_debut]", loc["samedi"].isoformat())
    page.click("label:has([name=moment][value=journee])")
    page.click(f"label:has([name=espace_id][value='{loc['grande']}'])")
    _dit(page, ".ni-total-seances", "90 €")
    page.click(f"label:has([name=prestation_{loc['menage']}])")
    _dit(page, ".ni-total-seances", "120 €")
    _dit(page, ".ni-apercu", "L'assurance n'est pas encore là")
    page.click("text=Confirmer la location")
    page.wait_for_selector("#ni-prochaine")
    page.click("button:has-text(\"C'est signé\")")
    page.wait_for_selector("text=Recevoir le paiement")
    page.click("form[data-ni-encaisser] button:has-text('Encaisser 120')")
    _dit(page, "#ni-prochaine", "Il manque l'assurance")
    from app.models import Reservation
    with app.app_context():
        numero = Reservation.query.filter_by(preneur_id=loc["chorale"]).one().id
    assert _lire(app, numero, "montant_regle", "reste_du") == (120.0, 0.0) and page.erreurs == []


@pytest.mark.parametrize("largeur", [390, 1360])
def test_rien_ne_deborde_meme_en_tres_grand(app, loc, ouvrir, largeur):  # noqa: F811
    page = ouvrir("/salles/reservations", largeur)
    for chemin in ("/salles/reservation/nouvelle", "/salles/reservations", f"/salles/planning?site_id={loc['site']}&semaine={loc['mardi']}",
                   "/activite/atelier/new", f"/activite/atelier/{loc['atelier']}/sessions"):
        page.goto("http://erp.test" + chemin)
        page.evaluate("document.documentElement.dataset.textSize = 'xlarge'")
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 1, chemin
