"""Le dossier d'un enfant dans un vrai navigateur : la signature au doigt, les
refus avant l'envoi, l'appel au téléphone, et le papier qui tient sur une page."""
import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_mineurs import ANNEE, CONSIGNE, en_base, jeu  # noqa: F401
from test_nouvelle_interface import _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_equipe_navigateur import ouvrir  # noqa: F401


def signer(page):
    cadre = page.locator("[data-signature] canvas")
    cadre.scroll_into_view_if_needed()
    b = cadre.bounding_box()
    page.mouse.move(b["x"] + 30, b["y"] + 40)
    page.mouse.down()
    page.mouse.move(b["x"] + 180, b["y"] + 110, steps=8)
    page.mouse.up()


def tient(page):
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def dit(page):
    return page.locator("[data-ni-probleme]").inner_text()


@pytest.mark.parametrize("largeur", [1360, 390])
def test_remplir_et_signer_au_doigt(app, jeu, ouvrir, largeur):  # noqa: F811
    client, _ = _essayer(app, "accueil")
    page = ouvrir(client, f"/personnes/{jeu['sami']}/dossier", largeur)
    assert tient(page)
    enregistrer = page.get_by_role("button", name="Enregistrer")
    assert not page.locator("[data-signature]").is_visible() and not page.locator('[name="consigne"]').is_visible()

    # Une deuxième personne sans téléphone : refusé ici, rien ne part.
    page.locator('[name="proche_nom"]').nth(1).fill("Ali")
    page.get_by_label("Au doigt, ici").check()
    assert page.locator('[name="accord_par"]').input_value().startswith("Nora Keller"), "proposé, à corriger si besoin"
    signer(page)
    enregistrer.click()
    assert dit(page) == "Il manque le téléphone de Ali." and page.envois == []
    page.locator('[name="proche_telephone"]').nth(1).fill("06 55 50 10 40")
    enregistrer.click()
    assert dit(page).startswith("Cochez ce que les parents acceptent")
    page.get_by_label("Il peut participer aux activités").check()
    page.get_by_label("Oui, l'écrire").check()
    enregistrer.click()
    assert dit(page).startswith("Écrivez la consigne")
    page.locator('[name="consigne"]').fill("Sans gluten")
    enregistrer.click()
    assert dit(page).startswith("Sans l'accord des parents")
    page.get_by_label("Ses parents acceptent que ce soit écrit ici").check()

    # Une troisième, ajoutée sans recharger : la signature est toujours là.
    page.get_by_role("button", name="Ajouter une personne").click()
    page.locator('[name="proche_nom"]').nth(2).fill("Odile")
    page.locator('[name="proche_telephone"]').nth(2).fill("06 55 50 10 41")
    page.locator('[name="proche_vient"]').nth(2).check()
    page.get_by_label("Il rentre seul").check()
    assert page.locator("[data-ni-resume]").inner_text() == "3 personnes à prévenir, il rentre seul, accord signé."
    assert page.envois == [] and tient(page)
    enregistrer.click()
    page.get_by_role("heading", name="L'accord des parents").wait_for()
    assert "Sans gluten" in page.inner_text("main") and tient(page) and page.erreurs == []
    d, proches = en_base(app, jeu)
    assert d["signature_path"] and d["depart"] == "seul" and [c[2] for c in proches] == [False, False, True]


def test_signer_dans_le_vide_est_refuse(app, jeu, ouvrir):  # noqa: F811
    client, _ = _essayer(app, "accueil")
    page = ouvrir(client, f"/personnes/{jeu['sami']}/dossier")
    page.get_by_label("Au doigt, ici").check()
    page.get_by_label("Il peut participer aux activités").check()
    page.get_by_role("button", name="Enregistrer").click()
    assert dit(page).startswith("Le parent n'a pas signé") and page.envois == []
    page.get_by_label("Plus tard").check()
    page.get_by_role("button", name="Enregistrer").click()
    page.get_by_text("Le dossier est enregistré.").first.wait_for()
    assert en_base(app, jeu)[0]["accord_le"] is None


@pytest.mark.parametrize("largeur", [1360, 390])
def test_l_appel_garde_les_numeros_ouverts(app, jeu, ouvrir, largeur):  # noqa: F811
    client, _ = _essayer(app, "animateur", secteur=jeu["secteur"])
    page = ouvrir(client, f"/activite/session/{jeu['seance']}/emargement", largeur)
    prevenir = page.locator(f"#pr-{jeu['inaya']}")
    prevenir.locator("summary").click()
    assert prevenir.get_by_role("link", name="06 55 50 10 21").is_visible()
    with page.expect_response("**/noter"):
        page.locator(f'li:has(#pr-{jeu["inaya"]})').get_by_role("button").first.click()
    page.get_by_text("un enfant attend quelqu'un.").wait_for()
    assert page.locator(f"#pr-{jeu['inaya']}").get_by_role("link", name="06 55 50 10 21").is_visible(), "resté ouvert"
    assert tient(page) and page.erreurs == []


@pytest.mark.parametrize("qui", ["sami", "inaya"])
def test_le_papier_tient_sur_une_page(app, jeu, ouvrir, qui):  # noqa: F811
    client, _ = _essayer(app, "accueil")
    page = ouvrir(client, f"/personnes/{jeu[qui]}/papier-des-parents")
    page.emulate_media(media="print")
    page.set_viewport_size({"width": 718, "height": 1000})  # A4 moins les marges
    hauteur = page.locator(".ni-accord").bounding_box()["height"]
    assert hauteur < 1040, hauteur
    assert not page.locator(".no-print").first.is_visible()


@pytest.mark.parametrize("ambiance", ["clair", "sombre"])
def test_les_consignes_se_lisent_dans_les_deux_ambiances(app, jeu, ouvrir, ambiance):  # noqa: F811
    client, _ = _essayer(app, "accueil")
    page = ouvrir(client, f"/participants/{jeu['inaya']}/synthese", ambiance=ambiance)
    for choix in (".ni-consigne", ".ni-savoir__dit", ".ni-urgence h2"):
        rapport = page.locator(choix).first.evaluate("""e => {
            const lum = c => { const v = c.match(/[\\d.]+/g).slice(0, 3).map(x => (x /= 255) <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4);
                               return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
            let f = e; while (/, 0\\)$|transparent/.test(getComputedStyle(f).backgroundColor)) f = f.parentElement;
            const [a, b] = [lum(getComputedStyle(e).color), lum(getComputedStyle(f).backgroundColor)].sort((x, y) => y - x);
            return (a + .05) / (b + .05); }""")
        assert rapport >= 7, (choix, ambiance, rapport)
