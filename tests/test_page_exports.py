"""Page Exports des statistiques : niveau de données personnelles de chaque fichier.

Recette de décembre 2026 : faute d'indication sur la page, un Magatomatique
nominatif a été confié à un assistant d'IA en ligne à la place du Dossier
bilan agrégé. Chaque bouton dit maintenant ce que contient son fichier, et le
Dossier bilan, seul fichier transmissible, vient en premier.
"""
from __future__ import annotations

import re


def _page(client):
    r = client.get("/stats-impact", query_string={"date_from": "2003-01-01", "date_to": "2003-12-31"})
    assert r.status_code == 200
    return r.get_data(as_text=True)


def _section(html, ident):
    debut = html.index(f'id="{ident}"')
    suite = html.find('<div class="section-card', debut)
    return html[debut:suite if suite != -1 else len(html)]


def _niveaux(fragment):
    return set(re.findall(r'data-niveau-donnees="([a-z]+)"', fragment))


def test_le_dossier_bilan_vient_en_premier(admin_client):
    html = _page(admin_client)
    positions = [html.index(lien) for lien in ("dossier-bilan.xlsx", "magatomatique-dynamique.xlsx",
                                                "magatomatique.xlsx", "magatomatique.csv")]
    assert positions == sorted(positions)


def test_chaque_export_porte_son_niveau(admin_client):
    html = _page(admin_client)
    assert "Quel fichier pour quel usage" in html
    assert _niveaux(_section(html, "export-dossier-bilan")) == {"agrege"}
    verification = _section(html, "export-verification")
    assert _niveaux(verification) == {"nominatif", "pseudonymise"}
    # Le badge suit immédiatement son bouton : pas d'inversion possible.
    assert re.search(r'pseudonymise=1">Version pseudonymisée \(\.xlsx\)</a><span[^>]*data-niveau-donnees="pseudonymise"',
                     verification)
    assert re.search(r'magatomatique-dynamique\.xlsx\?[^"]*">Magatomatique dynamique \(\.xlsx\)</a>'
                     r'<span[^>]*data-niveau-donnees="nominatif"', verification)
    detail = _section(html, "export-detail")
    assert _niveaux(detail) == {"nominatif"} and detail.count('data-niveau-donnees="nominatif"') == 2
    assert "Nominatif selon les colonnes cochées" in html
    # Deux étiquettes « Agrégé » en tout : la légende et le Dossier bilan.
    assert html.count('data-niveau-donnees="agrege"') == 2


def test_un_seul_bouton_pour_le_magatomatique_classique(admin_client):
    """« Exporter XLSX » et « XLSX annuel » sortaient le même classeur sous deux noms."""
    html = _page(admin_client)
    assert "export_mode=per_atelier" not in html and "XLSX annuel" not in html
    assert html.count("Magatomatique classique (.xlsx)</a>") == 1
    # Les liens gardés en favori continuent de fonctionner.
    r = admin_client.get("/stats-impact/magatomatique.xlsx",
                         query_string={"date_from": "2003-01-01", "date_to": "2003-12-31",
                                       "export_mode": "per_atelier"})
    assert r.status_code == 200 and r.data[:2] == b"PK"


def test_les_liens_portent_la_periode_affichee(admin_client):
    """Les boutons reprennent les dates appliquées, pas l'adresse brute de la page."""
    html = _page(admin_client)
    for lien in re.findall(r'href="(/stats-impact/(?:magatomatique|dossier-bilan)[^"]*)"', html):
        assert "date_from=2003-01-01" in lien and "date_to=2003-12-31" in lien, lien


def test_aide_de_la_page(admin_client):
    from app.aide.contenu import AIDE_PAGES
    etapes = " ".join(AIDE_PAGES["statsimpact.exports"]["etapes"])
    assert "Agrégé" in etapes and "Pseudonymisé" in etapes and "Nominatif" in etapes
