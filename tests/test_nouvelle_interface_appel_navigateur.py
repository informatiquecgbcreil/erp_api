"""L'appel dans un vrai navigateur : appuis rapides, coupure de réseau,
signature au doigt, clavier. Se saute sans Playwright ni Chromium."""
import re

import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_nouvelle_interface import _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_appel import _presence, jeu  # noqa: F401


@pytest.fixture
def appel(app, jeu, navigateur):  # noqa: F811
    contextes = []

    def _ouvrir(largeur=820, hauteur=1180, suite="", **options):
        client, _ = _essayer(app, "animateur", jeu["secteur"])
        contexte = navigateur.new_context(viewport={"width": largeur, "height": hauteur}, **options)
        contextes.append(contexte)
        page = contexte.new_page()
        page.set_default_timeout(8000)
        page.erreurs, page.coupe = [], False
        page.on("pageerror", lambda e: page.erreurs.append(str(e)))

        def servir(route):
            q = route.request
            if page.coupe:
                return route.abort()
            chemin = q.url.split("http://erp.test", 1)[-1]
            entetes = {k: v for k, v in q.headers.items() if k in ("x-appel", "referer")}
            if q.method == "POST":
                r = client.post(chemin, data=q.post_data_buffer, content_type=q.headers["content-type"],
                                headers=entetes, follow_redirects=True)
            else:
                r = client.get(chemin, headers=entetes, follow_redirects=True)
            route.fulfill(status=r.status_code, body=r.data, headers={"content-type": r.content_type or "text/plain"})

        page.route("http://erp.test/**", servir)
        page.goto(f"http://erp.test/activite/session/{jeu['ici']}/emargement{suite}")
        return page

    yield _ouvrir
    for contexte in contextes:
        contexte.close()


def _nombre(page):
    return int(page.inner_text(".ni-compteur__nombre strong"))


def _attendre(page, nombre):
    page.wait_for_function("n => document.querySelector('.ni-compteur__nombre strong').textContent === n", arg=str(nombre))


def test_des_appuis_rapides_sont_tous_enregistres(app, jeu, appel):  # noqa: F811
    page = appel()
    for qui in ("ana", "rosa", "karim"):
        page.click(f"#b-{jeu[qui]}")
        # L'appui se voit sans attendre la réponse.
        assert page.get_attribute(f"#b-{jeu[qui]}", "aria-pressed") == "true"
    _attendre(page, 3)
    assert all(_presence(app, jeu, q)["type"] == "present" for q in ("ana", "rosa", "karim"))
    assert "erp.test/activite/session" in page.url and page.erreurs == []
    # Un deuxième appui sur la même personne annule.
    page.click(f"#b-{jeu['ana']}")
    _attendre(page, 2)
    assert _presence(app, jeu, "ana") is None


def test_une_coupure_de_reseau_se_voit_et_ne_ment_pas(app, jeu, appel):  # noqa: F811
    page = appel()
    page.coupe = True
    page.click(f"#b-{jeu['ana']}")
    page.wait_for_selector(".ni-page > .ni-message--erreur")
    texte = page.inner_text(".ni-page > .ni-message--erreur")
    assert "Pas enregistré : Ana" in texte and "connexion" in texte
    assert page.get_attribute(f"#b-{jeu['ana']}", "aria-pressed") == "false" and _nombre(page) == 0
    page.coupe = False
    page.click(f"#b-{jeu['ana']}")
    _attendre(page, 1)
    assert page.locator(".ni-page > .ni-message--erreur").count() == 0


def test_ajouter_quelqu_un_sans_quitter_l_appel(app, jeu, appel):  # noqa: F811
    page = appel()
    page.click("[data-ni-en-plus]")
    assert page.evaluate("document.activeElement.id") == "ni-qui"
    page.keyboard.type("zoe loin" + jeu["tag"])
    page.click("#ni-ajout .ni-trouves button[value=present]")
    page.wait_for_function("document.querySelector('#ni-ajout [data-ni-message]').textContent.includes('présent')")
    # Prêt pour la personne suivante.
    assert page.evaluate("document.activeElement.id") == "ni-qui" and page.input_value("#ni-qui") == ""
    page.keyboard.type("Wassila Nouvelle")
    page.click("#ni-ajout .ni-creer button.ni-bouton--fort")
    page.wait_for_function("document.querySelector('#ni-ajout [data-ni-message]').textContent.includes('fiche créée')")
    page.keyboard.press("Escape")
    _attendre(page, 2)
    assert "Wassila Nouvelle" in page.inner_text("#ni-appel") and page.erreurs == []


def test_signer_a_l_ecran(app, jeu, appel):  # noqa: F811
    page = appel()
    page.click(f"#d-{jeu['ana']} summary")
    page.click(f"#d-{jeu['ana']} [data-ni-signer]")
    page.click("#ni-signer button[type=submit]")
    assert "Le cadre est vide" in page.inner_text("#ni-signer [data-ni-message]")
    cadre = page.locator("#ni-signer canvas").bounding_box()
    page.mouse.move(cadre["x"] + 40, cadre["y"] + 40)
    page.mouse.down()
    page.mouse.move(cadre["x"] + 300, cadre["y"] + 120, steps=8)
    page.mouse.up()
    page.click("#ni-signer button[type=submit]")
    page.wait_for_function("!document.getElementById('ni-signer').open")
    _attendre(page, 1)
    assert _presence(app, jeu, "ana")["signature"] and "signature faite" in page.inner_text(f"#p-{jeu['ana']}")
    # Un appui de trop ne l'efface pas.
    page.click(f"#b-{jeu['ana']}")
    page.wait_for_selector(".ni-page > .ni-message--erreur")
    assert page.get_attribute(f"#b-{jeu['ana']}", "aria-pressed") == "true" and _presence(app, jeu, "ana")


def test_au_clavier_le_curseur_reste_sur_la_personne(app, jeu, appel):  # noqa: F811
    page = appel(1360, 900)
    page.focus(f"#b-{jeu['karim']}")
    page.keyboard.press("Space")
    _attendre(page, 1)  # Karim quitte « Venus récemment » pour la liste du haut
    assert page.evaluate("document.activeElement.id") == f"b-{jeu['karim']}"
    page.focus(f"#d-{jeu['ana']} summary")
    page.keyboard.press("Enter")
    page.locator(f"#d-{jeu['ana']} button[value=absent_excuse]").press("Enter")
    page.wait_for_selector(f"#p-{jeu['ana']}[data-etat=absent_excuse]")
    page.wait_for_function("document.activeElement.tagName === 'SUMMARY'")


def test_un_ancien_lien_vers_le_bilan_ouvre_la_feuille_complete(app, jeu, appel):  # noqa: F811
    page = appel(suite="#bilan-seance")
    page.wait_for_url(re.compile("vue=complete#bilan-seance"))
    assert page.locator("#bilan-seance").count() == 1


@pytest.mark.parametrize("taille, ecriture", [("normal", "normale"), ("xlarge", "large")])
def test_au_telephone_tout_tient_et_le_compteur_reste_visible(app, jeu, appel, taille, ecriture):  # noqa: F811
    page = appel(390, 700)
    page.evaluate("([t, e]) => { localStorage.setItem('a11y-text-size', t); localStorage.setItem('ni-ecriture', e); }",
                  [taille, ecriture])
    page.reload()
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    page.evaluate("id => document.getElementById(id).scrollIntoView({block: 'center', behavior: 'instant'})", f"p-{jeu['karim']}")
    assert page.evaluate("window.scrollY") > 100, page.evaluate("document.documentElement.outerHTML.length")
    haut = page.evaluate("document.querySelector('.ni-compteur').getBoundingClientRect().top")
    assert -1 <= haut <= 1, haut
    # De quoi appuyer au pouce, et rien qui se chevauche.
    for qui in ("ana", "rosa"):
        nom, autre = (page.locator(f"#p-{jeu[qui]} {s}").bounding_box() for s in (".ni-gens__nom strong", "summary"))
        assert page.locator(f"#b-{jeu[qui]}").bounding_box()["height"] >= 60
        assert nom["x"] + nom["width"] <= autre["x"] + 1
