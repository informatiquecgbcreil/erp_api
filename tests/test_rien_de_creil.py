"""Un autre centre n'a pas à trouver Creil, l'Oise ou l'ACSO dans ses écrans.

Le centre d'origine, lui, garde exactement les lignes qu'il avait.
"""
import re
from pathlib import Path

import pytest

from app.previsionnel.cerfa import default_structure, parse_structure
from app.services.territoire import Territoire, financeurs_locaux

APP = Path(__file__).parents[1] / "app"

#: Le compte 74 du générateur, tel qu'il était écrit en dur.
LIGNES_HISTORIQUES = [
    "Politique de la Ville / P147", "Fonjep", "DRAC", "ARS", "Région", "Hauts-de-France", "Département", "OISE",
    "Intercommunalité : EPCI", "DRAJES (Jeunesse Éducation Populaire)", "Fonds propres", "Commune", "CREIL",
    "Organismes sociaux : CAF OISE", "REAAP", "Fonds européens", "Recherche de financement",
    "ASP / emplois aidés", "Creil ACSO", "Aides privées (Caisse d'épargne)",
]


def _subventions(structure):
    return [l["libelle"] for c in structure["produits"] if c["code"] == "74" for l in c["lines"]]


@pytest.mark.parametrize("ville", ["Creil", "CREIL (60)"])
def test_le_generateur_ne_change_pas_pour_le_centre_d_origine(ville):
    lignes = _subventions(default_structure(financeurs_locaux(Territoire(ville_siege=ville))))
    if ville == "Creil":
        assert lignes == LIGNES_HISTORIQUES
    assert len(lignes) == len(LIGNES_HISTORIQUES) and "Creil ACSO" in lignes


def test_le_generateur_nomme_la_commune_du_centre():
    lignes = _subventions(default_structure(financeurs_locaux(Territoire(ville_siege="Beauvais"))))
    propres_a_creil = {"Hauts-de-France", "OISE", "CREIL", "Organismes sociaux : CAF OISE", "Creil ACSO"}
    attendues = [{"CREIL": "BEAUVAIS", "Organismes sociaux : CAF OISE": "Organismes sociaux : CAF"}.get(l, l)
                 for l in LIGNES_HISTORIQUES if l not in {"Hauts-de-France", "OISE", "Creil ACSO"}]
    assert lignes == attendues and not propres_a_creil & set(lignes)


def test_sans_territoire_regle_aucune_ligne_vide():
    for structure in (default_structure(), parse_structure(""), default_structure(financeurs_locaux(Territoire()))):
        lignes = _subventions(structure)
        assert all(lignes) and "Commune" in lignes and "Région" in lignes
        assert not re.search("creil|oise|{", " ".join(lignes), re.I)
        assert structure == default_structure()


def test_les_ecrans_lisent_le_territoire_regle(app, admin_client):
    from app.extensions import db
    from app.models import InstanceSettings
    from app.services.territoire import oublier

    def regler(ville):
        with app.app_context():
            reglages = InstanceSettings.query.first()
            if reglages is None:
                reglages = InstanceSettings()
                db.session.add(reglages)
            avant, reglages.territoire_ville = reglages.territoire_ville, ville
            db.session.commit()
            oublier()
            return avant

    avant = regler("Beauvais")
    try:
        site = admin_client.get("/salles/site/nouveau").get_data(as_text=True)
        assert re.search(r'name="ville"[^>]*value="Beauvais"', site)
        generateur = admin_client.get("/previsionnel/generateur").get_data(as_text=True)
        assert "BEAUVAIS" in generateur and "ACSO" not in generateur
        regler(None)
        site = admin_client.get("/salles/site/nouveau").get_data(as_text=True)
        assert re.search(r'name="ville"[^>]*value=""', site)
    finally:
        regler(avant)


def test_aucun_champ_ne_donne_creil_en_exemple():
    fautifs = [f.name for f in (APP / "templates").rglob("*.html")
               if re.search(r'<(input|textarea|option)[^>]*(creil|60100|rouher)', f.read_text("utf-8"), re.I)]
    assert fautifs == []


def test_le_modele_d_import_des_partenaires_est_neutre(admin_client):
    modele = admin_client.get("/partenaires/import/modele.csv").get_data(as_text=True)
    assert "Exemple Association" in modele and "Creil" not in modele
