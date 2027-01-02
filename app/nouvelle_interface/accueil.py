"""« Aujourd'hui » : les séances du jour, ce qui reste à finir, quatre chiffres.

Rien n'est recalculé à part : les séances suivent la portée de l'émargement
(``seances_du_secteur``), les chiffres celle des statistiques
(``statsimpact.engine``) et ce qui compte comme une venue
(``presences_comptees``). Deux écrans ne doivent pas se contredire.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from flask import current_app, url_for
from flask_login import current_user
from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import (
    AtelierActivite, Espace, InscriptionActivite, Participant, PresenceActivite, SessionActivite, Subvention, SuiviRappel,
)
from app.nouvelle_interface import menu
from app.rbac import can
from app.services.access_scope import own_sector, seances_du_secteur
from app.services.poste_travail import JOURS_FR, MOIS_FR
from app.services.presences_comptees import date_seance, seance_non_annulee, seance_tenue, venue_reelle
from app.statsimpact.engine import _apply_common_filters, _parse_time_minutes, _resolve_secteur_scope, normalize_filters

#: Métiers dont la journée ne se règle pas séance par séance.
SANS_SEANCES = {"direction", "directrice", "finance", "admin_tech"}
EN_LETTRES = ("zéro", "une", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix")
MAX_A_FINIR = 6
MAX_PRENOMS = 12


# --------------------------------------------------------------------- mots

def jour_mois(jour: date) -> str:
    return f"{'1er' if jour.day == 1 else jour.day} {MOIS_FR[jour.month - 1]}"


def jour_en_toutes_lettres(jour: date) -> str:
    return f"{JOURS_FR[jour.weekday()]} {jour_mois(jour)}"


def heure(minutes: int) -> str:
    return f"{minutes // 60} h" + (f" {minutes % 60:02d}" if minutes % 60 else "")


def compter(n: int, singulier: str, pluriel: str | None = None) -> str:
    """« trois séances » : en lettres jusqu'à dix (mots féminins), puis en chiffres."""
    nombre = EN_LETTRES[n] if 0 < n <= 10 else str(n)
    return f"{nombre} {singulier if n == 1 else (pluriel or singulier + 's')}"


def _majuscule(texte: str) -> str:
    return texte[:1].upper() + texte[1:]


def _sans_casser(calcul, defaut):
    """Un bloc en panne disparaît : l'accueil, lui, s'affiche toujours."""
    try:
        return calcul()
    except Exception:  # noqa: BLE001
        current_app.logger.warning("Accueil : bloc indisponible (%s)", calcul.__name__, exc_info=True)
        # PostgreSQL refuse toute requête après une erreur, jusqu'au retour arrière.
        db.session.rollback()
        return defaut


# ------------------------------------------------------------------ séances

def _seances(*filtres):
    return (
        SessionActivite.query
        .join(AtelierActivite, AtelierActivite.id == SessionActivite.atelier_id)
        .options(joinedload(SessionActivite.atelier))
        .filter(SessionActivite.is_deleted.is_(False), AtelierActivite.is_deleted.is_(False),
                seance_non_annulee(), seances_du_secteur(), *filtres)
    )


def _attendus(seances) -> dict[int, set[int]]:
    """Inscrits à la séance, plus inscrits à l'atelier entier (même règle que l'appel)."""
    attendus = {s.id: set() for s in seances}
    if not seances:
        return attendus
    lignes = db.session.query(
        InscriptionActivite.atelier_id, InscriptionActivite.session_id, InscriptionActivite.participant_id,
    ).filter(InscriptionActivite.atelier_id.in_({s.atelier_id for s in seances}),
             InscriptionActivite.statut == "inscrit").all()
    for atelier_id, session_id, participant_id in lignes:
        for s in seances:
            if s.atelier_id == atelier_id and session_id in (None, s.id):
                attendus[s.id].add(participant_id)
    return attendus


def _salles(seances) -> dict[int, str]:
    ids = {s.espace_id for s in seances if s.espace_id}
    return dict(db.session.query(Espace.id, Espace.nom).filter(Espace.id.in_(ids)).all()) if ids else {}


def _fiche_seance(s, attendus: set[int], salles: dict[int, str]) -> dict:
    debut = _parse_time_minutes(s.rdv_debut or s.heure_debut)
    fin = _parse_time_minutes(s.rdv_fin or s.heure_fin)
    if debut is not None and (fin is None or fin <= debut):
        fin = min(debut + int(s.duree_minutes or s.atelier.duree_defaut_minutes or 60), 24 * 60)
    horaire = f"{heure(debut)} à {heure(fin)}" if debut is not None else (s.creneau_source or "")
    return {
        "id": s.id, "nom": s.atelier.nom, "salle": salles.get(s.espace_id, ""),
        "debut": debut, "fin": fin, "horaire": horaire, "attendus": attendus,
        "personnes": compter(len(attendus), "personne") if attendus else "",
        "lien": url_for("activite.emargement", session_id=s.id),
    }


def frise(seances: list[dict], maintenant: int) -> dict | None:
    """Place chaque séance sur la journée ; celles qui se chevauchent s'empilent."""
    datees = [s for s in seances if s["debut"] is not None]
    if not datees:
        return None
    de = min(9, min(s["debut"] for s in datees) // 60)
    # Une séance d'une demi-heure garde la place de son nom : une heure au moins.
    fins = [max(s["fin"], s["debut"] + 60) for s in datees]
    a = min(24, max(18, math.ceil(max(fins) / 60)))
    duree = (a - de) * 60
    lignes: list[int] = []  # fin de la dernière séance de chaque ligne
    for s, fin_visible in zip(datees, fins):
        rang = next((i for i, fin in enumerate(lignes) if fin <= s["debut"]), len(lignes))
        lignes[rang:rang + 1] = [fin_visible]
        s["rang"] = rang
        s["gauche"] = round((s["debut"] - de * 60) / duree * 100, 2)
        s["largeur"] = round((min(fin_visible, a * 60) - s["debut"]) / duree * 100, 2)
    repere = round((maintenant - de * 60) / duree * 100, 2)
    return {"heures": [f"{h} h" for h in range(de, a)], "lignes": len(lignes),
            "repere": repere if 0 <= repere <= 100 else None}


def _delai(s: dict, maintenant: int) -> str:
    if s["debut"] is None:
        return "Aujourd'hui"
    ecart = s["debut"] - maintenant
    if ecart <= 0:
        return "En ce moment"
    if ecart < 60:
        return f"Dans {ecart} minute{'s' if ecart > 1 else ''}"
    return f"Aujourd'hui à {heure(s['debut'])}"


def _qui_vient(attendus: set[int]) -> dict:
    """Les prénoms attendus, et qui vient pour la première fois."""
    if not attendus or not (can("participants:view") or can("participants:view_all")):
        return {"prenoms": [], "reste": 0, "nouveaux": []}
    personnes = (Participant.query.filter(Participant.id.in_(attendus))
                 .order_by(Participant.prenom, Participant.nom).all())
    connus = {pid for (pid,) in db.session.query(PresenceActivite.participant_id)
              .join(SessionActivite, SessionActivite.id == PresenceActivite.session_id)
              .filter(PresenceActivite.participant_id.in_(attendus), venue_reelle(),
                      SessionActivite.is_deleted.is_(False)).distinct()}
    noms = [(p.prenom or p.nom or "").strip() for p in personnes]
    return {"prenoms": noms[:MAX_PRENOMS], "reste": max(0, len(noms) - MAX_PRENOMS),
            "nouveaux": [n for p, n in zip(personnes, noms) if p.id not in connus][:3]}


def journee(aujourd_hui: date, maintenant: int) -> dict:
    brutes = _seances(date_seance() == aujourd_hui).all()
    attendus, salles = _attendus(brutes), _salles(brutes)
    seances = sorted((_fiche_seance(s, attendus[s.id], salles) for s in brutes),
                     key=lambda s: (s["debut"] is None, s["debut"] or 0, s["nom"]))
    prochaine = next((s for s in seances if s["debut"] is None or s["fin"] > maintenant), None)
    if prochaine:
        prochaine["quand"], prochaine["jour_meme"] = _delai(prochaine, maintenant), True
    else:
        suivante = _seances(date_seance() > aujourd_hui, date_seance() <= aujourd_hui + timedelta(days=60)).order_by(
            date_seance(), SessionActivite.heure_debut, SessionActivite.id).first()
        if suivante:
            prochaine = _fiche_seance(suivante, _attendus([suivante])[suivante.id], _salles([suivante]))
            prochaine["quand"] = _majuscule(jour_en_toutes_lettres(suivante.rdv_date or suivante.date_session))
            prochaine["jour_meme"] = False
    if prochaine:
        prochaine.update(_qui_vient(prochaine["attendus"]))
    total = len(set().union(*(s["attendus"] for s in seances))) if seances else 0
    phrase = "Aucune séance aujourd'hui."
    if seances:
        phrase = _majuscule(compter(len(seances), "séance"))
        phrase += f", {compter(total, 'personne attendue', 'personnes attendues')}." if total else "."
    return {"seances": seances, "frise": frise(seances, maintenant), "prochaine": prochaine, "phrase": phrase}


# ------------------------------------------------------------------ à finir

def _demandes_equipe() -> list[dict]:
    from app.services.modules import module_enabled
    from app.services.poste_travail import _ctx_demandes_equipe

    if not module_enabled("rh") or not (can("recup:transmettre") or can("recup:decider")):
        return []
    n = _ctx_demandes_equipe(current_user)["count"]
    if not n:
        return []
    return [{"titre": _majuscule(compter(n, "demande")) + " de récupération", "detail": "L'équipe attend une réponse",
             "action": "Répondre", "lien": url_for("salaries.equipe_recuperations")}]


def _bilans_a_rendre(aujourd_hui: date) -> list[dict]:
    """Même règle que « À traiter » : 45 jours avant l'échéance."""
    from app.services.modules import module_enabled

    if not module_enabled("finances") or not can("subventions:view"):
        return []
    q = Subvention.query.filter(
        Subvention.est_archive.is_(False), ~Subvention.statut_cycle.in_(["soldee", "refusee"]),
        Subvention.date_bilan_prevu.isnot(None), Subvention.date_bilan_prevu <= aujourd_hui + timedelta(days=45))
    if not can("scope:all_secteurs"):
        q = q.filter(Subvention.secteur == own_sector())
    return [{"titre": f"Bilan à rendre : {s.nom}",
             "detail": ("En retard depuis le " if s.date_bilan_prevu < aujourd_hui else "Avant le ")
             + jour_mois(s.date_bilan_prevu),
             "action": "Préparer", "lien": url_for("main.subvention_justificatif", subvention_id=s.id)}
            for s in q.order_by(Subvention.date_bilan_prevu, Subvention.id).limit(3)]


def _appels_oublies(aujourd_hui: date) -> list[dict]:
    from app.activite.saisie_grille import seances_sans_presence_query

    if not can("emargement:edit"):
        return []
    partout, secteur = can("scope:all_secteurs"), own_sector()
    if not partout and not secteur:
        return []
    q = seances_sans_presence_query(None if partout else secteur).join(
        AtelierActivite, AtelierActivite.id == SessionActivite.atelier_id).filter(AtelierActivite.is_deleted.is_(False))
    total = q.count()
    lignes = []
    for s in q.order_by(None).order_by(date_seance().desc(), SessionActivite.id.desc()).limit(2):
        jour = s.rdv_date or s.date_session
        recent = (aujourd_hui - jour).days < 7
        lignes.append({"titre": f"L'appel {'de ' + JOURS_FR[jour.weekday()] if recent else 'du ' + jour_mois(jour)}"
                                " n'est pas fait",
                       "detail": f"{s.atelier.nom}, {jour_mois(jour)}", "action": "Faire l'appel",
                       "lien": url_for("activite.emargement", session_id=s.id)})
    if total > len(lignes):
        reste = total - len(lignes)
        lignes.append({"titre": _majuscule(compter(reste, "autre appel", "autres appels")).replace("Une ", "Un ")
                       + " à rattraper", "detail": "Séances passées sans aucune présence", "action": "Voir la liste",
                       "lien": url_for("activite.emargements_attente")})
    return lignes


def _rappels(aujourd_hui: date) -> list[dict]:
    from app.main.suivi_rappels import _suivi_rappel_visible_query

    lignes = []
    q = _suivi_rappel_visible_query().filter(
        SuiviRappel.echeance.isnot(None), SuiviRappel.echeance <= aujourd_hui + timedelta(days=7))
    for r in q.order_by(SuiviRappel.echeance, SuiviRappel.id).limit(3):
        interne = (r.lien_url or "").startswith("/") and not r.lien_url.startswith("//")
        lignes.append({"titre": r.titre, "action": "Ouvrir",
                       "detail": ("Rappel en retard, " if r.echeance < aujourd_hui else "Rappel pour le ")
                       + jour_mois(r.echeance),
                       "lien": r.lien_url if interne else url_for("main.suivi_rappels")})
    return lignes


def _fiches_incompletes() -> list[dict]:
    from app.services.poste_travail import _ctx_fiches_incompletes

    if not can("participants:edit"):
        return []
    n = _ctx_fiches_incompletes(current_user)["count"]
    if not n:
        return []
    return [{"titre": _majuscule(compter(n, "fiche")) + " à compléter",
             "detail": "Ce qui manque ne comptera pas dans les bilans", "action": "Compléter",
             "lien": url_for("main.qualite_donnees_transverse", famille="participants")}]


def a_finir(aujourd_hui: date) -> list[dict]:
    lignes = []
    for bloc in (_demandes_equipe, lambda: _bilans_a_rendre(aujourd_hui), lambda: _appels_oublies(aujourd_hui),
                 lambda: _rappels(aujourd_hui), _fiches_incompletes):
        lignes += _sans_casser(bloc, [])
    return lignes[:MAX_A_FINIR]


# ------------------------------------------------------------------ chiffres

def rentree(aujourd_hui: date) -> date:
    return date(aujourd_hui.year if aujourd_hui.month >= 9 else aujourd_hui.year - 1, 9, 1)


def _un_an_avant(jour: date) -> date:
    return jour.replace(year=jour.year - 1, day=28) if (jour.month, jour.day) == (2, 29) else \
        jour.replace(year=jour.year - 1)


def seances_comptees(flt, *colonnes):
    """Les séances tenues du périmètre : même filtre que les statistiques."""
    q = (db.session.query(*colonnes).select_from(SessionActivite)
         .join(AtelierActivite, AtelierActivite.id == SessionActivite.atelier_id))
    return _apply_common_filters(q, flt).filter(seance_tenue())


def venues_comptees(flt, *colonnes):
    return (seances_comptees(flt, *colonnes)
            .join(PresenceActivite, PresenceActivite.session_id == SessionActivite.id).filter(venue_reelle()))


#: Places : seulement les séances collectives dont le nombre de places est connu.
PLACES = func.coalesce(SessionActivite.capacite, AtelierActivite.capacite_defaut)
JAUGE = (PLACES > 0, SessionActivite.session_type == "COLLECTIF")


def nouvelles_venues(flt, secteur: str | None = None) -> int:
    """Personnes du périmètre venues pour la première fois depuis le début de la
    période : au centre, ou avec ``secteur`` dans ce secteur seulement."""
    q = (db.session.query(PresenceActivite.participant_id.label("pid"), func.min(date_seance()).label("jour"))
         .join(SessionActivite, SessionActivite.id == PresenceActivite.session_id)
         .filter(SessionActivite.is_deleted.is_(False), venue_reelle(), seance_tenue()))
    if secteur:
        q = q.filter(SessionActivite.secteur == secteur)
    premieres = q.group_by(PresenceActivite.participant_id).subquery()
    return venues_comptees(flt, func.count(func.distinct(PresenceActivite.participant_id))).join(
        premieres, premieres.c.pid == PresenceActivite.participant_id).filter(
        premieres.c.jour >= flt.date_from).scalar() or 0


def dire_nouvelles_du_secteur(flt, au_centre: int) -> str:
    """« 4 dans le secteur Numérique, dont 3 déjà venues ailleurs au centre ».

    Amener au numérique une habituée des Familles est un résultat que le seul
    chiffre du centre taisait. Rien à dire quand on regarde tout le centre.
    """
    secteur = _resolve_secteur_scope(flt)
    if not secteur or secteur == "__restricted__":
        return ""
    n = nouvelles_venues(flt, secteur)
    if not n:
        return ""
    if n == au_centre:
        return f"Et autant dans le secteur {secteur}"
    ailleurs = n - au_centre
    return f"{n} dans le secteur {secteur}" + (
        f", dont {ailleurs} déjà venue{'s' if ailleurs > 1 else ''} ailleurs au centre" if ailleurs > 0 else "")


def mesurer(flt) -> dict:
    presences, personnes = venues_comptees(
        flt, func.count(PresenceActivite.id), func.count(func.distinct(PresenceActivite.participant_id))).one()
    offertes = seances_comptees(flt, func.sum(PLACES)).filter(*JAUGE).scalar() or 0
    prises = venues_comptees(flt, func.count(PresenceActivite.id)).filter(*JAUGE).scalar() or 0
    return {"presences": presences, "personnes": personnes, "nouvelles": nouvelles_venues(flt),
            "places": round(prises / offertes * 100) if offertes else None}


def nouveaux_comparables(avant: date) -> bool:
    """A-t-on un an d'historique avant la période de comparaison ?

    La première année du logiciel, chaque habitué y paraît « nouveau » : s'y
    comparer annoncerait une chute des nouvelles personnes qui n'a pas eu lieu.
    """
    premiere = (db.session.query(func.min(date_seance())).join(PresenceActivite, PresenceActivite.session_id == SessionActivite.id)
                .filter(SessionActivite.is_deleted.is_(False), venue_reelle(), seance_tenue()).scalar())
    if isinstance(premiere, str):  # SQLite rend parfois le minimum sous forme de texte
        premiere = date.fromisoformat(premiere[:10])
    return premiere is not None and premiere <= _un_an_avant(avant)


TROP_COURT = "Historique trop court pour comparer"


def _periode(debut: date, fin: date):
    return normalize_filters(date_from=debut.isoformat(), date_to=fin.isoformat())


def _comparer(valeur: int, avant: int, unite: str = "", repere: str = "l'an dernier") -> dict:
    ecart = valeur - avant
    if not ecart:
        return {"sens": "egal", "texte": f"Comme {repere}"}
    points = f" point{'s' if abs(ecart) > 1 else ''}" if unite else ""
    return {"sens": "plus" if ecart > 0 else "moins",
            "texte": f"{abs(ecart):,}".replace(",", "\u202f") + f"{points} de {'plus' if ecart > 0 else 'moins'} "
                     + (f"qu'{repere}" if repere.startswith("un") else f"que {repere}")}


def chiffres(aujourd_hui: date) -> dict | None:
    from app.services.modules import module_enabled

    if not module_enabled("statistiques") or not (can("statsimpact:view") or can("stats:view")):
        return None
    partout, secteur = can("scope:all_secteurs"), own_sector()
    if not partout and not secteur:
        return None
    debut = rentree(aujourd_hui)
    flt = _periode(debut, aujourd_hui)
    ici, avant = mesurer(flt), mesurer(_periode(_un_an_avant(debut), _un_an_avant(aujourd_hui)))
    cartes = []
    for cle, nom in (("presences", "Présences"), ("personnes", "Personnes différentes"),
                     ("places", "Places occupées"), ("nouvelles", "Nouvelles au centre")):
        if ici[cle] is None:
            continue
        unite = " %" if cle == "places" else ""
        # Sans activité l'an dernier (logiciel installé depuis peu), « 234 de
        # plus » serait un faux progrès.
        comparable = avant["presences"] > 0 and avant[cle] is not None
        trop_court = comparable and cle == "nouvelles" and not nouveaux_comparables(_un_an_avant(debut))
        cartes.append({"nom": nom, "valeur": f"{ici[cle]:,}".replace(",", "\u202f") + unite,
                       "detail": dire_nouvelles_du_secteur(flt, ici[cle]) if cle == "nouvelles" else "",
                       **({"sens": "", "texte": TROP_COURT} if trop_court else
                          _comparer(ici[cle], avant[cle], unite) if comparable else
                          {"sens": "", "texte": "Pas de chiffre l'an dernier"})})
    return {"titre": f"{'Le centre' if partout else secteur} depuis la rentrée", "cartes": cartes,
            "lien": url_for("statsimpact.dashboard", date_from=debut.isoformat(), date_to=aujourd_hui.isoformat())}


# ------------------------------------------------------------------- la page

def construire(aujourd_hui: date | None = None, maintenant: int | None = None) -> dict:
    from app.nouvelle_interface.coups_de_pouce import anniversaires

    instant = datetime.now()
    aujourd_hui = aujourd_hui or instant.date()
    maintenant = instant.hour * 60 + instant.minute if maintenant is None else maintenant
    seances = None
    if can("emargement:view") and menu.metier(current_user) not in SANS_SEANCES:
        seances = _sans_casser(lambda: journee(aujourd_hui, maintenant), None)
    raccourcis = []
    if seances is None:
        from app.services.poste_travail import build_poste_travail
        raccourcis = [a for a in _sans_casser(lambda: build_poste_travail(current_user)["actions"], [])
                      if a["key"] != "a_traiter"]
    return {
        "titre": _majuscule(jour_en_toutes_lettres(aujourd_hui)), "journee": seances, "raccourcis": raccourcis,
        "a_finir": a_finir(aujourd_hui), "chiffres": _sans_casser(lambda: chiffres(aujourd_hui), None),
        "sans_secteur": not can("scope:all_secteurs") and not own_sector(),
        "anniversaires": _sans_casser(lambda: anniversaires(aujourd_hui), None),
    }
