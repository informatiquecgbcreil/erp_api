"""Un bouton grisé à l'envoi doit resservir quand la page ne change pas :
fichier téléchargé, confirmation refusée, autre onglet.

La première moitié se joue sans navigateur ; l'autre se saute sans Playwright
ni Chromium."""
import threading
import time
import uuid

import pytest

TEMOIN = "attente_fichier"


def test_le_serveur_dit_que_le_fichier_est_parti(app, admin_client):
    from app.extensions import db
    from app.models import Participant
    with app.app_context():
        db.session.add(Participant(nom=f"Temoin{uuid.uuid4().hex[:6]}", prenom="Léa"))
        db.session.commit()
    url = "/participants/export-csat.csv"
    assert TEMOIN not in "".join(admin_client.get(url).headers.getlist("Set-Cookie")), "personne n'attend : rien à dire"
    admin_client.set_cookie(TEMOIN, "1")
    efface = [c for c in admin_client.get(url).headers.getlist("Set-Cookie") if c.startswith(TEMOIN)]
    assert len(efface) == 1 and "Max-Age=0" in efface[0] and "Path=/" in efface[0]


def test_une_page_ordinaire_n_y_touche_pas(admin_client):
    admin_client.set_cookie(TEMOIN, "1")
    assert TEMOIN not in "".join(admin_client.get("/participants/").headers.getlist("Set-Cookie"))


@pytest.fixture(scope="module")
def navigateur():
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright
    from test_generateur_browser import _launch
    with sync_playwright() as p:
        nav = _launch(p)
        if nav is None:
            pytest.skip("Chromium indisponible")
        yield nav
        nav.close()


@pytest.fixture()
def page(app, navigateur):
    """Un vrai serveur : le témoin et le téléchargement passent par le navigateur."""
    from werkzeug.serving import make_server
    from app.extensions import db
    from app.models import Participant, Role, User
    t = uuid.uuid4().hex[:6]
    with app.app_context():
        u = User(email=f"bouton-{t}@example.org", nom="Bouton")
        u.set_password("pw-test-123")
        u.roles.append(Role.query.filter_by(code="direction").one())
        db.session.add_all([u, Participant(nom=f"Bouton{t}", prenom="Léa")])
        db.session.commit()
    serveur = make_server("127.0.0.1", 0, app, threaded=False)
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    # Sans le mode hors ligne (pwa) : il ferait les requêtes à la place de la
    # page, et les lenteurs simulées plus bas n'auraient pas lieu.
    contexte = navigateur.new_context(accept_downloads=True, service_workers="block")
    p = contexte.new_page()
    p.set_default_timeout(8000)
    p.base = f"http://127.0.0.1:{serveur.server_port}"
    p.goto(p.base + "/")
    p.fill("[name=email]", f"bouton-{t}@example.org")
    p.fill("[name=password]", "pw-test-123")
    p.press("[name=password]", "Enter")
    p.wait_for_url(lambda url: url.rstrip("/") != p.base)
    yield p
    contexte.close()
    serveur.shutdown()
    fil.join(5)


def _libre(page, bouton, texte):
    fin = time.time() + 4
    while time.time() < fin and bouton.is_disabled():
        page.wait_for_timeout(50)
    return bouton.is_enabled() and bouton.inner_text() == texte


def _formulaire(page, attributs, bouton="Partir"):
    """Un formulaire quelconque, posé dans une vraie page de l'application."""
    page.evaluate("""([attributs, nom]) => document.body.insertAdjacentHTML('beforeend',
        `<form id="essai" ${attributs}><button type="submit">${nom}</button></form>`)""", [attributs, bouton])
    return page.locator("#essai button")


def test_apres_un_fichier_le_bouton_ressert(page):
    page.goto(page.base + "/participants/export-csat")
    bouton = _formulaire(page, 'method="get" action="/participants/export-csat.csv"')
    for _ in range(2):
        with page.expect_download() as recu:
            bouton.click()
        assert recu.value.suggested_filename.endswith(".csv")
        assert _libre(page, bouton, "Partir")


def test_un_fichier_long_a_faire_garde_le_bouton_bloque(page):
    """Sinon un deuxième clic relancerait tout, et couperait le premier."""
    page.goto(page.base + "/participants/export-csat")

    def lentement(route):
        time.sleep(2)
        route.continue_()
    page.route("**/export-csat.csv*", lentement)
    bouton = _formulaire(page, 'method="get" action="/participants/export-csat.csv"')
    with page.expect_download() as recu:
        bouton.click()
        assert bouton.is_disabled()
    assert recu.value and _libre(page, bouton, "Partir")


def test_refuser_la_confirmation_rend_le_bouton(page):
    page.goto(page.base + "/participants/")
    page.on("dialog", lambda d: d.dismiss())
    bouton = _formulaire(page, '''action="/participants/" onsubmit="return confirm('Sûr ?')"''', "Supprimer")
    bouton.click()
    assert _libre(page, bouton, "Supprimer")


def test_une_reponse_dans_un_autre_onglet_rend_le_bouton(page):
    page.goto(page.base + "/participants/")
    bouton = _formulaire(page, 'action="/participants/" target="_blank"')
    with page.expect_popup():
        bouton.click()
    assert _libre(page, bouton, "Partir")


def test_un_envoi_ordinaire_reste_protege_du_double_clic(page):
    page.goto(page.base + "/participants/")
    page.route("**/envoi-lent", lambda route: None)  # le serveur réfléchit encore
    dits = []
    page.on("console", lambda m: dits.append(m.text))
    bouton = _formulaire(page, 'method="post" action="/envoi-lent"')
    # Playwright attend la page suivante avant de répondre : l'état se lit de l'intérieur.
    page.evaluate("""() => setTimeout(() => { const b = document.querySelector('#essai button');
        console.log(`etat ${b.disabled} ${b.textContent}`); }, 2000)""")
    bouton.click(no_wait_after=True)
    page.wait_for_timeout(2500)
    assert "etat true Enregistrement…" in dits
