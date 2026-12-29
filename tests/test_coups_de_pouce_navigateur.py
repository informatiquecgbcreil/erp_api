"""Copier les adresses et cacher les numéros, dans un vrai navigateur.
Se saute sans Playwright ni Chromium."""
import pytest

pytest.importorskip("playwright.sync_api")

from test_coups_de_pouce import Atelier
from test_depense_navigateur import navigateur  # noqa: F401
from test_nouvelle_interface import comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_appel import jeu  # noqa: F401
from test_nouvelle_interface_appel_navigateur import appel  # noqa: F401


def test_copier_les_adresses_marche_sans_https(app, jeu, appel):  # noqa: F811
    """Le centre est en http : le presse-papiers moderne n'y existe pas."""
    page = appel()
    cousu = Atelier(app, jeu["secteur"])
    cousu.personne("Lina", inscrire=True, email="lina@exemple.org")
    cousu.personne("Omar", inscrire=True, email="omar@exemple.org")
    page.goto(f"http://erp.test/ateliers/{cousu.id}/courriels")
    assert page.evaluate("!navigator.clipboard"), "la page doit être ouverte comme au centre, en http"
    page.click("[data-ni-copier]")
    page.get_by_text("Copié. Collez dans la case").wait_for()
    page.evaluate("document.body.insertAdjacentHTML('beforeend', '<textarea id=essai></textarea>')")
    page.focus("#essai")
    page.keyboard.press("Control+V")
    assert page.input_value("#essai") == "lina@exemple.org; omar@exemple.org"
    assert page.erreurs == []


def test_qui_signe_ne_lit_pas_le_numero_des_autres(app, jeu, appel):  # noqa: F811
    from app.extensions import db
    from app.models import Participant
    with app.app_context():
        db.session.get(Participant, jeu["rosa"]).telephone = "06 11 22 33 44"
        db.session.commit()
    page = appel()
    numero = page.locator(".ni-gens__tel")
    assert numero.is_visible()
    page.click(f"#d-{jeu['ana']} > summary")
    page.click(f"[data-ni-signer='{jeu['ana']}']")
    page.locator("#ni-signer[open]").wait_for()
    assert numero.count() == 1 and not numero.is_visible()
    page.click("#ni-signer [data-ni-fermer]")
    assert numero.is_visible() and page.erreurs == []
