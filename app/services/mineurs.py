"""Le dossier des moins de 18 ans : les règles, et elles seules.

Cinq règles, décidées avec le centre :

1. santé : la consigne (« pas d'arachide »), jamais la maladie, et seulement
   avec l'accord exprès des parents. L'ordonnance reste sur papier ;
2. cette consigne n'est lue que par l'accueil, la direction et les personnes
   qui animent les ateliers de l'enfant ;
3. un dossier incomplet prévient, il n'empêche jamais un enfant de venir ;
4. départ non précisé : on vient chercher l'enfant ;
5. tout sauf les numéros vaut jusqu'au 31 août, et la santé est alors effacée.
"""
from __future__ import annotations

import re
from datetime import date

from flask import current_app

from app.extensions import db
from app.models import (AtelierActivite, DossierMineur, InscriptionActivite, Participant, PresenceActivite, ProcheMineur,
                        SessionActivite)
from app.rbac import can
from app.services.cotisations import annee_scolaire_courante, annee_scolaire_de
from app.services.genre import FEMININ, MAJORITE, est_mineur, normaliser

LIRE_CONSIGNE = "mineurs:consigne"
CHERCHE, SEUL = "cherche", "seul"
RIEN, CONSIGNE, SANS_REPONSE = "rien", "consigne", "sans_reponse"
#: Ce qui fait un dossier complet. La santé n'y est pas : la réponse est facultative.
MANQUES = {"prevenir": "qui prévenir", "depart": "comment {il} repart", "accord": "l'accord des parents"}


def mineur(p, jour: date | None = None) -> bool:
    """Une année de naissance seule suffit quand elle ne laisse aucun doute.
    Âge inconnu : on ne réclame pas l'accord des parents d'un adulte."""
    jour = jour or date.today()
    if p.date_naissance:
        return est_mineur(p.age_au(jour))
    return bool(p.annee_naissance) and jour.year - p.annee_naissance < MAJORITE


def filtre_mineurs(jour: date | None = None):
    """La même question que ``mineur``, posée à la base."""
    jour = jour or date.today()
    an = jour.year - MAJORITE
    # Un 29 février, dix-huit ans plus tôt il n'y en avait pas : même réponse que ``age_au``.
    limite = date(an, 2, 28) if (jour.month, jour.day) == (2, 29) else jour.replace(year=an)
    return db.or_(Participant.date_naissance > limite,
                  db.and_(Participant.date_naissance.is_(None), Participant.annee_naissance > an))


def mots(p) -> dict:
    """« il » ou « elle ». Genre inconnu : « l'enfant », donc « il »."""
    fille = normaliser(p.genre) == FEMININ
    return {"il": "elle", "le": "la", "seul": "seule", "ne": "née", "inscrit": "inscrite"} if fille else \
        {"il": "il", "le": "le", "seul": "seul", "ne": "né", "inscrit": "inscrit"}


# --------------------------------------------------------------- lire

def dossiers(ids, annee: int | None = None) -> dict[int, DossierMineur]:
    annee, ids = annee if annee is not None else annee_scolaire_courante(), set(ids)
    if not ids:
        return {}
    return {d.participant_id: d for d in DossierMineur.query.filter(
        DossierMineur.participant_id.in_(ids), DossierMineur.annee_scolaire == annee)}


def dossier(p, annee: int | None = None) -> DossierMineur | None:
    return dossiers([p.id], annee).get(p.id)


def proches(ids) -> dict[int, list[ProcheMineur]]:
    suite: dict[int, list[ProcheMineur]] = {}
    ids = set(ids)
    if ids:
        for c in ProcheMineur.query.filter(ProcheMineur.participant_id.in_(ids)).order_by(
                ProcheMineur.participant_id, ProcheMineur.rang, ProcheMineur.id):
            suite.setdefault(c.participant_id, []).append(c)
    return suite


def manques(d: DossierMineur | None, contacts) -> list[str]:
    absents = {"prevenir": not contacts, "depart": d is None or not d.depart, "accord": d is None or not d.accord_le}
    return [cle for cle in MANQUES if absents[cle]]


def rentre_seul(d: DossierMineur | None) -> bool:
    return d is not None and d.depart == SEUL


def phrase_depart(p, d: DossierMineur | None) -> str:
    m = mots(p)
    return f"Rentre {m['seul']}" if rentre_seul(d) else f"On vient {m['le']} chercher"


def peut_lire_consigne(p) -> bool:
    """La compta n'a pas ce droit. Qui l'a sans voir tout le centre : seulement pour
    les enfants de ses ateliers ; ou ceux de son secteur, tant qu'ils n'en ont aucun
    (c'est ce jour-là que le parent est là pour le dire)."""
    from app.services.access_scope import own_sector

    if not can(LIRE_CONSIGNE):
        return False
    if can("scope:all_secteurs"):
        return True
    mien, secteurs = own_sector(), _secteurs_des_ateliers(p.id)
    return bool(mien) and (mien in secteurs or "*" in secteurs if secteurs else p.created_secteur == mien)


def _secteurs_des_ateliers(participant_id: int) -> set[str]:
    """Les secteurs des ateliers de l'enfant cette année ; « * » pour un atelier de tous les secteurs."""
    rentree = date(annee_scolaire_courante(), 9, 1)
    inscrit = db.session.query(AtelierActivite.secteur, AtelierActivite.est_intersecteur).join(
        InscriptionActivite, InscriptionActivite.atelier_id == AtelierActivite.id).filter(
        InscriptionActivite.participant_id == participant_id, InscriptionActivite.statut.in_(("inscrit", "attente")),
        AtelierActivite.is_deleted.is_(False))
    venu = db.session.query(SessionActivite.secteur, AtelierActivite.est_intersecteur).join(
        AtelierActivite, AtelierActivite.id == SessionActivite.atelier_id).join(
        PresenceActivite, PresenceActivite.session_id == SessionActivite.id).filter(
        PresenceActivite.participant_id == participant_id, SessionActivite.is_deleted.is_(False),
        db.func.coalesce(SessionActivite.rdv_date, SessionActivite.date_session) >= rentree)
    return {"*" if partout else secteur for secteur, partout in {*inscrit.distinct(), *venu.distinct()}}


def consigne(d: DossierMineur | None) -> str:
    """Ce qu'il faut savoir, en quelques mots. Une consigne d'une autre année n'existe plus."""
    if d is None or d.sante != CONSIGNE or not d.consigne_accord_le or d.annee_scolaire < annee_scolaire_courante():
        return ""
    return d.consigne or ("Protocole de soins (PAI)" if d.pai else "")


# -------------------------------------------------------------- écrire

def ouvrir(p, annee: int) -> DossierMineur:
    d = dossier(p, annee)
    if d is None:
        d = DossierMineur(participant_id=p.id, annee_scolaire=annee)
        db.session.add(d)
    return d


def changer_signature(d: DossierMineur, chemin: str | None) -> None:
    from app.services.file_cleanup import schedule

    if d.signature_path and d.signature_path != chemin:
        schedule(d.signature_path)
    d.signature_path = chemin


def retirer_accord(d: DossierMineur) -> None:
    d.accord_le = d.accord_par = d.accord_sur = d.papier_revenu_le = None
    d.accord_activites = d.accord_sortie = d.accord_photos = False
    changer_signature(d, None)


def effacer_sante(d: DossierMineur) -> None:
    d.sante = d.consigne = d.consigne_accord_le = d.pai_lieu = None
    d.pai = False


# ------------------------------------------------------------- effacer

def oublier(participant_id: int) -> None:
    """Anonymisation ou suppression : il ne reste rien, signature comprise."""
    from app.services.file_cleanup import schedule

    ProcheMineur.query.filter_by(participant_id=participant_id).delete(synchronize_session=False)
    for d in DossierMineur.query.filter_by(participant_id=participant_id).all():
        schedule(d.signature_path)
        db.session.delete(d)
    db.session.flush()


def nettoyer(jour: date | None = None) -> int:
    """Chaque jour, et sans attendre la purge RGPD (qui peut être éteinte) :

    - les consignes de santé des années finies sont effacées ;
    - un accord pour les photos d'une année finie ne vaut plus : la fiche
      repasse à « pas encore demandé », sauf si quelqu'un l'a renoté depuis.
    """
    courante = annee_scolaire_de(jour or date.today())
    finis = DossierMineur.query.filter(DossierMineur.annee_scolaire < courante)
    effaces = 0
    for d in finis.filter(db.or_(DossierMineur.sante.isnot(None), DossierMineur.consigne.isnot(None),
                                 DossierMineur.pai.is_(True), DossierMineur.pai_lieu.isnot(None),
                                 DossierMineur.consigne_accord_le.isnot(None))).all():
        effacer_sante(d)
        effaces += 1
    suivants = db.session.query(DossierMineur.participant_id).filter(
        DossierMineur.annee_scolaire >= courante, DossierMineur.accord_le.isnot(None))
    for p in (Participant.query.join(DossierMineur, DossierMineur.participant_id == Participant.id)
              .filter(DossierMineur.annee_scolaire < courante, DossierMineur.accord_photos.is_(True),
                      Participant.droit_image_statut == "accepte", Participant.droit_image_date == DossierMineur.accord_le,
                      Participant.id.notin_(suivants)).all()):
        p.droit_image_statut, p.droit_image_date, p.droit_image_recueilli_par = "non_renseigne", None, None
    db.session.commit()
    if effaces:
        current_app.logger.info("Dossiers des mineurs : %s consigne(s) de l'année passée effacée(s).", effaces)
    return effaces


def reunir(garde_id: int, absorbes: list[int]) -> None:
    """Avant une fusion de fiches. Deux dossiers de la même année n'en font plus qu'un,
    et rien de ce que les parents ont dit ne se perd : chaque partie vide de la fiche
    gardée est prise sur l'autre. Un proche déjà noté (même numéro) ne l'est pas deux fois."""
    tous = DossierMineur.query.filter(DossierMineur.participant_id.in_([garde_id, *absorbes])).all()
    gardes = {d.annee_scolaire: d for d in tous if d.participant_id == garde_id}
    for d in tous:
        if d.participant_id == garde_id:
            continue
        mien = gardes.get(d.annee_scolaire)
        if mien is None:
            d.participant_id, gardes[d.annee_scolaire] = garde_id, d
            continue
        # Deux réponses contraires : on ne laisse pas partir seul un enfant sur un doute.
        mien.depart = CHERCHE if CHERCHE in (mien.depart, d.depart) else mien.depart or d.depart
        mien.papier_revenu_le = mien.papier_revenu_le or d.papier_revenu_le
        if not mien.accord_le and d.accord_le:
            for champ in ("accord_le", "accord_par", "accord_sur", "accord_activites", "accord_sortie", "accord_photos",
                          "signature_path"):
                setattr(mien, champ, getattr(d, champ))
            d.signature_path = None
        # Une consigne l'emporte sur « rien à signaler » : on ne perd pas une allergie.
        if d.sante and (not mien.sante or (d.sante == CONSIGNE and mien.sante != CONSIGNE)):
            for champ in ("sante", "consigne", "consigne_accord_le", "pai", "pai_lieu"):
                setattr(mien, champ, getattr(d, champ))
        changer_signature(d, None)
        db.session.delete(d)
    connus, rang = set(), 0
    for c in sorted(ProcheMineur.query.filter(ProcheMineur.participant_id.in_([garde_id, *absorbes])).all(),
                    key=lambda c: (c.participant_id != garde_id, c.participant_id, c.rang, c.id)):
        numero = chiffres(c.telephone)[-9:]
        if numero in connus:
            db.session.delete(c)
            continue
        connus.add(numero)
        c.participant_id, c.rang, rang = garde_id, rang, rang + 1
    db.session.flush()


def chiffres(telephone: str | None) -> str:
    return re.sub(r"[^\d+]", "", telephone or "")
