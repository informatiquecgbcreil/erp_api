"""Nouvelle interface dans un vrai navigateur (Playwright).

Le serveur ne voit ni les couleurs, ni le clavier, ni le téléphone : c'est ici
qu'on vérifie que « Confort de lecture » tient ses promesses. Se saute sans
Playwright ni Chromium.
"""
import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_nouvelle_interface import _essayer, comptes_fermes_ensuite  # noqa: F401


@pytest.fixture()
def ouvrir(app, navigateur):  # noqa: F811
    contextes = []

    def _ouvrir(role="animateur", largeur=1360, hauteur=900, **options):
        client, _ = _essayer(app, role)
        contexte = navigateur.new_context(viewport={"width": largeur, "height": hauteur}, **options)
        contextes.append(contexte)
        page = contexte.new_page()
        page.set_default_timeout(8000)
        page.erreurs = []
        page.on("pageerror", lambda e: page.erreurs.append(str(e)))

        def servir(route):
            q = route.request
            chemin = q.url.split("http://erp.test", 1)[-1]
            if q.method == "POST":
                r = client.post(chemin, data=q.post_data_buffer, content_type=q.headers["content-type"],
                                follow_redirects=True)
            else:
                r = client.get(chemin, follow_redirects=True)
            route.fulfill(status=r.status_code, body=r.data, headers={"content-type": r.content_type or "text/plain"})

        page.route("http://erp.test/**", servir)
        page.goto("http://erp.test/aujourdhui")
        return page

    yield _ouvrir
    for contexte in contextes:
        contexte.close()


def _attribut(page, nom):
    return page.evaluate("n => document.documentElement.getAttribute(n)", nom)


def _fond(page):
    return page.evaluate("getComputedStyle(document.body).backgroundColor")


def _choisir(page, nom, valeur):
    page.check(f'#ni-confort input[name="{nom}"][value="{valeur}"]')


def test_les_reglages_de_confort_tiennent_d_une_page_a_l_autre(ouvrir):
    page = ouvrir()
    assert _attribut(page, "data-ambiance") == "clair"
    page.click('[data-ni-ouvrir="ni-confort"]')
    fonds = {_fond(page)}
    for ambiance in ("doux", "contraste", "sombre"):
        _choisir(page, "ni-ambiance", ambiance)
        fonds.add(_fond(page))
    assert len(fonds) == 4
    _choisir(page, "a11y-text-size", "xlarge")
    _choisir(page, "ni-ecriture", "large")
    # Une page existante, pas seulement les nouvelles.
    page.goto("http://erp.test/participants/")
    assert [_attribut(page, a) for a in ("data-ambiance", "data-theme", "data-text-size", "data-ecriture")] == [
        "sombre", "dark", "xlarge", "large"]
    assert page.evaluate("getComputedStyle(document.body).fontFamily").startswith("Lexend")
    assert page.evaluate("getComputedStyle(document.body).zoom") == "1.25"
    # Le zoom ne s'applique qu'une fois.
    assert page.evaluate("getComputedStyle(document.getElementById('main-content')).zoom") == "1"
    page.click('[data-ni-ouvrir="ni-confort"]')
    page.click("[data-ni-remettre]")
    assert _attribut(page, "data-ambiance") == "clair" and _attribut(page, "data-text-size") is None
    assert page.is_checked('#ni-confort input[value="clair"]')
    assert page.erreurs == []


def test_suivre_les_couleurs_de_l_ordinateur(ouvrir):
    page = ouvrir(color_scheme="dark")
    assert _attribut(page, "data-ambiance") == "clair"  # jamais sans l'avoir demandé
    page.click('[data-ni-ouvrir="ni-confort"]')
    page.check('[name="ni-ordinateur"]')
    assert _attribut(page, "data-ambiance") == "sombre"
    page.emulate_media(color_scheme="light")
    page.wait_for_function("document.documentElement.getAttribute('data-ambiance') === 'clair'")


def test_les_reglages_au_clavier(ouvrir):
    page = ouvrir()
    page.focus('[data-ni-ouvrir="ni-confort"]')
    page.keyboard.press("Enter")
    page.focus('#ni-confort input[value="clair"]')
    page.keyboard.press("ArrowRight")
    assert _attribut(page, "data-ambiance") == "doux"
    page.keyboard.press("Escape")
    assert not page.evaluate("document.getElementById('ni-confort').open")
    # Le curseur revient d'où il vient.
    assert page.evaluate("document.activeElement.dataset.niOuvrir") == "ni-confort"


def test_chercher_une_page_avec_ctrl_k(ouvrir):
    page = ouvrir()
    page.keyboard.press("Control+k")
    assert page.evaluate("document.activeElement.id") == "global-search-input"
    page.keyboard.type("recuperations")  # sans accent
    lien = page.locator(".ni-pages-trouvees a", has_text="Mes heures et récupérations")
    lien.wait_for()
    lien.click()
    page.wait_for_load_state()
    assert "aujourdhui" not in page.url and page.erreurs == []


@pytest.mark.parametrize("tape, attendue", [
    ("faire l'appel", "Séances et appel"), ("appel", "Séances et appel"), ("inscrire une famille", "Inscriptions annuelles"),
    ("ajouter un atelier", "Ateliers"), ("note de frais", "Mes frais kilométriques"), ("planning des salles", "Planning des salles"),
    ("changer mon mot de passe", "Changer mon mot de passe")])
def test_chercher_avec_ses_mots(ouvrir, tape, attendue):
    page = ouvrir("responsable_secteur")
    page.click('[data-ni-ouvrir="ni-chercher"]')
    page.fill("#global-search-input", tape)
    page.wait_for_selector(".ni-pages-trouvees a")
    assert page.locator(".ni-pages-trouvees a").first.inner_text() == attendue


def test_entree_ouvre_la_page_trouvee(ouvrir):
    page = ouvrir("accueil")
    page.click('[data-ni-ouvrir="ni-chercher"]')
    page.fill("#global-search-input", "émargement")
    page.wait_for_selector("[data-aucune-fiche]")
    # Rien ne contredit plus les pages trouvées juste en dessous.
    assert "Aucun résultat" not in page.inner_text("#ni-chercher")
    page.wait_for_selector(".ni-pages-trouvees a")
    page.press("#global-search-input", "Enter")
    page.wait_for_url("**/seances")
    assert page.erreurs == []


def test_filtrer_toutes_les_pages(ouvrir):
    page = ouvrir()
    page.goto("http://erp.test/toutes-les-pages")
    total = page.locator("#ni-themes li:visible").count()
    page.fill("#ni-quoi", "FREQUENTATION")
    assert page.locator("#ni-themes li:visible").count() < total
    assert page.locator("#ni-themes a:visible", has_text="Statistiques").count() == 1
    page.fill("#ni-quoi", "zzz")
    assert "Aucune page" in page.inner_text("[data-ni-compte]")
    page.fill("#ni-quoi", "")
    assert page.locator("#ni-themes li:visible").count() == total


def test_ajouter_puis_retirer_le_menu_expert(ouvrir):
    page = ouvrir()
    assert page.locator(".ni-expert").count() == 0
    page.click('[data-ni-ouvrir="ni-confort"]')
    page.click(".ni-avance summary")
    page.click("text=Ajouter le menu expert")
    page.wait_for_selector(".ni-expert")
    # Ouvrir un thème referme l'autre.
    page.click('.ni-expert summary:has-text("Mon espace")')
    assert page.locator(".ni-expert details[open]").count() == 1
    page.click('[data-ni-ouvrir="ni-confort"]')
    page.click("text=Retirer le menu expert")
    page.wait_for_selector(".ni-expert", state="detached")


def test_le_menu_du_telephone(ouvrir):
    page = ouvrir(largeur=390, hauteur=844)
    assert not page.is_visible("#ni-menu")
    assert page.locator(".ni-barre a, .ni-barre button").count() == 5
    # Pages, boutons et champs du menu fermé ne se parcourent pas au clavier.
    assert page.evaluate("getComputedStyle(document.querySelector('#ni-menu a')).visibility") == "hidden"
    page.click("[data-ni-ouvrir-menu]")
    assert page.is_visible("#ni-menu") and page.get_attribute("[data-ni-ouvrir-menu]", "aria-expanded") == "true"
    page.keyboard.press("Escape")
    assert not page.is_visible("#ni-menu")
    assert page.evaluate("document.activeElement.hasAttribute('data-ni-ouvrir-menu')")


@pytest.mark.parametrize("largeur", [360, 768, 1280])
def test_rien_ne_deborde_en_tres_grand_texte(ouvrir, largeur):
    page = ouvrir(role="direction", largeur=largeur)
    page.evaluate("localStorage.setItem('a11y-text-size','xlarge'); localStorage.setItem('ni-ecriture','large')")
    for url in ("/aujourdhui", "/toutes-les-pages"):
        page.goto("http://erp.test" + url)
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 1, url


def test_la_pause_pour_les_yeux(ouvrir):
    page = ouvrir()
    page.clock.install()
    page.evaluate("localStorage.setItem('ni-pause','oui'); localStorage.setItem('ni-pause-depuis', String(Date.now()))")
    page.reload()
    page.clock.run_for(50 * 60 * 1000)
    assert page.locator(".ni-pause").count() == 0
    page.clock.run_for(12 * 60 * 1000)
    page.click(".ni-pause button")
    assert page.locator(".ni-pause").count() == 0


def test_l_impression_laisse_le_menu_de_cote(ouvrir):
    page = ouvrir()
    page.emulate_media(media="print")
    assert not page.is_visible("#ni-menu") and page.is_visible("h1")
