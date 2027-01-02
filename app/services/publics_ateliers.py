"""Qui est venu à des ateliers sur une période : âge, genre, quartier prioritaire. Jamais de nom."""
from __future__ import annotations

from datetime import date

from app.extensions import db

TRANCHES = ((11, "0-11 ans"), (17, "12-17 ans"), (25, "18-25 ans"), (59, "26-59 ans"))


def demographie(atelier_ids: list[int], du: date, au: date) -> dict | None:
    """Les personnes venues au moins une fois à une séance tenue ; None s'il n'y en a pas."""
    from app.services.genre import FEMININ, MASCULIN, normaliser
    from app.models import Participant, PresenceActivite, SessionActivite
    from app.services.presences_comptees import seance_tenue, venue_reelle
    from app.services.qpv import compter_qpv, dire_effectifs, taux_qpv

    if not atelier_ids:
        return None
    jour = db.func.coalesce(SessionActivite.rdv_date, SessionActivite.date_session)
    gens = (Participant.query
            .join(PresenceActivite, PresenceActivite.participant_id == Participant.id)
            .join(SessionActivite, SessionActivite.id == PresenceActivite.session_id)
            .filter(SessionActivite.atelier_id.in_(atelier_ids), SessionActivite.is_deleted.is_(False),
                    seance_tenue(), venue_reelle(), jour >= du, jour <= au)
            .distinct().all())
    if not gens:
        return None
    genres: dict[str, int] = {}
    tranches = {**{nom: 0 for _, nom in TRANCHES}, "60 ans et +": 0, "Âge inconnu": 0}
    for p in gens:
        genre = (p.genre or "").strip() or "Non renseigné"
        genres[genre] = genres.get(genre, 0) + 1
        # Âge au dernier jour de la période : un justificatif de 2024 réimprimé en 2026
        # donne les mêmes tranches, et les mêmes que le SENACS et les statistiques.
        age = p.age_au(au)
        tranches["Âge inconnu" if age is None else next((nom for borne, nom in TRANCHES if age <= borne), "60 ans et +")] += 1
    qpv = compter_qpv(gens)
    taux = taux_qpv(qpv)
    codes = [normaliser(p.genre) for p in gens]
    return {"total": len(gens), "feminin": codes.count(FEMININ), "masculin": codes.count(MASCULIN), "genres": sorted(genres.items(), key=lambda x: -x[1]),
            "tranches": [(nom, n) for nom, n in tranches.items() if n],
            "qpv": qpv["qpv"], "qpv_pct": None if taux is None else round(taux), "qpv_dit": dire_effectifs(qpv)}
