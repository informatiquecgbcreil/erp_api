"""L'annuaire habituel montre tout le monde, même au-delà de 1 000 personnes.

Il s'arrêtait à 1 000 fiches et annonçait « 1000 résultat(s) » : dans un
centre qui suit 3 000 personnes, deux sur trois n'y figuraient pas, sans un
mot. La liste est maintenant découpée en pages et donne le vrai total.
"""
import html
import re
import uuid
from datetime import date

import pytest

URL = "/participants/"


@pytest.fixture()
def foule(app):
    """1 010 personnes dans une ville neuve, dont une Éloïse parmi les E."""
    from app.extensions import db
    from app.models import Foyer, Participant

    tag = uuid.uuid4().hex[:10]
    with app.app_context():
        famille = Foyer(nom="Famille" + tag)
        db.session.add(famille)
        db.session.flush()
        gens = [Participant(nom=f"Foule{n:04d}{tag}", prenom="Ana", ville=tag, genre="Femme", date_naissance=date(1980, 1, 1),
                            email=f"{n}@ex.org" if n % 2 else None, telephone="0344000000" if n % 5 == 0 else "")
                for n in range(1008)]
        gens[0].foyer_id = famille.id
        db.session.add_all([*gens, Participant(nom="Éluard" + tag, prenom="Zoé", ville=tag),
                            Participant(nom="eluard" + tag, prenom="Ana", ville=tag)])
        db.session.commit()
    yield tag
    with app.app_context():
        Participant.query.filter_by(ville=tag).delete()
        db.session.commit()


def _page(client, tag, **args):
    r = client.get(URL, query_string={"ville": tag, **args})
    assert r.status_code == 200
    texte = r.get_data(as_text=True)
    noms = re.findall(rf"<td><strong>([^<]*{tag})</strong>", texte)
    return texte, noms


def _suite(texte, libelle):
    lien = re.search(rf'href="([^"]+)"[^>]*>{libelle}', texte)
    return html.unescape(lien.group(1)) if lien else None


def test_on_parcourt_tout_le_monde_sans_manque_ni_doublon(admin_client, foule):
    texte, noms = _page(admin_client, foule)
    assert "1010 résultat(s)" in texte and "Personnes 1 à 100 sur 1010" in texte and "Page 1 sur 11" in texte
    assert "Page précédente" not in texte
    vus = list(noms)
    while adresse := _suite(texte, "Page suivante"):
        texte = admin_client.get(adresse).get_data(as_text=True)
        vus += re.findall(rf"<td><strong>([^<]*{foule})</strong>", texte)
    assert len(vus) == 1010
    assert len(set(vus)) == 1010
    assert "Personnes 1001 à 1010 sur 1010" in texte
    # « Éluard » se range avec les E, quel que soit le réglage de la base.
    assert {vus[0], vus[1]} == {"Éluard" + foule, "eluard" + foule}


def test_le_resume_compte_tout_le_monde_pas_la_page(admin_client, foule):
    texte, _ = _page(admin_client, foule)
    valeurs = dict(re.findall(r'metric-label">([^<]+)</div><div class="metric-value">(\d+)', texte))
    assert valeurs["Personnes trouvées"] == "1010"
    assert valeurs["Avec e-mail"] == "504" and valeurs["Avec téléphone"] == "202"


def test_changer_de_page_garde_la_recherche_et_les_filtres(admin_client, foule):
    texte, noms = _page(admin_client, foule, q="ana", genre="Femme", naissance="avec", par_page=300, endpoint="x", _external="1")
    assert "1008 résultat(s)" in texte and len(noms) == 300
    suite = _suite(texte, "Page suivante")
    for morceau in (f"ville={foule}", "q=ana", "genre=Femme", "naissance=avec", "par_page=300", "page=2"):
        assert morceau in suite
    texte = admin_client.get(suite).get_data(as_text=True)
    assert "Personnes 301 à 600 sur 1008" in texte


@pytest.mark.parametrize("page, attendue", [("999", "11"), ("0", "1"), ("-3", "1"), ("abc", "1"), ("", "1")])
def test_une_page_qui_nexiste_pas_ne_plante_pas(admin_client, foule, page, attendue):
    texte, noms = _page(admin_client, foule, page=page, par_page="7")
    assert f"Page {attendue} sur 11" in texte and noms


def test_les_liens_du_tableau_de_bord_donnent_aussi_le_vrai_total(admin_client, foule):
    """Ces filtres-là sont calculés par l'application, pas par la base."""
    texte, noms = _page(admin_client, foule, genre_group="femmes")
    total = int(re.search(r"(\d+) résultat\(s\)", texte).group(1))
    assert total == 1008 and len(noms) == 100
    texte = admin_client.get(_suite(texte, "Fin »")).get_data(as_text=True)
    assert "Personnes 1001 à 1008 sur 1008" in texte


def test_une_petite_liste_reste_sans_pages(admin_client, foule):
    texte, noms = _page(admin_client, foule, q="eluard")
    assert len(noms) == 2 and "2 résultat(s)" in texte
    assert "Par page :" not in texte and _suite(texte, "Page suivante") is None
