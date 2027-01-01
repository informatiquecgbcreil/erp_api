"""Inscrire, encaisser, compter dans un vrai navigateur : les additions à
l'écran disent ce que le serveur enregistre. Se saute sans Playwright ni Chromium."""
import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_nouvelle_interface import comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_caisse import _mouvements, _recevoir, caisse  # noqa: F401
from test_nouvelle_interface_guichet import ANNEE, _lire, accueil, jeu  # noqa: F401


@pytest.fixture
def ouvrir(accueil, navigateur):  # noqa: F811
    contextes = []

    def _ouvrir(chemin, largeur=1360, hauteur=900, **options):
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
            suite = q.url.split("http://erp.test", 1)[-1]
            entetes = {k: v.replace("http://erp.test", "http://localhost") for k, v in q.headers.items() if k in ("x-appel", "referer")}
            commun = {"headers": entetes, "follow_redirects": True}
            if q.method == "POST":
                r = accueil.post(suite, data=q.post_data_buffer, content_type=q.headers["content-type"], **commun)
            else:
                r = accueil.get(suite, **commun)
            route.fulfill(status=r.status_code, body=r.data, headers={"content-type": r.content_type or "text/plain"})

        page.route("http://erp.test/**", servir)
        page.goto("http://erp.test" + chemin)
        return page

    yield _ouvrir
    for contexte in contextes:
        contexte.close()


def _dit(page, ou, texte):
    page.wait_for_function("([ou, t]) => document.querySelector(ou) && document.querySelector(ou).innerText.replace(/\\s/g, ' ').includes(t)",
                           arg=[ou, texte])


def test_choisir_filtrer_encaisser(app, jeu, ouvrir):  # noqa: F811
    page = ouvrir(f"/inscriptions-annuelles/?annee={ANNEE}")
    page.type("#ni-qui", jeu["tag"], delay=10)
    _dit(page, "[data-ni-gens] h2", "4 inscriptions")
    page.click("[data-ni-filtrer=a_relier]")
    _dit(page, "[data-ni-gens] h2", "1 inscription")
    assert "filtre=a_relier" in page.url and page.evaluate("document.activeElement.dataset.niFiltrer") == "a_relier"
    page.click("[data-ni-filtrer='']")
    page.click(f"[data-ni-cle='{jeu['jean']}']")
    _dit(page, ".ni-apercu h2", "Jean")
    assert f"i={jeu['jean']}" in page.url
    page.click(".ni-apercu summary")
    form = ".ni-apercu form[data-ni-encaisser]"
    assert page.input_value(f"{form} [name=montant]") == "23" and page.is_hidden(".ni-numero")
    page.click(f"{form} label:has-text('Chèque')")
    page.fill(f"{form} [name=numero_cheque]", "4567")
    page.fill(f"{form} [name=montant]", "10,10")
    _dit(page, form, "Il restera 12,90 €")
    page.fill(f"{form} [name=montant]", "30")
    _dit(page, form, "rendez 7 €")
    page.fill(f"{form} [name=montant]", "10,10")
    page.click(f"{form} button:has-text('Encaisser 10,10')")
    _dit(page, "main", "Il reste 12,90 € à payer")
    assert [(e["montant"], e["numero_cheque"]) for e in _lire(app, "Encaissement", inscription_annuelle_id=jeu["jean"])] == [(10.1, "4567")]
    assert page.erreurs == []


def test_le_prix_suit_la_famille(app, jeu, ouvrir):  # noqa: F811
    page = ouvrir(f"/inscriptions-annuelles/nouvelle?annee={ANNEE}")
    droite = ".ni-inscription .ni-apercu"
    _dit(page, droite, "23 €")
    assert page.is_hidden(".ni-famille")
    page.fill("[name=prenom]", "colette")
    page.fill("[name=nom]", "verne" + jeu["tag"])
    page.wait_for_selector("[data-ni-connue] a")
    page.fill("[name=prenom]", "Omar")
    page.fill("[name=nom]", "Nouveau" + jeu["tag"])
    page.wait_for_selector("[data-ni-connue] a", state="detached")
    page.click("label:has-text('Une famille')")
    page.fill("[name=membre_prenom]", "Lina")
    page.click("[data-ni-ajouter]")
    page.keyboard.type("Sami")  # le curseur est déjà dans la nouvelle ligne
    _dit(page, droite, "× 3 personnes")
    _dit(page, droite, "Inscrire et encaisser 57 €")
    page.click("[aria-label='Retirer Sami']")
    _dit(page, droite, "Inscrire et encaisser 42 €")
    page.click("label:has-text('Plus tard')")
    _dit(page, droite, "Restera à payer : 42 €")
    assert page.is_hidden("[name=montant]") and page.inner_text(f"{droite} button[type=submit]") == "Inscrire"
    page.click("label:has-text('Espèces')")
    page.fill("[name=montant]", "20")
    page.click("button:has-text('Inscrire et encaisser 20')")
    _dit(page, "h1", "et sa famille : inscription enregistrée")
    _dit(page, "main", "20 € payés, il reste 22 € à payer")
    assert len(_lire(app, "Participant", nom="Nouveau" + jeu["tag"])) == 2 and page.erreurs == []


def test_compter_et_deposer(app, caisse, ouvrir):  # noqa: F811
    _recevoir(app, 80.30, "especes")
    _recevoir(app, 30.10)
    _recevoir(app, 45.20, nom="Martin")
    page = ouvrir("/caisse")
    compter, deposer = "[data-ni-compter]", "[data-ni-deposer]"
    assert page.is_hidden(f"{compter} [data-ni-verdict]")
    page.fill("[name=nb_5000]", "1")
    page.fill("[name=nb_1000]", "3")
    _dit(page, compter, "Il manque 0,30 €")
    page.fill("[name=nb_10]", "3")
    _dit(page, compter, "Le compte est bon.")
    page.click(f"{compter} button[type=submit]")
    _dit(page, "main", "compte juste")
    assert _mouvements(app, "comptage")[0][1] == 80.3
    _dit(page, deposer, "80,30 € en espèces et 2 chèques pour 75,30 €")
    page.click(f"{deposer} label:has-text('Martin')")
    _dit(page, deposer, "110,40 €")
    page.click(f"{deposer} button[type=submit]")
    page.wait_for_selector("text=Détail des chèques")
    assert [m[:3] for m in _mouvements(app, "depot")] == [("especes", 80.3, None), ("cheque", 30.1, 1)] and page.erreurs == []


def test_sur_un_telephone_le_detail_prend_la_page(jeu, ouvrir):  # noqa: F811
    page = ouvrir(f"/impayes?annee={ANNEE}&q={jeu['tag']}", 390, 844)
    assert page.is_hidden(".ni-apercu")
    page.click("text=Fatou")
    page.wait_for_selector(".ni-apercu h2")
    assert page.is_hidden(".ni-guichet__liste") and page.is_visible("text=Retour à la liste")
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    page.click("text=Retour à la liste")
    page.wait_for_selector(".ni-guichet__liste")


def test_reseau_coupe_on_le_dit(jeu, ouvrir):  # noqa: F811
    page = ouvrir(f"/impayes?annee={ANNEE}")
    page.coupe = True
    page.type("#ni-qui", "abc")
    page.wait_for_selector("[data-ni-panne]:not([hidden])")
    assert "Vérifiez la connexion" in page.inner_text("[data-ni-panne]")


def test_sans_javascript_tout_marche_encore(app, jeu, ouvrir):  # noqa: F811
    page = ouvrir(f"/inscriptions-annuelles/nouvelle?annee={ANNEE}", java_script_enabled=False)
    page.fill("[name=prenom]", "Omar")
    page.fill("[name=nom]", "Nouveau" + jeu["tag"])
    page.click("label:has-text('Une famille')")
    page.fill(".ni-membre:nth-of-type(2) [name=membre_prenom]", "Lina")
    page.fill("[name=montant]", "42")
    page.click(".ni-inscription .ni-apercu button")
    assert "Tout est réglé" in page.inner_text("main")
    page.goto(f"http://erp.test/impayes?annee={ANNEE}&q={jeu['tag']}")
    page.click("text=Fatou")
    page.click("button:has-text('Encaisser')")
    assert "Tout est réglé" in page.inner_text(".ni-apercu")


@pytest.mark.parametrize("chemin", ["/caisse", f"/inscriptions-annuelles/nouvelle?annee={ANNEE}", f"/impayes?annee={ANNEE}&i="])
def test_en_tres_grand_sur_un_telephone_rien_ne_deborde(app, caisse, jeu, ouvrir, chemin):  # noqa: F811
    from app.extensions import db
    from app.models import AtelierActivite
    with app.app_context():  # un nom d'atelier fait d'un seul très long mot
        db.session.add(AtelierActivite(nom="Accompagnementsocioprofessionnel" + jeu["tag"], secteur="Long-" + jeu["tag"]))
        db.session.commit()
    page = ouvrir(chemin + (f"p{jeu['p_jean']}" if chemin.endswith("i=") else ""), 390, 844)
    page.evaluate("() => { const d = document.documentElement.dataset; d.textSize = 'xlarge'; d.ecriture = 'large'; }")
    if "caisse" in chemin:
        page.fill("[name=nb_5000]", "20")
    trop = page.evaluate("""() => [...document.querySelectorAll('.ni-choix label, .ni-piece > span, .ni-cheque, .ni-bouton')]
        .filter(e => e.offsetWidth > 1 && e.offsetParent && (e.scrollWidth > e.clientWidth + 1 || e.getBoundingClientRect().right > innerWidth))
        .map(e => e.innerText)""")
    assert trop == []
