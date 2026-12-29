"""Équipe, partenaires et bénévoles dans un vrai navigateur : le bouton dit ce
qui part, et rien ne part sans raison ni signature, pour ne jamais faire
redessiner une signature. Se saute sans Playwright ni Chromium."""
from datetime import timedelta

import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_nouvelle_interface import _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_equipe import (  # noqa: F401
    AUJOURD_HUI, _demande, _heures, _jour_libre, _lignes_benevoles, _lue, _personne, _seance, _voiture, aide, groupe)
from test_nouvelle_interface_guichet_navigateur import _dit


@pytest.fixture
def ouvrir(navigateur):  # noqa: F811
    contextes = []

    def _ouvrir(client, chemin, largeur=1360, ambiance="clair"):
        client.get("/aujourdhui")  # le mot de bienvenue ne doit pas masquer un bouton
        contexte = navigateur.new_context(viewport={"width": largeur, "height": 900})
        contextes.append(contexte)
        contexte.add_init_script(f"localStorage.setItem('ni-ambiance', '{ambiance}')")
        page = contexte.new_page()
        page.set_default_timeout(8000)
        page.erreurs, page.envois = [], []
        page.on("pageerror", lambda e: page.erreurs.append(str(e)))

        def servir(route):
            q = route.request
            suite = q.url.split("http://erp.test", 1)[-1]
            entetes = {k: v.replace("http://erp.test", "http://localhost") for k, v in q.headers.items() if k in ("x-appel", "referer")}
            commun = {"headers": entetes, "follow_redirects": True}
            if q.method == "POST":
                page.envois.append(suite)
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


def _signer(page, ou=""):
    cadre = page.locator(f"{ou} canvas")
    cadre.scroll_into_view_if_needed()
    b = cadre.bounding_box()
    page.mouse.move(b["x"] + 20, b["y"] + 40)
    page.mouse.down()
    for i in range(1, 16):
        page.mouse.move(b["x"] + 20 + i * 12, b["y"] + 40 + (i % 4) * 18)
    page.mouse.up()


def test_repondre_a_deux_demandes_et_signer_une_fois(app, ouvrir):
    client, _ = _essayer(app, "direction", None)
    a, b = (_demande(app, _personne(app)[1]) for _ in range(2))
    page = ouvrir(client, "/rh")
    page.click("[data-ni-bouton]")
    _dit(page, "[data-ni-non-signe]", "Répondez au moins à une demande.")
    page.click(f"label:has([name=rep_{a}][value=accepter])")
    _dit(page, "[data-ni-bouton]", "Envoyer ma réponse")
    assert not page.is_visible(f"[name=raison_{b}]")
    page.click(f"label:has([name=rep_{b}][value=refuser])")
    _dit(page, "[data-ni-bouton]", "Envoyer mes 2 réponses")
    page.click("[data-ni-bouton]")
    _dit(page, "[data-ni-non-signe]", "Un refus doit être expliqué")
    page.fill(f"[name=raison_{b}]", "Trop peu de monde")
    page.click("[data-ni-bouton]")
    _dit(page, "[data-ni-non-signe]", "Signez dans le cadre")
    assert page.envois == [], "rien n'est parti tant qu'il manque quelque chose"
    _signer(page)
    page.click("[data-ni-bouton]")
    page.wait_for_selector("text=Vos 2 réponses sont parties.")
    assert (_lue(app, "DemandeRecuperation", a, "statut"), _lue(app, "DemandeRecuperation", b, "statut")) == (("acceptee",), ("refusee",))
    assert page.erreurs == []


def test_demander_a_recuperer_un_jour_ou_il_y_a_une_seance(app, ouvrir):
    client, sid, _ = _personne(app)
    _heures(app, sid, 300)
    jour = _jour_libre()
    nom, _ = _seance(app, jour)
    page = ouvrir(client, "/salarie/recuperations")
    bloc = "section:has(#ni-recup)"
    page.click(f"{bloc} label:has([name=jour][value=autre])")
    page.fill(f"{bloc} [name=jour_autre]", jour.isoformat())
    page.wait_for_selector(f"{bloc} >> text={nom}")
    page.click(f"{bloc} [data-ni-pas-plus]")
    page.wait_for_selector(f"{bloc} >> text=il vous restera 2 h 30")
    page.click(f"{bloc} button[type=submit]")
    _dit(page, f"{bloc} [data-ni-non-signe]", "Signez dans le cadre")
    assert not [e for e in page.envois if "recuperer" in e]
    _signer(page, bloc)
    page.click(f"{bloc} button[type=submit]")
    page.wait_for_selector("section:has(#ni-demandes) >> text=Envoyée")
    assert page.erreurs == []


def test_un_trajet_se_calcule_pendant_qu_on_le_saisit(app, ouvrir):
    client, _, _ = _personne(app)
    voiture = _voiture(app)
    for lieu, km in (("Mairie", 10), ("Gare", 20)):
        assert client.post("/mes-deplacements/noter", data={"trajet": "ailleurs", "lieu": lieu, "motif": "Réunion " + lieu, "distance_km": km,
                                                           "date_trajet": AUJOURD_HUI.isoformat(), "voiture": voiture, "je_signe": "1"}).status_code == 302
    page = ouvrir(client, "/salarie/frais-km")
    page.click("label:has([name=trajet]):has-text('Mairie')")
    assert (page.input_value("[name=distance_km]"), page.input_value("[name=motif]")) == ("10", "Réunion Mairie")
    page.wait_for_selector(".ni-moi__prix >> text=6,36")
    assert not page.is_visible("[name=lieu]")
    page.click("label:has([name=trajet][value=ailleurs])")
    page.fill("[name=lieu]", "Clinique")
    page.fill("[name=distance_km]", "100")
    page.wait_for_selector(".ni-moi__prix >> text=63,60")
    assert page.input_value("[name=lieu]") == "Clinique"
    page.check("[name=je_signe]")
    page.fill("[name=motif]", "Visite")
    page.click("button:has-text('Enregistrer ce trajet')")
    page.wait_for_selector("text=63,60 € : c'est noté.")
    assert page.erreurs == []


def test_le_bouton_dit_la_duree_et_le_nombre_de_benevoles(app, groupe, ouvrir):  # noqa: F811
    client, _ = _essayer(app, "responsable_secteur")
    page = ouvrir(client, "/benevolat")
    page.click("[data-ni-bouton]")
    if page.locator("[name=mission][value=autre][type=radio]").count():
        page.click("label:has([name=mission][value=autre])")
    page.fill("[name=mission_autre]", "Tri " + groupe["suf"])
    page.click("[data-ni-bouton]")
    _dit(page, "[data-ni-personne-cochee]", "Cochez au moins une personne.")
    for i in groupe["ids"][:2]:
        page.click(f"label:has([name=qui][value='{i}'])")
    page.select_option("[name=duree]", "2h00")
    _dit(page, "[data-ni-bouton]", "Noter 2 h pour 2 personnes")
    page.click("[data-ni-pas-moins]")
    _dit(page, "[data-ni-bouton]", "Noter 1 h 30 pour 2 personnes")
    page.click("[data-ni-bouton]")
    page.wait_for_selector("text=3 h de bénévolat ajoutées")
    assert [x[1] for x in _lignes_benevoles(app, groupe["ids"])] == [1.5, 1.5]
    assert page.erreurs == []


def test_choisir_un_partenaire_orienter_et_imprimer_sa_fiche(app, aide, ouvrir):  # noqa: F811
    client, _ = _essayer(app, "accueil", None)
    page = ouvrir(client, "/partenaires/")
    page.fill("[name=q]", aide["nom"])
    page.click(f".ni-guichet__liste a:has-text('{aide['nom']}')")
    page.wait_for_selector(".ni-grand-tel")
    page.emulate_media(media="print")
    assert page.is_visible(".ni-grand-tel") and not page.is_visible("[name=q]") and not page.is_visible(f".ni-guichet__liste a:has-text('{aide['nom']}')")
    assert not page.is_visible("summary:has-text('Orienter une personne')")
    page.emulate_media(media="screen")
    page.click("summary:has-text('Orienter une personne')")
    assert page.is_checked("[name=delai][value='14']"), "deux semaines par défaut"
    page.fill("[name=qui]", "Élodie " + aide["nom_qui"])
    page.fill("[name=demande]", "Impayé de loyer")
    page.click("button:has-text('Noter')")
    page.wait_for_selector("text=C'est noté pour Élodie")
    assert page.erreurs == []


CONTRASTE = """(el) => { const lum = c => { const [r, g, b] = c.match(/[\\d.]+/g).map(Number).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; });
  return .2126 * r + .7152 * g + .0722 * b; }; const s = getComputedStyle(el), a = lum(s.color), b = lum(s.backgroundColor); return (Math.max(a, b) + .05) / (Math.min(a, b) + .05); }"""


@pytest.mark.parametrize("ambiance", ["clair", "sombre", "contraste"])
def test_le_grand_bouton_se_lit_dans_tous_les_themes(app, aide, ouvrir, ambiance):  # noqa: F811
    """En sombre, « Orienter une personne » était écrit clair sur jaune."""
    client, _ = _essayer(app, "accueil", None)
    page = ouvrir(client, f"/partenaires/?i={aide['id']}", ambiance=ambiance)
    assert page.locator("summary:has-text('Orienter une personne')").evaluate(CONTRASTE) >= 6


def test_rien_ne_deborde_sur_un_telephone(app, ouvrir):
    client, sid, _ = _personne(app, "direction", None)
    _demande(app, sid, AUJOURD_HUI + timedelta(days=3))
    for adresse in ("/salarie/recuperations", "/salarie/frais-km", "/rh", "/partenaires/", "/partenaires/orientations", "/benevolat", "/bilans-hub"):
        page = ouvrir(client, adresse, largeur=360)
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, adresse
        assert page.erreurs == [], adresse
