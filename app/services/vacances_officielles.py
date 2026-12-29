"""Les dates officielles des vacances, prises chez l'Éducation nationale.

Jeu ouvert « fr-en-calendrier-scolaire » (licence ouverte 2.0). La demande ne
contient que l'année scolaire et la zone : rien sur le centre, ni sur personne.
Les dates sont PROPOSÉES : quelqu'un les relit avant qu'elles comptent, et la
saisie à la main reste possible quand Internet manque.

Un piège : la date de fin publiée est celle de la REPRISE des cours. Le dernier
jour sans séance est la veille. Un pont d'un seul jour porte deux fois la même
date : là, c'est bien ce jour-là.
"""
from __future__ import annotations

import json
import urllib.parse
from datetime import date, datetime, timedelta

from app.services.vacances import DUREE_MAX, Periode

ADRESSE = "https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/fr-en-calendrier-scolaire/records"
ZONES = ("Zone A", "Zone B", "Zone C", "Corse", "Guadeloupe", "Guyane", "Martinique", "Mayotte", "Réunion",
         "Polynésie", "Saint Pierre et Miquelon")
#: Où l'on habite, pour qui ne connaît pas sa zone par cœur (académies).
AIDE_ZONES = {
    "Zone A": "Besançon, Bordeaux, Clermont-Ferrand, Dijon, Grenoble, Limoges, Lyon, Poitiers",
    "Zone B": "Aix-Marseille, Amiens, Lille, Nancy-Metz, Nantes, Nice, Normandie, Orléans-Tours, Reims, Rennes, Strasbourg",
    "Zone C": "Créteil, Montpellier, Paris, Toulouse, Versailles",
}


class DatesIndisponibles(RuntimeError):
    """Pas de réponse, ou une réponse illisible. Le message s'affiche tel quel."""


def annee_scolaire(jour: date | None = None) -> int:
    """2026 pour l'année 2026-2027. En juillet et en août, celle qui arrive."""
    jour = jour or date.today()
    return jour.year if jour.month >= 7 else jour.year - 1


def _jour(texte: str) -> date:
    # L'heure publiée est minuit à Paris, écrite en temps universel (22 h ou 23 h
    # la veille). Deux heures de plus ramènent au bon jour, été comme hiver.
    moment = datetime.fromisoformat(str(texte).replace("Z", "+00:00"))
    return (moment + timedelta(hours=2)).date()


def comprendre(lignes) -> list[Periode]:
    """Les périodes d'une réponse, du premier au dernier jour sans séance."""
    vues: dict[tuple, Periode] = {}
    for x in lignes:
        if (x.get("population") or "").strip().lower().startswith("enseignants"):
            continue
        try:
            du, reprise = _jour(x["start_date"]), _jour(x["end_date"])
        except (KeyError, TypeError, ValueError):
            continue
        nom = " ".join(str(x.get("description") or "Vacances scolaires").split())
        # « Début des vacances d'été » : la fin n'est pas encore publiée.
        if nom.lower().startswith("début"):
            continue
        ou = (x.get("population") or "").strip(" -")
        if ou and ou.lower() != "élèves":
            nom = f"{nom} ({ou})"
        au = max(du, reprise - timedelta(days=1))
        if (au - du).days > DUREE_MAX:
            continue
        vues[(nom[:60], du, au)] = Periode(nom[:60], du, au)
    return sorted(vues.values(), key=lambda p: (p.du, p.au))


def chercher(zone: str, annee: int) -> list[Periode]:
    """Les vacances de la zone pour l'année scolaire « annee » - « annee + 1 »."""
    from app.services.veille_financements import _telecharger

    if zone not in ZONES:
        raise DatesIndisponibles("Choisissez votre zone.")
    question = urllib.parse.urlencode({
        "where": f'annee_scolaire="{annee}-{annee + 1}" and zones="{zone}"',
        "select": "description,population,start_date,end_date",
        "group_by": "description,population,start_date,end_date", "limit": 100})
    try:
        reponse = json.loads(_telecharger(f"{ADRESSE}?{question}", {"Accept": "application/json"}, timeout=15))
        lignes = reponse["results"]
    except Exception as exc:  # noqa: BLE001 — réseau coupé, pare-feu, réponse inattendue : même conseil
        raise DatesIndisponibles("Les dates officielles ne répondent pas. Vérifiez la connexion à Internet, "
                                 "ou notez les dates à la main.") from exc
    periodes = comprendre(lignes)
    if not periodes:
        raise DatesIndisponibles(f"Les dates {annee}-{annee + 1} ne sont pas encore publiées pour cette zone. "
                                 "Réessayez plus tard, ou notez-les à la main.")
    return periodes
