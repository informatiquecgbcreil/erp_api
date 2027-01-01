"""Purge RGPD : anonymisation automatique des participants inactifs.

Principe de limitation de conservation (RGPD art. 5) : les données
identifiantes d'une personne sans aucune activité depuis
``PURGE_INACTIFS_ANNEES`` ans (3 par défaut) sont anonymisées.
Les statistiques historiques restent exploitables (la fiche devient
« ANONYME P<id> », les présences et données chiffrées sont conservées).

La « dernière activité » est la date la plus récente parmi : la fiche
elle-même (création/modification), les présences aux activités (et la
date des sessions), les orientations, les questionnaires, les notes et
pièces du passeport pédagogique, les évaluations.

La purge se déclenche automatiquement une fois par jour (voir
app/__init__.py) et peut être lancée manuellement depuis la page
Contrôle -> Purge RGPD. Chaque anonymisation est journalisée.
"""
import os
from datetime import date, datetime, timedelta

from flask import current_app
from sqlalchemy import func

from app.extensions import db
from app.models import (
    AtelierActivite,
    BenevoleHeures,
    Cotisation,
    DefiTransition,
    Encaissement,
    HartEvaluation,
    InscriptionActivite,
    ObjectifSuivi,
    ParticipantInsertionCertification,
    ParticipantInsertionPositionnement,
    PortailAttempt,
    InscriptionAnnuelle,
    InscriptionAnnuelleMembre,
    Evaluation,
    OrientationAccesDroit,
    Paiement,
    Participant,
    ParticipantInsertionParcours,
    PasseportNote,
    PasseportPieceJointe,
    PresenceActivite,
    QuestionnaireResponseGroup,
    SessionActivite,
    TachePlanifiee,
)
from app.utils.dates import utcnow

NOM_ANONYME = "ANONYME"
NOM_TACHE = "purge_rgpd"


def _reglages_instance():
    """Ligne des paramètres d'instance, ou None.

    Défensif : au premier démarrage (table pas encore migrée), la requête
    peut échouer — on retombe alors sur les variables d'environnement.
    """
    try:
        from app.models import InstanceSettings
        return InstanceSettings.query.first()
    except Exception:
        db.session.rollback()
        return None


def annees_inactivite() -> int:
    """Délai d'inactivité (années) avant anonymisation automatique.

    Réglable depuis la page Contrôle → Purge RGPD (prioritaire) ;
    sinon variable d'environnement PURGE_INACTIFS_ANNEES (3 par défaut).
    """
    reglages = _reglages_instance()
    valeur = getattr(reglages, "purge_rgpd_annees", None)
    if valeur:
        return max(1, min(int(valeur), 10))
    return int(os.environ.get("PURGE_INACTIFS_ANNEES", "3"))


def purge_auto_active() -> bool:
    """La purge quotidienne automatique est-elle allumée ?

    Réglage de la page Contrôle → Purge RGPD (prioritaire), sinon variable
    d'environnement PURGE_INACTIFS_AUTO. DÉSACTIVÉE par défaut : une
    anonymisation est irréversible, elle ne doit jamais démarrer seule sur
    une installation neuve ou juste reprise. La direction l'allume, en
    connaissance de cause, après avoir relu la liste des fiches en attente.
    """
    reglages = _reglages_instance()
    valeur = getattr(reglages, "purge_rgpd_auto", None)
    if valeur is not None:
        return bool(valeur)
    return os.environ.get("PURGE_INACTIFS_AUTO", "0").strip() in {"1", "true", "True", "yes"}


def _vers_datetime(valeur) -> datetime | None:
    if isinstance(valeur, datetime):
        return valeur
    if isinstance(valeur, date):
        return datetime(valeur.year, valeur.month, valeur.day)
    return None


def _max_par_participant(colonne_pid, colonne_date, jointure=None, base=None) -> dict[int, datetime]:
    q = db.session.query(colonne_pid, func.max(colonne_date))
    if base is not None:
        q = q.select_from(base)
    if jointure is not None:
        q = q.join(*jointure)
    resultat = {}
    for pid, valeur in q.group_by(colonne_pid).all():
        dt = _vers_datetime(valeur)
        if pid and dt:
            resultat[int(pid)] = dt
    return resultat


def derniere_activite_par_participant() -> dict[int, datetime]:
    eff_session = db.func.coalesce(SessionActivite.rdv_date, SessionActivite.date_session)
    sources = [
        _max_par_participant(PresenceActivite.participant_id, PresenceActivite.created_at),
        _max_par_participant(
            PresenceActivite.participant_id,
            eff_session,
            jointure=(SessionActivite, PresenceActivite.session_id == SessionActivite.id),
        ),
        _max_par_participant(OrientationAccesDroit.participant_id, OrientationAccesDroit.updated_at),
        _max_par_participant(OrientationAccesDroit.participant_id, OrientationAccesDroit.date_orientation),
        _max_par_participant(QuestionnaireResponseGroup.participant_id, QuestionnaireResponseGroup.created_at),
        _max_par_participant(PasseportNote.participant_id, PasseportNote.created_at),
        _max_par_participant(PasseportPieceJointe.participant_id, PasseportPieceJointe.created_at),
        _max_par_participant(Evaluation.participant_id, Evaluation.date_evaluation),
        # Un adhérent, un bénévole ou une personne en parcours reste « actif »
        # même sans présence en atelier : sans ça, la purge anonymiserait des
        # contacts encore en lien avec la structure.
        _max_par_participant(BenevoleHeures.participant_id, BenevoleHeures.date_action),
        _max_par_participant(Cotisation.participant_id, Cotisation.updated_at),
        _max_par_participant(Cotisation.participant_id, Cotisation.date_reference),
        # Règlements d'une cotisation individuelle : Paiement -> Cotisation -> participant.
        _max_par_participant(
            Cotisation.participant_id,
            Paiement.date_paiement,
            jointure=(Cotisation, Paiement.cotisation_id == Cotisation.id),
            base=Paiement,
        ),
        # Adhésion familiale : la cotisation est portée par le foyer, elle vaut
        # activité pour tous ses membres.
        _max_par_participant(
            Participant.id,
            Cotisation.updated_at,
            jointure=(Cotisation, Cotisation.foyer_id == Participant.foyer_id),
        ),
        _max_par_participant(ParticipantInsertionParcours.participant_id, ParticipantInsertionParcours.updated_at),
        # Une inscription annuelle vaut activité : quelqu'un qui vient de
        # s'inscrire à la rentrée n'a encore aucune présence, la purge ne doit
        # surtout pas l'anonymiser avant sa première venue.
        _max_par_participant(InscriptionAnnuelle.participant_id, InscriptionAnnuelle.updated_at),
        _max_par_participant(InscriptionAnnuelle.participant_id, InscriptionAnnuelle.date_inscription),
        # Audit 3.4 : autres traces d'une personne encore en lien avec la
        # structure. Une inscription à une séance à venir, une évaluation, un
        # passage au portail, une place sur le bulletin d'un proche ou un
        # règlement la gardent « active ».
        _max_par_participant(InscriptionActivite.participant_id, InscriptionActivite.updated_at),
        _max_par_participant(
            InscriptionActivite.participant_id,
            eff_session,
            jointure=(SessionActivite, InscriptionActivite.session_id == SessionActivite.id),
        ),
        _max_par_participant(PortailAttempt.participant_id, PortailAttempt.created_at),
        _max_par_participant(HartEvaluation.participant_id, HartEvaluation.date_evaluation),
        _max_par_participant(ObjectifSuivi.participant_id, ObjectifSuivi.date_saisie),
        _max_par_participant(DefiTransition.participant_id, DefiTransition.updated_at),
        _max_par_participant(DefiTransition.participant_id, DefiTransition.date_realisation),
        _max_par_participant(ParticipantInsertionPositionnement.participant_id,
                             ParticipantInsertionPositionnement.updated_at),
        _max_par_participant(ParticipantInsertionPositionnement.participant_id,
                             ParticipantInsertionPositionnement.date_positionnement),
        _max_par_participant(ParticipantInsertionCertification.participant_id,
                             ParticipantInsertionCertification.updated_at),
        _max_par_participant(ParticipantInsertionCertification.participant_id,
                             ParticipantInsertionCertification.date_obtention),
        _max_par_participant(
            InscriptionAnnuelleMembre.participant_id,
            InscriptionAnnuelle.updated_at,
            jointure=(InscriptionAnnuelle, InscriptionAnnuelleMembre.inscription_id == InscriptionAnnuelle.id),
            base=InscriptionAnnuelleMembre,
        ),
        _max_par_participant(
            InscriptionAnnuelleMembre.participant_id,
            InscriptionAnnuelle.date_inscription,
            jointure=(InscriptionAnnuelle, InscriptionAnnuelleMembre.inscription_id == InscriptionAnnuelle.id),
            base=InscriptionAnnuelleMembre,
        ),
        _max_par_participant(Encaissement.participant_id, Encaissement.date_encaissement),
    ]
    fusion: dict[int, datetime] = {}
    for source in sources:
        for pid, dt in source.items():
            if pid not in fusion or dt > fusion[pid]:
                fusion[pid] = dt
    return fusion


def engages_en_cours() -> set[int]:
    """Personnes attendues : inscrites (ou en liste d'attente) à un atelier en
    cours ou à une séance à venir. Jamais anonymisées, quelle que soit la
    date de leurs autres traces (audit 3.4)."""
    aujourd_hui = date.today()
    eff_session = db.func.coalesce(SessionActivite.rdv_date, SessionActivite.date_session)
    q = (db.session.query(InscriptionActivite.participant_id)
         .join(AtelierActivite, AtelierActivite.id == InscriptionActivite.atelier_id)
         .outerjoin(SessionActivite, SessionActivite.id == InscriptionActivite.session_id)
         .filter(InscriptionActivite.statut.in_(("inscrit", "attente")),
                 AtelierActivite.is_deleted.is_(False),
                 db.or_(InscriptionActivite.session_id.is_(None), eff_session >= aujourd_hui)))
    return {int(pid) for (pid,) in q.distinct().all() if pid}


def participants_inactifs(annees: int | None = None) -> list[dict]:
    """Participants dont TOUTE activité date de plus de `annees` ans.

    Retourne [{"participant": Participant, "derniere_activite": datetime}],
    du plus ancien au plus récent. Les fiches déjà anonymisées et les
    personnes engagées (``engages_en_cours``) sont ignorées.
    """
    annees = annees_inactivite() if annees is None else annees
    seuil = utcnow() - timedelta(days=annees * 365)
    activites = derniere_activite_par_participant()
    engages = engages_en_cours()

    en_attente = []
    for p in Participant.query.filter(Participant.nom != NOM_ANONYME).all():
        if p.id in engages:
            continue
        candidates = [
            _vers_datetime(p.updated_at),
            _vers_datetime(p.created_at),
            activites.get(p.id),
        ]
        derniere = max((c for c in candidates if c is not None), default=None)
        if derniere is not None and derniere < seuil:
            en_attente.append({"participant": p, "derniere_activite": derniere})

    en_attente.sort(key=lambda item: item["derniere_activite"])
    return en_attente


def anonymiser_participant(p: Participant, actor_id: int | None = None) -> None:
    """Efface les données identifiantes en conservant l'exploitabilité statistique."""
    from app.ateliers.historical_privacy import redact_sources
    from app import models as m
    from app.services.file_cleanup import schedule

    redact_sources(p.id)

    p.nom = NOM_ANONYME
    p.prenom = f"P{p.id}"
    p.adresse = None
    p.ville = None
    p.email = None
    p.telephone = None
    p.annee_naissance = p.annee_naissance or (p.date_naissance.year if p.date_naissance else None)
    p.date_naissance = None
    p.portail_code = None
    from app.services.code_pseudonyme import effacer_code
    effacer_code(p.id)
    for field in ("latitude", "longitude", "geocode_precision", "geocode_score", "geocoded_at", "geocode_query"):
        setattr(p, field, None)
    if p.foyer_id:
        foyer = db.session.get(m.Foyer, p.foyer_id)
        if foyer and not m.Participant.query.filter(m.Participant.foyer_id == p.foyer_id, m.Participant.id != p.id).first():
            foyer.nom = f"Foyer anonymisé #{foyer.id}"
        p.foyer_id = None
    p.pays_origine = None
    p.titre_sejour_type = None
    p.diplome_obtenu = None
    p.cir_obtenu = None
    p.date_entree_dispositif = None
    p.date_sortie_dispositif = None
    p.droit_image_statut = "non_renseigne"
    p.droit_image_date = None
    p.droit_image_recueilli_par = None
    # Qui prévenir, l'accord des parents, leur signature, la consigne de santé.
    from app.services.mineurs import oublier
    oublier(p.id)

    # Les bulletins d'inscription annuelle recopient l'identité et les
    # coordonnées : les laisser intacts reviendrait à ne rien anonymiser du
    # tout. Ce qui décrit la DEMANDE (ateliers souhaités, mission de
    # bénévolat, créneaux) reste : ces données ne désignent personne et
    # servent aux bilans de campagne.
    bulletins = InscriptionAnnuelle.query.filter_by(participant_id=p.id).all()
    for bulletin in bulletins:
        bulletin.nom = NOM_ANONYME
        bulletin.prenom = f"P{p.id}"
        bulletin.adresse = None
        bulletin.code_postal = None
        bulletin.ville = None
        bulletin.email = None
        bulletin.telephone = None
        bulletin.date_naissance = None
        bulletin.commentaire = None
        bulletin.reglement_commentaire = None
        bulletin.ateliers_libre = None
        bulletin.benevolat_mission = None
        bulletin.foyer_id = None

    # Les membres du foyer déclarés sur un bulletin portent eux aussi une
    # identité. Deux cas, et deux seulement :
    # - le membre a SA fiche : on anonymise sa ligne quand c'est SA fiche
    #   qu'on anonymise (il est une personne à part entière, pas une annexe
    #   de son parent) ;
    # - le membre n'a aucune fiche : il n'est connu que par ce bulletin, sa
    #   ligne part donc avec l'anonymisation de l'inscrit·e principal·e.
    lignes_membres = list(InscriptionAnnuelleMembre.query.filter_by(participant_id=p.id).all())
    for bulletin in bulletins:
        lignes_membres += [m for m in bulletin.membres if m.participant_id is None]
    for membre in lignes_membres:
        membre.nom = NOM_ANONYME
        membre.prenom = f"P{membre.participant_id or membre.id}"
        membre.date_naissance = None
        membre.lien_filiation = None

    # Conservation des compteurs et montants ; retrait des textes libres et
    # des identifiants qui permettraient de retrouver la personne.
    fields = {
        m.ParticipantInsertionProfile: ("pays_origine", "cir_obtenu"),
        m.ParticipantInsertionParcours: ("titre_sejour_type_id", "date_debut_titre_sejour", "date_expiration_titre_sejour"),
        m.ParticipantInsertionPositionnement: ("commentaire",),
        m.ParticipantInsertionCertification: ("commentaire",),
        m.HartEvaluation: ("temoignage", "remarque_pro"),
        m.BenevoleHeures: ("mission", "commentaire"),
        m.Evaluation: ("commentaire",), m.ObjectifSuivi: ("commentaire",),
        m.InscriptionActivite: ("commentaire",),
        m.PresenceActivite: ("motif_autre", "signature_token"),
        m.OrientationAccesDroit: ("note", "demandeur_libre", "ville", "quartier_id"),
        m.PortailAttempt: ("external_id",), m.DefiTransition: ("commentaire",),
    }
    for model, names in fields.items():
        for row in model.query.filter_by(participant_id=p.id).all():
            for name in names:
                setattr(row, name, None)
            if isinstance(row, m.OrientationAccesDroit):
                row.demande = "Donnée effacée"
            elif isinstance(row, m.DefiTransition):
                row.titre = "Défi anonymisé"
    # Montants, modes et dates restent (pièces de caisse) ; le texte libre,
    # qui porte souvent un nom (« chèque DUPONT »), part.
    ids_bulletins = [b.id for b in bulletins]
    conditions = [m.Encaissement.participant_id == p.id]
    if ids_bulletins:
        conditions.append(m.Encaissement.inscription_annuelle_id.in_(ids_bulletins))
    for row in m.Encaissement.query.filter(db.or_(*conditions)).all():
        row.commentaire = None
        row.numero_cheque = None  # il désigne un compte bancaire
    for row in (m.Paiement.query.join(m.Cotisation, m.Cotisation.id == m.Paiement.cotisation_id)
                .filter(m.Cotisation.participant_id == p.id).all()):
        row.commentaire = None
    for row in m.RepartitionArreteeLigne.query.filter_by(participant_id=p.id).all():
        row.participant_nom = f"ANONYME P{p.id}"
    for row in m.PasseportNote.query.filter_by(participant_id=p.id).all():
        row.contenu = "Donnée effacée"
    for row in m.PasseportPieceJointe.query.filter_by(participant_id=p.id).all():
        schedule(row.file_path)
        db.session.delete(row)
    for row in m.PresenceActivite.query.filter_by(participant_id=p.id).all():
        schedule(row.signature_path)
        row.signature_path = None
    for group in m.QuestionnaireResponseGroup.query.filter_by(participant_id=p.id).all():
        for response in m.QuestionResponse.query.filter_by(response_group_id=group.id).all():
            # Les réponses numériques restent exploitables pour les bilans.
            response.value_text = None
            response.value_json = None
    # Séances individuelles (rendez-vous) où la personne était seule : le
    # bilan qualitatif parle d'elle (mineur RGPD de l'audit). Les séances
    # collectives gardent leur bilan, qui décrit le groupe.
    seances_ids = [pr.session_id for pr in m.PresenceActivite.query.filter_by(participant_id=p.id).all()]
    if seances_ids:
        seules = (db.session.query(m.PresenceActivite.session_id)
                  .filter(m.PresenceActivite.session_id.in_(seances_ids))
                  .group_by(m.PresenceActivite.session_id)
                  .having(func.count(m.PresenceActivite.id) == 1))
        for seance in m.SessionActivite.query.filter(
                m.SessionActivite.id.in_(seules), m.SessionActivite.session_type != "COLLECTIF").all():
            seance.bilan_qualitatif = None
            seance.commentaire_pedagogique = None
            seance.intention_seance_detail = None
    effacer_copies_de_fichiers(p.id)
    from app.services.audit import effacer_identite
    effacer_identite(p.id)
    from app.services.registre_effacements import noter
    noter("anonymises", p)


def effacer_copies_de_fichiers(participant_id: int) -> int:
    """Copies figées des signatures (archives de feuilles d'émargement) et
    bilans pédagogiques nominatifs conservés par les anciennes versions
    (audit 3.1). La feuille archivée elle-même reste : c'est la pièce
    justificative de la séance."""
    from pathlib import Path
    from app.services.file_cleanup import schedule
    instance = Path(current_app.instance_path)
    fichiers = (list(instance.glob(f"archives_emargements/**/signatures/sig_*_p{participant_id}__*"))
                + list(instance.glob(f"archives_pedagogie/bilan_{participant_id}_*")))
    for fichier in fichiers:
        schedule(str(fichier))
    return len(fichiers)


def derniere_purge() -> datetime | None:
    tache = TachePlanifiee.query.filter_by(nom=NOM_TACHE).first()
    return tache.derniere_execution if tache else None


def _marquer_purge_executee() -> None:
    tache = TachePlanifiee.query.filter_by(nom=NOM_TACHE).first()
    if tache is None:
        tache = TachePlanifiee(nom=NOM_TACHE)
        db.session.add(tache)
    tache.derniere_execution = utcnow()
    db.session.commit()


#: Audit 3.5 : jamais tout d'un coup. Plafond par passage (le reste attend le
#: passage suivant) et validation par lots, chaque fiche dans son propre point
#: de sauvegarde : une fiche en erreur est journalisée et sautée, elle ne
#: bloque plus toute la purge chaque jour.
LIMITE_PAR_PASSAGE = 300
TAILLE_LOT = 50


def purger_par_lots(annees: int | None = None, declenchement: str = "automatique",
                    limite: int = LIMITE_PAR_PASSAGE, lot: int = TAILLE_LOT) -> dict:
    """Anonymise au plus ``limite`` fiches inactives. Rapport :
    {"anonymises": n, "echecs": [ids], "restants": n}."""
    from app.services.audit import enregistrer
    en_attente = participants_inactifs(annees)
    a_traiter, anonymises, echecs = en_attente[:limite], 0, []
    for rang, item in enumerate(a_traiter, start=1):
        p = item["participant"]
        try:
            with db.session.begin_nested():
                anonymiser_participant(p)
                enregistrer("participant.anonymize", cible=f"participant #{p.id}", participant_id=p.id,
                            details={"declenchement": declenchement,
                                     "derniere_activite": item["derniere_activite"].date().isoformat()})
            anonymises += 1
            current_app.logger.warning(
                "Purge RGPD: participant #%s anonymisé (dernière activité: %s, déclenchement: %s)",
                p.id, item["derniere_activite"].date(), declenchement)
        except Exception:  # noqa: BLE001 — une fiche ne bloque pas les autres
            current_app.logger.exception("Purge RGPD : participant #%s ignoré", p.id)
            echecs.append(p.id)
        if rang % lot == 0:
            db.session.commit()
    db.session.commit()
    _marquer_purge_executee()
    rapport = {"anonymises": anonymises, "echecs": echecs,
               "restants": max(0, len(en_attente) - len(a_traiter))}
    if anonymises or echecs:
        current_app.logger.warning("Purge RGPD (%s) : %s anonymisée(s), %s en échec, %s restante(s).",
                                   declenchement, anonymises, len(echecs), rapport["restants"])
    return rapport


def purger_participants_inactifs(annees: int | None = None, declenchement: str = "automatique") -> int:
    """Compatibilité : nombre de fiches anonymisées lors de ce passage."""
    return purger_par_lots(annees, declenchement)["anonymises"]


def purge_quotidienne_si_necessaire() -> None:
    """Lance la purge au plus une fois par jour. Ne doit jamais casser une requête."""
    try:
        from app.services.file_cleanup import drain
        drain()
        derniere = derniere_purge()
        if derniere is None:
            # Première activation: on s'arme sans rien effacer, pour laisser
            # une journée à l'équipe pour consulter la liste des fiches en
            # attente (Contrôle -> Purge RGPD) avant la première exécution.
            _marquer_purge_executee()
            current_app.logger.warning(
                "Purge RGPD activée. Première exécution automatique demain ; "
                "%s fiche(s) en attente. Vérifiez la liste dans Contrôle -> Purge RGPD.",
                len(participants_inactifs()),
            )
            return
        if derniere.date() >= utcnow().date():
            return
        nombre = purger_participants_inactifs(declenchement="automatique (quotidien)")
        if nombre:
            current_app.logger.warning("Purge RGPD quotidienne: %s participant(s) anonymisé(s).", nombre)
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Échec de la purge RGPD quotidienne")
