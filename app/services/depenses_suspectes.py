"""Dépenses à vérifier avant un bilan : celles dont les chiffres se contredisent.

Deux défauts corrigés en décembre 2026 (``app/services/depenses.py``) ont pu
laisser des traces dans les bases existantes : des montants illisibles
enregistrés à 0 €, et des répartitions restées à l'ancien montant après une
correction. Rien n'est réparé d'office — seule la facture dit le vrai montant.
Ce module les retrouve ; la personne corrige.

Calculé en base, sur TOUTES les dépenses : ces erreurs sont anciennes, une
limite aux plus récentes les cacherait.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import and_, case, func, literal, or_, select, true
from sqlalchemy.orm import joinedload, selectinload

from app.extensions import db
from app.models import Depense, DepenseAffectation, LigneBudget, Subvention

ZERO = "zero"
TROP = "trop"
INCOMPLETE = "incomplete"
NATURES = (ZERO, TROP, INCOMPLETE)

#: Un centime d'écart est un arrondi de partage, pas une erreur : même
#: tolérance que ``Depense.statut_affectation``.
_TOLERANCE = 0.015


@dataclass
class Comptes:
    par_nature: dict[str, int] = field(default_factory=dict)

    @property
    def certaines(self) -> int:
        """Celles qui faussent un bilan à coup sûr. Une répartition
        incomplète peut être voulue : elle ne déclenche pas d'alerte."""
        return self.par_nature.get(ZERO, 0) + self.par_nature.get(TROP, 0)

    @property
    def total(self) -> int:
        return sum(self.par_nature.values())


def _rattachee(criteres):
    """Dépenses dont l'enveloppe remplit ``criteres`` (conditions sur
    ``Subvention``). Même règle que ``depense_visible`` : la ligne de la
    dépense, ou à défaut l'une de ses parts."""
    if not criteres:
        return true()
    par_ligne = select(LigneBudget.id).join(Subvention, LigneBudget.subvention_id == Subvention.id).where(*criteres)
    par_part = (select(DepenseAffectation.depense_id)
                .join(Subvention, DepenseAffectation.subvention_id == Subvention.id).where(*criteres))
    return or_(Depense.ligne_budget_id.in_(par_ligne),
               and_(Depense.ligne_budget_id.is_(None), Depense.id.in_(par_part)))


def _classees(criteres):
    """Sous-requête ``(id, nature, ecart)`` des dépenses à vérifier.

    Sans aucune part, ``reparti`` est NULL : les comparaisons le sont aussi et
    la dépense n'est pas signalée. C'est voulu — les anciennes dépenses et
    celles des factures comptent à 100 % sur leur ligne.
    """
    reparti = (select(DepenseAffectation.depense_id, func.sum(DepenseAffectation.montant).label("total"))
               .group_by(DepenseAffectation.depense_id).subquery())
    montant = func.coalesce(Depense.montant, 0.0)
    ecart = reparti.c.total - montant
    nature = case(
        (func.abs(montant) < 0.005, literal(ZERO)),
        (ecart > _TOLERANCE, literal(TROP)),
        # Un avoir ne se partage pas : tout écart est une erreur.
        (and_(montant < 0, ecart < -_TOLERANCE), literal(TROP)),
        (ecart < -_TOLERANCE, literal(INCOMPLETE)),
    )
    classees = (
        select(Depense.id.label("id"), nature.label("nature"), func.coalesce(ecart, 0.0).label("ecart"))
        .outerjoin(reparti, reparti.c.depense_id == Depense.id)
        .where(func.coalesce(Depense.est_supprimee, False).is_(False), _rattachee(criteres))
        .subquery()
    )
    return select(classees).where(classees.c.nature.is_not(None)).subquery()


def garder_les_suspectes(requete, *criteres):
    """Restreint une requête sur ``Depense`` à celles dont les chiffres se contredisent."""
    return requete.filter(Depense.id.in_(select(_classees(criteres).c.id)))


def natures(ids) -> dict[int, str]:
    """``{depense_id: nature}`` pour les dépenses affichées ; rien pour celles qui vont bien."""
    ids = list(ids)
    if not ids:
        return {}
    classees = _classees(())
    return dict(db.session.query(classees.c.id, classees.c.nature).filter(classees.c.id.in_(ids)).all())


def visibles(*criteres):
    """La condition « cette dépense me regarde », la même partout."""
    return _rattachee(criteres)


def compter(*criteres) -> Comptes:
    """Nombre de dépenses à vérifier par nature, en une requête."""
    classees = _classees(criteres)
    lignes = db.session.query(classees.c.nature, func.count()).group_by(classees.c.nature).all()
    return Comptes(dict(lignes))


def lister(nature: str, *criteres, limite: int = 100) -> list[Depense]:
    """Les dépenses d'une nature, les plus gros écarts d'abord : ce sont eux
    qui faussent le plus un bilan."""
    classees = _classees(criteres)
    return (
        Depense.query.join(classees, classees.c.id == Depense.id)
        .filter(classees.c.nature == nature)
        .options(
            joinedload(Depense.budget_source).joinedload(LigneBudget.source_sub),
            selectinload(Depense.affectations).options(
                joinedload(DepenseAffectation.subvention), joinedload(DepenseAffectation.ligne_budget)),
        )
        .order_by(func.abs(classees.c.ecart).desc(), Depense.date_paiement.desc().nullslast(), Depense.id.desc())
        .limit(limite)
        .all()
    )
