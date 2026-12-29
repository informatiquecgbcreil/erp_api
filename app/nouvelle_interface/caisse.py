"""La caisse : ce qu'il doit y avoir, compter, aller à la banque.

Même adresse que la caisse habituelle, ouverte avec ``?vue=complete``. Les
gestes partent aux mêmes routes (``app/main/caisse``) et tous les calculs
viennent de ``app/services/caisse``.
"""
from __future__ import annotations

from datetime import date

from flask import request, url_for

from app.nouvelle_interface import active
from app.nouvelle_interface.paiements import euros, onglets, pour_un_champ
from app.rbac import can
from app.services import caisse

MAX_JOURNAL = 12


def demandee() -> bool:
    return active() and request.args.get("vue") != "complete"


def _dire_ecart(ecart) -> str:
    if abs(ecart or 0) < 0.01:
        return "compte juste"
    return f"il manquait {euros(-ecart)}" if ecart < 0 else f"{euros(ecart)} en trop"


def _dire_valeur(centimes: int) -> str:
    return euros(centimes / 100) if centimes >= 100 else f"{centimes} centime{'s' if centimes > 1 else ''}"


def _ligne(valeur: int) -> dict:
    return {"centimes": valeur, "nom": _dire_valeur(valeur), "quoi": "Billets de" if valeur >= 500 else "Pièces de"}


def _detail(mouvement) -> str:
    return ", ".join(f"{nombre} × {_dire_valeur(valeur)}" for valeur, nombre in caisse.detail_du_comptage(mouvement))


def _journal() -> list[dict]:
    from app.nouvelle_interface.personnes import dire_jour, _majuscule

    lignes = []
    for m in caisse.journal(MAX_JOURNAL):
        quoi, suite = m.type_label, m.commentaire or ""
        if m.type_mouvement == "comptage":
            quoi = f"Comptage : {_dire_ecart(m.ecart)}"
            suite = ". ".join(x for x in (_detail(m), suite) if x)
        elif m.type_mouvement == "depot":
            quoi = f"{m.type_label} : " + ("espèces" if m.canal == "especes" else f"{m.nb_cheques or 1} chèque{'s' if (m.nb_cheques or 1) > 1 else ''}")
            if m.annulation:
                quoi += " (annulé depuis)"
        lignes.append({"jour": _majuscule(dire_jour(m.date_mouvement)), "quoi": quoi, "suite": suite, "montant": euros(m.montant),
                       "bordereau": url_for("main.caisse_bordereau", mouvement_id=m.id) if m.type_mouvement == "depot" else ""})
    return lignes


def _alertes(etat: dict) -> list[tuple[str, str]]:
    """Ce que le total ne compte pas encore : le taire donnerait un chiffre faux."""
    alertes = []
    for cle, un, plusieurs, page in (
            ("nb_a_qualifier", "somme ancienne à préciser", "sommes anciennes à préciser", "main.caisse_a_qualifier"),
            ("nb_a_rapprocher", "ancien bulletin à vérifier", "anciens bulletins à vérifier", "main.caisse_rapprochement_bulletins"),
            ("nb_anomalies", "montant illisible à corriger", "montants illisibles à corriger", "main.anomalies_montants")):
        n = etat[cle]
        if n:
            alertes.append((f"{n} {plusieurs if n > 1 else un}", url_for(page)))
    return alertes


def page() -> dict:
    from app.nouvelle_interface.personnes import dire_jour

    etat, cheques = caisse.etat_caisse(), caisse.cheques_a_deposer()
    attendu, fond, recette = etat["theorique_especes"], etat["fond"], etat["recette_deposable"]
    dernier = etat["dernier_comptage"]

    def fiches(liste):
        return [{"cle": c["cle"], "nom": c["nom"], "numero": c["numero"], "jour": dire_jour(c["date"]),
                 "montant": c["montant"], "dit": euros(c["montant"])} for c in liste]

    return {
        "onglets": onglets("main.caisse"), "peut_editer": can("caisse:edit"),
        "attendu": attendu, "attendu_dit": euros(attendu), "attendu_centimes": round(attendu * 100),
        "fond": fond, "fond_dit": euros(fond), "recette": recette, "recette_dit": euros(recette), "recette_champ": pour_un_champ(recette),
        "part_fond": round(min(1.0, fond / attendu), 3) if attendu > 0 else 1, "sous_le_fond": attendu < fond - 0.009,
        "cheques": fiches(cheques["liste"]), "anciens": fiches(cheques["anciens"]),
        "attente": cheques["attente"], "attente_dit": euros(cheques["attente"]), "ecart_cheques": cheques["ecart"],
        "dernier": f"{dire_jour(dernier.date_mouvement)}, {_dire_ecart(dernier.ecart)}" if dernier else "",
        "dernier_detail": _detail(dernier) if dernier else "",
        "billets": [_ligne(v) for v in caisse.BILLETS], "pieces": [_ligne(v) for v in caisse.PIECES],
        "gros": [_ligne(v) for v in caisse.GROS_BILLETS],
        "aujourd_hui": date.today().isoformat(), "journal": _journal(), "alertes": _alertes(etat),
        "vierge": not etat["dernier_comptage"] and not fond,
    }
