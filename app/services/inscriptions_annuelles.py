"""Inscriptions annuelles (campagne de rentrée) — logique métier.

Le module suit une personne depuis le bulletin papier rempli à l'accueil
jusqu'à sa première participation :

1. **Saisie** du bulletin : coordonnées, secteur qui fait venir, ateliers
   souhaités (cases + champ libre), envie de bénévolat (mission libre,
   créneaux jour × demi-journée, ou « je ne sais pas »).
2. **Transformation en fiche participant** : la fiche est créée — ou
   rattachée à une fiche existante quand c'est un ancien inscrit — avec le
   statut spécial ``attente_premiere_participation``. Les ateliers cochés
   deviennent des inscriptions dans le module Activité (avec sa jauge et sa
   liste d'attente).
3. **Règlement** : confirmé ou non à l'accueil au moment du paiement, avec
   création facultative de l'adhésion dans le module Adhésions.
4. **Première participation** : dès qu'une venue est pointée (émargement,
   kiosque, import, saisie en grille — peu importe la porte), le statut
   d'attente tombe automatiquement ; il revient si le pointage est corrigé et
   que la personne n'est finalement jamais venue (``premieres_venues``).

Convention d'année : celle des cotisations — l'année scolaire court de
septembre à août et porte le nom de son année de rentrée (2026 -> « 2026-2027 »).
"""
from __future__ import annotations

from datetime import date
from io import BytesIO

from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    DEMI_JOURNEES,
    DEMI_JOURNEES_LABELS,
    JOURS_SEMAINE,
    JOURS_SEMAINE_LABELS,
    STATUT_PARTICIPANT_ACTIF,
    STATUT_PARTICIPANT_ATTENTE,
    STATUTS_INSCRIPTION_ANNUELLE_LABELS,
    AtelierActivite,
    Cotisation,
    Foyer,
    InscriptionAnnuelle,
    InscriptionAnnuelleDispo,
    InscriptionAnnuelleMembre,
    Participant,
    PresenceActivite,
    SessionActivite,
)
from app.services.cotisations import (
    ETATS_REGLEMENT_LABELS,
    ETATS_REGLEMENT_TONS,
    annee_scolaire_courante,
    cotisation_existante,
    cout_inscription,
    libelle_annee_scolaire,
    regrouper_en_foyer,
    tarif_en_vigueur,
)
from app.services.premieres_venues import installer_garde_fou, premieres_venues, recaler
from app.services.presences_comptees import date_seance, seance_tenue, venue_reelle
from app.services.recherche_texte import sans_accent


class InscriptionAnnuelleErreur(ValueError):
    """Erreur métier à afficher telle quelle à l'utilisateur."""


# ---------------------------------------------------------------------------
# Années scolaires
# ---------------------------------------------------------------------------

def annees_disponibles() -> list[int]:
    """Années scolaires ayant déjà des bulletins, plus l'année courante."""
    annees = {annee_scolaire_courante()}
    try:
        for (a,) in db.session.query(InscriptionAnnuelle.annee_scolaire).distinct():
            if a:
                annees.add(int(a))
    except Exception:  # noqa: BLE001 — table absente (première installation)
        pass
    return sorted(annees, reverse=True)


# ---------------------------------------------------------------------------
# Saisie du bulletin
# ---------------------------------------------------------------------------

def appliquer_disponibilites(inscription: InscriptionAnnuelle, creneaux) -> None:
    """Remplace les créneaux bénévolat cochés.

    ``creneaux`` est une suite de chaînes « jour|demi_journee » (format des
    cases du formulaire) ou de couples ``(jour, demi_journee)``. Les valeurs
    hors référentiel sont ignorées silencieusement : une case inconnue ne
    doit jamais faire échouer une inscription à l'accueil.
    """
    valides: set[tuple[str, str]] = set()
    for brut in creneaux or []:
        if isinstance(brut, (tuple, list)):
            jour, demi = (list(brut) + ["", ""])[:2]
        else:
            jour, _, demi = str(brut).partition("|")
        jour, demi = jour.strip().lower(), demi.strip().lower()
        if jour in JOURS_SEMAINE and demi in DEMI_JOURNEES:
            valides.add((jour, demi))

    actuels = {(d.jour, d.demi_journee): d for d in list(inscription.disponibilites or [])}
    for cle, ligne in actuels.items():
        if cle not in valides:
            inscription.disponibilites.remove(ligne)
    for jour, demi in sorted(valides, key=lambda c: (JOURS_SEMAINE.index(c[0]), DEMI_JOURNEES.index(c[1]))):
        if (jour, demi) not in actuels:
            inscription.disponibilites.append(InscriptionAnnuelleDispo(jour=jour, demi_journee=demi))


def appliquer_ateliers(inscription: InscriptionAnnuelle, atelier_ids) -> None:
    """Remplace les ateliers souhaités (ids ignorés s'ils n'existent pas)."""
    ids: set[int] = set()
    for brut in atelier_ids or []:
        try:
            ids.add(int(brut))
        except (TypeError, ValueError):
            continue
    inscription.ateliers = (
        AtelierActivite.query.filter(AtelierActivite.id.in_(ids)).all() if ids else []
    )


def appliquer_membres(inscription: InscriptionAnnuelle, lignes) -> None:
    """Remplace les autres membres du foyer déclarés sur le bulletin.

    ``lignes`` est une suite de dicts ``{prenom, nom, date_naissance,
    lien_filiation}`` (le formulaire en envoie autant que la famille en
    compte). Une ligne sans prénom est ignorée : c'est une ligne vide qu'on a
    ajoutée sans la remplir, pas une erreur à signaler.

    Un membre déjà rattaché à une fiche participant n'est jamais supprimé
    silencieusement par une modification du bulletin : on met ses champs à
    jour, sinon la fiche créée se retrouverait orpheline de son bulletin.
    """
    existants = {m.id: m for m in list(inscription.membres or [])}
    gardes: set[int] = set()
    ordre = 0

    for ligne in lignes or []:
        prenom = (ligne.get("prenom") or "").strip()
        if not prenom:
            continue
        membre_id = ligne.get("id")
        membre = existants.get(int(membre_id)) if str(membre_id or "").isdigit() else None
        if membre is None:
            membre = InscriptionAnnuelleMembre(prenom=prenom)
            inscription.membres.append(membre)
        else:
            gardes.add(membre.id)
        membre.prenom = prenom[:120]
        membre.nom = (ligne.get("nom") or "").strip()[:120] or None
        membre.date_naissance = ligne.get("date_naissance") or None
        membre.lien_filiation = (ligne.get("lien_filiation") or "").strip()[:80] or None
        membre.ordre = ordre
        ordre += 1

    for membre_id, membre in existants.items():
        if membre_id in gardes:
            continue
        if membre.participant_id:
            # Une fiche existe déjà pour cette personne : on ne l'efface pas
            # d'un coup de formulaire, on la garde en fin de liste.
            membre.ordre = ordre
            ordre += 1
            continue
        inscription.membres.remove(membre)


def personnes_couvertes(inscription: InscriptionAnnuelle) -> list[dict]:
    """Toutes les personnes que le bulletin fait payer, l'inscrit·e en tête.

    Chaque entrée : ``{nom_complet, date_naissance, lien, participant_id,
    principal}``. C'est la liste qui multiplie la participation et celle qui
    peuple le foyer."""
    personnes = [{
        "nom_complet": inscription.nom_complet,
        "date_naissance": inscription.date_naissance,
        "lien": None,
        "participant_id": inscription.participant_id,
        "principal": True,
    }]
    for membre in inscription.membres or []:
        personnes.append({
            "nom_complet": membre.nom_complet,
            "date_naissance": membre.date_naissance,
            "lien": membre.lien_filiation,
            "participant_id": membre.participant_id,
            "principal": False,
        })
    return personnes


def ateliers_proposables(secteur: str | None = None) -> list[AtelierActivite]:
    """Ateliers cochables sur le bulletin : actifs, non supprimés.

    ``secteur`` restreint aux ateliers du secteur (les ateliers intersecteurs
    restent toujours proposés : ils sont ouverts à tout le monde)."""
    q = AtelierActivite.query.filter(
        AtelierActivite.is_deleted.is_(False),
        AtelierActivite.is_active.is_(True),
    )
    if secteur:
        q = q.filter(
            db.or_(AtelierActivite.secteur == secteur, AtelierActivite.est_intersecteur.is_(True))
        )
    return q.order_by(AtelierActivite.secteur.asc(), AtelierActivite.nom.asc()).all()


# ---------------------------------------------------------------------------
# Transformation en fiche participant
# ---------------------------------------------------------------------------

def doublons_possibles(inscription: InscriptionAnnuelle) -> list[Participant]:
    """Fiches ressemblantes — à proposer AVANT de créer un doublon."""
    from app.services.doublons import candidats_doublons

    return candidats_doublons(inscription.nom, inscription.prenom)


def _copier_coordonnees(inscription: InscriptionAnnuelle, participant: Participant, *, ecraser: bool) -> None:
    """Recopie les coordonnées du bulletin vers la fiche.

    ``ecraser=False`` (rattachement à une fiche existante) ne comble que les
    trous : on ne remplace jamais une donnée déjà présente par celle d'un
    bulletin, qui peut être plus ancienne ou moins fiable.
    """
    champs = {
        "adresse": (inscription.adresse or "").strip() or None,
        "ville": (inscription.ville or "").strip() or None,
        "email": (inscription.email or "").strip() or None,
        "telephone": (inscription.telephone or "").strip() or None,
        "genre": (inscription.genre or "").strip() or None,
        "date_naissance": inscription.date_naissance,
    }
    for champ, valeur in champs.items():
        if valeur is None:
            continue
        if ecraser or not getattr(participant, champ, None):
            setattr(participant, champ, valeur)

    uniformiser_la_fiche(participant)


def uniformiser_la_fiche(participant: Participant) -> list[str]:
    """Nettoie l'ÉCRITURE des valeurs déjà présentes sur la fiche.

    Ne change JAMAIS le sens, seulement la façon d'écrire : « nogent sur
    OISE » devient « Nogent-sur-Oise », « Femme » devient le code du
    référentiel. Une commune n'est jamais remplacée par une autre — la
    troncature « Nogent » reste « Nogent », c'est à la fusion de trancher.

    Sans ça, un bulletin propre et une fiche sale coexistent : la ville
    apparaît sous deux écritures dans la base, et c'est précisément le
    geste censé ranger — inscrire depuis une fiche existante — qui vient
    de fabriquer le doublon.

    Retourne la liste des champs touchés, pour pouvoir le dire.
    """
    from app.services.genre import normaliser as normaliser_genre
    from app.services.villes import normaliser as normaliser_ville

    touches: list[str] = []
    for champ, normaliser in (("ville", normaliser_ville), ("genre", normaliser_genre)):
        actuel = getattr(participant, champ, None)
        if not actuel:
            continue
        propre = normaliser(actuel)
        if propre and propre != actuel:
            setattr(participant, champ, propre)
            touches.append(champ)
    return touches


def _date_des_ages(annee: int) -> date:
    """La date à laquelle dire les âges d'une campagne : aujourd'hui tant qu'elle court,
    puis son dernier jour. Réexportée deux ans plus tard, la liste des foyers ne vieillit pas."""
    return min(date.today(), bornes_annee_scolaire(annee)[1])


def _libelle_genre(code, naissance=None, reference: date | None = None) -> str:
    """« F » -> « Fille » ou « Femme », selon l'âge à la date de référence.

    Un bulletin est un document papier : il porte le mot, pas le code.
    """
    from app.services.genre import age_au, libelle

    return libelle(code, age_au(naissance, reference))


def cle_nom(nom, prenom) -> tuple[str, str] | None:
    """De quoi reconnaître une personne par son nom : ni accents, ni majuscules, ni tirets.

    Comparé ici et non dans la base, dont le ``lower()`` laisse « É » intact
    selon son réglage : le bulletin d'une Élodie lui échappait."""
    cle = tuple("".join(c for c in sans_accent(x or "") if c.isalnum()) for x in (nom, prenom))
    return cle if all(cle) else None


class BulletinsDeLAnnee:
    """Qui est déjà sur un bulletin de l'année, inscrit·e en titre ou en famille.

    Ne regarder que le titulaire faisait passer un enfant inscrit avec sa mère
    pour « sans bulletin » : la régularisation lui en créait un second, et sa
    participation était additionnée deux fois dans la campagne."""

    def __init__(self, annee: int):
        self._par_fiche: dict[int, int] = {}
        self._par_nom: dict[tuple[str, str], int] = {}
        self._membres_par_nom: dict[tuple[str, str], list[tuple[int, date | None]]] = {}

        titulaires = (
            db.session.query(InscriptionAnnuelle.id, InscriptionAnnuelle.participant_id, InscriptionAnnuelle.nom,
                             InscriptionAnnuelle.prenom, InscriptionAnnuelle.statut)
            .filter(InscriptionAnnuelle.annee_scolaire == annee).order_by(InscriptionAnnuelle.id).all()
        )
        membres = (
            db.session.query(InscriptionAnnuelleMembre, InscriptionAnnuelle.nom)
            .join(InscriptionAnnuelle, InscriptionAnnuelle.id == InscriptionAnnuelleMembre.inscription_id)
            .filter(InscriptionAnnuelle.annee_scolaire == annee, InscriptionAnnuelle.statut != "annulee")
            .order_by(InscriptionAnnuelleMembre.id).all()
        )
        # Du moins sûr au plus sûr, le dernier écrit gagne : un bulletin annulé
        # ne cache pas celui de la famille, qui s'efface devant le sien propre.
        for annules in (True, False):
            for i in titulaires:
                if (i.statut == "annulee") == annules:
                    self._noter(i.id, i.participant_id, i.nom, i.prenom)
            if annules:
                for m, nom_titulaire in membres:
                    if m.participant_id:
                        self._par_fiche[m.participant_id] = m.inscription_id
                    elif cle := cle_nom((m.nom or "").strip() or nom_titulaire, m.prenom):
                        self._membres_par_nom.setdefault(cle, []).append((m.inscription_id, m.date_naissance))

    def _noter(self, numero, participant_id, nom, prenom) -> None:
        if participant_id:
            self._par_fiche[participant_id] = numero
        if cle := cle_nom(nom, prenom):
            self._par_nom[cle] = numero

    def ajouter(self, inscription: InscriptionAnnuelle) -> None:
        self._noter(inscription.id, inscription.participant_id, inscription.nom, inscription.prenom)

    def du_nom(self, nom, prenom, naissance: date | None = None) -> int | None:
        """Par le nom. Un membre de la famille né un autre jour est quelqu'un d'autre."""
        cle = cle_nom(nom, prenom)
        if cle is None:
            return None
        if cle in self._par_nom:
            return self._par_nom[cle]
        return next((numero for numero, ne in self._membres_par_nom.get(cle, ())
                     if not (ne and naissance and ne != naissance)), None)

    def de(self, participant: Participant) -> int | None:
        """Le rattachement à la fiche est certain ; le nom rattrape les bulletins sans fiche."""
        return self._par_fiche.get(participant.id) or self.du_nom(
            participant.nom, participant.prenom, participant.date_naissance)


def bulletin_existant(participant: Participant, annee: int) -> InscriptionAnnuelle | None:
    """Le bulletin de cette personne pour cette année scolaire, s'il existe :
    le sien, ou celui de sa famille.

    L'accueil a la personne devant lui et ne sait pas si elle est déjà passée
    en septembre. Plutôt que de resaisir puis découvrir le doublon, on regarde
    d'abord.
    """
    numero = BulletinsDeLAnnee(annee).de(participant)
    return db.session.get(InscriptionAnnuelle, numero) if numero else None


def bornes_annee_scolaire(annee: int) -> tuple[date, date]:
    """Du 1er septembre au 31 août — la convention du module."""
    return date(annee, 9, 1), date(annee + 1, 8, 31)


def participants_sans_bulletin(
    annee: int, *, secteur: str | None = None, limite: int = 500
) -> list[dict]:
    """Qui est venu cette année-là sans avoir de bulletin d'inscription.

    Le module d'inscription est récent ; les participations, non. Une
    personne qui vient depuis un an a des présences mais aucun bulletin —
    et rien, jusqu'ici, ne disait LESQUELLES. Il fallait ouvrir les fiches
    une par une pour le découvrir.

    Tri par nombre de présences décroissant : les plus assidues d'abord.
    Ce sont elles qui pèsent le plus dans un bilan, et celles pour qui
    l'absence de bulletin se remarquera.

    Chaque entrée : ``{participant, presences, derniere, secteurs}``.
    """
    debut, fin = bornes_annee_scolaire(annee)
    jour = date_seance()

    requete = (
        db.session.query(
            PresenceActivite.participant_id,
            db.func.count(PresenceActivite.id),
            db.func.max(jour),
        )
        .join(SessionActivite, SessionActivite.id == PresenceActivite.session_id)
        .filter(SessionActivite.is_deleted.is_(False))
        .filter(venue_reelle(), seance_tenue())
        .filter(jour.isnot(None))
        .filter(jour >= debut, jour <= fin)
        .group_by(PresenceActivite.participant_id)
    )
    if secteur:
        requete = requete.filter(SessionActivite.secteur == secteur)

    comptes = {
        pid: {"presences": int(nb or 0), "derniere": derniere}
        for pid, nb, derniere in requete.all()
        if pid
    }
    if not comptes:
        return []

    bulletins = BulletinsDeLAnnee(annee)
    fiches = Participant.query.filter(Participant.id.in_(list(comptes))).all()

    lignes = []
    for fiche in fiches:
        if bulletins.de(fiche):
            continue
        lignes.append({
            "participant": fiche,
            "presences": comptes[fiche.id]["presences"],
            "derniere": comptes[fiche.id]["derniere"],
        })

    lignes.sort(
        key=lambda ligne: (
            -ligne["presences"],
            (ligne["participant"].nom or "").lower(),
            (ligne["participant"].prenom or "").lower(),
        )
    )
    return lignes[:limite]


def regulariser_depuis_les_fiches(
    annee: int, participants, *, user_id: int | None = None, secteur: str | None = None
) -> tuple[list[InscriptionAnnuelle], list[str]]:
    """Crée le bulletin manquant de plusieurs personnes déjà fichées.

    Rattrapage d'historique : ces personnes sont venues, leur bulletin
    n'existe pas parce que le module n'existait pas encore.

    Le bulletin créé n'AFFIRME rien qui n'ait été constaté : il reprend les
    coordonnées de la fiche, porte un commentaire qui dit d'où il vient, et
    reste au statut de départ. Aucun règlement, aucune adhésion, aucune
    inscription d'atelier n'est fabriquée — ce sont des actes administratifs
    qui demandent une personne, pas un bouton.

    Retourne (bulletins créés, avertissements).
    """
    crees: list[InscriptionAnnuelle] = []
    avertissements: list[str] = []
    bulletins = BulletinsDeLAnnee(annee)

    for participant in participants:
        deja = bulletins.de(participant)
        if deja:
            bulletin = db.session.get(InscriptionAnnuelle, deja)
            en_famille = any(m.participant_id == participant.id for m in bulletin.membres)
            avertissements.append(
                f"{participant.prenom} {participant.nom} "
                + (f"est déjà sur l'inscription familiale de {bulletin.nom_complet} : ignoré."
                   if en_famille else "avait déjà un bulletin : ignoré.")
            )
            continue

        valeurs = prefill_depuis_participant(participant)
        inscription = InscriptionAnnuelle(
            annee_scolaire=annee,
            date_inscription=date.today(),
            nom=valeurs.get("nom") or participant.nom,
            prenom=valeurs.get("prenom") or participant.prenom,
            adresse=valeurs.get("adresse"),
            ville=valeurs.get("ville"),
            email=valeurs.get("email"),
            telephone=valeurs.get("telephone"),
            genre=valeurs.get("genre"),
            date_naissance=participant.date_naissance,
            secteur_orienteur=valeurs.get("secteur_orienteur"),
            commentaire=(
                "Bulletin créé après coup depuis la fiche participant : la "
                "personne a participé à cette année scolaire alors que le "
                "module d'inscription n'existait pas encore. Coordonnées "
                "reprises de la fiche ; règlement et ateliers restent à saisir."
            ),
            created_secteur=secteur or participant.created_secteur,
            created_by_user_id=user_id,
        )
        db.session.add(inscription)
        db.session.flush()

        try:
            avertissements += rattacher_participant(
                inscription, participant,
                user_id=user_id,
                inscrire_ateliers=False,   # on ne réinscrit pas à des ateliers
                creer_cotisations=False,   # et on n'invente aucune adhésion
            )
        except InscriptionAnnuelleErreur as exc:
            avertissements.append(str(exc))
        bulletins.ajouter(inscription)
        crees.append(inscription)

    db.session.commit()
    return crees, avertissements


def prefill_depuis_participant(participant: Participant) -> dict[str, str]:
    """Ce que l'application sait déjà de la personne, au format du formulaire.

    Sens inverse de ``creer_participant`` : le bulletin alimentait la fiche,
    la fiche peut maintenant préremplir le bulletin. Une fiche connue depuis
    trois ans ne redemande pas son adresse à son propriétaire.

    Les valeurs vides ne sont pas posées : le gabarit retombe alors sur son
    propre défaut au lieu d'afficher une chaîne vide qui a l'air renseignée.
    Le code postal est absent — la fiche participant ne le porte pas.
    """
    valeurs = {
        "nom": (participant.nom or "").strip(),
        "prenom": (participant.prenom or "").strip(),
        "adresse": (participant.adresse or "").strip(),
        "ville": (participant.ville or "").strip(),
        "email": (participant.email or "").strip(),
        "telephone": (participant.telephone or "").strip(),
        "genre": (participant.genre or "").strip(),
        "secteur_orienteur": (participant.created_secteur or "").strip(),
    }
    if participant.date_naissance:
        valeurs["date_naissance"] = participant.date_naissance.isoformat()
    return {champ: valeur for champ, valeur in valeurs.items() if valeur}


def _inscrire_aux_ateliers(inscription: InscriptionAnnuelle, participant: Participant, user_id: int | None) -> tuple[int, list[str]]:
    """Crée les inscriptions d'activité pour les ateliers cochés.

    Retourne (nombre créé, avertissements). Un atelier déjà pris ou complet
    n'interrompt jamais la transformation : on remonte le message et on
    continue — l'accueil ne doit pas rester bloqué avec la personne devant lui.
    """
    from app.services.inscriptions import InscriptionErreur, inscrire

    crees, avertissements = 0, []
    for atelier in list(inscription.ateliers or []):
        try:
            inscrire(
                participant, atelier,
                commentaire=f"Inscription annuelle {inscription.libelle_annee}",
                user_id=user_id,
            )
            crees += 1
        except InscriptionErreur as exc:
            avertissements.append(str(exc))
        except Exception as exc:  # noqa: BLE001 — jamais bloquant
            db.session.rollback()
            avertissements.append(f"{atelier.nom} : inscription impossible ({exc}).")
    return crees, avertissements


def _fiche_existante_pour_membre(membre: InscriptionAnnuelleMembre) -> Participant | None:
    """Fiche déjà connue pour ce membre, ou None.

    On ne rattache que sur un signal FORT : mêmes nom et prénom **et** même
    date de naissance. Un homonyme sans date de naissance reste une personne
    différente — mieux vaut une fiche à fusionner ensuite (l'application sait
    le faire) qu'un enfant rattaché à la mauvaise famille.
    """
    from app.services.doublons import candidats_doublons

    if not membre.date_naissance:
        return None
    for candidat in candidats_doublons(membre.nom_effectif(), membre.prenom):
        if candidat.date_naissance == membre.date_naissance:
            return candidat
    return None


def _creer_fiches_membres(
    inscription: InscriptionAnnuelle,
    *,
    user_id: int | None,
    secteur: str | None,
    quartier_id: int | None,
) -> list[str]:
    """Ouvre (ou retrouve) une fiche participant pour chaque membre déclaré.

    Les coordonnées du foyer sont recopiées — adresse, ville, téléphone : à
    l'accueil, le téléphone d'un enfant est celui de son parent. L'e-mail,
    lui, reste sur la fiche de l'inscrit·e principal·e : il est personnel et
    sert aux envois individuels.
    """
    avertissements: list[str] = []
    for membre in inscription.membres or []:
        if membre.participant_id:
            continue

        existante = _fiche_existante_pour_membre(membre)
        if existante is not None:
            membre.participant_id = existante.id
            avertissements.append(
                f"{membre.nom_complet} a été rattaché·e à sa fiche existante (n°{existante.id})."
            )
            continue

        fiche = Participant(
            nom=membre.nom_effectif() or inscription.nom,
            prenom=(membre.prenom or "").strip(),
            date_naissance=membre.date_naissance,
            adresse=(inscription.adresse or "").strip() or None,
            ville=(inscription.ville or "").strip() or None,
            telephone=(inscription.telephone or "").strip() or None,
            statut_inscription=STATUT_PARTICIPANT_ATTENTE,
            created_by_user_id=user_id,
            created_secteur=(secteur or inscription.secteur_orienteur or inscription.created_secteur or None),
        )
        if quartier_id:
            from app.services.quartiers import normalize_quartier_for_ville

            fiche.quartier_id = normalize_quartier_for_ville(fiche.ville, quartier_id)
        db.session.add(fiche)
        db.session.flush()
        membre.participant_id = fiche.id
    return avertissements


def completer_famille(inscription: InscriptionAnnuelle, *, user_id: int | None = None) -> list[str]:
    """Membres ajoutés à un bulletin déjà relié à une fiche : leur fiche et leur participation.

    Comme à la première inscription (règle validée le 1er janvier 2027). Avant,
    la personne ajoutée comptait dans la famille mais n'était jamais facturée,
    et le bulletin s'affichait « réglé » sans sa participation."""
    if (not inscription.est_familiale or not inscription.participant_id or inscription.statut == "annulee"
            or all(m.participant_id for m in inscription.membres)):
        return []
    titulaire = inscription.participant
    avertissements = _creer_fiches_membres(
        inscription, user_id=user_id,
        secteur=(inscription.secteur_orienteur or titulaire.created_secteur),
        quartier_id=titulaire.quartier_id,
    )
    avertissements += _constituer_foyer(inscription)
    db.session.commit()
    _, messages = generer_cotisations(inscription, user_id=user_id)
    return avertissements + messages


def _constituer_foyer(inscription: InscriptionAnnuelle) -> list[str]:
    """Regroupe l'inscrit·e et les membres dans un même foyer.

    Réutilise ``regrouper_en_foyer`` du module Adhésions — celui-là même que
    l'on déclenche à la main depuis une fiche participant — pour que la
    famille composée à l'inscription soit strictement la même chose qu'une
    famille composée après coup. Sa prudence s'applique donc aussi : il
    refuse de fusionner deux familles déjà constituées, et on remonte alors
    son message plutôt que de mélanger des adhésions déjà réglées.
    """
    fiches = participants_couverts(inscription)
    if not fiches:
        return []

    if len(fiches) == 1:
        # Famille déclarée mais un seul membre a une fiche : on ouvre quand
        # même le foyer, il accueillera les autres au fur et à mesure.
        fiche = fiches[0]
        if not fiche.foyer_id:
            foyer = Foyer(nom=f"Famille {fiche.nom}")
            db.session.add(foyer)
            db.session.flush()
            fiche.foyer_id = foyer.id
        inscription.foyer_id = fiche.foyer_id
        db.session.flush()
        return []

    ok, message = regrouper_en_foyer(fiches)
    if not ok:
        return [message]
    inscription.foyer_id = fiches[0].foyer_id
    db.session.flush()
    return []


def creer_participant(
    inscription: InscriptionAnnuelle,
    *,
    user_id: int | None = None,
    secteur: str | None = None,
    quartier_id: int | None = None,
    marquer_benevole: bool = False,
    inscrire_ateliers: bool = True,
    creer_cotisations: bool = True,
) -> tuple[Participant, list[str]]:
    """Crée la fiche participant en attente de 1re participation.

    La fiche est immédiatement utilisable partout dans l'application (elle
    apparaît dans l'annuaire, l'émargement, les recherches) mais porte le
    statut ``attente_premiere_participation`` tant que personne ne l'a
    pointée présente.

    Pour une inscription **familiale**, la même opération ouvre une fiche par
    membre déclaré et regroupe tout le monde dans un ``Foyer`` — le même objet
    que celui composé à la main depuis une fiche participant. Les cotisations
    (adhésion + une participation par personne) sont générées dans la foulée,
    sauf demande contraire."""
    if inscription.participant_id:
        raise InscriptionAnnuelleErreur(
            f"{inscription.nom_complet} a déjà une fiche participant rattachée à cette inscription."
        )
    if inscription.statut == "annulee":
        raise InscriptionAnnuelleErreur("Cette inscription est annulée : réactive-la avant de créer la fiche.")

    participant = Participant(
        nom=(inscription.nom or "").strip(),
        prenom=(inscription.prenom or "").strip(),
        statut_inscription=STATUT_PARTICIPANT_ATTENTE,
        est_benevole=bool(marquer_benevole and inscription.benevolat_souhaite),
        created_by_user_id=user_id,
        created_secteur=(secteur or inscription.secteur_orienteur or inscription.created_secteur or None),
    )
    _copier_coordonnees(inscription, participant, ecraser=True)
    if quartier_id:
        from app.services.quartiers import normalize_quartier_for_ville

        participant.quartier_id = normalize_quartier_for_ville(participant.ville, quartier_id)

    db.session.add(participant)
    db.session.flush()

    inscription.participant_id = participant.id
    inscription.statut = "en_attente"
    db.session.commit()

    avertissements: list[str] = []
    if inscription.est_familiale:
        avertissements += _creer_fiches_membres(
            inscription, user_id=user_id, secteur=secteur, quartier_id=quartier_id
        )
        avertissements += _constituer_foyer(inscription)
        db.session.commit()

    if inscrire_ateliers:
        _, messages = _inscrire_aux_ateliers(inscription, participant, user_id)
        avertissements += messages

    if creer_cotisations:
        _, messages = generer_cotisations(inscription, user_id=user_id)
        avertissements += messages

    return participant, avertissements


def rattacher_participant(
    inscription: InscriptionAnnuelle,
    participant: Participant,
    *,
    user_id: int | None = None,
    inscrire_ateliers: bool = True,
    creer_cotisations: bool = True,
) -> list[str]:
    """Rattache le bulletin à une fiche EXISTANTE (ancien inscrit, homonyme
    déjà connu) plutôt que de créer un doublon.

    Une fiche déjà venue au centre garde son statut « actif » : elle n'a rien
    à attendre. Une fiche jamais pointée passe, elle, en attente de 1re
    participation."""
    if inscription.participant_id:
        raise InscriptionAnnuelleErreur(
            f"{inscription.nom_complet} a déjà une fiche participant rattachée à cette inscription."
        )

    _copier_coordonnees(inscription, participant, ecraser=False)
    venues = premieres_venues([participant.id])
    if participant.id in venues:
        participant.statut_inscription = STATUT_PARTICIPANT_ACTIF
        inscription.statut = "active"
        inscription.premiere_participation_le = (
            inscription.premiere_participation_le or venues[participant.id] or date.today())
    else:
        participant.statut_inscription = STATUT_PARTICIPANT_ATTENTE
        inscription.statut = "en_attente"

    inscription.participant_id = participant.id
    db.session.commit()

    avertissements: list[str] = []
    if inscription.est_familiale:
        avertissements += _creer_fiches_membres(
            inscription, user_id=user_id,
            secteur=(inscription.secteur_orienteur or participant.created_secteur),
            quartier_id=participant.quartier_id,
        )
        avertissements += _constituer_foyer(inscription)
        db.session.commit()

    if inscrire_ateliers:
        _, messages = _inscrire_aux_ateliers(inscription, participant, user_id)
        avertissements += messages

    if creer_cotisations:
        _, messages = generer_cotisations(inscription, user_id=user_id)
        avertissements += messages

    return avertissements


# ---------------------------------------------------------------------------
# Coût de l'inscription et règlement
# ---------------------------------------------------------------------------

class ReglementsDeLAnnee:
    """Tout ce que le règlement des bulletins d'une année va chercher, lu en une fois.

    La liste et l'export recalculent chaque bulletin. Lus un par un, tarifs,
    cotisations et versements coûtaient plusieurs allers-retours par famille :
    3 à 4 secondes d'attente pour 600 inscriptions. Ici ne se trouvent que des
    LECTURES : les règles de calcul restent dans ``etat_reglement``, communes
    à la fiche, à la liste et à l'export."""

    def __init__(self, annee: int):
        from app.models import Encaissement
        from app.services.cotisations import bareme_annee

        self.bareme = bareme_annee(annee)
        self._par_personne: dict[int, list[Cotisation]] = {}
        self._par_foyer: dict[int, list[Cotisation]] = {}
        for c in Cotisation.query.options(selectinload(Cotisation.paiements)).filter(Cotisation.annee_scolaire == annee):
            if c.participant_id:
                self._par_personne.setdefault(c.participant_id, []).append(c)
            if c.foyer_id:
                self._par_foyer.setdefault(c.foyer_id, []).append(c)
        self._recus: dict[int, list[Encaissement]] = {}
        for e in (Encaissement.query.options(selectinload(Encaissement.ventilations),
                                             selectinload(Encaissement.contre_passations))
                  .join(InscriptionAnnuelle, InscriptionAnnuelle.id == Encaissement.inscription_annuelle_id)
                  .filter(InscriptionAnnuelle.annee_scolaire == annee)
                  .order_by(Encaissement.date_encaissement.asc(), Encaissement.id.asc())):
            self._recus.setdefault(e.inscription_annuelle_id, []).append(e)

    def cotisations(self, ids: list[int], foyer_id: int | None) -> list[Cotisation]:
        trouvees = [c for pid in ids for c in self._par_personne.get(pid, ())]
        trouvees += self._par_foyer.get(foyer_id, ()) if foyer_id else ()
        # Une même ligne peut porter la personne ET son foyer.
        return list({c.id: c for c in trouvees}.values())

    def encaissements(self, inscription: InscriptionAnnuelle) -> list:
        return self._recus.get(inscription.id, [])


def calculer_cout(inscription: InscriptionAnnuelle, a_la_date: date | None = None,
                  lectures: ReglementsDeLAnnee | None = None) -> dict:
    """Ce que doit payer ce bulletin : adhésion + participation par personne.

    Le détail vient du barème du module Adhésions, lu **à la date de
    référence** (par défaut la date d'inscription) : c'est ainsi qu'un tarif
    revu en cours d'année s'applique aux nouvelles inscriptions sans toucher
    à celles déjà enregistrées."""
    return cout_inscription(
        inscription.annee_scolaire,
        familiale=inscription.est_familiale,
        nb_personnes=inscription.nb_personnes,
        a_la_date=a_la_date or inscription.date_inscription or date.today(),
        bareme=lectures.bareme if lectures is not None else None,
    )


def montant_adhesion_suggere(annee_scolaire: int, a_la_date: date | None = None) -> float | None:
    """Tarif d'adhésion individuelle en vigueur (None si aucun barème saisi)."""
    ligne = tarif_en_vigueur(annee_scolaire, "adhesion_individuelle", a_la_date)
    return float(ligne.montant) if ligne is not None else None


def participants_couverts(inscription: InscriptionAnnuelle) -> list[Participant]:
    """Fiches participant existantes du bulletin : l'inscrit·e et les membres."""
    ids = [p["participant_id"] for p in personnes_couvertes(inscription) if p["participant_id"]]
    if not ids:
        return []
    fiches = {p.id: p for p in Participant.query.filter(Participant.id.in_(ids)).all()}
    return [fiches[i] for i in ids if i in fiches]


def cotisations_du_bulletin(inscription: InscriptionAnnuelle,
                            lectures: ReglementsDeLAnnee | None = None) -> list[Cotisation]:
    """Les cotisations de l'année qui matérialisent ce bulletin.

    L'adhésion (portée par la personne ou par le foyer) d'abord, puis les
    participations dans l'ordre des personnes : c'est l'ordre dans lequel un
    versement partiel se ventile."""
    ids = [p["participant_id"] for p in personnes_couvertes(inscription) if p["participant_id"]]
    if not ids and not inscription.foyer_id:
        return []

    if lectures is not None:
        lignes = lectures.cotisations(ids, inscription.foyer_id)
    else:
        conditions = []
        if ids:
            conditions.append(Cotisation.participant_id.in_(ids))
        if inscription.foyer_id:
            conditions.append(Cotisation.foyer_id == inscription.foyer_id)
        lignes = (
            Cotisation.query
            .filter(Cotisation.annee_scolaire == inscription.annee_scolaire)
            .filter(db.or_(*conditions))
            .all()
        )
    rang_personne = {pid: i for i, pid in enumerate(ids)}

    def cle(c: Cotisation):
        est_adhesion = 0 if c.type_cotisation != "participation" else 1
        return (est_adhesion, rang_personne.get(c.participant_id or -1, 99), c.id)

    return sorted(lignes, key=cle)


def etat_reglement(inscription: InscriptionAnnuelle, lectures: ReglementsDeLAnnee | None = None) -> dict:
    """Où en est ce bulletin : rien / partiel / complet, avec les montants.

    L'argent reçu est toujours écrit en ENCAISSEMENTS (voir
    ``app.services.encaissements``), dès l'accueil. Le calcul lit :
    - **les cotisations** dès qu'elles existent (le module Adhésions fait
      foi : un versement saisi depuis une fiche participant compte ici) ;
    - **les encaissements du bulletin** avant la création de la fiche.
    ``trop_percu`` : ce qui a été reçu sur le bulletin et n'a pu être affecté
    à aucune cotisation (somme en attente ou payée en trop) — jamais perdu.

    ``lectures`` : à fournir pour traiter toute une année (voir la classe).
    """
    from app.services.encaissements import encaissements_du_bulletin, trop_percu
    if lectures is not None:
        encaissements = lectures.encaissements(inscription)
    else:
        encaissements = encaissements_du_bulletin(inscription) if inscription.id else []
    cotisations = cotisations_du_bulletin(inscription, lectures)
    if cotisations:
        du = round(sum(float(c.montant_du or 0) for c in cotisations), 2)
        regle = round(sum(c.montant_regle for c in cotisations), 2)
        source = "cotisations"
    else:
        du = calculer_cout(inscription, lectures=lectures)["total"]
        regle = round(sum(float(e.montant) for e in encaissements), 2)
        source = "bulletin"
    surplus = trop_percu(encaissements) if cotisations else round(max(0.0, regle - du), 2)

    reste = round(max(0.0, du - regle), 2)
    if du <= 0.009 and regle <= 0.009:
        statut = "rien"
    elif reste <= 0.009:
        statut = "complet"
    elif regle > 0.009:
        statut = "partiel"
    else:
        statut = "rien"

    return {
        "statut": statut,
        "libelle": ETATS_REGLEMENT_LABELS[statut],
        "ton": ETATS_REGLEMENT_TONS[statut],
        "du": du,
        "regle": regle,
        "reste": reste,
        "trop_percu": surplus,
        "source": source,
        "cotisations": cotisations,
        "encaissements": encaissements,
        "a_qualifier": any(e.a_qualifier for e in encaissements),
    }


def resynchroniser_reglement(inscription: InscriptionAnnuelle, lectures: ReglementsDeLAnnee | None = None) -> dict:
    """Recopie l'état de règlement sur le bulletin (sans commit).

    Les colonnes ``reglement_statut`` / ``reglement_du`` /
    ``reglement_montant`` / ``reglement_confirme`` sont un miroir : elles
    permettent de filtrer et d'exporter sans recalculer, mais la vérité
    reste dans les cotisations. Ce recalage est rejoué à l'ouverture de la
    liste, pour qu'un règlement saisi depuis une fiche participant se voie
    ici aussi."""
    etat = etat_reglement(inscription, lectures)
    inscription.reglement_statut = etat["statut"]
    inscription.reglement_du = etat["du"]
    inscription.reglement_montant = etat["regle"]
    inscription.reglement_confirme = etat["statut"] == "complet"
    return etat


def _rattraper_montant_placeholder(cotisation: Cotisation, nouveau_montant: float) -> bool:
    """Corrige une cotisation créée à 0 € faute de tarif, une fois le tarif connu.

    À la génération, un tarif manquant au barème donne une cotisation à 0 € —
    c'est un PLACEHOLDER, pas un montant décidé. Sans ce rattrapage, le bouton
    « Mettre les cotisations à jour » resterait sans effet sur elle pour
    toujours, même après avoir complété le barème : ``cotisation_existante``
    la retrouve et la génération s'arrête là, croyant qu'il n'y a rien à faire.

    On ne touche JAMAIS une cotisation qui a déjà reçu un versement (même
    partiel) : passé ce point, son montant est une dette réelle, à corriger
    à la main si besoin (fiche participant) plutôt que par un recalcul
    automatique qui pourrait surprendre. Un montant à 0 € volontaire (tarif
    réduit négocié) reste également protégé par cette règle dès qu'un premier
    euro a été réglé dessus."""
    if cotisation.paiements:
        return False
    if float(cotisation.montant_du or 0) > 0.009:
        return False
    if nouveau_montant <= 0.009:
        return False
    cotisation.montant_du = round(nouveau_montant, 2)
    return True


def _adhesion_devenue_familiale(
    inscription: InscriptionAnnuelle, montant_famille: float, a_la_date: date
) -> tuple[Cotisation | None, str]:
    """Une inscription individuelle devenue familiale garde UNE adhésion, pas deux.

    Celle de la personne devient celle du foyer : ce qui a déjà été versé reste
    dessus, seul l'écart de tarif reste à payer. Un montant fixé à la main
    (tarif réduit) n'est jamais recalculé : on le signale."""
    adhesion = cotisation_existante(
        annee_scolaire=inscription.annee_scolaire,
        type_cotisation="adhesion_individuelle",
        participant_id=inscription.participant_id,
    )
    if adhesion is None:
        return None, ""
    ligne = tarif_en_vigueur(inscription.annee_scolaire, "adhesion_individuelle", adhesion.date_reference or a_la_date)
    au_tarif = ligne is not None and abs(float(ligne.montant) - float(adhesion.montant_du or 0)) < 0.01
    # Par les numéros, pas par la relation : retirer une cotisation de la liste
    # d'une personne l'EFFACERAIT, versements compris (« delete-orphan »).
    adhesion.type_cotisation, adhesion.foyer_id, adhesion.participant_id = "adhesion_familiale", inscription.foyer_id, None
    db.session.flush()
    db.session.expire(adhesion, ["participant", "foyer"])
    db.session.expire(inscription.participant, ["cotisations"])
    if montant_famille > 0.009 and (au_tarif or not (adhesion.montant_du or adhesion.paiements)):
        adhesion.montant_du = montant_famille
        return adhesion, ""
    return adhesion, (f"L'adhésion devient familiale, son montant reste à {adhesion.montant_du:.2f} € : "
                      "vérifiez-le avec la famille.")


def generer_cotisations(
    inscription: InscriptionAnnuelle,
    *,
    user_id: int | None = None,
    a_la_date: date | None = None,
) -> tuple[list[Cotisation], list[str]]:
    """Crée dans le module Adhésions ce que le bulletin doit générer.

    Une adhésion (familiale portée par le foyer, individuelle portée par la
    personne) et **une participation par personne ayant une fiche**. Les
    montants sont figés au tarif en vigueur à la date de référence — un
    changement de barème plus tard ne réécrit jamais une dette déjà posée.

    Idempotent : relancer la génération (bouton « Mettre les cotisations à
    jour ») ne crée pas de doublon, elle complète ce qui manque (un membre
    reçoit sa fiche après coup) ET rattrape les montants restés à 0 € faute
    de tarif au moment de la première génération (voir
    ``_rattraper_montant_placeholder``).
    """
    if not inscription.participant_id:
        raise InscriptionAnnuelleErreur(
            "Créez d'abord la fiche participant : sans elle, il n'y a personne à qui rattacher l'adhésion."
        )

    a_la_date = a_la_date or inscription.date_inscription or date.today()
    cout = calculer_cout(inscription, a_la_date)
    avertissements: list[str] = []
    if cout["manquants"]:
        libelles = ", ".join(cout["manquants"])
        avertissements.append(
            f"Aucun tarif {libelles} au barème {inscription.libelle_annee} : "
            "le montant correspondant est à 0 €. Complète le barème des tarifs puis "
            "reviens cliquer sur « Mettre les cotisations à jour » pour rattraper le montant."
        )

    creees: list[Cotisation] = []
    corrigees: list[str] = []

    # --- Adhésion ---------------------------------------------------------
    if inscription.est_familiale and inscription.foyer_id:
        adhesion = cotisation_existante(
            annee_scolaire=inscription.annee_scolaire,
            type_cotisation="adhesion_familiale",
            foyer_id=inscription.foyer_id,
        )
        if adhesion is None:
            adhesion, message = _adhesion_devenue_familiale(inscription, cout["montant_adhesion"], a_la_date)
            avertissements += [message] if message else []
        if adhesion is None:
            adhesion = Cotisation(
                annee_scolaire=inscription.annee_scolaire,
                type_cotisation="adhesion_familiale",
                foyer_id=inscription.foyer_id,
                montant_du=cout["montant_adhesion"],
                date_reference=a_la_date,
                created_by_user_id=user_id,
            )
            db.session.add(adhesion)
            creees.append(adhesion)
        elif _rattraper_montant_placeholder(adhesion, cout["montant_adhesion"]):
            corrigees.append(f"Adhésion familiale : {adhesion.montant_du:.2f} €")
    else:
        montant_adhesion = cout["montant_adhesion"]
        if inscription.est_familiale:
            # Repli : le bulletin dit « familiale » mais aucun foyer n'a été
            # constitué (aucun autre membre n'a de fiche). On facture au tarif
            # individuel plutôt que d'appliquer un tarif famille à une personne
            # seule — et on le dit.
            avertissements.append(
                "Inscription familiale sans foyer constitué : l'adhésion a été enregistrée "
                "au tarif individuel. Regroupe les membres depuis la fiche participant pour "
                "basculer sur le tarif familial."
            )
            ligne = tarif_en_vigueur(inscription.annee_scolaire, "adhesion_individuelle", a_la_date)
            montant_adhesion = round(float(ligne.montant), 2) if ligne else 0.0

        adhesion = cotisation_existante(
            annee_scolaire=inscription.annee_scolaire,
            type_cotisation="adhesion_individuelle",
            participant_id=inscription.participant_id,
        )
        if adhesion is None:
            adhesion = Cotisation(
                annee_scolaire=inscription.annee_scolaire,
                type_cotisation="adhesion_individuelle",
                participant_id=inscription.participant_id,
                montant_du=montant_adhesion,
                date_reference=a_la_date,
                created_by_user_id=user_id,
            )
            db.session.add(adhesion)
            creees.append(adhesion)
        elif _rattraper_montant_placeholder(adhesion, montant_adhesion):
            corrigees.append(f"Adhésion individuelle : {adhesion.montant_du:.2f} €")

    db.session.flush()
    inscription.cotisation_id = adhesion.id

    # --- Une participation par personne ayant une fiche -------------------
    for fiche in participants_couverts(inscription):
        existante = cotisation_existante(
            annee_scolaire=inscription.annee_scolaire,
            type_cotisation="participation",
            participant_id=fiche.id,
        )
        if existante is not None:
            if _rattraper_montant_placeholder(existante, cout["montant_participation_unitaire"]):
                corrigees.append(f"Participation {fiche.prenom} {fiche.nom} : {existante.montant_du:.2f} €")
            continue
        participation = Cotisation(
            annee_scolaire=inscription.annee_scolaire,
            type_cotisation="participation",
            participant_id=fiche.id,
            montant_du=cout["montant_participation_unitaire"],
            date_reference=a_la_date,
            created_by_user_id=user_id,
        )
        db.session.add(participation)
        creees.append(participation)

    db.session.flush()

    sans_fiche = [m.nom_complet for m in inscription.membres if not m.participant_id] if inscription.est_familiale else []
    if sans_fiche:
        avertissements.append(f"Participation non créée, faute de fiche : {', '.join(sans_fiche)}. "
                              "Ouvrez « Modifier » puis enregistrez : la fiche et la participation se créeront.")

    if corrigees:
        avertissements.append("Montant(s) rattrapé(s) depuis le barème : " + " ; ".join(corrigees) + ".")

    # --- Rattachement de l'argent reçu avant la fiche ----------------------
    # Chaque encaissement du bulletin garde son mode et sa date ; seul le
    # reste non encore ventilé est affecté : rejouer ne double rien, et un
    # versement déjà saisi depuis la fiche n'empêche plus le report.
    from app.services.encaissements import ventiler_bulletin
    ventiler_bulletin(inscription, user_id=user_id)

    resynchroniser_reglement(inscription)
    db.session.commit()
    return creees, avertissements


def encaisser(
    inscription: InscriptionAnnuelle,
    montant: float,
    *,
    mode: str | None = None,
    date_paiement: date | None = None,
    commentaire: str | None = None,
    user_id: int | None = None,
    jeton: str | None = None,
    numero_cheque: str | None = None,
) -> tuple[float, str]:
    """Enregistre une somme reçue à l'accueil — totale ou partielle.

    La somme devient IMMÉDIATEMENT un encaissement (la caisse la voit tout
    de suite), rattaché au bulletin. Quand les cotisations existent, elle se
    ventile dessus (adhésion d'abord, puis les participations) ; sinon elle
    attend la fiche participant et sera ventilée à la génération des
    cotisations, avec son mode et sa date. Un surplus reste un trop-perçu
    visible sur le bulletin.

    Retourne (montant encaissé, message).
    """
    from app.services.encaissements import EncaissementErreur, enregistrer, ventiler_bulletin
    try:
        encaissement = enregistrer(
            montant, (mode or "especes"),
            date_encaissement=date_paiement or date.today(),
            inscription=inscription,
            libelle=f"Inscription annuelle {inscription.libelle_annee}",
            commentaire=commentaire,
            user_id=user_id,
            jeton=jeton,
            numero_cheque=numero_cheque,
        )
    except EncaissementErreur as exc:
        raise InscriptionAnnuelleErreur(str(exc)) from None
    inscription.reglement_mode = encaissement.mode
    inscription.reglement_date = encaissement.date_encaissement
    if commentaire:
        inscription.reglement_commentaire = commentaire[:255]

    versements = ventiler_bulletin(inscription, user_id=user_id)
    encaisse = encaissement.montant
    if cotisations_du_bulletin(inscription):
        message = f"{encaisse:.2f} € encaissés et ventilés sur {len(versements)} cotisation(s)."
        if encaissement.reste_a_ventiler > 0.009:
            message += (
                f" {encaissement.reste_a_ventiler:.2f} € dépassent ce qui reste dû : ils sont conservés "
                "comme trop-perçu sur le bulletin (à rendre ou à affecter). Vérifie le montant saisi."
            )
    else:
        message = (
            f"{encaisse:.2f} € encaissés ({encaissement.mode_label.lower()}), visibles en caisse dès maintenant. "
            "Ils seront affectés aux cotisations à la création de la fiche participant."
        )

    etat = resynchroniser_reglement(inscription)
    db.session.commit()
    if etat["statut"] == "complet":
        message += " L'inscription est intégralement réglée."
    elif etat["statut"] == "partiel":
        message += f" Reste dû : {etat['reste']:.2f} €."
    return encaisse, message


def annuler_reglement(inscription: InscriptionAnnuelle, motif: str = "", *, user_id: int | None = None,
                      jeton: str | None = None) -> int:
    """Annule l'argent reçu sur ce bulletin, par CONTRE-PASSATION motivée.

    Chaque encaissement du bulletin encore actif reçoit une écriture inverse
    (ventilations comprises) : le livre de caisse garde l'original et la
    correction, avec l'auteur et le motif. Rien n'est effacé.
    Retourne le nombre d'encaissements contre-passés.
    """
    from app.services.encaissements import EncaissementErreur, contre_passer, encaissements_du_bulletin
    actifs = [e for e in encaissements_du_bulletin(inscription)
              if e.origine_id is None and e.montant > 0 and not e.est_contre_passe]
    if not actifs:
        raise InscriptionAnnuelleErreur("Aucun règlement à annuler sur ce bulletin.")
    try:
        for i, encaissement in enumerate(actifs):
            contre_passer(encaissement, motif, user_id=user_id,
                          jeton=(f"{jeton}-{i}" if jeton else None))
    except EncaissementErreur as exc:
        db.session.rollback()
        raise InscriptionAnnuelleErreur(str(exc)) from None
    resynchroniser_reglement(inscription)
    db.session.commit()
    return len(actifs)

# ---------------------------------------------------------------------------
# Première participation : bascule automatique du statut d'attente
# ---------------------------------------------------------------------------

def rafraichir_statuts(annee_scolaire: int | None = None) -> int:
    """Filet de sécurité : recale les bulletins dont la personne est déjà venue.

    Le garde-fou sur la session couvre les présences créées par
    l'application ; ce balayage rattrape les autres cas (reprise de données,
    import massif, correction en base) et les séances pointées à l'avance,
    une fois leur jour venu. Il ne remet personne en attente : ce sens-là
    suit une correction de pointage, jamais l'ouverture d'un écran.

    Retourne le nombre de personnes recalées."""
    titulaires = db.session.query(InscriptionAnnuelle.participant_id).filter(
        InscriptionAnnuelle.statut == "en_attente",
        InscriptionAnnuelle.participant_id.isnot(None),
    )
    membres = (
        db.session.query(InscriptionAnnuelleMembre.participant_id)
        .join(InscriptionAnnuelle, InscriptionAnnuelle.id == InscriptionAnnuelleMembre.inscription_id)
        .join(Participant, Participant.id == InscriptionAnnuelleMembre.participant_id)
        .filter(Participant.statut_inscription == STATUT_PARTICIPANT_ATTENTE)
    )
    if annee_scolaire is not None:
        titulaires = titulaires.filter(InscriptionAnnuelle.annee_scolaire == annee_scolaire)
        membres = membres.filter(InscriptionAnnuelle.annee_scolaire == annee_scolaire)

    recales = recaler({pid for (pid,) in [*titulaires, *membres]}, remettre_en_attente=False)
    if recales:
        db.session.commit()
    return recales


def rafraichir_reglements(annee_scolaire: int | None = None) -> int:
    """Recale l'état de règlement des bulletins de l'année (sans rien créer).

    Un versement saisi depuis une fiche participant ne passe pas par ce
    module : ce balayage, joué à l'ouverture de la liste, garantit que la
    colonne « Règlement » y dit la même chose que la fiche."""
    q = InscriptionAnnuelle.query.options(selectinload(InscriptionAnnuelle.membres)).filter(
        InscriptionAnnuelle.statut != "annulee")
    if annee_scolaire is not None:
        q = q.filter(InscriptionAnnuelle.annee_scolaire == annee_scolaire)

    recales, lectures = 0, {}
    for inscription in q.all():
        annee = inscription.annee_scolaire
        if annee not in lectures:
            lectures[annee] = ReglementsDeLAnnee(annee)
        avant = (inscription.reglement_statut, inscription.reglement_du, inscription.reglement_montant)
        resynchroniser_reglement(inscription, lectures[annee])
        if (inscription.reglement_statut, inscription.reglement_du, inscription.reglement_montant) != avant:
            recales += 1
    if recales:
        db.session.commit()
    return recales


installer_garde_fou()


# ---------------------------------------------------------------------------
# Tableau de bord
# ---------------------------------------------------------------------------

def avec_details(requete):
    """Membres, ateliers et disponibilités lus d'un bloc : la liste, la synthèse
    et l'export les affichent pour chaque bulletin."""
    return requete.options(
        selectinload(InscriptionAnnuelle.membres),
        selectinload(InscriptionAnnuelle.ateliers),
        selectinload(InscriptionAnnuelle.disponibilites),
    )


def synthese(annee_scolaire: int, inscriptions: list[InscriptionAnnuelle] | None = None) -> dict:
    """Compteurs de la campagne : où en est-on de la rentrée ?"""
    if inscriptions is None:
        inscriptions = InscriptionAnnuelle.query.filter_by(annee_scolaire=annee_scolaire).all()

    actives = [i for i in inscriptions if i.statut != "annulee"]
    par_statut = {code: 0 for code in STATUTS_INSCRIPTION_ANNUELLE_LABELS}
    par_secteur: dict[str, int] = {}
    par_atelier: dict[str, int] = {}
    par_creneau_benevolat: dict[tuple[str, str], int] = {}

    for inscription in inscriptions:
        par_statut[inscription.statut] = par_statut.get(inscription.statut, 0) + 1
        if inscription.statut == "annulee":
            continue
        secteur = (inscription.secteur_orienteur or "Non précisé").strip() or "Non précisé"
        par_secteur[secteur] = par_secteur.get(secteur, 0) + 1
        for atelier in inscription.ateliers or []:
            par_atelier[atelier.nom] = par_atelier.get(atelier.nom, 0) + 1
        if inscription.benevolat_souhaite:
            for cle in inscription.creneaux_benevolat:
                par_creneau_benevolat[cle] = par_creneau_benevolat.get(cle, 0) + 1

    return {
        "annee_scolaire": annee_scolaire,
        "libelle_annee": libelle_annee_scolaire(annee_scolaire),
        "total": len(inscriptions),
        "actives": len(actives),
        "par_statut": par_statut,
        "sans_fiche": sum(1 for i in actives if not i.participant_id),
        "en_attente": sum(1 for i in actives if i.statut == "en_attente"),
        "a_regler": sum(1 for i in actives if not i.reglement_confirme),
        "regles": sum(1 for i in actives if i.reglement_statut == "complet"),
        "partiels": sum(1 for i in actives if i.reglement_statut == "partiel"),
        "non_regles": sum(1 for i in actives if i.reglement_statut not in ("complet", "partiel")),
        "montant_du": round(sum(float(i.reglement_du or 0) for i in actives), 2),
        "montant_regle": round(sum(float(i.reglement_montant or 0) for i in actives), 2),
        "montant_reste": round(sum(i.reglement_reste for i in actives), 2),
        "familiales": sum(1 for i in actives if i.est_familiale),
        "personnes_couvertes": sum(i.nb_personnes for i in actives),
        "benevoles": sum(1 for i in actives if i.benevolat_souhaite),
        "benevoles_sans_dispo": sum(
            1 for i in actives if i.benevolat_souhaite and (i.benevolat_dispo_inconnue or not i.disponibilites)
        ),
        "par_secteur": dict(sorted(par_secteur.items(), key=lambda kv: (-kv[1], kv[0]))),
        "par_atelier": dict(sorted(par_atelier.items(), key=lambda kv: (-kv[1], kv[0]))),
        "grille_benevolat": [
            {
                "jour": jour,
                "jour_label": JOURS_SEMAINE_LABELS[jour],
                "cellules": [
                    {
                        "demi_journee": demi,
                        "demi_journee_label": DEMI_JOURNEES_LABELS[demi],
                        "nb": par_creneau_benevolat.get((jour, demi), 0),
                    }
                    for demi in DEMI_JOURNEES
                ],
            }
            for jour in JOURS_SEMAINE
        ],
    }


# ---------------------------------------------------------------------------
# Export XLSX
# ---------------------------------------------------------------------------

COLONNES_EXPORT = [
    "Année scolaire", "Date d'inscription", "Statut", "Nom", "Prénom",
    "Date de naissance", "Genre", "Adresse", "Code postal", "Ville",
    "E-mail", "Téléphone", "Secteur qui fait venir",
    "Type d'inscription", "Personnes couvertes", "Membres du foyer", "N° de foyer",
    "Ateliers choisis", "Autres souhaits (champ libre)",
    "Bénévolat souhaité", "Bénévolat — pour quoi faire",
    "Bénévolat — disponibilités", "Bénévolat — ne sait pas encore",
    "Adhésion (€)", "Participation unitaire (€)", "Participation totale (€)",
    "Total dû (€)", "Montant réglé (€)", "Reste dû (€)", "État du règlement",
    "Mode de règlement", "Date de règlement", "Note sur le règlement",
    "Fiche participant", "N° de fiche",
    "1re participation", "Commentaire", "Saisi par", "Saisi le",
]


def _libelle_membre(membre: InscriptionAnnuelleMembre) -> str:
    """« Léa Martin (12/03/2015, fille) » — tout ce qu'on sait, sans les vides."""
    details = []
    if membre.date_naissance:
        details.append(membre.date_naissance.strftime("%d/%m/%Y"))
    if membre.lien_filiation:
        details.append(membre.lien_filiation)
    suffixe = f" ({', '.join(details)})" if details else ""
    return f"{membre.nom_complet}{suffixe}"


def _ligne_export(inscription: InscriptionAnnuelle, utilisateurs: dict[int, str],
                  lectures: ReglementsDeLAnnee | None = None) -> list:
    from app.models import MODES_PAIEMENT_LABELS

    cout = calculer_cout(inscription, lectures=lectures)
    etat = etat_reglement(inscription, lectures)

    return [
        inscription.libelle_annee,
        inscription.date_inscription.isoformat() if inscription.date_inscription else "",
        inscription.statut_label,
        inscription.nom or "",
        inscription.prenom or "",
        inscription.date_naissance.isoformat() if inscription.date_naissance else "",
        # Le libelle et non le code : une colonne « F » dans un tableur
        # remis a un financeur ne veut rien dire.
        _libelle_genre(inscription.genre, inscription.date_naissance, _date_des_ages(inscription.annee_scolaire)),
        inscription.adresse or "",
        inscription.code_postal or "",
        inscription.ville or "",
        inscription.email or "",
        inscription.telephone or "",
        inscription.secteur_orienteur or "",
        inscription.type_inscription_label,
        inscription.nb_personnes,
        " ; ".join(_libelle_membre(m) for m in inscription.membres or []),
        inscription.foyer_id or "",
        " ; ".join(a.nom for a in sorted(inscription.ateliers or [], key=lambda a: a.nom)),
        inscription.ateliers_libre or "",
        "Oui" if inscription.benevolat_souhaite else "Non",
        inscription.benevolat_mission or "",
        inscription.creneaux_benevolat_libelle if inscription.benevolat_souhaite else "",
        "Oui" if inscription.benevolat_dispo_inconnue else "",
        cout["montant_adhesion"],
        cout["montant_participation_unitaire"],
        cout["montant_participation_total"],
        etat["du"],
        etat["regle"],
        etat["reste"],
        etat["libelle"],
        MODES_PAIEMENT_LABELS.get(inscription.reglement_mode or "", inscription.reglement_mode or ""),
        inscription.reglement_date.isoformat() if inscription.reglement_date else "",
        inscription.reglement_commentaire or "",
        "Oui" if inscription.participant_id else "Non",
        inscription.participant_id or "",
        inscription.premiere_participation_le.isoformat() if inscription.premiere_participation_le else "",
        inscription.commentaire or "",
        utilisateurs.get(inscription.created_by_user_id or 0, ""),
        inscription.created_at.strftime("%d/%m/%Y %H:%M") if inscription.created_at else "",
    ]


def _titre_feuille_secteur(secteur: str, titres_utilises: set[str]) -> str:
    """Construit un nom d'onglet Excel valide et unique pour un secteur."""
    import re

    titre = re.sub(r"[\[\]:*?/\\]", " ", secteur or "Sans secteur").strip()
    titre = titre[:31] or "Sans secteur"
    base = titre
    numero = 2
    while titre.casefold() in titres_utilises:
        suffixe = f" ({numero})"
        titre = f"{base[:31 - len(suffixe)]}{suffixe}"
        numero += 1
    titres_utilises.add(titre.casefold())
    return titre


def _configurer_impression(feuille, *, lignes_entete: str | None = None) -> None:
    """Prépare une feuille pour une impression lisible sur une page A4."""
    from openpyxl.utils import get_column_letter

    feuille.sheet_properties.pageSetUpPr.fitToPage = True
    feuille.page_setup.orientation = "landscape"
    feuille.page_setup.paperSize = feuille.PAPERSIZE_A4
    feuille.page_setup.fitToWidth = 1
    feuille.page_setup.fitToHeight = 1
    feuille.print_options.horizontalCentered = True
    feuille.sheet_view.showGridLines = False
    if lignes_entete:
        feuille.print_title_rows = lignes_entete
    if feuille.max_row and feuille.max_column:
        feuille.print_area = (
            f"A1:{get_column_letter(feuille.max_column)}{feuille.max_row}"
        )


def export_xlsx(annee_scolaire: int, inscriptions: list[InscriptionAnnuelle]) -> BytesIO:
    """Classeur complet de la campagne : toutes les données récoltées.

    Le détail nominatif est ventilé dans un onglet par secteur. Il est complété
    par la synthèse de campagne, les foyers et la grille des disponibilités
    bénévolat. Chaque onglet est réglé pour tenir sur une page imprimée."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from app.models import User

    utilisateurs = {u.id: (u.nom or u.email or "") for u in User.query.all()}
    data = synthese(annee_scolaire, inscriptions)
    lectures = ReglementsDeLAnnee(annee_scolaire)

    wb = Workbook()

    # Réserver les titres des feuilles transversales évite qu'un secteur nommé
    # « Synthèse » ou « Foyers » provoque une collision dans le classeur.
    titres_utilises = {titre.casefold() for titre in ("Synthèse", "Foyers", "Bénévolat")}
    inscriptions_par_secteur: dict[str, list[InscriptionAnnuelle]] = {}
    for inscription in inscriptions:
        secteur = (inscription.secteur_orienteur or "").strip() or "Sans secteur"
        inscriptions_par_secteur.setdefault(secteur, []).append(inscription)

    # Un classeur vide doit malgré tout conserver un onglet de détail utile.
    if not inscriptions_par_secteur:
        inscriptions_par_secteur["Sans secteur"] = []

    premiere_feuille = True
    for secteur in sorted(inscriptions_par_secteur, key=str.casefold):
        lignes = inscriptions_par_secteur[secteur]
        if premiere_feuille:
            detail = wb.active
            detail.title = _titre_feuille_secteur(secteur, titres_utilises)
            premiere_feuille = False
        else:
            detail = wb.create_sheet(_titre_feuille_secteur(secteur, titres_utilises))
        detail.append([f"Inscriptions annuelles {data['libelle_annee']} — {secteur}"])
        detail.append([f"{len(lignes)} bulletin(s) — export du {date.today().strftime('%d/%m/%Y')}"])
        detail.append([])
        detail.append(COLONNES_EXPORT)
        for inscription in lignes:
            detail.append(_ligne_export(inscription, utilisateurs, lectures))
        detail.freeze_panes = "A5"
        if lignes:
            detail.auto_filter.ref = (
                f"A4:{get_column_letter(len(COLONNES_EXPORT))}{4 + len(lignes)}"
            )

    resume = wb.create_sheet("Synthèse")
    resume.append([f"Campagne {data['libelle_annee']}"])
    resume.append([])
    resume.append(["Indicateur", "Valeur"])
    for label, valeur in (
        ("Bulletins saisis", data["total"]),
        ("Inscriptions actives (hors annulées)", data["actives"]),
        ("dont inscriptions familiales", data["familiales"]),
        ("Personnes couvertes (participation)", data["personnes_couvertes"]),
        ("Sans fiche participant", data["sans_fiche"]),
        ("En attente de 1re participation", data["en_attente"]),
        ("Intégralement réglées", data["regles"]),
        ("Partiellement réglées", data["partiels"]),
        ("Non réglées", data["non_regles"]),
        ("Total dû (€)", data["montant_du"]),
        ("Total encaissé (€)", data["montant_regle"]),
        ("Reste à encaisser (€)", data["montant_reste"]),
        ("Envies de bénévolat", data["benevoles"]),
        ("Bénévoles sans créneau précisé", data["benevoles_sans_dispo"]),
    ):
        resume.append([label, valeur])

    resume.append([])
    resume.append(["Secteur qui fait venir", "Inscriptions"])
    for label, nb in data["par_secteur"].items():
        resume.append([label, nb])

    resume.append([])
    resume.append(["Atelier souhaité", "Inscriptions"])
    for label, nb in data["par_atelier"].items():
        resume.append([label, nb])

    from app.services.genre import age_au

    ages_au = _date_des_ages(annee_scolaire)
    foyers = wb.create_sheet("Foyers")
    foyers.append([f"Composition des foyers — {data['libelle_annee']}"])
    foyers.append([])
    foyers.append([
        "Inscription", "Type", "N° de foyer", "Personne", "Rôle", "Lien de filiation",
        "Date de naissance", f"Âge au {ages_au:%d/%m/%Y}", "N° de fiche",
    ])
    for inscription in inscriptions:
        if inscription.statut == "annulee":
            continue
        foyers.append([
            inscription.nom_complet, inscription.type_inscription_label,
            inscription.foyer_id or "", inscription.nom_complet, "Inscrit·e principal·e", "",
            inscription.date_naissance.isoformat() if inscription.date_naissance else "",
            "", inscription.participant_id or "",
        ])
        for membre in inscription.membres or []:
            foyers.append([
                inscription.nom_complet, inscription.type_inscription_label,
                inscription.foyer_id or "", membre.nom_complet, "Membre du foyer",
                membre.lien_filiation or "",
                membre.date_naissance.isoformat() if membre.date_naissance else "",
                "" if (age := age_au(membre.date_naissance, ages_au)) is None else age,
                membre.participant_id or "",
            ])

    benevolat = wb.create_sheet("Bénévolat")
    benevolat.append([f"Disponibilités bénévolat — {data['libelle_annee']}"])
    benevolat.append([])
    benevolat.append(["Jour"] + [DEMI_JOURNEES_LABELS[d] for d in DEMI_JOURNEES])
    for ligne in data["grille_benevolat"]:
        benevolat.append([ligne["jour_label"]] + [c["nb"] for c in ligne["cellules"]])
    benevolat.append([])
    benevolat.append(["Personne", "Pour quoi faire", "Disponibilités", "Téléphone", "E-mail"])
    for inscription in inscriptions:
        if not inscription.benevolat_souhaite or inscription.statut == "annulee":
            continue
        benevolat.append([
            inscription.nom_complet,
            inscription.benevolat_mission or "",
            inscription.creneaux_benevolat_libelle,
            inscription.telephone or "",
            inscription.email or "",
        ])

    entete = PatternFill("solid", fgColor="E8EEF9")
    for feuille in wb.worksheets:
        feuille["A1"].font = Font(bold=True, size=13)
        for ligne in feuille.iter_rows():
            for cellule in ligne:
                valeur = cellule.value
                if isinstance(valeur, str) and valeur in (
                    "Indicateur", "Jour", "Personne", "Secteur qui fait venir",
                    "Atelier souhaité", "Année scolaire", "Inscription",
                ):
                    for suivante in feuille[cellule.row]:
                        suivante.font = Font(bold=True)
                        suivante.fill = entete
                        suivante.alignment = Alignment(vertical="center", wrap_text=True)
        for col in range(1, feuille.max_column + 1):
            longueurs = [
                len(str(feuille.cell(row=r, column=col).value or ""))
                for r in range(1, min(feuille.max_row, 400) + 1)
            ]
            feuille.column_dimensions[get_column_letter(col)].width = min(44, max(12, max(longueurs or [0]) + 2))
        _configurer_impression(
            feuille,
            lignes_entete="1:4" if feuille.title not in ("Synthèse", "Foyers", "Bénévolat") else None,
        )

    sortie = BytesIO()
    wb.save(sortie)
    sortie.seek(0)
    return sortie
