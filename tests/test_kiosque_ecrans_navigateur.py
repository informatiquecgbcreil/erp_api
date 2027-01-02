"""Le kiosque refait, dans un vrai navigateur : ce que le doigt fait vraiment.

Se saute sans Playwright ni Chromium.
"""
import base64
import re
from io import BytesIO

import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: E402,F401
from test_kiosque_ecrans import borne  # noqa: E402,F401

BASE = "http://erp.test"


@pytest.fixture()
def tablette(app, navigateur):  # noqa: F811
    """Une tablette anonyme, servie par le client de test. ``coupe`` : réseau coupé."""
    contexte = navigateur.new_context(viewport={"width": 820, "height": 1180})
    page = contexte.new_page()
    page.set_default_timeout(8000)
    page.envois, page.erreurs, page.coupe = [], [], False
    page.on("pageerror", lambda e: page.erreurs.append(str(e)))
    client = app.test_client()

    def servir(route):
        q = route.request
        if page.coupe:
            return route.abort("internetdisconnected")
        chemin = q.url.split(BASE, 1)[-1]
        if q.method == "POST":
            page.envois.append(q.post_data)
            r = client.post(chemin, data=q.post_data_buffer, content_type=q.headers["content-type"], follow_redirects=True)
        else:
            r = client.get(chemin, follow_redirects=True)
        return route.fulfill(status=r.status_code, body=r.data, headers={"content-type": r.content_type or "text/plain"})

    page.route(f"{BASE}/**", servir)
    yield page
    contexte.close()


def _signer(page):
    page.locator("#sig").scroll_into_view_if_needed()
    b = page.locator("#sig").bounding_box()
    page.mouse.move(b["x"] + 60, b["y"] + 100)
    page.mouse.down()
    for i in range(1, 12):
        page.mouse.move(b["x"] + 60 + 20 * i, b["y"] + 100 + (40 if i % 2 else -40))
    page.mouse.up()


def _choisir(page, borne):  # noqa: F811
    page.goto(BASE + borne["url"])
    page.type("#search", borne["nom"][:9])
    page.click(f".k-nom:has-text('{borne['nom']}')")


def _presences(app, borne):  # noqa: F811
    from app.models import PresenceActivite
    with app.app_context():
        return [(p.motif, p.signature_path) for p in PresenceActivite.query.filter_by(session_id=borne["sid"]).all()]


def test_du_code_a_la_personne_suivante(app, tablette, borne):  # noqa: F811
    page = tablette
    page.clock.install()
    page.goto(f"{BASE}/kiosk/?code=1")
    page.click("[data-k-lecture]")
    page.click("[data-k-valeur=sombre]")
    page.click("[data-k-valeur=grande]")
    for c in "9" + borne["pin"]:
        page.click(f"[data-k-chiffre='{c}']")
    page.click("[data-k-chiffre=tout]")
    for c in borne["pin"]:
        page.click(f"[data-k-chiffre='{c}']")
    page.click("text=Ouvrir mon atelier")

    page.type("#search", borne["nom"][:9])
    page.clock.run_for(400)
    page.click(f".k-nom:has-text('{borne['nom']}')")
    # Le motif a son écran ; « Passer » devient « Continuer » dès qu'on répond.
    assert page.inner_text("#motifSuite") == "Passer"
    page.click(".k-choice:has-text('Un papier')")
    assert page.inner_text("#motifSuite") == "Continuer"
    page.click(".k-choice:has-text('Un papier')")
    assert page.inner_text("#motifSuite") == "Passer", "un choix se retire en le touchant à nouveau"
    page.click(".k-choice:has-text('Un papier')")
    page.click("#motifSuite")

    page.click("text=Valider ma présence")
    page.wait_for_selector("text=Signez d’abord dans le cadre.")
    assert len(page.envois) == 1, "seul le code est parti"
    _signer(page)
    page.dblclick("text=Valider ma présence")
    page.wait_for_selector("text=C'est fait, Nadia")
    assert len(page.envois) == 2, "deux appuis, un seul envoi"
    [(motif, chemin)] = _presences(app, borne)
    assert motif == "Un papier à remplir"
    from PIL import Image
    with Image.open(chemin) as image:
        assert image.size == (700, 200), "la feuille d'émargement garde des lignes de la même hauteur"

    # Les réglages suivent la personne jusqu'au bout…
    assert page.get_attribute("html", "data-ambiance") == "sombre"
    page.clock.run_for(15000)
    page.mouse.click(400, 300)  # elle est encore là : on recommence à compter
    page.clock.run_for(15000)
    assert page.is_visible("text=C'est fait, Nadia")
    page.clock.run_for(6000)
    page.wait_for_selector("#search")
    # … et s'effacent pour la suivante, avec son nom.
    assert page.get_attribute("html", "data-ambiance") == "clair" and page.get_attribute("html", "data-taille") is None
    assert "Nadia" not in page.inner_text("body") and page.input_value("#participant_id") == ""
    page.go_back()  # « Retour » ne ramène pas l'écran d'avant
    page.wait_for_load_state()
    assert "Nadia" not in page.inner_text("body")
    assert page.erreurs == []


def test_reseau_coupe_la_signature_attend(app, tablette, borne):  # noqa: F811
    page = tablette
    page.clock.install()
    page.goto(BASE + borne["url"])
    page.type("#search", borne["nom"][:9])
    page.clock.run_for(400)
    page.wait_for_selector(f".k-nom:has-text('{borne['nom']}')")
    page.coupe = True
    page.fill("#search", "")
    page.type("#search", "nadia")  # retrouvée parmi les noms déjà vus
    page.clock.run_for(400)
    page.click(f".k-nom:has-text('{borne['nom']}')")
    page.click("#motifSuite")
    _signer(page)
    assert page.is_visible("text=Votre signature est gardée") and page.is_disabled("[data-k-valider]")
    page.set_viewport_size({"width": 1180, "height": 820})  # on tourne la tablette
    page.coupe = False
    page.clock.run_for(6000)
    page.wait_for_selector("[data-k-valider]:enabled")
    page.click("text=Valider ma présence")
    page.wait_for_selector("text=C'est fait, Nadia")
    assert len(_presences(app, borne)) == 1


def test_la_coupure_au_moment_de_valider(app, tablette, borne):  # noqa: F811
    """Le navigateur se croit en ligne mais le serveur ne répond plus : sans cette
    vérification, sa page d'erreur remplaçait l'écran et la signature était perdue."""
    page = tablette
    _choisir(page, borne)
    page.click("#motifSuite")
    _signer(page)
    page.coupe = True
    page.click("text=Valider ma présence")
    page.wait_for_selector("text=On attend le réseau")
    assert page.is_visible("#sig") and page.envois == []


def test_ce_n_est_pas_moi_efface_tout(app, tablette, borne):  # noqa: F811
    page = tablette
    _choisir(page, borne)
    page.click(".k-choice:has-text('Autre chose')")
    page.fill("#motif_autre", "secret")
    page.press("#motif_autre", "Enter")  # avance, n'envoie pas
    _signer(page)
    page.click("text=Ce n'est pas moi")
    assert page.is_visible("#search")
    assert [page.input_value(c) for c in ("#search", "#participant_id", "#motif_autre")] == ["", "", ""]
    assert page.inner_text("#chosen") == "" and page.envois == []


def test_ecouter_ne_dit_aucun_nom_et_seulement_avec_une_voix_de_l_appareil(app, tablette, borne):  # noqa: F811
    page = tablette
    voix = """window.dit = []; window.SpeechSynthesisUtterance = function (t) { this.text = t; };
              speechSynthesis.speak = p => window.dit.push(p.text); speechSynthesis.getVoices = () => [{lang: 'fr-FR', localService: %s}];"""
    page.add_init_script(voix % "false")
    page.goto(BASE + borne["url"])
    assert page.is_hidden("[data-k-ecouter]"), "une voix par Internet enverrait le texte au dehors"
    page.add_init_script(voix % "true")
    _choisir(page, borne)
    page.click("#motifSuite")
    page.click("[data-k-ecouter]")
    assert page.evaluate("dit") == ["Bonjour. Signez dans le cadre, avec le doigt."]
    page.click("[data-k-ecouter]")
    page.click("text=Ce n'est pas moi")
    page.type("#search", borne["nom"][:9])
    page.wait_for_selector(".k-nom")
    page.click("[data-k-ecouter]")
    dernier = page.evaluate("dit").pop()
    assert "Quel est votre nom ?" in dernier and borne["nom"] not in dernier and "Nadia" not in dernier
    assert page.erreurs == []


def test_creer_sa_fiche_au_doigt(app, tablette, borne):  # noqa: F811
    from test_kiosque_ecrans import _fiches
    page = tablette
    page.goto(BASE + borne["url"])
    page.click("text=Je viens pour la première fois")
    page.fill("#np_nom", borne["nom"])
    page.fill("#np_prenom", "Nadya")
    page.click("text=Continuer")
    page.wait_for_selector("text=Êtes-vous l'une")
    page.click("text=Non, créer ma fiche")
    page.type("#np_date_naissance", "24031962")  # le clavier à chiffres n'a pas de barre
    assert page.input_value("#np_date_naissance") == "24/03/1962"
    page.fill("#np_date_naissance", "")
    page.type("#np_date_naissance", "4/3/1962")
    assert page.input_value("#np_date_naissance") == "4/3/1962"
    page.click(".k-choice:has-text('Bénévole')")
    page.click("text=Créer ma fiche >> visible=true")
    page.wait_for_selector("text=Qu'est-ce qui vous amène ?")
    [fiche] = [f for f in _fiches(app, borne["nom"]) if f[0] == "Nadya"]
    assert fiche[5] == "B" and str(fiche[-1]) == "1962-03-04"
    assert page.erreurs == []


@pytest.mark.parametrize("largeur, hauteur", [(820, 1180), (1180, 820), (390, 844)])
def test_valider_se_voit_sans_faire_defiler(app, tablette, borne, largeur, hauteur):  # noqa: F811
    page = tablette
    page.set_viewport_size({"width": largeur, "height": hauteur})
    _choisir(page, borne)
    page.click("#motifSuite")
    b = page.locator("[data-k-valider]").bounding_box()
    assert b["y"] + b["height"] <= hauteur and b["x"] + b["width"] <= largeur
    assert page.evaluate("document.documentElement.scrollWidth") <= largeur


def test_lien_personnel_meme_cadre(app, tablette, borne):  # noqa: F811
    from app.extensions import db
    from app.models import PresenceActivite
    with app.app_context():
        db.session.add(PresenceActivite(session_id=borne["sid"], participant_id=borne["pid"], signature_token="lien" + borne["token"]))
        db.session.commit()
    page = tablette
    page.goto(f"{BASE}/kiosk/signer/lien{borne['token']}")
    page.click("text=Valider ma signature")
    page.wait_for_selector("text=Signez d’abord dans le cadre.")
    _signer(page)
    page.click("text=Valider ma signature")
    page.wait_for_selector("text=Merci Nadia !")
    envoi = re.search(r"signature_data=([^&]+)", page.envois[-1]).group(1)
    from urllib.parse import unquote
    from PIL import Image
    image = Image.open(BytesIO(base64.b64decode(unquote(envoi).split(",", 1)[1])))
    assert image.size == (700, 200) and page.erreurs == []


def test_parti_sans_signer_rien_ne_reste(app, tablette, borne):  # noqa: F811
    page = tablette
    page.clock.install()
    page.goto(BASE + borne["url"])
    page.clock.run_for(130_000)
    assert page.is_hidden("[data-k-oubli]"), "un écran vierge ne demande rien"

    page.type("#search", borne["nom"][:9])
    page.clock.run_for(400)
    page.click(f".k-nom:has-text('{borne['nom']}')")
    page.click("#motifSuite")
    _signer(page)
    page.clock.run_for(99_000)
    assert page.is_hidden("[data-k-oubli]")
    page.clock.run_for(2_000)
    assert page.is_visible("text=Êtes-vous toujours là")
    # Elle est là : son nom et sa signature n'ont pas bougé.
    page.click("text=Je suis là")
    assert page.is_hidden("[data-k-oubli]") and borne["nom"] in page.inner_text("#chosen")
    page.clock.run_for(60_000)
    assert page.is_visible("#sig")
    page.clock.run_for(41_000)
    page.wait_for_selector("text=Êtes-vous toujours là")
    page.evaluate("window.ancienne = true")
    page.clock.run_for(20_000)
    page.wait_for_function("!window.ancienne")
    page.wait_for_selector("#search")
    assert borne["nom"] not in page.content() and page.input_value("#participant_id") == ""
    assert page.envois == [] and _presences(app, borne) == [] and page.erreurs == []


def test_une_recherche_abandonnee_s_efface_aussi(app, tablette, borne):  # noqa: F811
    """La liste des noms trouvés ne doit pas rester au mur non plus."""
    page = tablette
    page.clock.install()
    page.goto(BASE + borne["url"])
    page.type("#search", borne["nom"][:9])
    page.clock.run_for(400)
    page.wait_for_selector(".k-nom")
    page.clock.run_for(100_000)
    page.wait_for_selector("text=Êtes-vous toujours là")
    page.clock.run_for(20_000)
    page.wait_for_selector(".k-nom", state="detached")
    assert page.input_value("#search") == ""


def test_reseau_coupe_on_garde_une_signature_pas_un_nom(app, tablette, borne):  # noqa: F811
    page = tablette
    page.clock.install()
    page.goto(BASE + borne["url"])
    page.type("#search", borne["nom"][:9])
    page.clock.run_for(400)
    page.click(f".k-nom:has-text('{borne['nom']}')")
    page.click("#motifSuite")
    page.coupe = True
    page.evaluate("Kiosque.horsReseau(true)")
    _signer(page)
    page.clock.run_for(300_000)
    assert page.is_visible("#sig") and borne["nom"] in page.inner_text("#chosen"), "elle attend le réseau, sa signature aussi"
    page.click("text=Effacer")
    page.clock.run_for(100_000)
    page.clock.run_for(20_000)
    page.wait_for_selector("#search")  # sans recharger : le navigateur afficherait sa page d'erreur
    assert page.inner_text("#chosen") == "" and page.input_value("#participant_id") == ""
    assert page.erreurs == []


def test_un_avis_abandonne_ne_garde_ni_nom_ni_reponse(app, tablette, borne):  # noqa: F811
    from app.extensions import db
    from app.models import PresenceActivite, Question, Questionnaire, QuestionnaireAtelier, QuestionnaireResponseGroup
    with app.app_context():
        q = Questionnaire(nom="Avis " + borne["token"], type_questionnaire="satisfaction", is_active=True)
        db.session.add(q)
        db.session.flush()
        db.session.add_all([QuestionnaireAtelier(questionnaire_id=q.id, atelier_id=borne["aid"]),
                            Question(questionnaire_id=q.id, label="Content ?", kind="yesno"),
                            PresenceActivite(session_id=borne["sid"], participant_id=borne["pid"])])
        db.session.commit()
        qid = q.id
    try:
        page = tablette
        page.clock.install()
        page.goto(f"{BASE}{borne['url']}/feedback?suite=pointage&questionnaire_id={qid}")
        page.clock.run_for(130_000)
        assert page.is_hidden("[data-k-oubli]")
        page.select_option("#fb_participant", str(borne["pid"]))
        page.click(".k-choice:has-text('Oui')")
        page.clock.run_for(100_000)
        page.wait_for_selector("text=Êtes-vous toujours là")
        page.clock.run_for(20_000)
        page.wait_for_selector("#search")
        with app.app_context():
            assert QuestionnaireResponseGroup.query.filter_by(questionnaire_id=qid).count() == 0
        assert page.envois == [] and page.erreurs == []
    finally:
        with app.app_context():
            db.session.delete(db.session.get(Questionnaire, qid))
            db.session.commit()


def test_aucun_nom_dans_la_memoire_du_navigateur(app, tablette, borne):  # noqa: F811
    page = tablette
    page.goto(f"{BASE}/kiosk/")
    page.evaluate("localStorage.setItem('kiosk_search_cache_ancien', 'Dupont'); localStorage.setItem('theme', 'dark')")
    _choisir(page, borne)
    page.click("#motifSuite")
    _signer(page)
    page.click("text=Valider ma présence")
    page.wait_for_selector("text=C'est fait, Nadia")
    garde = page.evaluate("JSON.stringify([Object.entries(localStorage), Object.entries(sessionStorage)])")
    assert borne["nom"] not in garde and "Nadia" not in garde
    assert "Dupont" not in garde, "les noms gardés par l'ancienne version sont effacés"
    assert "theme" in garde, "et rien d'autre"
