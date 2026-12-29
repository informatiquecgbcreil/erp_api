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

from app.extensions import db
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


def parts_payees(subvention_id: int) -> list[tuple[Depense, float]]:
    """Ce que cette subvention paie, dépense par dépense : ``(dépense, part)``.

    Même règle que ``LigneBudget.engage`` : une dépense sans aucune part écrite
    compte à 100 % sur sa ligne. Sinon, le justificatif remis au financeur
    annonce moins que ce que le budget montre comme dépensé.
    """
    vivante = db.func.coalesce(Depense.est_supprimee, False).is_(False)
    parts = [(d, float(m or 0)) for d, m in (
        db.session.query(Depense, DepenseAffectation.montant)
        .join(DepenseAffectation, DepenseAffectation.depense_id == Depense.id)
        .filter(DepenseAffectation.subvention_id == subvention_id, vivante)
    )]
    parts += [(d, float(d.montant or 0)) for d in (
        Depense.query.join(LigneBudget, Depense.ligne_budget_id == LigneBudget.id)
        .filter(LigneBudget.subvention_id == subvention_id, LigneBudget.nature == "charge", vivante, ~Depense.affectations.any())
    )]
    return sorted(parts, key=lambda p: (p[0].date_paiement is None, p[0].date_paiement or 0, p[0].id))
