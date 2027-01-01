"""Les petits services du quotidien, chacun sur un écran.

Appeler un absent, écrire au groupe, remplir l'appel au stylo, retrouver qui ne
vient plus, savoir qui est dans les murs, afficher la semaine ou le Wi-Fi,
laisser un mot à l'équipe, penser aux anniversaires.

Rien ici n'élargit ce qu'un compte peut voir : une séance suit la portée de
l'émargement, un téléphone ou un courriel celle de la fiche de la personne.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, timedelta

import segno
from flask import url_for
from segno.helpers import make_wifi_data
from sqlalchemy import extract, func, or_
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import (
    AtelierActivite, InscriptionActivite, InstanceSettings, Participant, PresenceActivite, SessionActivite,
)
from app.nouvelle_interface.accueil import (
    _attendus, _fiche_seance, _majuscule, _salles, _seances, jour_en_toutes_lettres, jour_mois,
)
from app.nouvelle_interface.appel import _jour, feuille, nom_de
from app.rbac import can
from app.services.access_scope import seances_du_secteur
from app.services.poste_travail import JOURS_FR
from app.services.presences_comptees import VENUES_REELLES, date_seance, seance_non_annulee, seance_tenue, venue_reelle


def _s(n: int) -> str:
    return "s" if n > 1 else ""


# ------------------------------------------------- joindre les personnes

def contacts(ids) -> dict[int, dict]:
    """Téléphone et courriel des fiches que ce compte peut ouvrir ; les autres n'y sont pas.

    Faire l'appel d'une personne ne donne pas ses coordonnées : la règle est
    celle de sa fiche (``personnes.peut_ouvrir``), en une seule requête.
    """
    from app.nouvelle_interface.personnes import _ouvrables

    ids = set(ids)
    if not ids or not can("participants:view"):
        return {}
    lignes = db.session.query(Participant.id, Participant.telephone, Participant.email).filter(
        Participant.id.in_(ids), Participant.id.in_(_ouvrables()))
    return {i: {"telephone": (tel or "").strip(), "appeler": re.sub(r"[^\d+]", "", tel or ""),
                "email": (mail or "").strip()} for i, tel, mail in lignes}


#: Au-delà, certains logiciels de courrier n'ouvrent plus le lien.
MAX_LIEN_COURRIEL = 1800


def _groupe_inscrits(atelier) -> set[int]:
    """Inscrits à l'atelier entier, ou à l'une de ses séances à venir."""
    a_venir = db.select(SessionActivite.id).where(
        SessionActivite.atelier_id == atelier.id, SessionActivite.is_deleted.is_(False), seance_non_annulee(),
        date_seance() >= date.today())
    return {i for (i,) in db.session.query(InscriptionActivite.participant_id).filter(
        InscriptionActivite.atelier_id == atelier.id, InscriptionActivite.statut == "inscrit",
        or_(InscriptionActivite.session_id.is_(None), InscriptionActivite.session_id.in_(a_venir)))}


def _groupe_recents(atelier, seances: int = 5) -> set[int]:
    recentes = [i for (i,) in db.session.query(SessionActivite.id).filter(
        SessionActivite.atelier_id == atelier.id, SessionActivite.is_deleted.is_(False), seance_tenue(),
        SessionActivite.presences.any(PresenceActivite.presence_type.in_(VENUES_REELLES)))
        .order_by(date_seance().desc(), SessionActivite.id.desc()).limit(seances)]
    return {i for (i,) in db.session.query(PresenceActivite.participant_id).filter(
        PresenceActivite.session_id.in_(recentes), venue_reelle())} if recentes else set()


def courriels(atelier, qui: str | None) -> dict:
    """Les adresses d'un groupe, prêtes à coller en copie cachée ; et qui n'en a pas."""
    groupes = {"inscrits": _groupe_inscrits(atelier), "recents": _groupe_recents(atelier)}
    if qui not in groupes:
        qui = "inscrits" if groupes["inscrits"] else "recents"
    personnes = (Participant.query.filter(Participant.id.in_(groupes[qui]), ~Participant.nom.like("ANONYME%"))
                 .order_by(func.lower(Participant.prenom), func.lower(Participant.nom)).all()) if groupes[qui] else []
    fiches, adresses, sans = contacts(p.id for p in personnes), {}, []
    for p in personnes:
        if p.id not in fiches:
            continue
        mail = fiches[p.id]["email"]
        # Un « , » ou un « ; » dans une adresse mal tapée en casserait toute la liste.
        if re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", mail):
            # Une famille partage souvent la même adresse : un seul envoi.
            adresses.setdefault(mail.lower(), mail)
        else:
            sans.append({"nom": nom_de(p), "a_corriger": mail, **fiches[p.id],
                         "fiche": url_for("participants.synthese_participant", participant_id=p.id)})
    lien = "mailto:?bcc=" + ",".join(adresses.values())
    ici = {"atelier_id": atelier.id}
    return {
        "nom": atelier.nom, "retour": url_for("activite.sessions", **ici), "liste": "; ".join(adresses.values()),
        "nb": len(adresses), "sans": sans, "fermees": len(personnes) - len(fiches),
        "lien": lien if adresses and len(lien) <= MAX_LIEN_COURRIEL else "",
        "onglets": [{"nom": f"{nom} : {len(groupes[cle])}", "ici": cle == qui,
                     "lien": url_for("nouvelle.atelier_courriels", qui=cle, **ici)}
                    for cle, nom in (("inscrits", "Inscriptions en cours"), ("recents", "Venues récentes"))],
    }


# ------------------------------------------------------ l'appel au stylo

LIGNES_VIDES = 8


def papier(s, telephones: bool) -> dict:
    """La feuille à remplir au stylo : Wi-Fi en panne, sortie, tablette vide."""
    f, fiche, jour = feuille(s), _fiche_seance(s, set(), _salles([s])), _jour(s)
    gens = f["gens"] + f["habitues"]
    return {
        "id": s.id, "nom": s.atelier.nom, "gens": gens, "vides": LIGNES_VIDES, "telephones": telephones,
        "quand": ", ".join(m for m in (_majuscule(jour_en_toutes_lettres(jour)) + f" {jour.year}" if jour else "",
                                       fiche["horaire"], fiche["salle"]) if m),
        "peut_telephoner": any(g["appeler"] or (g["enfant"] or {}).get("proches") for g in gens),
        "consignes": any((g["enfant"] or {}).get("consigne") for g in gens), "refus": any(g["sans_photo"] for g in gens),
        "retour": url_for("activite.emargement", session_id=s.id),
    }


# --------------------------------------------------- on ne les voit plus

VENUES_HABITUE = 3
SEANCES_MANQUEES = 3
#: Tous les jours de l'atelier confondus : rattrape un atelier qui a changé de jour.
SEANCES_MANQUEES_TOUS_JOURS = 6
#: L'atelier tourne encore, et la personne n'est pas partie depuis une éternité.
ATELIER_VIVANT = 60
DERNIERE_VENUE = 183


def _ne_vient_plus(venues: set[date], excuses: set[date], dates: list[date]) -> bool:
    """``dates`` : celles de l'atelier où l'appel a été fait, de la plus récente à la plus ancienne.

    On regarde les jours où la personne vient d'habitude : quelqu'un du lundi
    n'a pas « manqué » les séances du jeudi. Une absence excusée n'est pas une
    disparition : on sait pourquoi la personne n'est pas là.
    """
    if len(venues) < VENUES_HABITUE:
        return False
    jours = {d.weekday() for d in venues}
    vues = venues | excuses

    def manquees(liste, combien):
        return len(liste) >= combien and not vues & set(liste[:combien])

    return manquees([d for d in dates if d.weekday() in jours], SEANCES_MANQUEES) or \
        manquees(dates, SEANCES_MANQUEES_TOUS_JOURS)


def disparus(aujourd_hui: date | None = None) -> dict:
    aujourd_hui = aujourd_hui or date.today()
    # La séance du jour ne compte pas : son appel est peut-être en cours.
    seances = {i: (atelier, jour) for i, atelier, jour in
               db.session.query(SessionActivite.id, SessionActivite.atelier_id, date_seance())
               .join(AtelierActivite, AtelierActivite.id == SessionActivite.atelier_id)
               .filter(SessionActivite.session_type == "COLLECTIF", SessionActivite.is_deleted.is_(False),
                       AtelierActivite.is_deleted.is_(False), AtelierActivite.is_active.is_(True),
                       seance_non_annulee(), date_seance() < aujourd_hui,
                       date_seance() >= aujourd_hui - timedelta(days=365), seances_du_secteur())}
    dates, venues, excuses = defaultdict(set), defaultdict(set), defaultdict(set)
    portee = db.select(SessionActivite.id).join(SessionActivite.atelier).where(
        SessionActivite.session_type == "COLLECTIF", date_seance() < aujourd_hui,
        date_seance() >= aujourd_hui - timedelta(days=365))
    for sid, pid, etat in db.session.query(PresenceActivite.session_id, PresenceActivite.participant_id,
                                           PresenceActivite.presence_type).filter(PresenceActivite.session_id.in_(portee)):
        if sid not in seances:
            continue
        atelier, jour = seances[sid]
        dates[atelier].add(jour)  # l'appel a été fait ce jour-là
        (venues if (etat or "present") in VENUES_REELLES else excuses)[(atelier, pid)].add(jour)
    trouves = []
    for (atelier, pid), jours in venues.items():
        rangees = sorted(dates[atelier], reverse=True)
        derniere = max(jours)
        if (aujourd_hui - rangees[0]).days <= ATELIER_VIVANT and (aujourd_hui - derniere).days <= DERNIERE_VENUE \
                and _ne_vient_plus(jours, excuses[(atelier, pid)], rangees):
            trouves.append((atelier, pid, derniere, len(jours)))
    ids = {pid for _a, pid, _d, _n in trouves}
    if not ids:
        return {"groupes": [], "total": 0}
    personnes = {p.id: p for p in Participant.query.filter(Participant.id.in_(ids), ~Participant.nom.like("ANONYME%"))}
    noms = dict(db.session.query(AtelierActivite.id, AtelierActivite.nom).filter(
        AtelierActivite.id.in_({a for a, *_ in trouves})))
    # Vue ailleurs au centre depuis : ce n'est pas la même inquiétude.
    revues = dict(db.session.query(PresenceActivite.participant_id, func.max(date_seance()))
                  .join(SessionActivite, SessionActivite.id == PresenceActivite.session_id)
                  .filter(PresenceActivite.participant_id.in_(ids), venue_reelle(), seance_tenue(aujourd_hui),
                          SessionActivite.is_deleted.is_(False)).group_by(PresenceActivite.participant_id))
    joindre, groupes = contacts(ids), defaultdict(list)
    for atelier, pid, derniere, nb in trouves:
        if pid not in personnes:
            continue
        c, revue = joindre.get(pid), revues.get(pid)
        groupes[noms[atelier]].append({
            "nom": nom_de(personnes[pid]), "derniere": derniere, "ailleurs": bool(revue and revue > derniere),
            "detail": f"{nb} venues cette année, la dernière le {jour_mois(derniere)}",
            "revue": jour_mois(revue) if revue else "", "ouverte": c is not None, **(c or {}),
            "fiche": url_for("participants.synthese_participant", participant_id=pid) if c is not None else ""})
    for liste in groupes.values():
        liste.sort(key=lambda g: (g["ailleurs"], -g["derniere"].toordinal(), g["nom"].lower()))
    return {"groupes": sorted(groupes.items(), key=lambda g: g[0].lower()),
            "total": len({pid for _a, pid, _d, _n in trouves if pid in personnes})}


# -------------------------------------------------- qui est là maintenant

#: On arrive un peu avant, on repart un peu après.
MARGE = 15


def dans_les_murs(instant: datetime | None = None) -> dict:
    """Les présents des séances en cours, salle par salle.

    Les autres secteurs apparaissent en nombre, sans aucun nom : pour vider un
    bâtiment, il faut savoir combien de personnes chercher, et où.
    """
    instant = instant or datetime.now()
    minute = instant.hour * 60 + instant.minute
    toutes = (SessionActivite.query.join(AtelierActivite, AtelierActivite.id == SessionActivite.atelier_id)
              .options(joinedload(SessionActivite.atelier))
              .filter(SessionActivite.is_deleted.is_(False), AtelierActivite.is_deleted.is_(False),
                      seance_non_annulee(), date_seance() == instant.date()).all())
    miennes = {s.id for s in _seances(date_seance() == instant.date())}
    presents = defaultdict(list)
    for sid, p in (db.session.query(PresenceActivite.session_id, Participant)
                   .join(Participant, Participant.id == PresenceActivite.participant_id)
                   .filter(PresenceActivite.session_id.in_([s.id for s in toutes]), venue_reelle())) if toutes else ():
        presents[sid].append(p)
    attendus, salles = _attendus(toutes), _salles(toutes)
    lignes, la = [], set()
    for s in toutes:
        f, gens = _fiche_seance(s, set(), salles), presents[s.id]
        # Sans horaire, on ne sait pas : la séance ne s'affiche que si quelqu'un y est noté.
        if f["debut"] is None and not gens or \
                f["debut"] is not None and not f["debut"] - MARGE <= minute <= f["fin"] + MARGE:
            continue
        la |= {p.id for p in gens}
        ici = s.id in miennes
        lignes.append({"salle": f["salle"] or "Salle non précisée", "sans_salle": not f["salle"], "nom": f["nom"],
                       "horaire": f["horaire"], "nb": len(gens), "ouverte": ici, "lien": f["lien"] if ici else "",
                       "gens": sorted((nom_de(p) for p in gens), key=str.lower) if ici else [],
                       "attendus": len(attendus[s.id])})
    lignes.sort(key=lambda x: (x["sans_salle"], x["salle"].lower(), x["horaire"]))
    return {"heure": f"{instant.hour} h {instant.minute:02d}", "jour": jour_en_toutes_lettres(instant.date()),
            "lignes": lignes, "total": len(la), "sans_appel": sum(not x["nb"] for x in lignes)}


# ------------------------------------------------ la semaine à afficher

def _lundi(jour: date) -> date:
    return jour - timedelta(days=jour.weekday())


def semaine_par_defaut(aujourd_hui: date) -> date:
    """À partir du vendredi, on prépare l'affiche de la semaine suivante."""
    return _lundi(aujourd_hui) + timedelta(days=7 if aujourd_hui.weekday() >= 4 else 0)


def programme(jour: date | None, exclus: set[int], aujourd_hui: date | None = None) -> dict:
    """Les ateliers collectifs de la semaine, tout le centre, sans aucun nom de personne.

    Même contenu que le programme public déjà téléchargeable, moins les séances
    annulées ; jamais un rendez-vous individuel, qui désignerait quelqu'un.
    """
    lundi = _lundi(jour) if jour else semaine_par_defaut(aujourd_hui or date.today())
    dimanche = lundi + timedelta(days=6)
    seances = (SessionActivite.query.join(AtelierActivite, AtelierActivite.id == SessionActivite.atelier_id)
               .options(joinedload(SessionActivite.atelier))
               .filter(SessionActivite.session_type == "COLLECTIF", AtelierActivite.type_atelier != "INDIVIDUEL_MENSUEL",
                       SessionActivite.is_deleted.is_(False), AtelierActivite.is_deleted.is_(False),
                       seance_non_annulee(), date_seance() >= lundi, date_seance() <= dimanche).all())
    salles, jours, ateliers = _salles(seances), defaultdict(list), {}
    for s in seances:
        ateliers[s.atelier_id] = s.atelier.nom
        if s.atelier_id not in exclus:
            f = _fiche_seance(s, set(), salles)
            jours[_jour(s)].append({"nom": f["nom"], "horaire": f["horaire"], "salle": f["salle"], "debut": f["debut"]})
    for liste in jours.values():
        liste.sort(key=lambda f: (f["debut"] is None, f["debut"] or 0, f["nom"].lower()))
    mois = "" if lundi.month == dimanche.month else f" {jour_mois(lundi).split(' ', 1)[1]}"
    premier = "1er" if lundi.day == 1 else str(lundi.day)
    # Ce qui est décoché le reste d'une semaine à l'autre ; un atelier qui apparaît est coché.
    autre = {"sans": sorted(exclus)} if exclus else {}
    return {
        "titre": f"Du {premier}{mois} au {jour_mois(dimanche)} {dimanche.year}", "lundi": lundi.isoformat(),
        "jours": [{"nom": _majuscule(JOURS_FR[j.weekday()]), "date": jour_mois(j), "seances": jours[j]} for j in sorted(jours)],
        "serre": sum(map(len, jours.values())) > 16,
        "ateliers": [{"id": i, "nom": n, "garde": i not in exclus}
                     for i, n in sorted(ateliers.items(), key=lambda a: a[1].lower())],
        "exclus_ailleurs": sorted(exclus - set(ateliers)),
        "avant": url_for("nouvelle.programme_semaine", semaine=(lundi - timedelta(days=7)).isoformat(), **autre),
        "apres": url_for("nouvelle.programme_semaine", semaine=(lundi + timedelta(days=7)).isoformat(), **autre),
    }


# ------------------------------------------------------- l'affiche Wi-Fi

def wifi(nom: str, mot_de_passe: str, cache: bool) -> dict:
    """L'affiche et son code. Rien n'est enregistré, ni ici ni dans la sauvegarde."""
    nom, probleme = nom.strip(), ""
    if not nom:
        probleme = "Il manque le nom du réseau."
    elif len(nom.encode()) > 32:
        probleme = "Ce nom est trop long pour un réseau Wi-Fi : 32 caractères au plus."
    elif mot_de_passe and not 8 <= len(mot_de_passe) <= 63:
        probleme = "Un mot de passe Wi-Fi a entre 8 et 63 caractères. Vérifiez-le sur la box ou l'étiquette."
    page = {"nom": nom, "mot_de_passe": mot_de_passe, "cache": cache, "probleme": probleme, "code": ""}
    if not probleme:
        texte = make_wifi_data(ssid=nom, password=mot_de_passe or None, security="WPA" if mot_de_passe else None,
                               hidden=cache)
        page["code"] = segno.make(texte, error="M", micro=False).svg_inline(border=2, omitsize=True)
    return page


# ----------------------------------------------------------- le mot du jour

MAX_MOT = 200
DUREES = (("0", "Aujourd'hui seulement"), ("1", "Jusqu'à demain soir"), ("7", "Pendant une semaine"))


def mot_du_jour(aujourd_hui: date | None = None) -> dict | None:
    """Le mot en cours, ou None. L'accueil s'affiche même si la lecture échoue."""
    from app.nouvelle_interface.accueil import _sans_casser

    def lire():
        aujourd = aujourd_hui or date.today()
        ligne = InstanceSettings.query.first()
        if ligne is None or not ligne.mot_du_jour or (ligne.mot_du_jour_fin and ligne.mot_du_jour_fin < aujourd):
            return None
        fin = ligne.mot_du_jour_fin
        ecart = (fin - aujourd).days if fin else 0
        return {"texte": ligne.mot_du_jour, "auteur": ligne.mot_du_jour_auteur or "",
                "jusqu_a": "aujourd'hui" if not ecart else "jusqu'à demain" if ecart == 1
                else f"jusqu'au {jour_en_toutes_lettres(fin)}"}

    return _sans_casser(lire, None)


def noter_mot(texte: str, duree: str, auteur: str, aujourd_hui: date | None = None) -> str:
    """Écrit, remplace ou efface le mot. Renvoie ce qui empêche de l'écrire, sinon rien."""
    from app.services.instance_settings import get_or_create_instance_settings

    texte = " ".join((texte or "").split())
    if len(texte) > MAX_MOT:
        return f"Le mot fait {len(texte)} caractères : {MAX_MOT} au plus."
    jours = int(duree) if duree in dict(DUREES) else 0
    ligne = get_or_create_instance_settings()
    ligne.mot_du_jour = texte or None
    ligne.mot_du_jour_fin = (aujourd_hui or date.today()) + timedelta(days=jours) if texte else None
    ligne.mot_du_jour_auteur = (auteur or "")[:120] or None if texte else None
    db.session.commit()
    return ""


# ------------------------------------------------------- les anniversaires

MAX_ANNIVERSAIRES = 8


def anniversaires(aujourd_hui: date) -> dict | None:
    """Aujourd'hui et les six jours suivants, parmi les personnes venues dans l'année.

    Le 1er janvier est écarté : c'est la date qu'on écrit quand le jour de
    naissance n'est pas connu, et la moitié du centre fêterait le Nouvel An.
    """
    from app.nouvelle_interface.personnes import _ouvrables, _venues

    if not can("participants:view"):
        return None
    jours = [aujourd_hui + timedelta(days=i) for i in range(7)]
    cles = {(j.month, j.day): j for j in jours if (j.month, j.day) != (1, 1)}
    # Né un 29 février : fêté le 28 les autres années.
    if (2, 28) in cles and cles[(2, 28)] + timedelta(days=1) == date(cles[(2, 28)].year, 3, 1):
        cles[(2, 29)] = cles[(2, 28)]
    mois, jour = extract("month", Participant.date_naissance), extract("day", Participant.date_naissance)
    venus = {i for (i,) in _venues(PresenceActivite.participant_id).filter(
        date_seance() >= aujourd_hui - timedelta(days=365)).distinct()}
    if not venus:
        return None
    trouves = [p for p in Participant.query.filter(
        Participant.date_naissance.isnot(None), Participant.id.in_(_ouvrables()), ~Participant.nom.like("ANONYME%"),
        or_(*((mois == m) & (jour == d) for m, d in cles))) if p.id in venus] if cles else []
    if not trouves:
        return None
    trouves.sort(key=lambda p: (cles[(p.date_naissance.month, p.date_naissance.day)], nom_de(p).lower()))

    def quand(j):
        ecart = (j - aujourd_hui).days
        return "Aujourd'hui" if not ecart else "Demain" if ecart == 1 else _majuscule(jour_en_toutes_lettres(j))

    lignes = [{"nom": nom_de(p), "quand": quand(cles[(p.date_naissance.month, p.date_naissance.day)]),
               "fiche": url_for("participants.synthese_participant", participant_id=p.id)}
              for p in trouves[:MAX_ANNIVERSAIRES]]
    return {"lignes": lignes, "reste": len(trouves) - len(lignes)}
