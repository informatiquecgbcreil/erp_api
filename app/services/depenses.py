"""Montant d'une dépense et répartition entre financeurs : les règles communes.

Deux défauts faussaient les budgets (relecture de décembre 2026) :

1. un montant illisible s'enregistrait à 0,00 € avec un message de réussite ;
2. corriger le montant d'une dépense laissait sa répartition à l'ancien
   montant : une facture ramenée de 40 à 10 € engageait toujours 40 € sur la
   ligne budgétaire, donc dans les bilans remis aux financeurs.

Règles métier validées avec le centre :

- une dépense négative (avoir, remboursement) est possible, après une
  confirmation explicite ;
- quand le montant change, la répartition suit toute seule s'il n'y a qu'une
  ligne ; s'il y en a plusieurs, c'est la personne qui décide.
"""
from __future__ import annotations

from app.extensions import db
from app.models import Depense, DepenseAffectation
from app.utils.montants import MontantIllisible, lire_montant_strict

NOM_MONTANT = "Le montant de la dépense"


def lire_montant_depense(form, *, ancien: float | None = None, champ: str = "montant",
                         nom: str = NOM_MONTANT) -> float:
    """Montant saisi pour une dépense, ou ``MontantIllisible`` (message affichable).

    ``ancien`` : montant déjà enregistré. Un avoir déjà confirmé n'est pas
    reconfirmé à chaque correction de libellé.
    """
    montant = lire_montant_strict(form.get(champ), nom=nom)
    deja_avoir = ancien is not None and ancien < 0
    if montant < 0 and not deja_avoir and form.get("avoir_confirme") != "1":
        raise MontantIllisible(
            f"{nom} est négatif. S'il s'agit bien d'un avoir ou d'un remboursement, "
            "cochez la case de confirmation avant d'enregistrer."
        )
    return montant


def _centimes(valeur) -> int:
    return round(float(valeur or 0) * 100)


def ajuster_repartition_unique(depense: Depense, ancien: float) -> DepenseAffectation | None:
    """Fait suivre la répartition quand elle tient sur une seule ligne.

    ``ancien`` : montant avant correction. Une ligne qui couvrait toute la
    dépense la couvre encore. Une part laissée volontairement incomplète
    (« reste à affecter ») n'est pas gonflée ; elle est seulement ramenée au
    nouveau montant si elle le dépasse. Rend l'affectation modifiée, ou None.
    """
    affectations = list(depense.affectations)
    if len(affectations) != 1:
        return None
    part = affectations[0]
    avant, nouveau = _centimes(part.montant), _centimes(depense.montant)
    couvrait_tout = avant >= _centimes(ancien) if ancien >= 0 else avant == _centimes(ancien)
    cible = nouveau if couvrait_tout or nouveau < 0 else min(avant, nouveau)
    if cible == avant:
        return None
    part.montant = cible / 100
    return part


def repartition_a_decider(depense: Depense, nouveau: float) -> bool:
    """Plusieurs lignes, et un montant qui change (ou une répartition déjà
    trop grande, héritée de l'ancien défaut) : à la personne de trancher."""
    if len(depense.affectations) < 2:
        return False
    return (_centimes(nouveau) != _centimes(depense.montant)
            or _centimes(depense.total_affecte) > _centimes(nouveau))


def proposer_repartition(depense: Depense, nouveau: float) -> dict[int, float]:
    """Proposition au prorata, au centime près : ``{affectation_id: montant}``.

    Une dépense entièrement répartie le reste ; une répartition incomplète
    n'est réduite que si elle dépasse le nouveau montant.
    """
    avant = {a.id: _centimes(a.montant) for a in depense.affectations}
    total = sum(avant.values())
    cible = _centimes(nouveau)
    if total < _centimes(depense.montant):
        cible = min(total, cible)
    if total <= 0 or cible < 0:
        return {i: 0.0 for i in avant}
    parts = {i: montant * cible // total for i, montant in avant.items()}
    # Les centimes d'arrondi vont aux parts les plus lésées, pour que la
    # somme tombe juste.
    manque = cible - sum(parts.values())
    for i in sorted(avant, key=lambda i: (-(avant[i] * cible % total), i))[:manque]:
        parts[i] += 1
    return {i: montant / 100 for i, montant in parts.items()}


def lire_repartition(depense: Depense, form, nouveau: float) -> dict[int, float]:
    """Parts saisies sur l'écran de répartition, ou ``MontantIllisible``."""
    parts = {}
    for aff in depense.affectations:
        nom = f"La part « {aff.source_label} »"
        parts[aff.id] = lire_montant_strict(form.get(f"part_{aff.id}"), nom=nom)
        if parts[aff.id] < 0:
            raise MontantIllisible(f"{nom} ne peut pas être négative.")
    total = sum(_centimes(m) for m in parts.values())
    if total > _centimes(nouveau):
        raise MontantIllisible(
            f"La répartition fait {total / 100:.2f} € pour une dépense de {nouveau:.2f} € : "
            f"il y a {(total - _centimes(nouveau)) / 100:.2f} € de trop."
        )
    if total == 0 and nouveau > 0:
        raise MontantIllisible("Indiquez au moins une part : aucune ligne ne serait plus financée.")

    hausses: dict[int, float] = {}
    for aff in depense.affectations:
        if aff.ligne_budget_id:
            hausses[aff.ligne_budget_id] = (
                hausses.get(aff.ligne_budget_id, 0) + _centimes(parts[aff.id]) - _centimes(aff.montant)
            )
    for aff in depense.affectations:
        hausse = hausses.pop(aff.ligne_budget_id, 0) if aff.ligne_budget_id else 0
        if hausse > 0 and hausse > _centimes(aff.ligne_budget.reste) + 1:
            raise MontantIllisible(
                f"Budget insuffisant sur « {aff.ligne_budget.libelle} » : la répartition demande "
                f"{hausse / 100:.2f} € de plus, il reste {aff.ligne_budget.reste:.2f} €."
            )
    return parts


def appliquer_repartition(depense: Depense, parts: dict[int, float]) -> None:
    """Pose les parts confirmées. Une part à zéro retire la ligne, sauf si
    toute la dépense est ramenée à zéro (on garde alors ses financeurs)."""
    tout_a_zero = not any(parts.values())
    for aff in list(depense.affectations):
        montant = parts[aff.id]
        if montant or tout_a_zero:
            aff.montant = montant
        else:
            depense.affectations.remove(aff)  # delete-orphan supprime la ligne
    db.session.flush()
