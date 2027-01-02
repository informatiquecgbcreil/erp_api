"""La part des habitants de quartiers prioritaires (QPV) : une seule règle.

Les statistiques divisaient par tout le monde, les indicateurs de projet par
les seules personnes dont on connaît la situation : 50 % d'un côté, 67 % de
l'autre, pour le même public et parfois le même financeur. La règle est
celle du SENACS, et le taux s'affiche toujours avec les effectifs.
"""
from __future__ import annotations


def regle_qpv():
    """Classe une personne : « qpv », « hors_qpv » ou « inconnu ».

    Sans quartier sur sa fiche, l'habitant d'une ville qui compte un QPV
    (ou sans ville) est « inconnu » ; celui d'une autre ville est hors QPV.
    Les villes concernées se lisent une fois, pas une fois par personne.
    """
    from app.services.senacs import NON_RENSEIGNE, _bucket_quartier, villes_avec_qpv
    from app.services.territoire import territoire

    terr = territoire()
    villes = villes_avec_qpv(terr)

    def situation(personne) -> str:
        if personne.is_qpv:
            return "qpv"
        return "inconnu" if _bucket_quartier(personne, villes, terr) == NON_RENSEIGNE else "hors_qpv"

    return situation


def compter_qpv(personnes) -> dict[str, int]:
    compte = {"qpv": 0, "hors_qpv": 0, "inconnu": 0}
    if personnes:
        situation = regle_qpv()
        for p in personnes:
            compte[situation(p)] += 1
    return compte


def taux_qpv(compte: dict[str, int]) -> float | None:
    """Parmi les personnes dont on connaît la situation ; None si on n'en connaît aucune."""
    connus = compte["qpv"] + compte["hors_qpv"]
    return compte["qpv"] * 100.0 / connus if connus else None


def dire_effectifs(compte: dict[str, int]) -> str:
    """« 2 personnes sur 3, situation inconnue pour 1 autre » : un taux ne part jamais seul."""
    n, connus, inconnus = compte["qpv"], compte["qpv"] + compte["hors_qpv"], compte["inconnu"]
    if not connus:
        return f"Situation inconnue pour {inconnus} personne{'s' if inconnus > 1 else ''}" if inconnus else ""
    suite = f", situation inconnue pour {inconnus} autre{'s' if inconnus > 1 else ''}" if inconnus else ""
    return f"{n} personne{'s' if n > 1 else ''} sur {connus}{suite}"
