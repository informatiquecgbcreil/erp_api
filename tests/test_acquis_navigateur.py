"""Évaluer, filtrer et imprimer dans un vrai navigateur (Playwright).

Se joue ici ce que le serveur ne voit pas : un niveau décoché d'un second
clic, une note d'équipe cachée à l'écran, des preuves absentes du papier.
Se saute sans Playwright ni Chromium.
"""
import pytest

pytest.importorskip("playwright.sync_api")

from test_acquis import JAN, MARS, OCT, PERIODE, _evals, _seance, monde  # noqa: F401
from test_depense_navigateur import navigateur, page  # noqa: F401
from test_secteurs_partout import _creer

SITE = "http://erp.test"


def test_evaluer_un_groupe_au_doigt(app, page, monde):  # noqa: F811
    m = monde
    a, b = m.personne("Durand"), m.personne("Benali")
    m.evaluer(b, m.c_mail, MARS, 2)
    page.goto(SITE + _seance(m, MARS))
    compte = page.locator("[data-compte]")
    assert compte.inner_text().startswith("1 sur 2")
    page.locator(f"input[name=etat_{a}_{m.c_mail}][value='2']").check()
    page.locator(f"input[name=etat_{b}_{m.c_mail}][value='2']").click()   # second clic : annule
    assert compte.inner_text().startswith("1 sur 2")
    page.get_by_role("button", name=m.souris).click()
    assert compte.inner_text().startswith("0 sur 2")
    assert not page.locator(f"input[name=etat_{a}_{m.c_mail}][value='2']").is_visible()
    page.locator(f"input[name=etat_{a}_{m.c_souris}][value='1']").check()
    page.locator(f"#p{a}").get_by_role("button", name="Ajouter une phrase").click()
    page.locator(f"textarea[name=phrase_{a}]").fill("Très patiente")
    page.get_by_role("button", name="Enregistrer dans les passeports").click()
    page.get_by_text("Équipe seulement :").wait_for()
    assert {x[0]: x[2] for x in _evals(app, a)} == {m.c_mail: 2, m.c_souris: 1}
    assert _evals(app, b) == []


def test_le_passeport_cache_ce_qui_reste_dans_l_equipe(app, page, monde):  # noqa: F811
    m = monde
    a = m.personne("Durand")
    m.evaluer(a, m.c_mail, JAN, 1)
    _creer(app, "PasseportNote", participant_id=a, categorie="journal", contenu="Note interne")
    page.goto(f"{SITE}/pedagogie/participant/{a}/passeport")
    faits = page.locator(".acq-fait:visible")
    assert faits.count() == 2 and page.locator(".acq-interne").is_visible()
    page.get_by_label("Cacher ce qui reste dans l’équipe").check()
    assert faits.count() == 1 and not page.locator(".acq-interne").is_visible()
    page.get_by_role("button", name="Note d’équipe").click()
    assert faits.count() == 0 and page.get_by_text("Rien à montrer").is_visible()


def test_les_preuves_ne_sortent_pas_sur_papier(app, page, monde):  # noqa: F811
    m = monde
    a = m.personne("Durand")
    m.evaluer(a, m.c_mail, OCT, 0)
    m.evaluer(a, m.c_mail, MARS, 2)
    page.goto(f"{SITE}/pedagogie/bilan?{PERIODE}&atelier_id={m.atelier}")
    assert page.get_by_text("Personne 01").is_visible()
    page.emulate_media(media="print")
    assert not page.get_by_text("Personne 01").is_visible()
    assert page.locator(".acq-papier").is_visible() and not page.locator("#texte-bilan").is_visible()
    page.goto(f"{SITE}/pedagogie/participant/{a}/passeport/feuille")
    assert page.locator(".feuille").is_visible() and not page.get_by_text("Imprimer ou enregistrer").is_visible()
