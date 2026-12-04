"""Quartiers homonymes : la ligne d'un quartier distingué ne compte que le bon.

Recette de décembre 2026 : le quartier distingué (le Rouher, à Creil) était
reconnu à son seul nom ; un quartier du même nom dans une autre commune
tombait dans sa ligne. Règle validée avec l'architecte fonctionnelle :
- sans précision, le quartier distingué est celui de la ville siège ;
- « Gare (Nogent-sur-Oise) » désigne celui d'une autre commune ;
- un quartier dont la commune n'est pas remplie compte toujours.
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.services.territoire import Territoire, decouper_distingue

CREIL = Territoire(ville_siege="Creil", qpv_suivis=("Hauts de Creil",), quartiers_distingues=("Rouher",))


def _habitant(ville, nom, qpv=None, is_qpv=False):
    quartier = SimpleNamespace(ville=ville, nom=nom, qpv=qpv, is_qpv=is_qpv)
    return SimpleNamespace(quartier=quartier, ville=ville)


def test_lecture_du_reglage():
    assert decouper_distingue("Rouher") == ("Rouher", None)
    assert decouper_distingue("Gare (Nogent-sur-Oise)") == ("Gare", "Nogent-sur-Oise")
    assert decouper_distingue("Gare ( )") == ("Gare ( )", None)


@pytest.mark.parametrize("ville, attendu", [
    ("Creil", "Rouher"),
    ("CREIL (60)", "Rouher"),     # écriture de la commune indifférente
    ("", "Rouher"),               # commune non remplie : compte, comme avant
    (None, "Rouher"),
    ("Montataire", None),         # l'homonyme d'une autre commune
])
def test_sans_precision_c_est_le_quartier_de_la_ville_siege(ville, attendu):
    assert CREIL.quartier_distingue("Rouher", ville) == attendu
    assert CREIL.quartier_distingue("Rouher (QPV Hauts de Creil)", ville) == attendu


def test_un_quartier_d_une_autre_commune_se_precise_entre_parentheses():
    terr = Territoire(ville_siege="Creil", quartiers_distingues=("Rouher", "Gare (Nogent-sur-Oise)"))
    assert terr.quartier_distingue("Gare", "Nogent-sur-Oise") == "Gare (Nogent-sur-Oise)"
    assert terr.quartier_distingue("Gare", "Creil") is None
    assert terr.quartier_distingue("Gare", "") == "Gare (Nogent-sur-Oise)"
    assert terr.quartier_distingue("Rouher", "Creil") == "Rouher"
    # La colonne du bilan porte le libellé saisi.
    assert terr.colonnes_provenance[:2] == ["Rouher", "Gare (Nogent-sur-Oise)"]


def test_deux_homonymes_chacun_sa_ligne():
    terr = Territoire(ville_siege="Creil", quartiers_distingues=("Gare", "Gare (Nogent-sur-Oise)"))
    assert terr.quartier_distingue("Gare", "Creil") == "Gare"
    assert terr.quartier_distingue("Gare", "Nogent-sur-Oise") == "Gare (Nogent-sur-Oise)"


def test_sans_ville_siege_le_nom_suffit_comme_avant():
    terr = Territoire(quartiers_distingues=("Rouher",))
    assert terr.quartier_distingue("Rouher", "Montataire") == "Rouher"


def test_bilan_senacs_et_provenance(app):
    from app.services.senacs import _bucket_quartier, provenance

    with app.app_context():
        creil = _habitant("Creil", "Rouher", qpv="Hauts de Creil", is_qpv=True)
        ailleurs = _habitant("Montataire", "Rouher", qpv="Les Martinets", is_qpv=True)
        hors_qpv = _habitant("Montataire", "Rouher")
        assert _bucket_quartier(creil, set(), CREIL) == "Rouher"
        assert provenance(creil, set(), CREIL) == "Rouher"
        # L'homonyme de Montataire suit sa propre géographie.
        assert _bucket_quartier(ailleurs, set(), CREIL) == "Autre QPV"
        assert provenance(hors_qpv, set(), CREIL) == "Hors Creil"


def test_un_homonyme_n_est_pas_qpv_par_son_nom(app):
    """Repli « le nom cite un quartier distingué » de Participant.is_qpv et de
    la liste des villes à QPV : pas pour l'homonyme d'une autre commune."""
    assert CREIL.nomme_un_qpv("Rouher", "Creil") is True
    assert CREIL.nomme_un_qpv("Rouher", "Montataire") is False


def test_la_page_identite_previent_des_homonymes(app, admin_client, regler_territoire):
    from app.extensions import db
    from app.models import Quartier

    suf = uuid.uuid4().hex[:6]
    nom = f"Gare{suf}"
    regler_territoire(territoire_ville="Creil", territoire_quartiers_distingues=nom)
    with app.app_context():
        db.session.add_all([Quartier(ville="Creil", nom=nom), Quartier(ville="Nogent-sur-Oise", nom=nom),
                            Quartier(ville="", nom=f"{nom} (sans commune)")])
        db.session.commit()
    page = admin_client.get("/admin/instance").get_data(as_text=True)
    assert page.count("data-homonyme-ecarte") == 1
    assert "existe aussi à Nogent-sur-Oise" in page and f"{nom} (Nogent-sur-Oise)" in page
    assert "ajoutez-la entre parenthèses" in page

    # Une fois la commune précisée, plus rien à signaler.
    regler_territoire(territoire_ville="Creil", territoire_quartiers_distingues=f"{nom} (Nogent-sur-Oise)")
    page = admin_client.get("/admin/instance").get_data(as_text=True)
    assert "data-homonyme-ecarte" not in page
