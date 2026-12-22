"""Charger d'un coup ce que lisent « engagé », « reste » et les totaux.

``LigneBudget.engage``, ``Subvention.total_engage`` ou ``Projet.total_engage``
parcourent les dépenses en mémoire. Sans précaution, chaque ligne puis chaque
dépense déclenche sa propre requête : plus de 6 000 pour un bilan sur 5 000
dépenses, soit 2,6 s d'attente, et bien plus à plusieurs.

À ajouter aux requêtes des pages qui affichent ces totaux ::

    Subvention.query.filter(...).options(*subventions_avec_engage()).all()

Pourquoi pas ``lazy="selectin"`` dans les modèles : essayé et mesuré, tout
écran qui touche une subvention ou une dépense chargeait alors l'ensemble des
dépenses. La liste des dépenses passait de 0,07 à 0,8 s. C'est donc un choix
page par page ; ``tests/test_requetes_budget.py`` surveille les principales.
"""
from __future__ import annotations

from sqlalchemy.orm import selectinload

from app.models import Depense, DepenseAffectation, LigneBudget, Projet, Subvention, SubventionProjet


def lignes_avec_engage() -> tuple:
    """Pour une requête sur ``LigneBudget`` : ``engage`` et ``reste``."""
    return (
        selectinload(LigneBudget.depenses).selectinload(Depense.affectations),
        selectinload(LigneBudget.depense_affectations).joinedload(DepenseAffectation.depense),
    )


def subventions_avec_engage() -> tuple:
    """Pour une requête sur ``Subvention`` : ``total_engage``, ``total_reste``
    et les totaux de lignes."""
    return (selectinload(Subvention.lignes).options(*lignes_avec_engage()),)


def subventions_avec_imputations() -> tuple:
    """En plus : ``total_impute_affectations`` et ``reste_imputable``."""
    return (
        *subventions_avec_engage(),
        selectinload(Subvention.depense_affectations).joinedload(DepenseAffectation.depense),
    )


def projets_avec_engage() -> tuple:
    """Pour une requête sur ``Projet`` : tous ses totaux de subventions."""
    return (
        selectinload(Projet.subventions)
        .joinedload(SubventionProjet.subvention)
        .options(*subventions_avec_engage()),
    )
