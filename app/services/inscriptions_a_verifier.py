"""Les inscriptions à vérifier à la main.

Trois défauts corrigés le 1er janvier 2027 ont pu laisser des traces dans les
bases : une personne inscrite deux fois la même année (son dû compte double),
un membre de la famille jamais facturé, une inscription « déjà venue » sans
aucune venue. Rien n'est réparé d'office : lequel de deux bulletins garder,
c'est à l'équipe de le dire. L'écran montre, explique, et mène au bon endroit.
"""
from __future__ import annotations

from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import Cotisation, InscriptionAnnuelle
from app.services.inscriptions_annuelles import cle_nom
from app.services.premieres_venues import premieres_venues


def _personnes(i) -> list[tuple]:
    """(fiche ou None, nom reconnaissable, naissance, nom affiché) pour tout le bulletin."""
    return [(i.participant_id, cle_nom(i.nom, i.prenom), i.date_naissance, i.nom_complet)] + [
        (m.participant_id, cle_nom(m.nom_effectif(), m.prenom), m.date_naissance, m.nom_complet) for m in i.membres]


def _deux_fois(tous, visibles: set[int]) -> list[dict]:
    par_fiche, par_nom, lignes = {}, {}, {}
    for i in tous:
        for fiche, cle, ne, nom in _personnes(i):
            if fiche:
                par_fiche.setdefault(fiche, []).append((i, nom))
            if cle:
                par_nom.setdefault(cle, []).append((i, fiche, ne, nom))
    for fiche, ou in par_fiche.items():
        if len(ou) > 1:
            lignes[frozenset(i.id for i, _ in ou), ou[0][1]] = (ou[0][1], [i for i, _ in ou], True)
    for ou in par_nom.values():
        # Même nom sans fiche d'un côté : peut-être la même personne. Deux fiches
        # différentes, ou deux dates de naissance différentes : des homonymes.
        for n, (i, fiche, ne, nom) in enumerate(ou):
            for j, autre_fiche, autre_ne, _ in ou[n + 1:]:
                if not (fiche and autre_fiche) and not (ne and autre_ne and ne != autre_ne):
                    lignes.setdefault((frozenset((i.id, j.id)), nom), (nom, [i, j], False))
    resultat = []
    for nom, bulletins, sur in lignes.values():
        uniques = list({b.id: b for b in bulletins}.values())
        if any(b.id in visibles for b in uniques):
            resultat.append({
                "nom": nom, "sur": sur, "meme_bulletin": len(uniques) == 1,
                "bulletins": [b for b in uniques if b.id in visibles],
                "ailleurs": sum(1 for b in uniques if b.id not in visibles),
            })
    return sorted(resultat, key=lambda x: (not x["sur"], x["nom"].lower()))


def _non_factures(annee: int, bulletins) -> list[dict]:
    """Membres d'un bulletin déjà facturé qui n'y ont pas leur participation."""
    relies = [i for i in bulletins if i.participant_id and i.est_familiale and i.membres]
    if not relies:
        return []
    factures = {pid for (pid,) in db.session.query(Cotisation.participant_id).filter(
        Cotisation.annee_scolaire == annee, Cotisation.type_cotisation == "participation")}
    lignes = []
    for i in relies:
        sans_fiche = [m.nom_complet for m in i.membres if not m.participant_id]
        # Un bulletin sans aucune cotisation reste « à saisir » : ce n'est pas une erreur.
        facture = i.cotisation_id or i.participant_id in factures
        sans_participation = [m.nom_complet for m in i.membres
                              if m.participant_id and m.participant_id not in factures] if facture else []
        if sans_fiche or sans_participation:
            lignes.append({"bulletin": i, "sans_fiche": sans_fiche, "sans_participation": sans_participation})
    return lignes


def a_verifier(annee: int, bulletins) -> dict:
    """``bulletins`` : ceux que la personne connectée a le droit de voir.

    Les doublons se cherchent dans toute l'année : l'autre bulletin peut avoir
    été saisi par un autre secteur. On dit alors qu'il existe, sans l'ouvrir."""
    visibles = {i.id for i in bulletins if i.statut != "annulee"}
    if not visibles:
        return {"nb": 0, "deux_fois": [], "non_factures": [], "jamais_venues": []}
    tous = (InscriptionAnnuelle.query.options(selectinload(InscriptionAnnuelle.membres))
            .filter(InscriptionAnnuelle.annee_scolaire == annee, InscriptionAnnuelle.statut != "annulee")
            .order_by(InscriptionAnnuelle.nom, InscriptionAnnuelle.prenom, InscriptionAnnuelle.id).all())
    miens = [i for i in tous if i.id in visibles]
    actives = [i for i in miens if i.statut == "active" and i.participant_id]
    venues = premieres_venues(i.participant_id for i in actives)
    listes = {
        "deux_fois": _deux_fois(tous, visibles),
        "non_factures": _non_factures(annee, miens),
        "jamais_venues": [i for i in actives if i.participant_id not in venues],
    }
    return {**listes, "nb": sum(len(v) for v in listes.values())}
