"""Chercher une personne dans un vrai navigateur : au fil des lettres, aperçu
à côté de la liste, retour, réseau coupé. Se saute sans Playwright ni Chromium."""
import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_nouvelle_interface import _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_personnes import _fiche, jeu  # noqa: F401


@pytest.fixture
def ouvrir(app, jeu, navigateur):  # noqa: F811
    contextes = []

    def _ouvrir(chemin="/participants/", largeur=1360, hauteur=900, **options):
        client, _ = _essayer(app, "animateur", jeu["secteur"])
        contexte = navigateur.new_context(viewport={"width": largeur, "height": hauteur}, **options)
        contextes.append(contexte)
        page = contexte.new_page()
        page.set_default_timeout(8000)
        page.erreurs, page.coupe, page.demandes = [], False, []
        page.on("pageerror", lambda e: page.erreurs.append(str(e)))

        def servir(route):
            q = route.request
            if page.coupe:
                return route.abort()
            suite = q.url.split("http://erp.test", 1)[-1]
            page.demandes.append(suite)
            # La connexion du client de test est liée à « localhost » : la page d'où l'on vient aussi.
            entetes = {k: v.replace("http://erp.test", "http://localhost") for k, v in q.headers.items()
                       if k in ("x-appel", "referer")}
            commun = {"headers": entetes, "follow_redirects": True}
            if q.method == "POST":
                r = client.post(suite, data=q.post_data_buffer, content_type=q.headers["content-type"], **commun)
            else:
                r = client.get(suite, **commun)
            route.fulfill(status=r.status_code, body=r.data, headers={"content-type": r.content_type or "text/plain"})

        page.route("http://erp.test/**", servir)
        page.goto("http://erp.test" + chemin)
        return page

    yield _ouvrir
    for contexte in contextes:
        contexte.close()


def test_chercher_au_fil_des_lettres_puis_voir_a_cote(jeu, ouvrir):  # noqa: F811
    page = ouvrir()
    assert page.is_hidden("[data-ni-sans-js]") and "Choisissez une personne" in page.inner_text(".ni-apercu")
    page.type("#ni-qui", "silva" + jeu["tag"], delay=15)
    # Une seule personne trouvée : l'essentiel de sa fiche vient tout seul.
    page.wait_for_selector(".ni-apercu h2")
    assert "Ana Silva" in page.inner_text(".ni-apercu h2") and "2 venues" in page.inner_text(".ni-apercu")
    assert page.inner_text("[data-ni-gens] h2") == "1 personne trouvée"
    assert sum("/personnes/chercher" in d for d in page.demandes) < 6  # pas une demande par lettre
    # Le curseur n'a pas quitté le champ : on peut continuer à taper.
    assert page.evaluate("document.activeElement.id") == "ni-qui"
    assert page.erreurs == []


def test_un_clic_montre_a_cote_un_deuxieme_ouvre(jeu, ouvrir):  # noqa: F811
    page = ouvrir("/participants/?q=" + jeu["tag"])
    lien = f'[data-ni-gens] a[href="{_fiche(jeu, "rosa")}"]'
    page.click(lien)
    page.wait_for_selector(".ni-apercu h2")
    assert "Rosa" in page.inner_text(".ni-apercu h2") and page.get_attribute(lien, "aria-current") == "true"
    assert "/synthese" not in page.url
    page.click(lien)
    page.wait_for_url("**/synthese")
    # Le retour retrouve la recherche, pas une liste vide.
    page.click("text=Retour aux personnes")
    page.wait_for_url("**/participants/?q=" + jeu["tag"])
    assert page.input_value("#ni-qui") == jeu["tag"]


def test_la_recherche_tapee_survit_au_retour_du_navigateur(jeu, ouvrir):  # noqa: F811
    page = ouvrir()
    page.fill("#ni-qui", "moreno" + jeu["tag"])
    page.wait_for_url("**?q=moreno*")
    page.click(".ni-apercu .ni-bouton--fort")
    page.wait_for_url("**/synthese")
    page.go_back()
    assert page.input_value("#ni-qui") == "moreno" + jeu["tag"]
    assert "Rosa" in page.inner_text("[data-ni-gens]")


def test_sur_un_telephone_la_fiche_s_ouvre_directement(jeu, ouvrir):  # noqa: F811
    page = ouvrir("/participants/?q=" + jeu["tag"], 390, 844, has_touch=True, is_mobile=True)
    assert page.is_hidden(".ni-apercu")
    page.tap(f'[data-ni-gens] a[href="{_fiche(jeu, "ana")}"]')
    page.wait_for_url("**/synthese")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_une_coupure_de_reseau_se_dit(jeu, ouvrir):  # noqa: F811
    page = ouvrir()
    page.coupe = True
    page.fill("#ni-qui", "ana")
    page.wait_for_selector("[data-ni-panne]:not([hidden])")
    assert "Pas de réponse" in page.inner_text("[data-ni-panne]")
    page.coupe = False
    page.fill("#ni-qui", "ana silva" + jeu["tag"])
    page.wait_for_selector(".ni-apercu h2")
    assert page.is_hidden("[data-ni-panne]")


def test_sans_javascript_tout_reste_possible(jeu, ouvrir):  # noqa: F811
    page = ouvrir(java_script_enabled=False)
    page.fill("#ni-qui", "silva" + jeu["tag"])
    page.click("[data-ni-sans-js]")
    page.click(f'a[href="{_fiche(jeu, "ana")}"]')
    assert "Ana Silva" in page.inner_text("h1")


def test_les_barres_gardent_leurs_proportions(jeu, ouvrir):  # noqa: F811
    """La plus haute était rabotée par son chiffre : 3 venues semblaient en valoir presque 4 sur 5."""
    page = ouvrir(_fiche(jeu, "ana"))
    page.eval_on_selector_all(".ni-mois__colonne", """cs => cs.slice(0, 2).forEach((c, i) =>
        c.innerHTML = `<span>${i ? 3 : 5}</span><span class="ni-mois__barre" style="--part:${i ? .6 : 1}"></span>`)""")
    hautes = page.eval_on_selector_all(".ni-mois__barre", "bs => bs.slice(0, 2).map(b => b.getBoundingClientRect().height)")
    assert hautes[1] / hautes[0] == pytest.approx(0.6, abs=0.02)
    assert page.evaluate("""[...document.querySelectorAll('.ni-mois__colonne')].every(c =>
        [...c.children].every(e => e.getBoundingClientRect().top >= c.getBoundingClientRect().top - 1))""")


def test_completer_puis_inscrire_depuis_la_fiche(jeu, ouvrir):  # noqa: F811
    page = ouvrir(_fiche(jeu, "rosa"))
    page.click("text=Compléter maintenant")
    page.fill('[name="ville"]', "Ville" + jeu["tag"])
    # Le script commun ne garde que les quartiers de cette ville.
    assert page.eval_on_selector_all('[name="quartier_id"] option',
                                     "os => os.filter(o => !o.hidden && o.value).map(o => o.value)") == [str(jeu["quartier"])]
    page.select_option('[name="quartier_id"]', str(jeu["quartier"]))
    page.click(".ni-suite button")
    page.wait_for_selector("text=La fiche est complétée.")
    page.click("text=Inscrire à un atelier")
    page.select_option('.ni-inscrire select', f"atelier-{jeu['atelier']}")
    page.click(".ni-inscrire button")
    page.wait_for_selector("text=Toutes les séances")
    assert page.erreurs == []
