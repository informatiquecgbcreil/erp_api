"""Le graphique des statistiques dans un vrai navigateur. Se saute sans Playwright ni Chromium."""
import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_nouvelle_interface import comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_personnes_navigateur import ouvrir  # noqa: F401
from test_nouvelle_interface_statistiques import ANNEE, PAGE, jeu  # noqa: F401

ADRESSE = PAGE + "?" + "&".join(f"{k}={v}" for k, v in ANNEE.items())


def test_les_barres_gardent_les_proportions(ouvrir):  # noqa: F811
    page = ouvrir(ADRESSE)
    hauteurs = page.evaluate("[...document.querySelectorAll('.ni-rythme__barre')].map(b => b.getBoundingClientRect().height)")
    assert len(hauteurs) == 2 and abs(hauteurs[1] / hauteurs[0] - 3 / 5) < 0.02
    # Le nombre n'est jamais barré par le trait « un an plus tôt ».
    assert page.evaluate("""[...document.querySelectorAll('.ni-rythme__colonne')].every(c => {
        const n = c.querySelector('.ni-rythme__nb'), t = c.querySelector('.ni-rythme__avant');
        if (!n || !t) { return true; }
        const a = n.getBoundingClientRect(), b = t.getBoundingClientRect();
        return a.bottom <= b.top + 1 || a.top >= b.bottom - 1; })""")
    assert not page.erreurs


def test_viser_une_colonne_ecrit_son_detail(ouvrir):  # noqa: F811
    page = ouvrir(ADRESSE)
    assert page.inner_text("[data-ni-lecture]").startswith("Le plus fort : janvier")
    page.hover("[data-ni-rythme] > div:nth-child(3)")
    assert page.inner_text("[data-ni-lecture]") == "Mars : 3 présences, contre 0 un an plus tôt."
    page.hover("h1")
    assert page.inner_text("[data-ni-lecture]").startswith("Le plus fort")
    page.click("text=Voir les nombres")
    assert page.is_visible(".ni-tableau td")


def test_choisir_un_atelier_puis_revenir(jeu, ouvrir):  # noqa: F811
    page = ouvrir(ADRESSE)
    page.click(f"a:text('Ordi {jeu['tag']}')")
    page.wait_for_selector("text=Dans cet atelier")
    assert page.inner_text(".ni-chiffres div:nth-child(2) .ni-chiffres__valeur") == "6"
    page.click("text=Revenir à tous les ateliers")
    page.wait_for_selector("h2:text('Par atelier')")
    page.click("text=Autres dates")
    page.select_option("select[name=atelier_ids]", str(jeu["libre"]))
    page.click("button:text('Afficher')")
    page.wait_for_selector("text=Dans cet atelier")
    assert page.inner_text(".ni-chiffres div:nth-child(2) .ni-chiffres__valeur") == "2"


@pytest.mark.parametrize("largeur, taille", [(390, "normal"), (390, "xlarge"), (820, "xlarge"), (1360, "normal")])
def test_rien_ne_depasse(ouvrir, largeur, taille):  # noqa: F811
    page = ouvrir(ADRESSE, largeur=largeur)
    page.evaluate(f"localStorage.setItem('a11y-text-size', '{taille}')")
    page.reload()
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0


def test_aucun_panneau_derriere_la_page_en_mode_sombre(ouvrir):  # noqa: F811
    """L'ancien style colorie tout ce dont la classe contient « stat » (ux-final.css) :
    la page doit rester sur le fond commun."""
    page = ouvrir(ADRESSE, largeur=390)
    page.evaluate("localStorage.setItem('ni-ambiance', 'sombre')")
    page.reload()
    fond = "getComputedStyle(document.querySelector('.ni-page')).backgroundColor"
    assert page.evaluate(fond) == "rgba(0, 0, 0, 0)"
