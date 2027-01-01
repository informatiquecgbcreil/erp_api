"""Bilan SENACS : pré-calcul des indicateurs du bilan structure.

SENACS (Système d'Échanges National des Centres Sociaux) demande chaque
année une photographie chiffrée de la structure. Ce service calcule
automatiquement ce que les données de l'application permettent de
produire, en respectant les règles de l'enquête :

- participants UNIQUES sans double comptage entre secteurs (le piège
  n°1 du SENACS : l'annuaire unique de l'application dédoublonne
  nativement),
- participations cumulées (présences),
- répartition par les 8 tranches d'âge SENACS, âge au 31/12 de l'année,
- genre, quartiers (quartiers distingués / QPV suivis / autre QPV /
  hors QPV, selon le territoire réglé pour le centre),
- tableau actions/séances par atelier (séances réalisées, heures face
  public, participants uniques, participations),
- partenaires recensés.

Les volets complémentaires respectent les modules actifs et les droits du compte.
"""
from datetime import date

from sqlalchemy import extract, or_

from app.extensions import db
from app.services.presences_comptees import seance_tenue, venue_reelle
from app.models import (
    Participant,
    Partenaire,
    PresenceActivite,
    SessionActivite,
)

# Tranches d'âge officielles SENACS (âge au 31 décembre de l'année).
TRANCHES_AGE = [
    ("0-6 ans", 0, 6),
    ("7-10 ans", 7, 10),
    ("11-14 ans", 11, 14),
    ("15-17 ans", 15, 17),
    ("18-25 ans", 18, 25),
    ("26-59 ans", 26, 59),
    ("60-74 ans", 60, 74),
    ("75 ans et plus", 75, 999),
]
NON_RENSEIGNE = "Non renseigné"


def _date_effective_session():
    """Date métier de la séance : rdv_date (individuel) sinon date_session
    (collectif) — même convention que le reste de l'application."""
    return db.func.coalesce(SessionActivite.rdv_date, SessionActivite.date_session)


def annees_disponibles() -> list[int]:
    """Années pour lesquelles il existe des sessions datées (collectives OU
    individuelles : on regarde la date effective, pas seulement date_session)."""
    eff = _date_effective_session()
    lignes = (
        db.session.query(extract("year", eff))
        .filter(eff.isnot(None))
        .distinct()
        .all()
    )
    annees = sorted({int(a) for (a,) in lignes if a}, reverse=True)
    return annees or [date.today().year - 1]


def _venues_annee(annee: int, *colonnes):
    """Requête des venues de l'année, sur les seules colonnes demandées.

    Date effective de la séance (rdv_date pour l'individuel, date_session
    pour le collectif), et seulement à défaut de toute date la date
    d'enregistrement de la présence. Venues réelles de séances tenues : ni
    absence excusée, ni séance annulée, ni séance encore à venir.

    On ne charge JAMAIS les objets présence : sur une année réelle (100 000
    présences) cela coûtait une requête par présence et 10 secondes.
    """
    eff = _date_effective_session()
    return (
        db.session.query(*colonnes)
        .select_from(PresenceActivite)
        .join(SessionActivite, PresenceActivite.session_id == SessionActivite.id)
        .filter(SessionActivite.is_deleted.is_(False))
        .filter(venue_reelle())
        .filter(seance_tenue())
        .filter(
            or_(
                extract("year", eff) == annee,
                eff.is_(None) & (extract("year", PresenceActivite.created_at) == annee),
            )
        )
    )


def annee_avec_presences(annee: int) -> bool:
    """Le centre a-t-il noté au moins une venue cette année-là ?"""
    return _venues_annee(annee, PresenceActivite.id).first() is not None


def _age_au_31_decembre(naissance: date | None, annee: int) -> int | None:
    if not naissance:
        return None
    return max(0, annee - naissance.year)


def _tranche_age(age: int | None) -> str:
    if age is None:
        return NON_RENSEIGNE
    for libelle, mini, maxi in TRANCHES_AGE:
        if mini <= age <= maxi:
            return libelle
    return NON_RENSEIGNE


def quartier_en_qpv(quartier, terr) -> bool:
    """Ce quartier est-il connu comme prioritaire (champ, case, nom ou réglage) ?"""
    from app.services.recherche_texte import sans_accent

    return bool((quartier.qpv or "").strip()) or bool(quartier.is_qpv) \
        or "qpv" in (sans_accent(quartier.nom) or "") or terr.nomme_un_qpv(quartier.nom, quartier.ville)


#: Affiché partout où l'on remet la répartition QPV / hors QPV.
QPV_A_DECLARER = (
    "Aucun quartier prioritaire (QPV) n'est déclaré dans l'application : des habitants de ces "
    "quartiers sont peut-être comptés « Hors QPV ». Vérifiez la liste des quartiers avant d'envoyer ce bilan."
)


def qpv_a_declarer(terr=None) -> bool:
    """Personne n'a dit quels quartiers sont prioritaires, ni qu'il n'y en a pas.

    « Hors QPV » est alors une réponse par défaut, pas une information : le
    bilan annonçait zéro habitant de QPV à la CAF sans que rien ne prévienne.
    """
    from app.models import Quartier
    from app.services.territoire import territoire

    terr = terr or territoire()
    return not terr.sans_qpv and not any(quartier_en_qpv(q, terr) for q in Quartier.query.all())


def villes_avec_qpv(terr=None) -> set[str]:
    """Villes (sans accents, en minuscules) qui ont au moins un quartier QPV.

    Dans ces villes, un habitant sans quartier renseigné peut habiter le QPV :
    le ranger « Hors QPV » sous-estimait la part QPV (une grande partie de
    Creil est en QPV, et le quartier reste facultatif au kiosque).
    """
    from app.models import Quartier
    from app.services.recherche_texte import sans_accent
    from app.services.territoire import territoire

    terr = terr or territoire()
    villes = set()
    for q in Quartier.query.all():
        if quartier_en_qpv(q, terr) and (q.ville or "").strip():
            villes.add((sans_accent(q.ville) or "").strip())
    return villes


def _bucket_quartier(p: Participant, villes_qpv: set[str] | None = None, terr=None) -> str:
    """Ligne du tableau SENACS : quartiers distingués / QPV suivis / autre QPV / hors QPV.

    Le territoire (Administration > Identité) dit quels QPV ont leur propre
    ligne — zéro, un ou plusieurs — et quels quartiers sont distingués à
    l'intérieur de leur QPV (à Creil : le Rouher, aux Hauts de Creil). Tout
    autre QPV tombe dans « Autre QPV » (« QPV » quand aucun n'est suivi).

    Lit d'abord le CHAMP ``qpv`` du quartier. Avant qu'il existe, cette
    fonction cherchait les noms dans le NOM du quartier — ce qui obligeait
    à coder l'appartenance dans le nom (« Cavée de Senlis (QPV Hauts de
    Creil) ») et rangeait dans « Hors QPV » tout quartier nommé simplement
    « Cavée de Senlis ».

    La lecture du nom reste en second recours, pour les quartiers d'une
    base pas encore reprise.
    """
    from app.services.recherche_texte import sans_accent
    from app.services.territoire import territoire

    terr = terr or territoire()
    quartier = p.quartier
    if quartier is None:
        ville = (sans_accent(p.ville) or "").strip()
        if not ville:
            return NON_RENSEIGNE
        if villes_qpv is None:
            villes_qpv = villes_avec_qpv(terr)
        # Ville qui compte un QPV : sans quartier, on ne sait pas.
        return NON_RENSEIGNE if ville in villes_qpv else "Hors QPV"

    nom = sans_accent(quartier.nom) or ""
    qpv = (getattr(quartier, "qpv", None) or "").strip()

    distingue = terr.quartier_distingue(quartier.nom, quartier.ville)
    if distingue:
        return distingue
    if qpv:
        return terr.qpv_suivi(qpv) or terr.libelle_autre_qpv

    # Repli sur le nom, pour une base dont les quartiers n'ont pas encore
    # reçu leur QPV.
    suivi = terr.qpv_suivi_dans_le_nom(quartier.nom)
    if suivi:
        return suivi
    if getattr(quartier, "is_qpv", False) or "qpv" in nom:
        return terr.libelle_autre_qpv
    if ((quartier.ville or "") or (p.ville or "")).strip():
        return "Hors QPV"
    return NON_RENSEIGNE


def provenance(p: Participant, villes_qpv: set[str] | None = None, terr=None) -> str:
    """Colonne « provenance » du Magatomatique pour un habitant.

    Mêmes règles que le bilan SENACS (:func:`_bucket_quartier`), la ligne
    « Hors QPV » étant coupée en deux : la ville siège (« Creil hors QPV »)
    et les autres communes (« Hors Creil »). Ce découpage remplace « Bas de
    Creil », qui voulait dire « Creil hors QPV » jusqu'à ce qu'un QPV
    s'ouvre dans le Bas de Creil, et « Autres », qui mélangeait des QPV, des
    quartiers de Creil et d'autres communes.
    """
    from app.services.territoire import PROVENANCE_INCONNUE, territoire

    terr = terr or territoire()
    ligne = _bucket_quartier(p, villes_qpv, terr)
    if ligne == NON_RENSEIGNE:
        return PROVENANCE_INCONNUE
    if ligne != "Hors QPV":
        return ligne
    if not terr.ville_siege:
        return terr.libelle_ville_hors_qpv
    quartier = p.quartier
    ville = quartier.ville if quartier is not None and (quartier.ville or "").strip() else p.ville
    return terr.libelle_ville_hors_qpv if terr.habite_ville_siege(ville) else terr.libelle_hors_ville


def publics_annee(annee: int) -> dict:
    """Indicateurs « publics » SENACS pour l'année (tableau 6.1)."""
    from sqlalchemy.orm import joinedload

    participations = int(_venues_annee(annee, db.func.count(PresenceActivite.id)).scalar() or 0)
    ids = _venues_annee(annee, PresenceActivite.participant_id).distinct().subquery()
    participants: dict[int, Participant] = {
        p.id: p
        for p in Participant.query.options(joinedload(Participant.quartier))
        .filter(Participant.id.in_(db.select(ids.c.participant_id)))
        .all()
    }

    from app.services.genre import libelle_participant, ordre_pluriels

    # Le 31 décembre : convention SENACS pour l'âge, et donc aussi pour
    # décider entre « fille » et « femme ». Un bilan retiré deux ans plus
    # tard doit rendre exactement les mêmes chiffres.
    reference = date(annee, 12, 31)

    ages = {libelle: 0 for libelle, _, _ in TRANCHES_AGE}
    ages[NON_RENSEIGNE] = 0
    # Colonnes figées et ordonnées : l'export comptait auparavant les mots
    # BRUTS de la base, si bien qu'une fiche « F », une fiche « Femme » et
    # une fiche « FEMME » produisaient trois lignes distinctes dans le
    # tableau remis au financeur.
    genres = {libelle: 0 for libelle in ordre_pluriels()}
    quartiers: dict[str, int] = {}
    from app.services.territoire import territoire

    terr = territoire()
    villes_qpv = villes_avec_qpv(terr)
    for p in participants.values():
        ages[_tranche_age(p.age_au(reference))] += 1
        mot = libelle_participant(p, reference, pluriel=True)
        genres[mot] = genres.get(mot, 0) + 1
        bucket = _bucket_quartier(p, villes_qpv, terr)
        quartiers[bucket] = quartiers.get(bucket, 0) + 1

    return {
        "annee": annee,
        "participants_uniques": len(participants),
        "participations": participations,
        "ages": ages,
        "genres": genres,
        "quartiers": dict(sorted(quartiers.items())),
        "qpv_a_declarer": bool(quartiers.get("Hors QPV")) and qpv_a_declarer(terr),
    }


def _duree_heures(session: SessionActivite) -> float | None:
    if session.duree_minutes:
        return round(session.duree_minutes / 60.0, 2)
    # Collectif : heure_debut/heure_fin ; individuel : rdv_debut/rdv_fin.
    debut = (session.heure_debut or session.rdv_debut or "").strip()
    fin = (session.heure_fin or session.rdv_fin or "").strip()
    try:
        h1, m1 = (int(x) for x in debut.split(":"))
        h2, m2 = (int(x) for x in fin.split(":"))
        minutes = (h2 * 60 + m2) - (h1 * 60 + m1)
        return round(minutes / 60.0, 2) if minutes > 0 else None
    except (ValueError, AttributeError):
        return None


def tableau_actions(annee: int) -> list[dict]:
    """Tableau actions/séances par atelier (tableau 6.2)."""
    from app.models import AtelierActivite

    venues = _venues_annee(annee, SessionActivite.id, PresenceActivite.participant_id).all()
    session_ids = {sid for sid, _pid in venues}
    sessions = {}
    if session_ids:
        colonnes = (SessionActivite.id, SessionActivite.atelier_id, SessionActivite.duree_minutes,
                    SessionActivite.heure_debut, SessionActivite.heure_fin,
                    SessionActivite.rdv_debut, SessionActivite.rdv_fin)
        sessions = {row.id: row for row in db.session.query(*colonnes)
                    .filter(SessionActivite.id.in_(session_ids)).all()}
    ateliers = {a.id: a for a in AtelierActivite.query.filter(
        AtelierActivite.id.in_({s.atelier_id for s in sessions.values()})).all()} if sessions else {}

    par_atelier: dict[int, dict] = {}
    sessions_vues: set[int] = set()
    for session_id, participant_id in venues:
        session = sessions.get(session_id)
        atelier = ateliers.get(session.atelier_id) if session is not None else None
        if atelier is None:
            continue
        ligne = par_atelier.setdefault(
            atelier.id,
            {
                "atelier": atelier.nom,
                "secteur": atelier.secteur,
                "seances": 0,
                "heures_face_public": 0.0,
                "heures_inconnues": 0,
                "participants_uniques": set(),
                "participations": 0,
            },
        )
        ligne["participations"] += 1
        if participant_id:
            ligne["participants_uniques"].add(participant_id)
        if session_id not in sessions_vues:
            sessions_vues.add(session_id)
            ligne["seances"] += 1
            heures = _duree_heures(session)
            if heures is None:
                ligne["heures_inconnues"] += 1
            else:
                ligne["heures_face_public"] += heures

    lignes = []
    for ligne in par_atelier.values():
        ligne["participants_uniques"] = len(ligne["participants_uniques"])
        ligne["heures_face_public"] = round(ligne["heures_face_public"], 1)
        lignes.append(ligne)
    lignes.sort(key=lambda l: (l["secteur"] or "", l["atelier"] or ""))
    return lignes


def section_allowed(key, permission):
    from flask import has_request_context
    from app.services.modules import module_enabled
    from app.rbac import can
    return module_enabled(key) and (not has_request_context() or can(permission))


def partenaires_recenses() -> list[dict]:
    """Base du tableau partenariats (6.4) : la nature et le rôle restent à qualifier."""
    partenaires = Partenaire.query.order_by(Partenaire.nom.asc()).all() if section_allowed("partenaires", "partenaires:view") else []
    return [
        {
            "nom": pa.nom,
            "territoire": (pa.territoire_couvert or "").strip(),
            "description": (pa.description or "").strip(),
        }
        for pa in partenaires
    ]


# ---------------------------------------------------------------------
# Export XLSX (tableaux de consolidation)
# ---------------------------------------------------------------------

def construire_export_senacs(annee: int):
    """Classeur Excel calqué sur les tableaux de consolidation du guide."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    wb.remove(wb.active)

    def feuille(titre, entetes, lignes):
        sections = {"Partenariats": ("partenaires", "partenaires:view"), "Emplois": ("rh", "rh:view"), "Finances": ("finances", "subventions:view")}
        if titre in sections and not section_allowed(*sections[titre]):
            return None
        ws = wb.create_sheet(title=titre[:31])
        ws.append(entetes)
        for cellule in ws[1]:
            cellule.font = Font(bold=True)
        for ligne in lignes:
            ws.append(["" if v is None else v for v in ligne])
        for idx, entete in enumerate(entetes, start=1):
            largeur = max([len(str(entete))] + [len(str(l[idx - 1] or "")) for l in lignes] or [10])
            ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = min(max(largeur + 2, 12), 55)
        return ws

    publics = publics_annee(annee)

    lignes_global = [
        ["Année des données", annee],
        ["Participants uniques (actions/projets/services, sans double comptage)", publics["participants_uniques"]],
        ["Participations cumulées (présences)", publics["participations"]],
        ["", ""],
        ["Répartition par âge (au 31/12)", ""],
    ]
    for libelle, _, _ in TRANCHES_AGE:
        lignes_global.append([f"  {libelle}", publics["ages"][libelle]])
    lignes_global.append([f"  {NON_RENSEIGNE}", publics["ages"][NON_RENSEIGNE]])
    lignes_global.append(["", ""])
    lignes_global.append(["Répartition par genre", ""])
    for genre, nombre in publics["genres"].items():
        lignes_global.append([f"  {genre}", nombre])
    lignes_global.append(["", ""])
    lignes_global.append(["Répartition par quartier", ""])
    for quartier, nombre in publics["quartiers"].items():
        lignes_global.append([f"  {quartier}", nombre])
    if publics["qpv_a_declarer"]:
        lignes_global.append([f"À VÉRIFIER : {QPV_A_DECLARER}", ""])
    feuille("Public global", ["Indicateur", "Valeur"], lignes_global)

    feuille(
        "Actions séances",
        ["Action / atelier", "Secteur porteur", "Séances réalisées", "Heures face public",
         "Séances sans durée connue", "Participants uniques", "Participations cumulées"],
        [[l["atelier"], l["secteur"], l["seances"], l["heures_face_public"],
          l["heures_inconnues"], l["participants_uniques"], l["participations"]]
         for l in tableau_actions(annee)],
    )

    feuille(
        "Partenariats",
        ["Partenaire", "Territoire couvert", "Description",
         "Nature (à qualifier : formalisé / non formalisé)", "Rôle (à qualifier)"],
        [[p["nom"], p["territoire"], p["description"], "", ""] for p in partenaires_recenses()],
    )

    benevolat = benevolat_annee(annee)
    lignes_benevolat = [
        ["Bénévoles actifs (avec heures saisies)", benevolat["nb_actifs"]],
        ["Bénévoles déclarés (fiches marquées)", benevolat["nb_declares"]],
        ["Heures de bénévolat", benevolat["total_heures"]],
        ["Taux horaire de valorisation (€)", benevolat["taux_horaire"]],
        ["Valorisation (contributions volontaires, €)", benevolat["valorisation"]],
        ["", ""],
        ["Heures par mission", ""],
    ] + [[f"  {mission}", heures] for mission, heures in benevolat["par_mission"].items()]
    feuille("Bénévolat", ["Indicateur", "Valeur"], lignes_benevolat)

    emplois = emplois_annee(annee)
    lignes_emplois = [
        [s.poste or "Salarié·e", s.contrat_label, s.etp, "Module RH"]
        for s in emplois["rh_salaries"]
    ] + [
        [p.intitule, p.contrat_label, p.etp, p.commentaire or "Saisie manuelle"]
        for p in emplois["postes"]
    ]
    lignes_emplois.append(["", "", "", ""])
    lignes_emplois.append(["TOTAL", f"{emplois['nb_rh'] + emplois['nb_postes']} poste(s)", emplois["etp_global"], ""])
    for contrat, d in emplois["par_contrat"].items():
        lignes_emplois.append([f"  dont {contrat}", d["nb"], d["etp"], ""])
    feuille("Emplois", ["Fonction", "Contrat", "ETP", "Source / commentaire"], lignes_emplois)

    finances = finances_annee(annee)
    lignes_finances = [
        ["Produits — subventions par financeur", "", ""],
    ] + [
        [f"  {financeur}", d["attribue"], d["recu"]]
        for financeur, d in finances["par_financeur"].items()
    ] + [
        ["TOTAL subventions", finances["total_attribue"], finances["total_recu"]],
        ["", "", ""],
        ["Charges réalisées (lignes budgétaires des subventions)", finances["total_charges_reelles"], ""],
        ["Masse salariale (module RH, brut chargé)", finances["masse_salariale"], ""],
        ["Valorisation du bénévolat (compte 87)", finances["valorisation_benevolat"], ""],
    ]
    feuille("Finances", ["Poste", "Attribué (€)", "Reçu (€)"], lignes_finances)

    evenementiel = evenementiel_annee(annee)
    feuille(
        "Événementiel",
        ["Indicateur", "Valeur"],
        [
            ["Événements réalisés (séances marquées « événement »)", evenementiel["nb_evenements"]],
            ["Participations aux événements", evenementiel["participations"]],
            ["Participants uniques aux événements", evenementiel["participants_uniques"]],
        ],
    )

    feuille(
        "Mode d'emploi",
        ["À savoir"],
        [
            ["Ce fichier pré-remplit les tableaux de consolidation SENACS à partir des données de l'application."],
            ["Les participants uniques sont dédoublonnés entre secteurs : une personne inscrite dans plusieurs ateliers compte une seule fois."],
            ["Seules les venues réelles comptent : les absences excusées, les séances annulées et les séances encore à venir sont exclues."],
            ["Quartier : un habitant d'une ville qui compte un QPV, sans quartier renseigné, est classé « Non renseigné » (et non « Hors QPV »)."],
            ["Bénévolat : onglet alimenté par la page Ressources -> Bénévolat (heures saisies, valorisation au taux configuré)."],
            ["Emplois : onglet alimenté par les postes déclarés sur la page Bilan SENACS (fonction, contrat, ETP)."],
            ["Finances : produits par financeur et charges réalisées issus des subventions de l'exercice ; à rapprocher de la comptabilité officielle."],
            ["Événementiel : séances cochées « événement » à la création ou depuis la correction de séance."],
            ["Les publics des partenaires hébergés restent à estimer à part, sans les mélanger."],
            ["La colonne 'Séances sans durée connue' signale les heures face public sous-évaluées : renseignez les horaires des séances pour fiabiliser le chiffre."],
            ["Le hors les murs (aller-vers) et les liens à distance relèvent d'un suivi spécifique non couvert ici."],
            ["La saisie officielle se fait sur senacs.fr ; en cas de doute, consultez vos référents CAF / fédération."],
        ],
    )

    return wb


# ---------------------------------------------------------------------------
# Volets complémentaires : bénévolat, emplois, finances, événementiel
# ---------------------------------------------------------------------------

def benevolat_annee(annee: int) -> dict:
    """Onglet « vitalité démocratique » : bénévoles, heures, valorisation."""
    from app.services.benevolat import stats_annee
    stats = stats_annee(annee)
    return {
        "nb_actifs": stats["nb_actifs"],
        "nb_declares": stats["nb_declares"],
        "total_heures": stats["total_heures"],
        "taux_horaire": stats["taux_horaire"],
        "valorisation": stats["valorisation"],
        "par_mission": stats["par_mission"],
    }


def emplois_annee(annee: int) -> dict:
    """Onglet « emplois » : salariés du module RH actifs sur l'exercice
    + postes complémentaires saisis à la main, avec totaux consolidés."""
    from app.models import SenacsEmploi, Salarie

    if not section_allowed("rh", "rh:view"):
        return dict(postes=[], nb_postes=0, total_etp=0, rh_salaries=[], nb_rh=0,
                    rh_etp=0, masse_salariale=0, etp_global=0, par_contrat={})

    postes = (SenacsEmploi.query.filter_by(annee=annee)
              .order_by(SenacsEmploi.intitule.asc()).all())
    rh_salaries = [s for s in Salarie.query.order_by(Salarie.nom.asc()).all()
                   if s.actif_sur(annee)]

    par_contrat: dict[str, dict] = {}
    for p in postes:
        d = par_contrat.setdefault(p.contrat_label, {"nb": 0, "etp": 0.0})
        d["nb"] += 1
        d["etp"] = round(d["etp"] + float(p.etp or 0), 2)
    for s in rh_salaries:
        d = par_contrat.setdefault(s.contrat_label, {"nb": 0, "etp": 0.0})
        d["nb"] += 1
        d["etp"] = round(d["etp"] + float(s.etp or 0), 2)

    total_etp_manuel = round(sum(float(p.etp or 0) for p in postes), 2)
    rh_etp = round(sum(float(s.etp or 0) for s in rh_salaries), 2)
    return {
        "postes": postes,
        "nb_postes": len(postes),
        "total_etp": total_etp_manuel,
        "rh_salaries": rh_salaries,
        "nb_rh": len(rh_salaries),
        "rh_etp": rh_etp,
        "masse_salariale": round(sum(float(s.salaire_brut_charge or 0) for s in rh_salaries), 2),
        "etp_global": round(total_etp_manuel + rh_etp, 2),
        "par_contrat": par_contrat,
    }


def finances_annee(annee: int) -> dict:
    """Onglet « finances » : produits par financeur et charges réalisées,
    à partir des subventions de l'exercice + valorisation du bénévolat."""
    from app.models import Subvention

    if not section_allowed("finances", "subventions:view"):
        return dict(par_financeur={}, total_attribue=0, total_recu=0,
                    total_charges_reelles=0, valorisation_benevolat=0, masse_salariale=0)

    from flask import has_request_context
    from flask_login import current_user
    from app.rbac import can
    query = Subvention.query.filter_by(est_archive=False, annee_exercice=annee)
    if has_request_context() and not can("scope:all_secteurs"):
        secteur = current_user.secteur_assigne
        query = query.filter(Subvention.secteur == secteur) if secteur else query.filter(False)
    subs = query.all()
    par_financeur: dict[str, dict] = {}
    total_charges_reelles = 0.0
    for s in subs:
        fin = (s.financeur or "").strip() or "— Non renseigné —"
        d = par_financeur.setdefault(fin, {"attribue": 0.0, "recu": 0.0, "nb": 0})
        d["attribue"] = round(d["attribue"] + float(s.montant_attribue or 0), 2)
        d["recu"] = round(d["recu"] + float(s.montant_recu or 0), 2)
        d["nb"] += 1
        total_charges_reelles += float(s.total_reel_lignes or 0)

    benevolat = benevolat_annee(annee)
    emplois = emplois_annee(annee)
    return {
        "par_financeur": dict(sorted(par_financeur.items(), key=lambda kv: -kv[1]["attribue"])),
        "total_attribue": round(sum(d["attribue"] for d in par_financeur.values()), 2),
        "total_recu": round(sum(d["recu"] for d in par_financeur.values()), 2),
        "total_charges_reelles": round(total_charges_reelles, 2),
        "valorisation_benevolat": benevolat["valorisation"],
        "masse_salariale": emplois["masse_salariale"],
    }


def evenementiel_annee(annee: int) -> dict:
    """Volet événementiel : séances marquées « événement » sur l'année."""
    eff = _date_effective_session()
    sessions = (SessionActivite.query
                .filter(SessionActivite.is_deleted.is_(False))
                .filter(SessionActivite.est_evenement.is_(True))
                .filter(seance_tenue())
                .filter(eff >= date(annee, 1, 1), eff <= date(annee, 12, 31))
                .all())
    ids = [s.id for s in sessions]
    participations = 0
    uniques = 0
    if ids:
        participations = (db.session.query(db.func.count(PresenceActivite.id))
                          .filter(PresenceActivite.session_id.in_(ids), venue_reelle()).scalar() or 0)
        uniques = (db.session.query(db.func.count(db.distinct(PresenceActivite.participant_id)))
                   .filter(PresenceActivite.session_id.in_(ids), venue_reelle()).scalar() or 0)
    return {
        "nb_evenements": len(sessions),
        "participations": int(participations),
        "participants_uniques": int(uniques),
        "sessions": sessions,
    }
