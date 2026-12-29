"""Vacances scolaires du centre, saisies une fois par an dans les réglages.

Contrairement aux jours fériés, elles ne se calculent pas : elles changent
chaque année et selon l'académie. Aucune date n'est donc écrite ici — une date
oubliée dans le code annulerait sans prévenir les séances d'un autre centre.

« Du … au … » désigne le premier et le dernier jour SANS séance, pas la
formule officielle « après la classe / au matin », qui se lit de deux façons.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta

from flask import g

#: Lignes proposées à la saisie : Toussaint, Noël, hiver, printemps, été.
LIGNES_VIDES = 5
#: Au-delà, c'est une année mal tapée, pas des vacances.
DUREE_MAX = 100


@dataclass(frozen=True)
class Periode:
    nom: str
    du: date
    au: date


def lire(texte: str | None) -> list[Periode]:
    """Les périodes enregistrées, dans l'ordre. Une ligne abîmée est ignorée."""
    try:
        brut = json.loads(texte or "[]")
    except (TypeError, ValueError):
        return []
    sortie = []
    for p in brut if isinstance(brut, list) else []:
        try:
            du, au = date.fromisoformat(p["du"]), date.fromisoformat(p["au"])
        except (KeyError, TypeError, ValueError):
            continue
        if du <= au:
            sortie.append(Periode(str(p.get("nom") or "Vacances scolaires"), du, au))
    return sorted(sortie, key=lambda p: p.du)


def a_montrer(texte: str | None) -> list[Periode]:
    """Pour les réglages : les vieilles années ne servent plus, elles s'effacent d'elles-mêmes."""
    return [p for p in lire(texte) if p.au >= date.today() - timedelta(days=400)]


def ecrire(periodes) -> str | None:
    return json.dumps([{"nom": p.nom, "du": p.du.isoformat(), "au": p.au.isoformat()}
                       for p in sorted(periodes, key=lambda p: p.du)], ensure_ascii=False) or None


def depuis_formulaire(form) -> tuple[list[Periode], str]:
    """Les lignes du formulaire des réglages. Le second élément dit ce qui ne va pas."""
    periodes = []
    for nom, du, au in zip(form.getlist("vacances_nom"), form.getlist("vacances_du"), form.getlist("vacances_au")):
        nom, du, au = nom.strip()[:60], du.strip(), au.strip()
        if not du and not au:
            continue
        quoi = f"« {nom} »" if nom else "Une ligne"
        try:
            debut, fin = date.fromisoformat(du), date.fromisoformat(au)
        except ValueError:
            return [], f"Vacances scolaires : {quoi} n'a pas ses deux dates."
        if fin < debut:
            return [], f"Vacances scolaires : {quoi} finit avant de commencer."
        if (fin - debut).days > DUREE_MAX:
            return [], f"Vacances scolaires : {quoi} dure plus de trois mois. Vérifiez l'année."
        periodes.append(Periode(nom or "Vacances scolaires", debut, fin))
    return periodes, ""


# --------------------------------------------------------------- le centre

def _reglages():
    from app.models import InstanceSettings

    return InstanceSettings.query.first()


def du_centre() -> list[Periode]:
    """Lues une fois par page : une série de séances interroge chaque jour."""
    if "vacances_du_centre" not in g:
        reglages = _reglages()
        g.vacances_du_centre = lire(reglages.vacances_scolaires_json if reglages else None)
    return g.vacances_du_centre


def oublier() -> None:
    g.pop("vacances_du_centre", None)


def vacances_du(jour: date) -> str | None:
    return next((p.nom for p in du_centre() if p.du <= jour <= p.au), None)


def dates_connues_jusqu_au() -> date | None:
    """Le dernier jour de vacances saisi : au-delà, l'application ne sait pas."""
    return max((p.au for p in du_centre()), default=None)


def jours_a_sauter(debut: date, fin: date, *, feries: bool, vacances: bool) -> dict[date, str]:
    """Les jours sans séance de la période, avec leur raison."""
    from app.services.temps_ouverture import feries_entre

    sortie: dict[date, str] = {}
    if vacances:
        for p in du_centre():
            jour = max(p.du, debut)
            while jour <= min(p.au, fin):
                sortie[jour] = p.nom
                jour += timedelta(days=1)
    if feries:
        sortie.update(feries_entre(debut, fin))
    return sortie


def assurance_exigee() -> bool:
    """Le centre refuse-t-il de confirmer une location sans attestation ? Non par défaut."""
    reglages = _reglages()
    return bool(reglages and reglages.location_assurance_exigee)
