"""La première venue d'une personne : ce qui active son inscription, et ce qui l'annule.

Une inscription attend la première venue de la personne. Seule une VENUE compte
(voir ``presences_comptees``) : ni une absence excusée, ni une séance annulée,
mise à la corbeille ou encore à venir. Auparavant toute ligne de présence
suffisait, et corriger le pointage ne revenait pas en arrière : une personne
excusée était annoncée « déjà venue » dans les chiffres de la rentrée.

Règle validée le 1er janvier 2027 : si, après correction, la personne n'est
finalement jamais venue, son bulletin et sa fiche repassent en attente.
"""
from __future__ import annotations

from datetime import date

from flask import current_app, has_app_context
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session as SASession

from app.extensions import db
from app.models import (
    STATUT_PARTICIPANT_ACTIF,
    STATUT_PARTICIPANT_ATTENTE,
    InscriptionAnnuelle,
    InscriptionAnnuelleMembre,
    Participant,
    PresenceActivite,
    SessionActivite,
)
from app.services.presences_comptees import date_seance, est_seance_tenue, est_venue_reelle, seance_tenue, venue_reelle

#: SQLite refuse les listes trop longues ; un import peut toucher des milliers de personnes.
TAILLE_LOT = 500
_CLE = "premieres_venues_a_revoir"


def premieres_venues(participant_ids, *, session=None) -> dict[int, date | None]:
    """{personne: date de sa première venue}. Absente du résultat : jamais venue.

    La date vaut ``None`` si aucune de ses séances n'est datée (vieux imports)."""
    session = session or db.session
    ids, venues = sorted(set(participant_ids)), {}
    for i in range(0, len(ids), TAILLE_LOT):
        venues.update(
            (pid, jour) for pid, jour in session.query(PresenceActivite.participant_id, db.func.min(date_seance()))
            .join(SessionActivite, SessionActivite.id == PresenceActivite.session_id)
            .filter(PresenceActivite.participant_id.in_(ids[i:i + TAILLE_LOT]), SessionActivite.is_deleted.is_(False),
                    venue_reelle(), seance_tenue())
            .group_by(PresenceActivite.participant_id)
        )
    return venues


def recaler(participant_ids, *, session=None, remettre_en_attente: bool = True) -> int:
    """Accorde bulletins et fiches aux venues réelles. Renvoie le nombre de personnes recalées.

    Ne valide pas la transaction : l'appelant en reste maître. Sans
    ``remettre_en_attente``, seul le sens « est venue » est appliqué."""
    session = session or db.session
    ids, recalees = sorted(set(participant_ids)), 0
    for i in range(0, len(ids), TAILLE_LOT):
        lot = ids[i:i + TAILLE_LOT]
        venues = premieres_venues(lot, session=session)
        bulletins: dict[int, list] = {}
        for b in session.query(InscriptionAnnuelle).filter(InscriptionAnnuelle.participant_id.in_(lot)):
            bulletins.setdefault(b.participant_id, []).append(b)
        en_famille = {pid for (pid,) in session.query(InscriptionAnnuelleMembre.participant_id)
                      .join(InscriptionAnnuelle, InscriptionAnnuelle.id == InscriptionAnnuelleMembre.inscription_id)
                      .filter(InscriptionAnnuelleMembre.participant_id.in_(lot), InscriptionAnnuelle.statut != "annulee")}
        for p in session.query(Participant).filter(Participant.id.in_(lot)):
            siens = bulletins.get(p.id, [])
            if p.id in venues:
                change = _est_venue(p, siens, venues[p.id] or date.today())
            else:
                change = remettre_en_attente and _jamais_venue(p, siens, p.id in en_famille)
            recalees += bool(change)
    return recalees


def _est_venue(participant, bulletins, jour: date) -> bool:
    change = participant.attend_premiere_participation
    if change:
        participant.statut_inscription = STATUT_PARTICIPANT_ACTIF
    for b in bulletins:
        if b.statut == "en_attente":
            b.statut, b.premiere_participation_le, change = "active", jour, True
        elif b.premiere_participation_le and b.premiere_participation_le < jour:
            # La toute première venue a été corrigée, d'autres restent.
            b.premiere_participation_le, change = jour, True
    return change


def _jamais_venue(participant, bulletins, en_famille: bool) -> bool:
    change = False
    for b in bulletins:
        if b.statut == "active" or b.premiere_participation_le:
            b.premiere_participation_le, change = None, True
            if b.statut == "active":
                b.statut = "en_attente"
    # Une fiche sans aucune inscription n'attend rien : on n'y touche pas.
    inscrite = en_famille or any(b.statut != "annulee" for b in bulletins)
    if inscrite and not participant.attend_premiere_participation:
        participant.statut_inscription, change = STATUT_PARTICIPANT_ATTENTE, True
    return change


# ---------------------------------------------------------------- garde-fou

def _a_change(objet, *champs) -> bool:
    etat = inspect(objet).attrs
    return any(etat[c].history.has_changes() for c in champs)


def _attend_et_vient(session, presence) -> bool:
    """Nouvelle présence : elle n'a d'effet que si la personne attendait, et vient pour de bon."""
    participant = session.get(Participant, presence.participant_id) if presence.participant_id else None
    if participant is None or not participant.attend_premiere_participation or not est_venue_reelle(presence):
        return False
    seance = presence.session or session.get(SessionActivite, presence.session_id)
    return seance is not None and not seance.is_deleted and est_seance_tenue(seance)


def _relever(session) -> None:
    personnes, seances = session.info.setdefault(_CLE, (set(), set()))
    for o in session.new:
        if isinstance(o, PresenceActivite) and _attend_et_vient(session, o):
            personnes.add(o.participant_id)
    for o in session.deleted:
        if isinstance(o, PresenceActivite):
            personnes.add(o.participant_id)
    for o in session.dirty:
        if isinstance(o, PresenceActivite) and _a_change(o, "presence_type", "participant_id", "session_id"):
            personnes.add(o.participant_id)
            personnes.update(inspect(o).attrs.participant_id.history.deleted or ())
        elif isinstance(o, SessionActivite) and _a_change(o, "statut", "is_deleted", "date_session", "rdv_date"):
            seances.add(o.id)


def _appliquer(session) -> None:
    personnes, seances = session.info.pop(_CLE, None) or ((), ())
    if seances:
        liste = sorted(seances)
        for i in range(0, len(liste), TAILLE_LOT):
            personnes.update(pid for (pid,) in session.query(PresenceActivite.participant_id)
                             .filter(PresenceActivite.session_id.in_(liste[i:i + TAILLE_LOT])).distinct())
    personnes = {p for p in personnes if p}
    if personnes:
        recaler(personnes, session=session)


def _sans_bloquer(action, session) -> None:
    try:
        action(session)
    except Exception:  # noqa: BLE001 — un émargement ne doit jamais échouer pour ça
        if has_app_context():
            current_app.logger.exception("Première venue : recalage des inscriptions impossible")


_POSE = False


def installer_garde_fou() -> None:
    """Écoute la session SQLAlchemy plutôt que chaque écran.

    Les présences se créent et se corrigent depuis une dizaine d'endroits
    (émargement, grille, kiosque, import, annulation d'une séance…) : répéter
    l'appel partout, c'est l'oublier quelque part."""
    global _POSE
    if _POSE:
        return
    _POSE = True

    @event.listens_for(SASession, "before_flush")
    def _avant(session, _contexte, _instances):
        _sans_bloquer(_relever, session)

    # Après l'écriture : la base dit alors la vérité, corrections comprises.
    # Ce qui change ici est écrit par le tour suivant du même « commit ».
    @event.listens_for(SASession, "after_flush_postexec")
    def _apres(session, _contexte):
        if session.info.get(_CLE):
            _sans_bloquer(_appliquer, session)
