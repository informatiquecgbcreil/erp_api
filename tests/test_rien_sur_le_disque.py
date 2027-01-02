"""Un portable volé ne doit pas livrer les pages consultées.

Le navigateur gardait une copie des fiches sur son disque, et le bouton
« Retour » remontrait la liste des participants après la déconnexion.
"""
import uuid

import pytest


def test_les_pages_vues_connecte_ne_sont_pas_gardees(app, admin_client):
    for adresse in ("/participants/", "/participants/new", "/dashboard", "/participants/?q=x", "/adresse-qui-n-existe-pas"):
        r = admin_client.get(adresse)
        assert r.headers["Cache-Control"] == "private, no-store", adresse


def test_les_fichiers_telecharges_non_plus(app, admin_client):
    """Flask pose « no-cache » sur un fichier : cela ne suffit pas, il est gardé."""
    import io
    from flask import send_file

    with app.test_request_context("/participants/"):
        from flask import session
        session["_user_id"] = "1"
        reponse = send_file(io.BytesIO(b"nom;prenom"), download_name="liste.csv", as_attachment=True)
        assert "no-store" not in reponse.headers.get("Cache-Control", "")
        assert app.process_response(reponse).headers["Cache-Control"] == "private, no-store"


def test_la_presentation_reste_gardee(app, admin_client, client):
    """Polices et feuilles de style : sans elles, chaque page deviendrait lente."""
    assert "no-store" not in admin_client.get("/static/kiosk.css").headers.get("Cache-Control", "")
    assert "no-store" not in admin_client.get("/sw.js").headers.get("Cache-Control", "")
    # Personne de connecté : rien à protéger.
    assert "no-store" not in client.get("/").headers.get("Cache-Control", "")


# --- Dans un vrai navigateur ------------------------------------------------

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: E402,F401

BASE = "http://erp.test"


@pytest.fixture()
def poste(app, admin_client, navigateur):  # noqa: F811
    contexte = navigateur.new_context()
    page = contexte.new_page()
    page.set_default_timeout(8000)
    page.envois, page.questions, page.accepter, page.erreurs = [], [], False, []
    page.on("pageerror", lambda e: page.erreurs.append(str(e)))

    def servir(route):
        q = route.request
        chemin = q.url.split(BASE, 1)[-1]
        if q.method == "POST":
            page.envois.append(chemin)
            return route.fulfill(status=204, body="")
        r = admin_client.get(chemin, follow_redirects=True)
        return route.fulfill(status=r.status_code, body=r.data, headers={"content-type": r.content_type or "text/plain"})

    def repondre(d):
        page.questions.append(d.message)
        d.accept() if page.accepter else d.dismiss()

    page.route(f"{BASE}/**", servir)
    page.on("dialog", repondre)
    yield page
    contexte.close()


def _quitter(page):
    page.evaluate("""() => { const a = document.createElement('a'); a.href = '/dashboard'; a.id = 'sortie';
                     a.textContent = 'Sortir'; document.body.prepend(a); }""")
    page.click("#sortie")


def test_on_ne_perd_pas_une_saisie_en_cliquant_ailleurs(poste):
    page, nom = poste, f"Essai{uuid.uuid4().hex[:5]}"
    page.goto(f"{BASE}/participants/new")
    page.fill("input[name=nom]", nom)
    _quitter(page)
    assert page.questions == ["Vous avez commencé à remplir cette page. La quitter sans enregistrer ?"]
    assert page.url.endswith("/participants/new") and page.input_value("input[name=nom]") == nom
    page.accepter = True
    page.click("#sortie")
    page.wait_for_url("**/dashboard")
    assert page.erreurs == []


def test_sans_saisie_on_n_est_pas_derange(poste):
    page = poste
    page.goto(f"{BASE}/participants/new")
    page.fill("input[name=nom]", "a")
    page.fill("input[name=nom]", "")  # revenu au point de départ
    _quitter(page)
    page.wait_for_url("**/dashboard")
    # Une recherche n'est pas une saisie à enregistrer.
    page.goto(f"{BASE}/participants/")
    page.evaluate("""() => { const f = document.createElement('form'); f.method = 'get'; f.innerHTML = '<input id="cherche" name="q">';
                     document.body.prepend(f); }""")
    page.fill("#cherche", "mar")
    _quitter(page)
    page.wait_for_url("**/dashboard")
    assert page.questions == []


def test_une_fois_envoye_ce_n_est_plus_en_cours(poste):
    """Certains formulaires s'envoient sans changer de page."""
    page = poste
    page.goto(f"{BASE}/participants/new")
    page.fill("input[name=nom]", "Essai")
    page.evaluate("document.querySelector('input[name=nom]').form.noValidate = true")
    page.evaluate("document.querySelector('input[name=nom]').form.requestSubmit()")
    page.wait_for_timeout(300)
    assert len(page.envois) == 1
    _quitter(page)
    page.wait_for_url("**/dashboard")
    assert page.questions == []
