"""Suppression définitive d'une fiche participant.

L'anonymisation reste la voie normale : elle efface l'identité tout en
conservant présences et compteurs, donc les bilans déjà rendus aux
financeurs restent justes. La suppression totale répond à un autre besoin —
la fiche créée par erreur. Les encaissements sont détachés et conservés pour
ne pas modifier le livre de caisse.

Ce module fait deux choses :
- ``analyser`` : ce que la fiche porte comme historique, pour l'afficher
  avant de décider et pour le consigner dans le journal ;
- ``supprimer_definitivement`` : l'effacement, dépendances comprises.

Les suppressions sont explicites plutôt que confiées aux règles ON DELETE
de la base : le comportement est ainsi identique sur PostgreSQL et SQLite,
et l'ordre reste lisible pour qui reprendra ce code.
"""
from __future__ import annotations

import os

from app.extensions import db
from app.models import (
    BenevoleHeures,
    Cotisation,
    DefiTransition,
    DossierMineur,
    Evaluation,
    HartEvaluation,
    InscriptionActivite,
    InscriptionAnnuelle,
    ObjectifSuivi,
    OrientationAccesDroit,
    Paiement,
    Participant,
    ParticipantInsertionCertification,
    ParticipantInsertionParcours,
    ParticipantInsertionPositionnement,
    ParticipantInsertionProfile,
    PasseportNote,
    PasseportPieceJointe,
    PortailAttempt,
    PresenceActivite,
    PresenceMaterielConsommation,
    ProcheMineur,
    QuestionResponse,
    QuestionnaireResponseGroup,
)

#: Ce qu'on montre avant de supprimer et ce qu'on inscrit au journal.
#: (clé, libellé lisible, modèle) — l'ordre guide l'affichage.
INVENTAIRE = [
    ("presences", "présences à des séances", PresenceActivite),
    ("inscriptions", "inscriptions à des activités", InscriptionActivite),
    ("evaluations", "évaluations de compétences", Evaluation),
    ("notes_passeport", "notes de passeport", PasseportNote),
    ("pieces_jointes", "pièces jointes de passeport", PasseportPieceJointe),
    ("suivis_objectifs", "suivis d'objectifs", ObjectifSuivi),
    ("hart", "évaluations échelle de Hart", HartEvaluation),
    ("benevolat", "heures de bénévolat", BenevoleHeures),
    ("cotisations", "adhésions / cotisations", Cotisation),
    ("questionnaires", "réponses à des questionnaires", QuestionnaireResponseGroup),
    ("orientations", "orientations accès aux droits", OrientationAccesDroit),
    ("defis", "défis transition", DefiTransition),
    ("insertion_parcours", "parcours d'insertion", ParticipantInsertionParcours),
    ("insertion_positionnements", "positionnements d'insertion", ParticipantInsertionPositionnement),
    ("insertion_certifications", "certifications d'insertion", ParticipantInsertionCertification),
    ("inscriptions_annuelles", "bulletins d'inscription annuelle", InscriptionAnnuelle),
    ("dossiers_mineur", "accords des parents", DossierMineur),
    ("proches_mineur", "personnes à prévenir", ProcheMineur),
]


def analyser(participant: Participant) -> dict:
    """Compte l'historique rattaché à la fiche.

    Renvoie ``{"total": n, "details": [(libellé, nombre), …]}`` — total à zéro
    signifiant une fiche sans aucune donnée d'activité, donc typiquement une
    erreur de saisie qu'on peut retirer sans conséquence sur les bilans.
    """
    details = []
    total = 0
    for _cle, libelle, modele in INVENTAIRE:
        nombre = (
            db.session.query(db.func.count(modele.id))
            .filter(modele.participant_id == participant.id)
            .scalar()
        ) or 0
        if nombre:
            details.append((libelle, int(nombre)))
            total += int(nombre)
    return {"total": total, "details": details}


def instantane(participant: Participant) -> dict:
    """Trace technique minimale, sans recopier l'identité supprimée."""
    return {
        "id": participant.id,
        "created_secteur": participant.created_secteur,
        "cree_le": participant.created_at.isoformat() if getattr(participant, "created_at", None) else None,
    }


def _effacer_fichier(chemin: str | None) -> None:
    from app.services.file_cleanup import schedule
    schedule(chemin)


def supprimer_definitivement(participant: Participant) -> dict:
    """Efface la fiche et son historique individuel, conserve les encaissements.

    Ne commite pas : l'appelant décide du moment, ce qui lui permet
    d'inscrire d'abord la trace au journal dans la même transaction.
    """
    pid = participant.id
    resume = analyser(participant)
    # Audit 3.3 : l'anonymisation passe d'abord. Elle efface ce que la
    # suppression ne touchait pas : nom du foyer, lignes nominatives des
    # répartitions arrêtées, ligne de membre sur le bulletin d'un proche,
    # commentaires libres des règlements, copies de signatures, journal.
    from app.services.purge_rgpd import anonymiser_participant
    anonymiser_participant(participant)
    from app.models import InscriptionAnnuelleMembre
    db.session.query(InscriptionAnnuelleMembre).filter_by(participant_id=pid).update(
        {"participant_id": None}, synchronize_session=False)
    from app.services.registre_effacements import noter
    noter("supprimes", participant)
    from app.ateliers.historical_privacy import redact_sources
    redact_sources(pid, delete_links=True)
    db.session.flush()

    # Fichiers d'abord : une fois les lignes parties, plus moyen de les retrouver.
    for piece in PasseportPieceJointe.query.filter_by(participant_id=pid).all():
        _effacer_fichier(piece.file_path)
    for presence in PresenceActivite.query.filter_by(participant_id=pid).all():
        _effacer_fichier(presence.signature_path)

    def _supprimer(modele, **filtres):
        db.session.query(modele).filter_by(**filtres).delete(synchronize_session=False)

    # Petits-enfants avant enfants, enfants avant la fiche.
    groupes = [
        g.id for g in QuestionnaireResponseGroup.query.filter_by(participant_id=pid).all()
    ]
    if groupes:
        db.session.query(QuestionResponse).filter(
            QuestionResponse.response_group_id.in_(groupes)
        ).delete(synchronize_session=False)

    # Les encaissements alimentent le livre de caisse : une suppression de
    # fiche ne peut jamais les annuler. On conserve leurs pièces comptables
    # sans lien nominatif, puis on retire seulement les obligations non payées.
    for cotisation in Cotisation.query.filter_by(participant_id=pid).all():
        if cotisation.paiements:
            cotisation.participant_id = None
            for versement in cotisation.paiements:
                versement.commentaire = None
    # Les encaissements restent au livre de caisse, sans lien nominatif ni
    # texte libre ; ceux d'un bulletin qui va disparaître perdent ce lien
    # (SQLite n'applique pas le ON DELETE SET NULL).
    from app.models import Encaissement
    ids_bulletins = [b.id for b in InscriptionAnnuelle.query.filter_by(participant_id=pid).all()]
    conditions = [Encaissement.participant_id == pid]
    if ids_bulletins:
        conditions.append(Encaissement.inscription_annuelle_id.in_(ids_bulletins))
    for encaissement in Encaissement.query.filter(db.or_(*conditions)).all():
        encaissement.participant_id = None
        if encaissement.inscription_annuelle_id in ids_bulletins:
            encaissement.inscription_annuelle_id = None
        encaissement.commentaire = None
        encaissement.numero_cheque = None
    db.session.flush()
    db.session.expire(participant, ["cotisations"])

    # Bulletins d'inscription annuelle : supprimés PAR L'ORM et non en masse,
    # pour que les créneaux de bénévolat et les ateliers souhaités partent avec
    # eux (une suppression en masse ne déclenche aucune cascade, et SQLite
    # n'applique pas celles de la base).
    for bulletin in InscriptionAnnuelle.query.filter_by(participant_id=pid).all():
        db.session.delete(bulletin)
    db.session.flush()

    _supprimer(PresenceMaterielConsommation, participant_id=pid)
    for modele in (
        PresenceActivite, InscriptionActivite, Evaluation, PasseportNote,
        PasseportPieceJointe, ObjectifSuivi, HartEvaluation, BenevoleHeures,
        Cotisation, QuestionnaireResponseGroup, OrientationAccesDroit,
        DefiTransition, ParticipantInsertionCertification,
        ParticipantInsertionPositionnement, ParticipantInsertionParcours,
        ParticipantInsertionProfile,
    ):
        _supprimer(modele, participant_id=pid)

    # Trace technique du portail : on garde la ligne, on coupe le lien.
    db.session.query(PortailAttempt).filter_by(participant_id=pid).update(
        {"participant_id": None}, synchronize_session=False
    )

    db.session.delete(participant)
    return resume
