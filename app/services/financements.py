"""Combien reste-t-il, qui paie, qu'a-t-on reçu : les règles des financements.

Règles validées avec le centre (décembre 2026) :

1. le reste se calcule sur la somme **accordée**, pas sur la somme reçue. Tant
   que le financeur n'a pas tout versé, le centre avance : on le dit ;
2. une facture qui manque se signale, elle n'empêche pas d'enregistrer ;
3. un poste ne paie jamais plus que ce qui lui reste : la différence est payée
   par un autre financement ou par les fonds propres, au choix de la personne ;
4. chaque versement a sa date (``SubventionVersement``).

Rien ici ne modifie la répartition saisie dans l'écran complet
(``LigneBudget.montant_reel``) : elle est lue, et complétée pour le calcul.
"""
from __future__ import annotations

from datetime import date

from app.extensions import db
from app.models import LigneBudget, Subvention, SubventionVersement
from app.services.audit import journaliser
from app.utils.montants import BUDGET_MAX, MontantIllisible, lire_montant_strict


def centimes(valeur) -> int:
    return round(float(valeur or 0) * 100)


def postes(sub: Subvention) -> list[LigneBudget]:
    """Les postes de dépense, dans l'ordre des comptes."""
    return sorted((l for l in sub.lignes if (l.nature or "charge") == "charge"),
                  key=lambda l: (l.compte or "", (l.libelle or "").lower(), l.id or 0))


def accorde(sub: Subvention) -> float:
    """La somme à dépenser. Une enveloppe de fonds propres n'a souvent que ses postes."""
    if sub.statut_cycle == "refusee":
        return 0.0
    return round(float(sub.montant_attribue or 0) or float(sub.montant_recu or 0)
                 or sum(max(0.0, float(l.montant_reel or 0)) for l in postes(sub)), 2)


def etat(sub: Subvention) -> str:
    """« sans_reponse », « en_cours » ou « termine »."""
    if sub.statut_cycle in ("soldee", "refusee"):
        return "termine"
    return "en_cours" if accorde(sub) > 0 or sub.statut_cycle in ("accordee", "versee") else "sans_reponse"


def budgets(sub: Subvention) -> dict[int, float]:
    """La somme accordée, poste par poste : ``{ligne_id: euros}``.

    Ce qui est déjà réparti (le « réel » de l'écran complet, souvent calculé
    sur la somme REÇUE) reste acquis à son poste ; ce qui manque pour atteindre
    la somme accordée se partage au prorata du prévu, au centime près.
    """
    lignes = postes(sub)
    parts = {l.id: max(0, centimes(l.montant_reel)) for l in lignes}
    prevu = {l.id: max(0, centimes(l.montant_base)) for l in lignes}
    manque, total = centimes(accorde(sub)) - sum(parts.values()), sum(prevu.values())
    if manque > 0 and total > 0:
        ajouts = {i: manque * p // total for i, p in prevu.items()}
        perdus = manque - sum(ajouts.values())
        for i in sorted(prevu, key=lambda i: (-(manque * prevu[i] % total), i))[:perdus]:
            ajouts[i] += 1
        parts = {i: parts[i] + ajouts[i] for i in parts}
    return {i: c / 100 for i, c in parts.items()}


def depense(sub: Subvention) -> float:
    return round(sum(float(l.engage or 0) for l in postes(sub)), 2)


def reste(sub: Subvention) -> float:
    """Négatif si le centre a dépensé plus que la somme accordée."""
    return round(accorde(sub) - depense(sub), 2)


def restes(sub: Subvention) -> dict[int, float]:
    """Ce que chaque poste peut encore payer, sans dépasser le reste du dossier."""
    plafond, parts = max(0.0, reste(sub)), budgets(sub)
    return {l.id: round(min(plafond, max(0.0, parts[l.id] - float(l.engage or 0))), 2) for l in postes(sub)}


def avance(sub: Subvention) -> float:
    """Ce que le centre a payé de sa poche en attendant le financeur."""
    promis = float(sub.montant_attribue or 0)
    return round(max(0.0, min(depense(sub), promis) - float(sub.montant_recu or 0)), 2)


def a_recevoir(sub: Subvention) -> float:
    if sub.statut_cycle in ("soldee", "refusee"):
        return 0.0
    return round(max(0.0, float(sub.montant_attribue or 0) - float(sub.montant_recu or 0)), 2)


def recu_sans_date(sub: Subvention) -> float:
    return round(max(0.0, float(sub.montant_recu or 0) - sum(float(v.montant or 0) for v in sub.versements)), 2)


# ---------------------------------------------------------------- écrire

def _euros(montant: float) -> str:
    from app.nouvelle_interface.paiements import euros
    return euros(montant)


def _reserver(sub: Subvention) -> None:
    """Deux postes qui notent le même versement ne lisent pas le même total."""
    from app.services.encaissements import verrouiller

    verrouiller("subvention", sub.id)
    db.session.refresh(sub)


def noter_versement(sub: Subvention, saisie: str, jour: date | None, *, deja_compte: bool = False,
                    user_id: int | None = None) -> SubventionVersement:
    """Lève ``MontantIllisible`` (message affichable) ; rien n'est alors enregistré."""
    montant = lire_montant_strict(saisie, nom="La somme reçue", maxi=BUDGET_MAX)
    if montant <= 0:
        raise MontantIllisible("La somme reçue doit être supérieure à 0 €.")
    if jour is None or jour > date.today():
        raise MontantIllisible("Indiquez le jour où l'argent est arrivé." if jour is None
                               else "Cette date n'est pas encore passée : notez le versement une fois l'argent arrivé.")
    _reserver(sub)
    if not float(sub.montant_attribue or 0):
        raise MontantIllisible("Notez d'abord la réponse du financeur, avec la somme accordée.")
    if any(v.recu_le == jour and centimes(v.montant) == centimes(montant) for v in sub.versements):
        raise MontantIllisible("Ce versement est déjà noté, le même jour et pour la même somme.")
    limite = recu_sans_date(sub) if deja_compte else a_recevoir(sub)
    if centimes(montant) > centimes(limite):
        raise MontantIllisible(
            f"Il n'y a que {_euros(limite)} reçus sans date." if deja_compte else
            f"{_euros(montant)}, c'est plus que ce qui reste à recevoir ({_euros(limite)}). "
            "Vérifiez la somme, ou corrigez d'abord la somme accordée dans l'écran complet.")
    v = SubventionVersement(recu_le=jour, montant=montant, deja_compte=deja_compte, created_by_user_id=user_id)
    sub.versements.append(v)
    if not deja_compte:
        sub.montant_recu = round(float(sub.montant_recu or 0) + montant, 2)
        if not a_recevoir(sub) and sub.statut_cycle in ("sollicitee", "accordee"):
            sub.statut_cycle = "versee"
    db.session.commit()
    journaliser("subvention.versement", cible=f"subvention#{sub.id}",
                details={"montant": montant, "date": jour.isoformat(), "total_recu": sub.montant_recu})
    return v


def retirer_versement(v: SubventionVersement) -> None:
    sub, montant = v.subvention, v.montant
    _reserver(sub)
    if not v.deja_compte:
        sub.montant_recu = round(max(0.0, float(sub.montant_recu or 0) - float(montant or 0)), 2)
        if a_recevoir(sub) and sub.statut_cycle == "versee":
            sub.statut_cycle = "accordee"
    sub.versements.remove(v)
    db.session.commit()
    journaliser("subvention.versement_retire", cible=f"subvention#{sub.id}",
                details={"montant": montant, "total_recu": sub.montant_recu})


def noter_reponse(sub: Subvention, reponse: str, saisie: str, jour: date | None) -> None:
    if reponse not in ("oui", "non"):
        raise MontantIllisible("Choisissez la réponse du financeur.")
    if jour is None or jour > date.today():
        raise MontantIllisible("Indiquez le jour où la réponse est arrivée.")
    montant = 0.0
    if reponse == "oui":
        montant = lire_montant_strict(saisie, nom="La somme accordée", maxi=BUDGET_MAX)
        if montant <= 0:
            raise MontantIllisible("La somme accordée doit être supérieure à 0 €.")
    sub.statut_cycle = "accordee" if reponse == "oui" else "refusee"
    sub.montant_attribue, sub.date_decision = montant, jour
    db.session.commit()
    journaliser("subvention.reponse", cible=f"subvention#{sub.id}", details={"statut": sub.statut_cycle, "attribue": montant})
