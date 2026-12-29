"""Finances dans un vrai navigateur : la dépense se recalcule pendant qu'on la
saisit, la recherche garde le financement choisi, la feuille suit les cases.
Se saute sans Playwright ni Chromium."""
import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_nouvelle_interface import comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_finances import _achat, _depenses, direction, sub  # noqa: F401
from test_nouvelle_interface_guichet_navigateur import _dit


@pytest.fixture
def ouvrir(direction, navigateur):  # noqa: F811
    contextes = []

    def _ouvrir(chemin, ambiance="clair"):
        contexte = navigateur.new_context(viewport={"width": 1360, "height": 900})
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
                page.envois.append((suite, q.post_data_buffer or b""))
                r = direction.post(suite, data=q.post_data_buffer, content_type=q.headers["content-type"], **commun)
            else:
                r = direction.get(suite, **commun)
            route.fulfill(status=r.status_code, body=r.data, headers={"content-type": r.content_type or "text/plain"})

        page.route("http://erp.test/**", servir)
        page.goto("http://erp.test" + chemin)
        return page

    yield _ouvrir
    for contexte in contextes:
        contexte.close()


def test_noter_une_depense_et_choisir_qui_paie_la_difference(app, sub, ouvrir):  # noqa: F811
    page = ouvrir(f"/depense/nouvelle?subvention_id={sub['id']}")
    page.fill("[name=montant]", "1 250")
    page.fill("[name=libelle]", "Tablettes " + sub["suf"])
    page.set_input_files("[name=facture]", {"name": "ticket.jpg", "mimeType": "image/jpeg", "buffer": b"PHOTO-UNIQUE"})
    page.click(f"label:has([name=ligne_budget_id][value='{sub['materiel']}'])")
    _dit(page, "[data-ni-part=suite]", "Il manque 250 € sur ce poste.")
    assert page.is_disabled("[data-ni-valider]")
    page.click("label:has([name=relais][value=fp])")
    _dit(page, "[data-ni-part=suite]", "1 000 € pour " + sub["nom"] + ", 250 € pour Fonds propres du centre.")
    # Le montant change : le partage suit, sans rien retaper.
    page.fill("[name=montant]", "900")
    _dit(page, "[data-ni-part=suite]", "il restera 100 € pour « Petit matériel »")
    page.fill("[name=montant]", "1 100")
    _dit(page, "[data-ni-part=suite]", "Il manque 100 € sur ce poste.")
    page.click("label:has([name=relais][value=fp])")
    _dit(page, "[data-ni-part=suite]", "100 € pour Fonds propres")
    assert page.input_value("[name=libelle]") == "Tablettes " + sub["suf"]
    page.click("[data-ni-valider]")
    _dit(page, ".ni-suite", "c'est noté")
    # La photo n'est partie qu'une fois, avec l'enregistrement.
    assert [u for u, corps in page.envois if b"PHOTO-UNIQUE" in corps] == ["/depenses/enregistrer"]
    (_, _, montant, _, parts), = _depenses(app, sub)
    assert montant == 1100 and sorted(p[3] for p in parts) == [100, 1000] and not page.erreurs


def test_chercher_dans_les_depenses_d_un_financement(sub, direction, ouvrir):  # noqa: F811
    direction.post("/depenses/enregistrer", data=_achat(sub))
    direction.post("/depenses/enregistrer", data=_achat(sub, libelle="Encre ailleurs " + sub["suf"], subvention_id=sub["autre"], ligne_budget_id=sub["sorties"]))
    page = ouvrir(f"/depenses?subvention_id={sub['id']}")
    page.type("#ni-qui", "encre", delay=10)
    page.wait_for_function("new URL(location).searchParams.get('q') === 'encre'")
    page.click("[data-ni-filtrer=sans_facture]")
    page.wait_for_function("new URL(location).searchParams.get('filtre') === 'sans_facture'")
    _dit(page, "[data-ni-gens] h2", "1 dépense, 100 €")
    assert f"subvention_id={sub['id']}" in page.url
    page.click("[data-ni-personne]")
    _dit(page, "[data-ni-apercu]", "Il manque la facture")
    assert not page.erreurs


def test_la_feuille_suit_les_cases_et_le_mot(sub, ouvrir):  # noqa: F811
    page = ouvrir(f"/subvention/{sub['id']}/justificatif", "contraste")
    assert page.is_visible("[data-ni-bloc=argent]") and page.is_hidden("[data-ni-bloc=depenses]")
    page.click("label:has([value=argent])")
    page.click("label:has([value=depenses])")
    page.fill("[name=mot]", "Merci pour les anciens.")
    assert page.is_hidden("[data-ni-bloc=argent]") and page.is_visible("[data-ni-bloc=depenses]")
    assert page.inner_text("[data-ni-mot]") == "Merci pour les anciens."
    page.emulate_media(media="print")
    assert page.is_hidden("[name=mot]") and page.is_visible("[data-ni-mot]") and page.is_hidden(".ni-menu")
    page.emulate_media(media="screen")
    page.wait_for_timeout(400)
    # Coché, en contraste fort : encre sombre sur jaune, pas blanc sur jaune.
    clair, fond = page.evaluate("""() => { const s = getComputedStyle(document.querySelector('.ni-blocs label:has(input:checked)'));
        return [s.color, s.backgroundColor].map(c => c.match(/\\d+/g).slice(0, 3).reduce((a, b) => a + Number(b), 0)); }""")
    assert clair < 150 < fond and not page.erreurs


def test_un_refus_ne_demande_pas_de_somme(app, sub, ouvrir):  # noqa: F811
    from app.extensions import db
    from app.models import Subvention
    with app.app_context():
        db.session.get(Subvention, sub["id"]).statut_cycle = "sollicitee"
        db.session.commit()
    page = ouvrir(f"/subvention/{sub['id']}/pilotage#reponse")
    assert page.is_visible("#reponse [name=montant]")
    page.click("label:has([value=non])")
    assert page.is_hidden("#reponse [name=montant]")
    page.click("#reponse button")
    _dit(page, ".ni-suite", "Demande refusée")
    page.wait_for_timeout(100)
    assert not page.erreurs
