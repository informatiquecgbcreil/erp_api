"""Les statistiques : quatre chiffres, le rythme, les ateliers, qui vient.

Même adresse que l'analyse détaillée, qui reste ouverte avec ``?vue=complete``.
Rien n'a sa propre règle : le périmètre vient de ``statsimpact.engine``, une
venue de ``presences_comptees``, les âges, le genre et les quartiers
prioritaires du moteur. Les tests comparent chaque chiffre à celui du moteur.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import copy
from datetime import date, timedelta

from flask import request, url_for
from flask_login import current_user
from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import AtelierActivite, Participant, PresenceActivite, SessionActivite
from app.nouvelle_interface import active
from app.nouvelle_interface.accueil import (
    JAUGE, PLACES, TROP_COURT, _comparer, _un_an_avant, jour_mois, mesurer, nouveaux_comparables, rentree, seances_comptees,
    venues_comptees,
)
from app.nouvelle_interface.menu import BILANS
from app.rbac import can
from app.services.poste_travail import MOIS_FR
from app.services.presences_comptees import date_seance, seance_tenue, venue_reelle
from app.statsimpact.common import _export_query_string_from_filter, ateliers_selectionnables
from app.statsimpact.engine import (
    _participant_age_bucket, _participant_genre_bucket, _qpv_bucket_key, _resolve_secteur_scope, _selected_atelier_ids,
    _user_can_view_all_stats, normalize_filters,
)

PAGE = "statsimpact.dashboard"
#: Ce que cette page comprend. Tout autre réglage (onglet, regroupement,
#: recherche…) vient de l'analyse détaillée et doit y retourner.
COMPRIS = {"date_from", "date_to", "secteur", "sector", "atelier_id", "atelier_ids", "preset", "periode_id", "periode",
           "arretes", "source", "embed"}
MAX_ATELIERS, MAX_QUARTIERS, MAX_VILLES = 10, 8, 5
AGES = (("0-10", "10 ans et moins"), ("11-17", "11 à 17 ans"), ("18-25", "18 à 25 ans"), ("26-59", "26 à 59 ans"),
        ("60+", "60 ans et plus"), ("Inconnu", "Âge inconnu"))
GENRES = (("Femmes", "Femmes et filles"), ("Hommes", "Hommes et garçons"), ("Autre / non renseigné", "Autre ou non renseigné"))
MOIS_COURTS = ("Janv.", "Févr.", "Mars", "Avr.", "Mai", "Juin", "Juil.", "Août", "Sept.", "Oct.", "Nov.", "Déc.")
PUBLICS = (("H", "Habitants"), ("B", "Bénévoles"), ("S", "Salariés"), ("P", "Partenaires"), ("A", "Autres"))


def demandee() -> bool:
    return active() and request.method == "GET" and not any(
        cle not in COMPRIS and any(v.strip() for v in valeurs) for cle, valeurs in request.args.lists())


# ----------------------------------------------------------------- mots

def nombre(n: int) -> str:
    return f"{n:,}".replace(",", "\u202f")


def _decimal(x: float) -> str:
    return f"{x:.1f}".replace(".", ",").removesuffix(",0")


def pluriel(n: int, mot: str, au_pluriel: str | None = None) -> str:
    return f"{nombre(n)} {mot if n < 2 else au_pluriel or mot + 's'}"


def _date_entiere(jour: date) -> str:
    return f"{jour_mois(jour)} {jour.year}"


def _part(n: int, total: int) -> int:
    return round(n / total * 100) if total else 0


# -------------------------------------------------------------- périmètre

def filtres(aujourd_hui: date):
    """Le filtre de l'analyse détaillée, année civile en cours par défaut."""
    flt = normalize_filters(request.args, user=current_user)
    if not flt.date_from and not flt.date_to:
        flt.date_from, flt.date_to = date(aujourd_hui.year, 1, 1), date(aujourd_hui.year, 12, 31)
    elif not flt.date_to:
        flt.date_to = max(aujourd_hui, flt.date_from)
    elif not flt.date_from:
        flt.date_from = date(flt.date_to.year, 1, 1)
    if flt.date_from > flt.date_to:  # dates saisies à l'envers
        flt.date_from, flt.date_to = flt.date_to, flt.date_from
    return flt


def un_an_plus_tot(flt, aujourd_hui: date):
    """La même période un an avant, arrêtée au même jour : une année entamée ne
    se compare pas à une année entière. Au-delà d'un an, les deux se
    recouvriraient : pas de comparaison."""
    fin = min(flt.date_to, aujourd_hui)
    if fin < flt.date_from or (fin - flt.date_from).days > 366:
        return None
    avant = copy(flt)
    avant.date_from, avant.date_to = _un_an_avant(flt.date_from), _un_an_avant(fin)
    return avant


def ateliers_arretes(flt, avant) -> list[str]:
    """Ateliers désactivés qui ont pourtant reçu du monde : le moteur les écarte,
    y compris du passé. Le taire ferait passer un atelier fermé pour un progrès."""
    secteur = _resolve_secteur_scope(flt)
    q = (db.session.query(AtelierActivite.id, AtelierActivite.nom)
         .join(SessionActivite, SessionActivite.atelier_id == AtelierActivite.id)
         .join(PresenceActivite, PresenceActivite.session_id == SessionActivite.id)
         .filter(AtelierActivite.is_active.is_(False), AtelierActivite.is_deleted.is_(False),
                 SessionActivite.is_deleted.is_(False), venue_reelle(), seance_tenue(),
                 date_seance() >= (avant or flt).date_from, date_seance() <= flt.date_to))
    if secteur:
        q = q.filter(SessionActivite.secteur == secteur)
    return sorted((nom for _id, nom in q.distinct()), key=str.lower)


# ---------------------------------------------------------------- le rythme

def _par_jour(flt) -> dict[date, int]:
    return {jour: n for jour, n in venues_comptees(flt, date_seance(), func.count(PresenceActivite.id))
            .group_by(date_seance()) if jour}


def rythme(flt, avant, aujourd_hui: date) -> dict:
    """Présences par semaine jusqu'à quatre mois, par mois jusqu'à trois ans, par année ensuite."""
    debut, fin = flt.date_from, max(flt.date_from, min(flt.date_to, aujourd_hui))
    duree = (fin - debut).days
    ici, jadis = _par_jour(flt), _par_jour(avant) if avant else {}
    if duree <= 125:
        lundi = debut - timedelta(days=debut.weekday())

        def rang(jour):
            return (jour - lundi).days // 7

        def nommer(r):
            jour = max(debut, lundi + timedelta(days=7 * r))
            return f"Semaine du {jour_mois(jour)}", f"{jour.day}/{jour.month}"
        pas = "semaine"
    elif duree <= 1100:
        def rang(jour):
            return (jour.year - debut.year) * 12 + jour.month - debut.month

        def nommer(r):
            annee, m = divmod(debut.year * 12 + debut.month - 1 + r, 12)
            nom = MOIS_FR[m][:1].upper() + MOIS_FR[m][1:]
            return (nom if debut.year == fin.year else f"{nom} {annee}"), MOIS_COURTS[m]
        pas = "mois"
    else:
        def rang(jour):
            return jour.year - debut.year

        def nommer(r):
            return str(debut.year + r), str(debut.year + r)
        pas = "année"
    dernier = rang(fin)
    n, a = Counter(), Counter()
    for jour, nb in ici.items():
        n[min(rang(jour), dernier)] += nb
    for jour, nb in jadis.items():
        # Ramené à cette année : 28 février pour un 29.
        a[max(0, min(rang(_un_an_apres(jour)), dernier))] += nb
    haut = max([1, *n.values(), *a.values()])
    colonnes = []
    for r in range(dernier + 1):
        nom, court = nommer(r)
        colonnes.append({"nom": nom, "court": court, "nb": n[r], "avant": a[r], "part": round(n[r] / haut, 4),
                         "part_avant": round(a[r] / haut, 4),
                         "phrase": f"{nom} : {pluriel(n[r], 'présence')}" + (
                             f", contre {nombre(a[r])} un an plus tôt" if jadis else "") + "."})
    meilleure = max(colonnes, key=lambda c: c["nb"])
    for i, c in enumerate(colonnes):
        # Faute de place, seuls le sommet et le dernier gardent leur nombre, et une date sur quatre reste.
        c["repere"], c["jalon"] = c is meilleure or c is colonnes[-1], i % 4 == 0
        # Le trait passerait sur le nombre : celui-ci monte au-dessus.
        c["leve"] = jadis and -0.02 < c["part_avant"] - c["part"] < 0.16
        c["part_nb"] = max(c["part"], c["part_avant"]) if c["leve"] else c["part"]
    return {"colonnes": colonnes, "pas": pas, "compare": bool(jadis),
            "serre": len(colonnes) > 13 or haut > 99, "dense": len(colonnes) > 20, "longue": len(colonnes) > 13,
            "phrase": f"Le plus fort : {meilleure['nom'][:1].lower() + meilleure['nom'][1:]}, "
                      f"{pluriel(meilleure['nb'], 'présence')}."}


def _un_an_apres(jour: date) -> date:
    return jour.replace(year=jour.year + 1, day=28) if (jour.month, jour.day) == (2, 29) else \
        jour.replace(year=jour.year + 1)


# ------------------------------------------------------------- les ateliers

def _lien(flt, **change) -> str:
    """La même page, un réglage changé."""
    reglages = {"date_from": flt.date_from.isoformat(), "date_to": flt.date_to.isoformat(),
                "secteur": flt.secteur if _user_can_view_all_stats(current_user) else None,
                "atelier_ids": request.args.getlist("atelier_ids") + request.args.getlist("atelier_id") or None,
                "arretes": request.args.get("arretes") or None, **change}
    return url_for(PAGE, **{k: v for k, v in reglages.items() if v})


def ateliers(flt, avant) -> list[dict]:
    """Un atelier reconduit d'une année sur l'autre ne fait qu'une ligne, comme dans le moteur."""
    groupe = func.coalesce(AtelierActivite.continuity_parent_id, AtelierActivite.id)
    membres = defaultdict(list)
    for gid, i, nom, secteur, nb in seances_comptees(
            flt, groupe, AtelierActivite.id, AtelierActivite.nom, AtelierActivite.secteur, func.count(SessionActivite.id),
    ).group_by(groupe, AtelierActivite.id, AtelierActivite.nom, AtelierActivite.secteur):
        membres[gid].append((i, nom, secteur, nb))
    venues = {g: (n, p) for g, n, p in venues_comptees(
        flt, groupe, func.count(PresenceActivite.id), func.count(func.distinct(PresenceActivite.participant_id)),
    ).group_by(groupe)}
    jadis = dict(venues_comptees(avant, groupe, func.count(PresenceActivite.id)).group_by(groupe).all()) if avant else {}
    offertes = dict(seances_comptees(flt, groupe, func.sum(PLACES)).filter(*JAUGE).group_by(groupe).all())
    prises = dict(venues_comptees(flt, groupe, func.count(PresenceActivite.id)).filter(*JAUGE).group_by(groupe).all())
    lignes = []
    for gid, qui in membres.items():
        _i, nom, secteur, _nb = max(qui)  # le nom actuel, pas celui d'il y a trois ans
        seances = sum(m[3] for m in qui)
        nb, personnes = venues.get(gid, (0, 0))
        details = [pluriel(personnes, "personne"), pluriel(seances, "séance"), f"{_decimal(nb / seances)} par séance"]
        if offertes.get(gid):
            details.append(f"{_part(prises.get(gid, 0), offertes[gid])} % des places occupées")
        lignes.append({"nom": nom, "secteur": secteur or "", "nb": nb, "personnes": personnes, "seances": seances,
                       "details": ", ".join(details) if nb else f"{pluriel(seances, 'séance')}, aucune présence notée",
                       "compare": _comparer(nb, jadis[gid], repere=_repere(flt)) if jadis.get(gid) else None,
                       "lien": _lien(flt, atelier_ids=[m[0] for m in qui], atelier_id=None, arretes=None)})
    lignes.sort(key=lambda x: (-x["nb"], -x["seances"], x["nom"].lower()))
    return _mettre_a_l_echelle(lignes)


def _mettre_a_l_echelle(lignes: list[dict]) -> list[dict]:
    haut = max([1, *(x["nb"] for x in lignes)])
    for x in lignes:
        x["part"] = round(x["nb"] / haut, 4)
    return lignes


def secteurs(flt) -> list[dict]:
    """Par secteur d'imputation de la séance : la règle des bilans."""
    lignes = [{"nom": s or "Sans secteur", "nb": n, "detail": pluriel(p, "personne"), "lien": _lien(flt, secteur=s) if s else ""}
              for s, n, p in venues_comptees(flt, SessionActivite.secteur, func.count(PresenceActivite.id),
                                             func.count(func.distinct(PresenceActivite.participant_id)))
              .group_by(SessionActivite.secteur)]
    lignes.sort(key=lambda x: (-x["nb"], x["nom"].lower()))
    return _mettre_a_l_echelle(lignes)


# --------------------------------------------------------------- qui vient

def _repartir(compte: Counter, ordre, total: int, inconnu: str = "") -> list[dict]:
    lignes = [{"nom": nom, "nb": compte.get(cle, 0), "pc": _part(compte.get(cle, 0), total), "inconnu": cle == inconnu}
              for cle, nom in ordre if compte.get(cle, 0) or cle != inconnu]
    return _mettre_a_l_echelle(lignes)


def _les_premiers(compte: Counter, maximum: int, total: int, autres: str, inconnu: str) -> list[dict]:
    """Les plus nombreux, le reste regroupé, l'inconnu toujours à part et dit."""
    manquants = compte.pop(None, 0)
    tries = sorted(compte.items(), key=lambda x: (-x[1], x[0].lower()))
    if len(tries) == maximum + 1:  # « 1 autre » prendrait autant de place que son nom
        maximum += 1
    lignes = [{"nom": nom, "nb": n} for nom, n in tries[:maximum]]
    if tries[maximum:]:
        lignes.append({"nom": f"{len(tries) - maximum} {autres}", "nb": sum(n for _, n in tries[maximum:])})
    if manquants:
        lignes.append({"nom": inconnu, "nb": manquants, "inconnu": True})
    for x in lignes:
        x["pc"] = _part(x["nb"], total)
    return _mettre_a_l_echelle(lignes)


def publics(flt) -> dict:
    """Chaque personne compte une fois, quel que soit son nombre de venues."""
    pids = venues_comptees(flt, PresenceActivite.participant_id).distinct().subquery()
    personnes = (Participant.query.filter(Participant.id.in_(db.select(pids.c.participant_id)))
                 .options(joinedload(Participant.quartier)).all())
    total = len(personnes)
    plusieurs_villes = len({(p.quartier.ville or "").lower() for p in personnes if p.quartier}) > 1

    def _nom_quartier(q) -> str:
        return f"{q.nom} ({q.ville})" if q.ville and plusieurs_villes else q.nom

    quartiers = Counter(_nom_quartier(p.quartier) if p.quartier else None for p in personnes)
    prioritaires = {_nom_quartier(p.quartier) for p in personnes if p.quartier and p.is_qpv}
    qpv = Counter(_qpv_bucket_key(p) for p in personnes)
    n_quartiers = len(quartiers) - (None in quartiers)
    liste_quartiers = _les_premiers(quartiers, MAX_QUARTIERS, total, "autres quartiers", "Quartier inconnu")
    for x in liste_quartiers:
        x["marque"] = "QPV" if x["nom"] in prioritaires else ""
    assidus = Counter()
    for _pid, n in venues_comptees(flt, PresenceActivite.participant_id, func.count(PresenceActivite.id)).group_by(
            PresenceActivite.participant_id):
        assidus["1" if n < 2 else "2-3" if n < 4 else "4-6" if n < 7 else "7+"] += 1
    types = _repartir(Counter(p.type_public or "H" for p in personnes), PUBLICS, total)
    villes = Counter((p.ville or "").strip() or None for p in personnes)
    return {
        "total": total, "qpv": dict(qpv), "n_quartiers": n_quartiers, "quartiers": liste_quartiers,
        # Âge à la fin de la période : un bilan passé ne vieillit pas son public.
        "ages": _repartir(Counter(_participant_age_bucket(p, flt.date_to) for p in personnes), AGES, total, "Inconnu"),
        "genres": _repartir(Counter(_participant_genre_bucket(p) for p in personnes), GENRES, total,
                            "Autre / non renseigné"),
        "assiduite": _repartir(assidus, (("1", "Une seule fois"), ("2-3", "2 ou 3 fois"), ("4-6", "4 à 6 fois"),
                                         ("7+", "7 fois et plus")), total),
        "types": [x for x in types if x["nb"]],
        "villes": _les_premiers(villes, MAX_VILLES, total, "autres villes", "Ville inconnue"),
    }


# ------------------------------------------------------------------ la page

def _repere(flt) -> str:
    return "l'an dernier" if flt.date_to >= date(date.today().year, 1, 1) else "un an plus tôt"


def _cartes(flt, avant, qui: dict) -> list[dict]:
    ici, jadis = mesurer(flt), mesurer(avant) if avant else None
    cartes = []
    for cle, nom, detail in (("personnes", "Personnes différentes", ""), ("presences", "Présences", ""),
                             ("nouvelles", "Nouvelles personnes", "Leur toute première venue au centre")):
        # Sans activité un an plus tôt (logiciel récent), « 234 de plus » serait un faux progrès.
        comparable = jadis and jadis["presences"] > 0
        trop_court = comparable and cle == "nouvelles" and not nouveaux_comparables(avant.date_from)
        cartes.append({"nom": nom, "valeur": nombre(ici[cle]), "detail": detail,
                       **({"sens": "", "texte": TROP_COURT} if trop_court else
                          _comparer(ici[cle], jadis[cle], repere=_repere(flt)) if comparable else
                          {"sens": "", "texte": "Pas de chiffre un an plus tôt" if avant else ""})})
    inconnus = qui["qpv"].get("inconnu", 0)
    note = f"Quartier inconnu pour {pluriel(inconnus, 'personne')}" if inconnus else ""
    if qui["qpv"].get("qpv"):
        n = qui["qpv"]["qpv"]
        cartes.append({"nom": "En quartier prioritaire", "valeur": f"{_part(n, qui['total'])} %", "sens": "",
                       "texte": f"{pluriel(n, 'personne')} sur {nombre(qui['total'])}", "detail": note})
    else:
        cartes.append({"nom": "Quartiers représentés", "valeur": nombre(qui["n_quartiers"]), "sens": "",
                       "texte": "", "detail": note})
    return cartes


def _periodes(flt, aujourd_hui: date) -> list[dict]:
    an = aujourd_hui.year
    fin_mois = (aujourd_hui.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    choix = [("Cette année", date(an, 1, 1), date(an, 12, 31)), ("Depuis la rentrée", rentree(aujourd_hui), aujourd_hui),
             ("Ce mois-ci", aujourd_hui.replace(day=1), fin_mois),
             ("L'an dernier", date(an - 1, 1, 1), date(an - 1, 12, 31))]
    return [{"nom": nom, "ici": (flt.date_from, flt.date_to) == (de, a),
             "lien": _lien(flt, date_from=de.isoformat(), date_to=a.isoformat())} for nom, de, a in choix]


def _meme_perimetre(flt) -> str:
    """Sans le regroupement par mois : il ferait revenir sur l'analyse détaillée
    au lieu de cette page (« Retour » recopie l'adresse reçue)."""
    sans = copy(flt)
    sans.group_by = None
    return _export_query_string_from_filter(sans)


def _suites(flt) -> list[tuple[str, str]]:
    from app.services.modules import module_enabled

    ou = _meme_perimetre(flt)
    suites = [("Exporter ces chiffres", f"{url_for('statsimpact.exports')}?{ou}"),
              ("Analyse détaillée : tableaux, horaires, parcours", f"{url_for(PAGE)}?{ou}&vue=complete")]
    if module_enabled("pedagogie") and can("pedagogie:view"):
        suites.append(("Acquis et apprentissages", url_for("statsimpact.stats_pedagogie")))
    if any(can(droit) for droit in BILANS):
        suites.append(("Préparer un bilan", url_for("main.hub_bilans")))
    return suites


def construire(aujourd_hui: date | None = None) -> dict:
    aujourd_hui = aujourd_hui or date.today()
    flt = filtres(aujourd_hui)
    avant = un_an_plus_tot(flt, aujourd_hui)
    tout_voir = _user_can_view_all_stats(current_user)
    secteur = _resolve_secteur_scope(flt)
    choisis = _selected_atelier_ids(flt)
    large = copy(flt)
    large.date_from = (avant or flt).date_from
    proposes = ateliers_selectionnables(large, inclure_inactifs=True)
    arretes, compris = [], bool(request.args.get("arretes")) and not choisis
    if compris:
        flt.atelier_ids = [a.id for a in proposes]
        if avant:
            avant.atelier_ids = flt.atelier_ids
    elif not choisis:
        arretes = ateliers_arretes(flt, avant)
    qui = publics(flt)
    noms = [a.nom for a in proposes if a.id in choisis]
    fin = min(flt.date_to, aujourd_hui) if flt.date_from <= aujourd_hui else flt.date_to
    de = jour_mois(flt.date_from) if flt.date_from.year == fin.year else _date_entiere(flt.date_from)
    ou = "Tous les secteurs" if not secteur else secteur
    if choisis:
        ou = " et ".join(noms) if 0 < len(noms) < 3 else f"{len(choisis)} ateliers choisis"
    lignes = ateliers(flt, avant)
    return {
        "nombre": nombre, "titre": ou, "phrase": f"Du {de} au {_date_entiere(fin)}", "sans_secteur": secteur == "__restricted__",
        "vide": not qui["total"], "cartes": _cartes(flt, avant, qui) if qui["total"] else [],
        "rythme": rythme(flt, avant, aujourd_hui) if qui["total"] else None,
        "ateliers": lignes, "un_atelier": bool(choisis) and len(noms) == 1, "max_ateliers": MAX_ATELIERS + (len(lignes) == MAX_ATELIERS + 1),
        "secteurs": secteurs(flt) if tout_voir and not secteur and not choisis else [],
        "publics": qui, "arretes": arretes, "arretes_compris": compris,
        "avec_arretes": _lien(flt, arretes="1"), "sans_arretes": _lien(flt, arretes=None),
        "tout": _lien(flt, atelier_ids=None, atelier_id=None, arretes=None) if choisis else "",
        "periodes": _periodes(flt, aujourd_hui), "suites": _suites(flt),
        "completer": f"{url_for('statsimpact.qualite_donnees')}?{_meme_perimetre(flt)}",
        "filtre": {"de": flt.date_from.isoformat(), "a": flt.date_to.isoformat(), "secteur": flt.secteur or "",
                   "choisis": choisis, "ateliers": proposes, "plusieurs_secteurs": len({a.secteur for a in proposes}) > 1,
                   "secteurs": _secteurs_possibles() if tout_voir else []},
    }


def _secteurs_possibles() -> list[str]:
    """Les mêmes que dans l'analyse détaillée."""
    return [s for (s,) in db.session.query(AtelierActivite.secteur).filter(
        AtelierActivite.is_deleted.is_(False), AtelierActivite.is_active.is_(True)).distinct()
        .order_by(AtelierActivite.secteur) if s]
