"""Enregistrer une présence : un seul chemin pour tous les écrans du personnel.

La feuille d'émargement et l'appel de la nouvelle interface passent par ici.
Une règle oubliée d'un côté ferait diverger les accès aux fiches, le journal
ou les consommations selon l'écran utilisé.
"""
from __future__ import annotations

from app.extensions import db
from app.models import ORIGINE_PERSONNEL, ORIGINES_A_VALIDER, PresenceActivite

STATUTS = ("present", "retard", "absent_excuse")

#: « Ne touche pas au motif déjà noté », différent de « efface le motif ».
INCHANGE = object()


def enregistrer_presence(session, participant, *, presence_type="present", motif=INCHANGE, motif_autre=INCHANGE,
                         signature_path=None, materiel_ids=(), quantite=1) -> PresenceActivite:
    """Crée ou met à jour la présence, puis trace ce qui ouvre l'accès à la fiche.

    Lève l'erreur de base de données (après retour arrière) : à l'écran de dire
    à la personne que rien n'est enregistré.
    """
    from flask import current_app
    from flask_login import current_user

    from app.activite.helpers import _ensure_month_capacity
    from app.activite.services.docx_utils import generate_individuel_mensuel_docx
    from app.services.access_scope import participant_allowed
    from app.services.audit import journaliser
    from app.services.consumption import (
        default_individual_materiel_id, ensure_presence_consumption_from_session_default, replace_presence_consumptions,
    )
    from app.utils.dates import utcnow

    if presence_type not in STATUTS:
        presence_type = "present"
    # Pointer quelqu'un que le secteur ne suivait pas encore lui ouvre la
    # fiche : c'est voulu (l'animateur l'accueille), mais c'est tracé.
    hors_secteur = not participant_allowed(participant, valide=True)
    try:
        pr = PresenceActivite.query.filter_by(session_id=session.id, participant_id=participant.id).first()
        if pr is None:
            pr = PresenceActivite(session_id=session.id, participant_id=participant.id)
            db.session.add(pr)
        elif pr.origine in ORIGINES_A_VALIDER:
            # Re-pointée par le personnel : une présence de kiosque ou
            # d'origine indéterminée devient validée (et tracée).
            pr.validee_par_user_id = current_user.id
            pr.validee_le = utcnow()
            hors_secteur = True  # la validation ouvre l'accès : journalisée
        pr.origine = ORIGINE_PERSONNEL
        pr.presence_type = presence_type
        if motif is not INCHANGE:
            pr.motif = motif
        if motif_autre is not INCHANGE:
            pr.motif_autre = motif_autre
        if signature_path:
            pr.signature_path = signature_path
        db.session.flush()
        if materiel_ids:
            replace_presence_consumptions(pr, materiel_ids=materiel_ids, quantite=quantite or 1,
                                          mode_calcul="manuel_emargement")
        elif default_individual_materiel_id(session):
            ensure_presence_consumption_from_session_default(pr)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    if session.session_type == "INDIVIDUEL_MENSUEL" and session.rdv_date:
        _ensure_month_capacity(session.atelier, session)
        generate_individuel_mensuel_docx(app=current_app, atelier=session.atelier, annee=session.rdv_date.year,
                                         mois=session.rdv_date.month)
    if hors_secteur:
        journaliser("presence.hors_secteur", cible=f"session #{session.id} · participant #{participant.id}",
                    details={"secteur_seance": session.secteur, "secteur_fiche": participant.created_secteur})
    return pr


def valider_presences(session, presences) -> int:
    """Confirme les arrivées pointées au kiosque ; renvoie combien l'ont été."""
    from flask_login import current_user

    from app.services.audit import journaliser
    from app.utils.dates import utcnow

    validees = []
    for pr in presences:
        if pr.origine in ORIGINES_A_VALIDER:
            validees.append((pr.participant_id, pr.origine))
            pr.origine = ORIGINE_PERSONNEL
            pr.validee_par_user_id = current_user.id
            pr.validee_le = utcnow()
    db.session.commit()
    for participant_id, origine in validees:
        # Valider ouvre la modification de la fiche au secteur : tracé.
        journaliser("presence.valider", cible=f"session #{session.id} · participant #{participant_id}",
                    details={"origine": origine})
    return len(validees)


def retirer_presence(presence) -> None:
    from app.services.audit import journaliser

    cible = f"session #{presence.session_id} · participant #{presence.participant_id}"
    db.session.delete(presence)
    db.session.commit()
    journaliser("presence.delete", cible=cible)


def presence_simple(presence) -> bool:
    """Rien à perdre en la retirant : ni signature, ni motif, ni matériel saisi à la main.

    Même garde-fou que la saisie en grille : ce qui a été signé ou précisé ne
    disparaît jamais d'un simple appui.
    """
    from app.models import PresenceMaterielConsommation

    return (presence.presence_type == "present" and presence.origine == ORIGINE_PERSONNEL
            and not presence.signature_path and not presence.motif and not presence.motif_autre
            and not PresenceMaterielConsommation.query.filter(
                PresenceMaterielConsommation.presence_id == presence.id,
                PresenceMaterielConsommation.mode_calcul != "auto_session_default").first())


def creer_fiche(session, saisie):
    """Crée la fiche d'une personne venue sans être connue du centre."""
    from datetime import datetime

    from app.models import Participant
    from app.services.genre import normaliser as normaliser_genre
    from app.services.quartiers import normalize_quartier_for_ville
    from app.services.villes import normaliser as normaliser_ville

    def texte(champ):
        return (saisie.get(champ) or "").strip() or None

    try:
        naissance = datetime.strptime(saisie.get("date_naissance") or "", "%Y-%m-%d").date()
    except ValueError:
        naissance = None
    ville = normaliser_ville(saisie.get("ville"))
    fiche = Participant(
        nom=texte("nom"), prenom=texte("prenom"), ville=ville, adresse=texte("adresse"), email=texte("email"),
        telephone=texte("telephone"), genre=normaliser_genre(saisie.get("genre")), date_naissance=naissance,
        quartier_id=normalize_quartier_for_ville(ville, saisie.get("quartier_id") or None),
        type_public=(texte("type_public") or "H").upper(), created_secteur=session.secteur,
    )
    db.session.add(fiche)
    db.session.commit()
    return fiche
