"""La page « Séances » : aujourd'hui, à venir, appels oubliés, et les ateliers.

Les séances suivent la portée de l'émargement (``seances_du_secteur``), les
appels oubliés celle de « Émargements en attente » : les deux pages doivent
annoncer le même nombre.
"""
from __future__ import annotations

from datetime import date, timedelta
from itertools import groupby

from flask import url_for
from sqlalchemy import func

from app.extensions import db
from app.models import AtelierActivite, PresenceActivite, SessionActivite
from app.nouvelle_interface.accueil import (
    _attendus, _fiche_seance, _salles, _sans_casser, _seances, compter, jour_en_toutes_lettres, jour_mois,
)
from app.rbac import can
from app.services.access_scope import own_sector
from app.services.poste_travail import JOURS_FR
from app.services.presences_comptees import date_seance, venue_reelle

JOURS_A_VENIR = 14
MAX_OUBLIES = 8


def _presents(seances) -> dict[int, int]:
    if not seances:
        return {}
    return dict(db.session.query(PresenceActivite.session_id, func.count(PresenceActivite.id))
                .filter(PresenceActivite.session_id.in_([s.id for s in seances]), venue_reelle())
                .group_by(PresenceActivite.session_id).all())


def _prochaines(aujourd_hui: date) -> list[dict]:
    """Quinze jours, groupés par jour ; aujourd'hui y figure même vide."""
    brutes = _seances(date_seance() >= aujourd_hui, date_seance() <= aujourd_hui + timedelta(days=JOURS_A_VENIR)).all()
    attendus, salles, presents = _attendus(brutes), _salles(brutes), _presents(brutes)
    fiches = []
    for s in brutes:
        f = _fiche_seance(s, attendus[s.id], salles)
        f["jour"] = s.rdv_date or s.date_session
        nb, inscrits = presents.get(s.id, 0), len(attendus[s.id])
        f["etat"] = compter(nb, "présence notée", "présences notées").capitalize() if nb else (
            compter(inscrits, "personne inscrite", "personnes inscrites").capitalize() if inscrits else "Accueil libre")
        f["commence"] = bool(nb)
        fiches.append(f)
    fiches.sort(key=lambda f: (f["jour"], f["debut"] is None, f["debut"] or 0, f["nom"]))
    return [{"jour": jour, "titre": jour_en_toutes_lettres(jour).capitalize(), "seances": list(lot)}
            for jour, lot in groupby(fiches, key=lambda f: f["jour"])]


def _oublies(aujourd_hui: date) -> dict | None:
    from app.activite.saisie_grille import seances_sans_presence_query

    if not can("emargement:edit"):
        return None
    partout, secteur = can("scope:all_secteurs"), own_sector()
    if not partout and not secteur:
        return None
    q = seances_sans_presence_query(None if partout else secteur).join(
        AtelierActivite, AtelierActivite.id == SessionActivite.atelier_id).filter(AtelierActivite.is_deleted.is_(False))
    lignes = []
    for s in q.order_by(None).order_by(date_seance().desc(), SessionActivite.id.desc()).limit(MAX_OUBLIES):
        jour = s.rdv_date or s.date_session
        ecart = (aujourd_hui - jour).days
        quand = "Hier" if ecart == 1 else f"{JOURS_FR[jour.weekday()].capitalize()} dernier" if ecart < 7 \
            else f"{JOURS_FR[jour.weekday()].capitalize()} {jour_mois(jour)}"
        if jour.year != aujourd_hui.year:
            quand += f" {jour.year}"
        lignes.append({"nom": s.atelier.nom, "quand": quand, "lien": url_for("activite.emargement", session_id=s.id)})
    return {"total": q.count(), "lignes": lignes}


def _ateliers() -> list[dict]:
    from app.activite.saisie_grille import _ateliers_visibles

    return [{"nom": a.nom, "secteur": a.secteur or "", "lien": url_for("activite.sessions", atelier_id=a.id)}
            for a in _ateliers_visibles()]


def construire(aujourd_hui: date | None = None) -> dict:
    aujourd_hui = aujourd_hui or date.today()
    jours = _sans_casser(lambda: _prochaines(aujourd_hui), None)
    du_jour = next((j["seances"] for j in jours or [] if j["jour"] == aujourd_hui), [])
    ateliers = _sans_casser(_ateliers, [])
    return {
        "aujourd_hui": du_jour, "a_venir": [j for j in jours or [] if j["jour"] != aujourd_hui],
        "titre_jour": jour_en_toutes_lettres(aujourd_hui), "panne": jours is None,
        "oublies": _sans_casser(lambda: _oublies(aujourd_hui), None),
        "ateliers": ateliers, "plusieurs_secteurs": len({a["secteur"] for a in ateliers}) > 1,
        "sans_secteur": not can("scope:all_secteurs") and not own_sector(),
        "peut_creer": can("ateliers:edit"), "peut_noter": can("emargement:edit"),
    }
