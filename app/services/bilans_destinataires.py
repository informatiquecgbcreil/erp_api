"""« Pour qui est ce bilan ? » : la porte unique des bilans.

L'application a une vingtaine de pages de bilan, rangées par technique
(global, lourd, transverse…). Personne ne cherche « un bilan lourd » : on
prépare quelque chose POUR quelqu'un. Ce module range les pages existantes
par destinataire ; il n'en remplace aucune.

Chaque document porte le droit EXACT de la page visée : l'ancien sommaire se
contentait d'un droit voisin et proposait des liens qui répondaient « accès
refusé ». Changer le rangement se fait ici, et seulement ici.
"""
from __future__ import annotations

from datetime import date

from flask import url_for

from app.rbac import can
from app.services.modules import url_enabled


def _un(*codes) -> bool:
    return any(can(code) for code in codes)


def _doc(ok, titre, contenu, endpoint, *, fichiers=(), **params):
    """Un document, ou None si la personne n'a pas le droit de l'ouvrir."""
    if not ok:
        return None
    url = url_for(endpoint, **params)
    if not url_enabled(url):
        return None
    return {"titre": titre, "contenu": contenu, "url": url,
            "fichiers": [{"label": nom, "url": url_for(ep, **p)} for nom, ep, p in fichiers]}


def _groupe(code, titre, question, documents, complements=()):
    return {"code": code, "titre": titre, "question": question,
            "documents": [d for d in documents if d], "complements": [d for d in complements if d]}


def portes(annee: int) -> dict:
    """Les destinataires, les vérifications et toutes les autres pages."""
    subv, bilans, activite = can("subventions:view"), can("bilans:view"), _un("statsimpact:view", "statsimpact:view_all")
    accueil, personnes = can("dashboard:view"), can("participants:view")
    direction = accueil and (subv or bilans or _un("stats:view", "scope:all_secteurs"))
    du, au = date(annee, 1, 1).isoformat(), date(annee, 12, 31).isoformat()
    periode = {"date_from": du, "date_to": au}

    acquis = _doc(can("pedagogie:view"), "Le bilan des acquis", "Combien de personnes ont progressé, et sur quoi.",
                  "pedagogie.bilan_acquis", du=du, au=au)
    rapport = _doc(bilans, "Le rapport annuel", "Le récit de l’année, les chiffres clés et les photos.",
                   "bilans.bilans_lourds", year=annee,
                   fichiers=[("Word", "bilans.bilans_lourds_export_docx", {"year": annee})])
    destinataires = [
        _groupe("caf", "La CAF", "L’enquête SENACS et les chiffres qu’elle demande.", [
            _doc(bilans, "Le bilan SENACS", "Publics, tranches d’âge, actions, partenaires et emplois.",
                 "bilans.bilan_senacs", annee=annee,
                 fichiers=[("Excel", "bilans.bilan_senacs_export", {"annee": annee})]),
        ], [
            _doc(personnes, "Heures de bénévolat", "", "main.benevolat"),
            _doc(can("partenaires:view"), "Orientations et accès aux droits", "Des totaux, sans aucun nom.",
                 "partenaires.orientations", year=annee,
                 fichiers=[("Excel", "partenaires.export_orientations_xlsx", {"year": annee, "sans_noms": 1})]),
            _doc(can("rh:view"), "Équipe salariée", "", "main.rh"),
        ]),
        _groupe("financeur", "Un financeur", "Justifier une subvention : l’argent et ce qu’il a permis.", [
            _doc(accueil and (subv or bilans), "Préparer le dossier pas à pas",
                 "La liste de ce qui manque avant l’envoi, subvention par subvention.",
                 "main.assistant_bilan_financeur", year=annee),
            _doc(subv, "Le bilan d’une subvention", "Montant accordé, dépenses imputées et reste.",
                 "bilans.bilan_subvention", year=annee),
            _doc(activite, "Le dossier bilan de l’activité", "Séances, publics, quartiers : des totaux, sans aucun nom.",
                 "statsimpact.exports", **periode,
                 fichiers=[("Excel", "statsimpact.dossier_bilan", {"fmt": "xlsx", **periode})]),
            acquis,
        ], [
            _doc(subv, "Toutes les subventions de l’année", "", "bilans.bilans_financeurs", year=annee),
            _doc(can("stats:view"), "Coût d’une action", "", "main.cout_unitaire"),
        ]),
        _groupe("ca", "Le CA ou un comité", "Présenter l’année et faire décider.", [
            _doc(direction, "Le support comité / CA", "Une synthèse à imprimer, sans aucun nom.",
                 "main.comite_pilotage", year=annee),
            rapport,
            _doc(subv, "Le bilan financier global", "Subventions reçues, dépenses engagées et reste.",
                 "main.bilan_global", annee=annee,
                 fichiers=[("Excel", "main.bilan_global_export_xlsx", {"annee": annee})]),
        ], [
            _doc(direction, "Tableau de bord direction", "", "main.direction_pilotage", year=annee),
            _doc(can("stats:view"), "Comparer deux années", "", "main.comparaison", annee=annee),
        ]),
        _groupe("equipe", "L’équipe", "Voir ce qui marche et ce qu’il faut changer.", [
            _doc(activite, "Les résultats des activités", "Fréquentation, assiduité et publics, atelier par atelier.",
                 "statsimpact.dashboard", **periode),
            _doc(subv, "Le bilan d’un secteur", "Son budget de l’année, ligne par ligne, et ses principales dépenses.",
                 "bilans.bilan_secteur", year=annee),
            acquis,
        ], [
            _doc(personnes, "Participation des habitants", "", "main.hart_collectif"),
            _doc(can("questionnaires:view"), "Questionnaires", "", "questionnaires.index"),
            _doc(can("transitions:view"), "Transitions", "", "transitions.dashboard"),
            _doc(can("quartiers:view"), "Statistiques par quartier", "", "quartiers.stats", **periode),
        ]),
    ]
    verifier = [d for d in (
        _doc(accueil, "Les personnes et les séances", "Ce qui manque, du bloquant au confort.", "main.qualite_bilans"),
        _doc(subv, "Les dépenses et les factures", "Ce qui n’est pas rattaché à une subvention.",
             "bilans.qualite", year=annee),
    ) if d]
    autres = [d for d in (
        _doc(_un("stats:view", "statsimpact:view", "bilans:view", "partenaires:view", "dashboard:view",
                 "projets:view", "questionnaires:view", "emargement:view"), "Documents prêts", "", "main.documents_exports", year=annee),
        _doc(subv, "Vue d’ensemble des chiffres", "", "main.stats_bilans", annee=annee),
        _doc(subv, "Bilans et pilotage", "", "bilans.dashboard", year=annee),
        _doc(accueil, "Toutes les fiches à corriger", "", "main.qualite_donnees_transverse"),
        _doc(accueil, "À traiter", "", "main.suivi_rappels"),
        _doc(accueil and _un("admin:rbac", "controle:view", "scope:all_secteurs"), "Journal métier", "", "main.journal_metier"),
        _doc(can("inventaire:view"), "Bilan d’inventaire", "", "bilans.inventaire", year=annee),
        _doc(can("salles:view"), "Occupation des salles", "", "salles.bilan"),
        _doc(can("transitions:edit"), "Étiqueter les ateliers (transitions)", "", "transitions.ateliers"),
        _doc(can("transitions:view"), "Transitions : bilan annuel Excel", "", "transitions.export_xlsx"),
    ) if d]
    # Une carte sans vrai bilan promettrait ce qu'elle n'a pas : ses liens
    # descendent dans « Toutes les autres pages » au lieu de disparaître.
    for g in destinataires:
        if not g["documents"]:
            autres += g["complements"]
    return {"destinataires": [g for g in destinataires if g["documents"]], "verifier": verifier, "autres": autres}
