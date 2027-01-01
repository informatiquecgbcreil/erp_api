"""Dossier bilan : tous les chiffres d'un bilan, agrégés, sans donnée personnelle.

But : nourrir les bilans de financeurs et les rapports d'activité (bilan
Contrat de ville, grille égalité femmes-hommes, rapport d'activité…) à
partir de l'ERP, y compris par un assistant d'IA en ligne. Le dossier ne
contient donc QUE des comptes et des sommes : ni nom, ni code personne, ni
date de naissance, ni texte libre saisi sur une personne. Un tableau croise
au plus deux critères (par ex. tranche d'âge × sexe) ; les intitulés
d'atelier, de lieu, de subvention et de ligne budgétaire sont des données
de la structure, pas des personnes.

Périmètre : celui des statistiques d'impact (secteur ou sélection
d'ateliers, période), avec les mêmes règles que le Magatomatique : séance
imputée au secteur de la séance, séance tenue (ni annulée, ni à venir),
venue réelle (présent ou retard). Les chiffres « personnes » et « venues »
du dossier sont donc ceux du Magatomatique sur le même périmètre.

Date d'arrêt : la fin de période, ramenée à aujourd'hui si elle est dans le
futur. La projection ajoute les séances programmées (non annulées) d'ici
au 31 décembre, avec une estimation des venues à la moyenne observée.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import date, timedelta

from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import (
    AtelierActivite,
    BenevoleHeures,
    Espace,
    LigneBudget,
    Participant,
    PresenceActivite,
    SessionActivite,
    Subvention,
    SubventionAtelier,
)
from app.services.engagements import lignes_avec_engage
from app.services.presences_comptees import est_seance_tenue, seance_non_annulee, seance_tenue, venue_reelle
from app.services.senacs import NON_RENSEIGNE, TRANCHES_AGE, _tranche_age, provenance, qpv_a_declarer, villes_avec_qpv
from app.services.types_public import LIBELLES as LIBELLES_TYPES, declares_par_atelier, suggerer
from app.statsimpact.common import _continuity_group_key
from app.statsimpact.engine import (
    _participant_genre_bucket,
    _query_sessions_for_period,
    _resolve_secteur_scope,
    _selected_atelier_ids,
    _session_duration_minutes,
)

GENRES = ("Femmes", "Hommes", "Autre / non renseigné")
QPV_NON_PRECISE = "QPV non précisé"
# Comptes du plan comptable associatif repris par les bilans (CERFA, Contrat de ville).
COMPTES_CHARGES = tuple(str(c) for c in range(60, 69))
COMPTES_PRODUITS = tuple(str(c) for c in range(70, 79))
COMPTES_CONTRIBUTIONS = ("86", "87")


def _arrondi(x, n=2):
    return round(float(x or 0), n)


def _pct(part, total, n=1):
    return round(100.0 * part / total, n) if total else None


def _repartition_genre(personnes, reference):
    compte = Counter(_participant_genre_bucket(p, reference) for p in personnes)
    return {g: compte.get(g, 0) for g in GENRES}


def _ligne_genre(libelle, personnes, reference):
    rep = _repartition_genre(personnes, reference)
    return {"libelle": libelle, **rep, "total": len(personnes)}


def _jour(seance):
    return seance.rdv_date or seance.date_session


def _lieux(seances) -> dict[int, str]:
    ids = {s.espace_id for s in seances if s.espace_id}
    if not ids:
        return {}
    libelles = {}
    for espace in Espace.query.options(joinedload(Espace.site)).filter(Espace.id.in_(ids)).all():
        site = getattr(espace, "site", None)
        libelles[espace.id] = f"{espace.nom} – {site.nom}" if site is not None and site.nom else espace.nom
    return libelles


def _identification(flt, date_arret, ateliers_selection):
    from flask import current_app
    from app.services.instance_settings import resolve_identity

    app_name, structure, _, _ = resolve_identity(current_app.config.get("APP_NAME", "Mon Centre Social"),
                                                 current_app.config.get("ORGANIZATION_NAME", ""))
    secteur = _resolve_secteur_scope(flt)
    return {
        "structure": structure or "",
        "application": app_name,
        "secteur": "Tous les secteurs" if not secteur else secteur,
        "ateliers_selection": ateliers_selection,
        "date_debut": flt.date_from,
        "date_fin": flt.date_to,
        "date_arret": date_arret,
        "genere_le": date.today(),
    }


def _finances(flt, annees, atelier_ids_selection):
    """Subventions du périmètre et leurs lignes budgétaires, par compte.

    Réservé aux personnes qui voient les subventions (subventions:view),
    cloisonné au secteur comme l'onglet finances du SENACS. Sans sélection
    d'ateliers : les subventions du secteur ; avec : celles rattachées aux
    ateliers choisis (justificatif financeur)."""
    from flask import has_request_context
    from flask_login import current_user
    from app.rbac import can

    if has_request_context() and not can("subventions:view"):
        return None
    query = Subvention.query.filter(Subvention.est_archive.is_(False),
                                    Subvention.annee_exercice.in_(annees))
    if atelier_ids_selection:
        query = query.filter(Subvention.id.in_(
            db.select(SubventionAtelier.subvention_id).where(
                SubventionAtelier.atelier_id.in_(atelier_ids_selection))))
    secteur = _resolve_secteur_scope(flt)
    if secteur:
        query = query.filter(Subvention.secteur == secteur)
    if has_request_context() and not can("scope:all_secteurs"):
        propre = (getattr(current_user, "secteur_assigne", None) or "").strip()
        query = query.filter(Subvention.secteur == propre) if propre else query.filter(False)

    subventions = []
    for sub in query.order_by(Subvention.annee_exercice, Subvention.nom).all():
        lignes = (LigneBudget.query.filter_by(subvention_id=sub.id).options(*lignes_avec_engage())
                  .order_by(LigneBudget.compte, LigneBudget.id).all())
        charges, produits = [], []
        for ligne in lignes:
            entree = {
                "compte": (ligne.compte or "").strip(),
                "libelle": ligne.libelle,
                "prevu": _arrondi(ligne.montant_base),
                "realise": _arrondi(ligne.montant_reel),
                "depenses_imputees": _arrondi(ligne.engage),
            }
            (produits if (ligne.nature or "charge") == "produit" else charges).append(entree)
        total_prevu = _arrondi(sum(c["prevu"] for c in charges))
        total_realise = _arrondi(sum(c["realise"] for c in charges))
        imputees = _arrondi(sum(c["depenses_imputees"] for c in charges))
        recu = _arrondi(sub.montant_recu)
        part = _pct(recu, total_realise)
        # Le taux de couverture n'est pas plafonné (il serait faux), mais un
        # taux au-delà de 100 % trahit presque toujours des charges saisies
        # incomplètes : recette, 3 000 € reçus pour 180 € de charges saisies
        # affichaient « 1 666,70 % », prêt à être recopié dans un bilan.
        alertes = []
        if recu > 0 and not total_realise:
            alertes.append("charges_absentes")
        elif part is not None and part > 100:
            alertes.append("charges_incompletes")
        if imputees > total_realise:
            alertes.append("realise_en_retard")
        subventions.append({
            "nom": sub.nom,
            "financeur": (sub.financeur or "").strip() or NON_RENSEIGNE,
            "secteur": sub.secteur,
            "exercice": sub.annee_exercice,
            "statut": sub.statut_label,
            "montant_demande": _arrondi(sub.montant_demande),
            "montant_attribue": _arrondi(sub.montant_attribue),
            "montant_recu": _arrondi(sub.montant_recu),
            "charges": charges,
            "produits": produits,
            "total_charges_prevu": total_prevu,
            "total_charges_realise": total_realise,
            "total_produits_prevu": _arrondi(sum(p["prevu"] for p in produits)),
            "total_produits_realise": _arrondi(sum(p["realise"] for p in produits)),
            "depenses_imputees": imputees,
            # Part du coût réalisé couverte par ce financeur (« % » du bilan
            # Contrat de ville) : subvention perçue / charges réalisées.
            "part_recu_sur_charges_realisees": part,
            "alertes": alertes,
        })

    par_compte = defaultdict(lambda: {"prevu": 0.0, "realise": 0.0})
    for sub in subventions:
        for entree in sub["charges"] + sub["produits"]:
            cle = entree["compte"][:2] or "?"
            par_compte[cle]["prevu"] += entree["prevu"]
            par_compte[cle]["realise"] += entree["realise"]
    return {
        "subventions": subventions,
        "par_compte": [{"compte": c, "prevu": _arrondi(v["prevu"]), "realise": _arrondi(v["realise"])}
                       for c, v in sorted(par_compte.items())],
    }


def _contributions(flt, debut, fin):
    """Bénévolat du secteur sur la période (contributions volontaires, 87)."""
    from app.services.benevolat import taux_horaire

    query = db.session.query(BenevoleHeures.heures, BenevoleHeures.participant_id).filter(
        BenevoleHeures.date_action >= debut, BenevoleHeures.date_action <= fin)
    secteur = _resolve_secteur_scope(flt)
    if secteur:
        query = query.filter(BenevoleHeures.secteur == secteur)
    lignes = query.all()
    heures = _arrondi(sum(float(h or 0) for h, _ in lignes))
    taux = float(taux_horaire())
    return {
        "benevolat_heures": heures,
        "benevoles": len({pid for _, pid in lignes}),
        "taux_horaire": _arrondi(taux),
        "valorisation": _arrondi(heures * taux),
    }


def _projection(flt, aujourd_hui, moyennes_par_groupe, libelles_groupe):
    """Séances programmées d'ici au 31 décembre de l'année du bilan."""
    fin_annee = date(flt.date_to.year, 12, 31)
    if fin_annee <= aujourd_hui:
        return None
    debut = max(aujourd_hui + timedelta(days=1), flt.date_from)
    lignes = (_query_sessions_for_period(flt, debut, fin_annee)
              .filter(seance_non_annulee()).all())
    par_groupe = defaultdict(lambda: {"seances": 0, "heures": 0.0})
    for seance, atelier in lignes:
        g = _continuity_group_key(atelier)
        libelles_groupe.setdefault(g, {atelier.nom})
        par_groupe[g]["seances"] += 1
        par_groupe[g]["heures"] += (_session_duration_minutes(seance, atelier) or 0) / 60.0
    ateliers = []
    for g, v in par_groupe.items():
        moyenne = moyennes_par_groupe.get(g)
        ateliers.append({
            "atelier": " / ".join(sorted(libelles_groupe[g], key=str.casefold)),
            "seances_prevues": v["seances"],
            "heures_prevues": _arrondi(v["heures"]),
            "moyenne_venues_par_seance": moyenne,
            # Arrondi au plus proche (2,5 → 3) : round() de Python arrondit au pair.
            "venues_estimees": math.floor(v["seances"] * moyenne + 0.5) if moyenne is not None else None,
        })
    ateliers.sort(key=lambda a: a["atelier"].casefold())
    return {
        "du": debut,
        "jusqu_au": fin_annee,
        "seances_prevues": sum(a["seances_prevues"] for a in ateliers),
        "heures_prevues": _arrondi(sum(a["heures_prevues"] for a in ateliers)),
        "venues_estimees": sum(a["venues_estimees"] or 0 for a in ateliers),
        "ateliers": ateliers,
    }


def calculer_dossier(flt, aujourd_hui: date | None = None) -> dict:
    """Toutes les sections du dossier, en structures simples (dict, list).

    ``flt`` : filtres Stats Impact normalisés, période explicite."""
    from app.services.territoire import PROVENANCE_INCONNUE, territoire

    aujourd_hui = aujourd_hui or date.today()
    date_arret = min(flt.date_to, aujourd_hui)
    # Âge au dernier jour de la période, pas à la date d'arrêt : même
    # référence que le Magatomatique (classique et dynamique) et que le SENACS
    # pour une année civile. Sinon une personne née un 15 décembre n'a pas le
    # même âge dans le dossier et dans le dynamique pendant l'année en cours.
    reference_age = flt.date_to
    selection = _selected_atelier_ids(flt)

    lignes = _query_sessions_for_period(flt, flt.date_from, flt.date_to).all()
    seances_par_groupe = defaultdict(list)
    libelles_groupe = defaultdict(set)
    for seance, atelier in lignes:
        g = _continuity_group_key(atelier)
        seances_par_groupe[g].append((seance, atelier))
        libelles_groupe[g].add(atelier.nom)

    tenues = [(s, a) for s, a in lignes if est_seance_tenue(s, aujourd_hui)]
    ids_tenues = [s.id for s, _ in tenues]
    venues = []          # (session_id, participant_id)
    pointees = set()     # séances tenues avec au moins un pointage (quel qu'il soit)
    if ids_tenues:
        for i in range(0, len(ids_tenues), 900):    # limite de paramètres SQLite
            lot = ids_tenues[i:i + 900]
            venues += (db.session.query(PresenceActivite.session_id, PresenceActivite.participant_id)
                       .filter(PresenceActivite.session_id.in_(lot), venue_reelle()).all())
            pointees |= {sid for (sid,) in db.session.query(PresenceActivite.session_id)
                         .filter(PresenceActivite.session_id.in_(lot)).distinct().all()}

    ids_personnes = {pid for _, pid in venues if pid is not None}
    personnes = {}
    ids_liste = sorted(ids_personnes)
    for i in range(0, len(ids_liste), 900):
        for p in (Participant.query.options(joinedload(Participant.quartier))
                  .filter(Participant.id.in_(ids_liste[i:i + 900])).all()):
            personnes[p.id] = p

    terr = territoire()
    villes_qpv = villes_avec_qpv(terr)
    genre_de = {pid: _participant_genre_bucket(p, reference_age) for pid, p in personnes.items()}
    lieux = _lieux([s for s, _ in lignes])
    declares = declares_par_atelier({a.id for _, a in lignes} | set(selection))

    # ---- Ateliers -----------------------------------------------------------
    venues_par_seance = defaultdict(list)
    for sid, pid in venues:
        venues_par_seance[sid].append(pid)
    ateliers = []
    moyennes_par_groupe = {}
    for g, membres in seances_par_groupe.items():
        seances = [s for s, _ in membres]
        tenues_g = [(s, a) for s, a in membres if est_seance_tenue(s, aujourd_hui)]
        annulees = sum(1 for s in seances if (s.statut or "").strip().lower() == "annulee")
        a_venir = len(seances) - len(tenues_g) - annulees
        heures = sum((_session_duration_minutes(s, a) or 0) for s, a in tenues_g) / 60.0
        pids = [pid for s, _ in tenues_g for pid in venues_par_seance.get(s.id, [])]
        distincts = {pid for pid in pids if pid in personnes}
        rep = Counter(genre_de[pid] for pid in distincts)
        capacite = sum(int((s.capacite if s.capacite is not None else (a.capacite_defaut or 0)) or 0)
                       for s, a in tenues_g if (s.session_type or "").upper() == "COLLECTIF")
        venues_collectif = sum(len(venues_par_seance.get(s.id, [])) for s, _ in tenues_g
                               if (s.session_type or "").upper() == "COLLECTIF")
        dates = sorted(d for d in (_jour(s) for s, _ in tenues_g) if d)
        compte_lieux = Counter(lieux.get(s.espace_id) for s, _ in tenues_g if s.espace_id in lieux)
        moyenne = round(len(pids) / len(tenues_g), 2) if tenues_g else None
        moyennes_par_groupe[g] = moyenne
        types = sorted({c for _, a in membres for c in declares.get(a.id, [])},
                       key=list(LIBELLES_TYPES).index)
        suggestion = suggerer([personnes[pid] for pid in distincts], reference_age)
        modalites = sorted({"Individuel" if (s.session_type or "").upper() != "COLLECTIF" else "Collectif"
                            for s in seances})
        ateliers.append({
            "atelier": " / ".join(sorted(libelles_groupe[g], key=str.casefold)),
            "secteur_atelier": sorted({a.secteur for _, a in membres})[0],
            "modalite": " et ".join(modalites),
            "seances_tenues": len(tenues_g),
            "seances_annulees": annulees,
            "seances_a_venir_dans_periode": a_venir,
            "heures_realisees": _arrondi(heures),
            "premiere_seance": dates[0] if dates else None,
            "derniere_seance": dates[-1] if dates else None,
            "lieux": [{"lieu": l, "seances": n} for l, n in compte_lieux.most_common()],
            "seances_sans_lieu": sum(1 for s, _ in tenues_g if s.espace_id not in lieux),
            "personnes": len(distincts),
            **{g_: rep.get(g_, 0) for g_ in GENRES},
            "venues": len(pids),
            "moyenne_venues_par_seance": moyenne,
            "taux_remplissage_pct": _pct(venues_collectif, capacite),
            "types_public_declares": [LIBELLES_TYPES[c] for c in types],
            "types_public_suggeres": {LIBELLES_TYPES[c]: r for c, r in suggestion.items()},
        })
    ateliers.sort(key=lambda a: a["atelier"].casefold())

    # Ateliers choisis sans aucune séance sur la période : une ligne à zéro
    # signale l'atelier dormant au lieu de le faire disparaître.
    vus = {a.id for _, a in lignes}
    for at in AtelierActivite.query.filter(AtelierActivite.id.in_(set(selection) - vus)).all() if selection else []:
        ateliers.append({"atelier": at.nom, "secteur_atelier": at.secteur, "modalite": "",
                         "seances_tenues": 0, "seances_annulees": 0, "seances_a_venir_dans_periode": 0,
                         "heures_realisees": 0.0, "premiere_seance": None, "derniere_seance": None,
                         "lieux": [], "seances_sans_lieu": 0, "personnes": 0,
                         **{g_: 0 for g_ in GENRES}, "venues": 0, "moyenne_venues_par_seance": None,
                         "taux_remplissage_pct": None,
                         "types_public_declares": [LIBELLES_TYPES[c] for c in declares.get(at.id, [])],
                         "types_public_suggeres": {}})

    # ---- Publics (personnes différentes) -----------------------------------
    liste = list(personnes.values())
    par_tranche = defaultdict(list)
    par_provenance = defaultdict(list)
    par_qpv = defaultdict(list)
    for p in liste:
        par_tranche[_tranche_age(p.age_au(reference_age))].append(p)
        par_provenance[provenance(p, villes_qpv, terr)].append(p)
        if p.is_qpv:
            nom_qpv = (getattr(p.quartier, "qpv", None) or "").strip() if p.quartier is not None else ""
            par_qpv[nom_qpv or QPV_NON_PRECISE].append(p)
    tranches = [_ligne_genre(lib, par_tranche.get(lib, []), reference_age)
                for lib in [t[0] for t in TRANCHES_AGE] + [NON_RENSEIGNE]]
    colonnes_prov = list(terr.colonnes_provenance)
    colonnes_prov += [c for c in par_provenance if c not in colonnes_prov]
    provenances = [_ligne_genre(lib, par_provenance.get(lib, []), reference_age) for lib in colonnes_prov]
    residents_qpv = [p for v in par_qpv.values() for p in v]
    venues_genre = Counter(genre_de[pid] for _, pid in venues if pid in personnes)
    ages = [a for a in (p.age_au(reference_age) for p in liste) if a is not None]
    publics = {
        "personnes": len(liste),
        **_repartition_genre(liste, reference_age),
        "venues": len(venues),
        "venues_par_genre": {g: venues_genre.get(g, 0) for g in GENRES},
        "venues_par_personne": round(len(venues) / len(liste), 2) if liste else None,
        "age_moyen": round(sum(ages) / len(ages), 1) if ages else None,
        "tranches_age": tranches,
        "provenance": provenances,
        "residents_qpv": _ligne_genre("Résidents QPV", residents_qpv, reference_age),
        "par_qpv": sorted((_ligne_genre(nom, ps, reference_age) for nom, ps in par_qpv.items()),
                          key=lambda l: (l["libelle"] == QPV_NON_PRECISE, l["libelle"].casefold())),
    }

    # ---- Types de public (ensemble du périmètre) ---------------------------
    tous_declares = sorted({t for a in ateliers for t in a["types_public_declares"]},
                           key=list(LIBELLES_TYPES.values()).index)
    suggestion_globale = {LIBELLES_TYPES[c]: r for c, r in suggerer(liste, reference_age).items()}

    # ---- Synthèse ------------------------------------------------------------
    synthese = {
        "ateliers_avec_seance_tenue": sum(1 for a in ateliers if a["seances_tenues"]),
        "seances_tenues": len(tenues),
        "seances_annulees": sum(a["seances_annulees"] for a in ateliers),
        "heures_realisees": _arrondi(sum(a["heures_realisees"] for a in ateliers)),
        "personnes": publics["personnes"],
        "venues": publics["venues"],
    }

    # ---- Qualité des données -------------------------------------------------
    qualite = {
        "personnes_genre_non_renseigne": publics["Autre / non renseigné"],
        "personnes_hors_qpv_a_verifier": sum(
            l["total"] for l in provenances if l["libelle"] in {terr.libelle_ville_hors_qpv, terr.libelle_hors_ville}
        ) if qpv_a_declarer(terr) else 0,
        "personnes_age_inconnu": next(l["total"] for l in tranches if l["libelle"] == NON_RENSEIGNE),
        "personnes_provenance_inconnue": len(par_provenance.get(PROVENANCE_INCONNUE, [])),
        "seances_tenues_sans_pointage": sum(1 for sid in ids_tenues if sid not in pointees),
        "seances_tenues_sans_lieu": sum(a["seances_sans_lieu"] for a in ateliers),
        "seances_tenues_sans_duree": sum(1 for s, a in tenues if not _session_duration_minutes(s, a)),
        "ateliers_sans_type_public": sum(1 for a in ateliers if not a["types_public_declares"]),
    }

    annees = list(range(flt.date_from.year, flt.date_to.year + 1))
    finances = _finances(flt, annees, selection)
    if finances is not None:
        qualite["subventions_a_verifier"] = sum(1 for s in finances["subventions"] if s["alertes"])
    return {
        "identification": _identification(
            flt, date_arret,
            sorted({a["atelier"] for a in ateliers}, key=str.casefold) if selection else []),
        "synthese": synthese,
        "ateliers": ateliers,
        "publics": publics,
        "types_public": {"declares": tous_declares, "suggeres": suggestion_globale},
        "finances": finances,
        "contributions": _contributions(flt, flt.date_from, date_arret),
        "projection": _projection(flt, aujourd_hui, moyennes_par_groupe, libelles_groupe),
        "qualite": qualite,
    }
