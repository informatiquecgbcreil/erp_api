"""Un atelier et ses séances ; créer un atelier et toutes ses séances d'un coup.

Mêmes adresses que les écrans habituels, qui restent ouverts avec
``?vue=complete``. Les gestes sur les séances cochées partent à la même route
(``activite.sessions_actions``).

À la création, les dates se voient avant d'exister : ``plan`` relit tout le
formulaire à chaque changement, et l'enregistrement repart du même calcul. Ce
qui est créé est donc ce qui était affiché, avec ou sans JavaScript.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from flask import render_template, request, url_for
from werkzeug.datastructures import MultiDict

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import SessionActivite
from app.nouvelle_interface import active
from app.nouvelle_interface.accueil import _attendus, _fiche_seance, _majuscule, _salles, heure, jour_en_toutes_lettres, jour_mois
from app.nouvelle_interface.seances import _presents
from app.rbac import can
from app.services.poste_travail import JOURS_FR, MOIS_FR
from app.services.presences_comptees import date_seance
from app.statsimpact.engine import _parse_time_minutes

PAGE = "activite.sessions"
MAX_LIGNES = 30
DERNIERES = 8
#: Peu de salles : toutes sous les yeux. Au-delà, les autres se déplient.
MAX_SALLES = 6
MAX_JOURS = 400
SANS_SALLE = "0"


def demandee() -> bool:
    return active() and request.args.get("vue") != "complete" and request.args.get("corbeille") != "1"


def saisie_demandee() -> bool:
    return active() and request.args.get("vue") != "complete"


def vient_d_ici() -> bool:
    return request.form.get("ecran") == "simple"


def montrer(atelier) -> str:
    return render_template("nouvelle/atelier.html", page=page(atelier), AIDE_PAGE=AIDE_NOUVELLE["atelier"])


def montrer_saisie(v=None, atelier=None, probleme: str = "") -> str:
    return render_template("nouvelle/atelier_creer.html", page=page_saisie(v, atelier, probleme),
                           AIDE_PAGE=AIDE_NOUVELLE["atelier_creer"])


# ------------------------------------------------------------- les salles

def noms_salles() -> dict[int, str]:
    """Le nom court ; le chemin complet seulement si deux salles portent le même nom."""
    from app.services.salles import espaces_reservables

    salles = espaces_reservables()
    vus = Counter(e.nom for e in salles)
    return {e.id: e.nom if vus[e.nom] == 1 else e.chemin for e in salles}


def salles_a_choisir() -> list[dict]:
    from app.services.salles import espaces_reservables

    noms = noms_salles()
    return [{"id": e.id, "nom": noms[e.id], "places": e.capacite_affichee} for e in espaces_reservables()]


def etat_des_salles(espaces, dates, h1, h2, choisie, places: int = 0) -> tuple[list[dict], dict]:
    """Chaque salle, libre ou non à toutes ces dates ; et ce qui gêne dans celle choisie."""
    from app.services.salles import occupations_genantes

    noms, choisie, salles = noms_salles(), choisie or SANS_SALLE, []
    genes = occupations_genantes(espaces, dates, h1, h2) if dates else {}
    for e in espaces:
        n = len(genes.get(e.id, {}))
        dispo = "" if not dates else (f"Prise {n} fois" if len(dates) > 1 else "Prise") if n else \
            "Libre à chaque fois" if len(dates) > 1 else "Libre"
        salles.append({"id": str(e.id), "nom": noms.get(e.id, e.chemin), "places": e.capacite_affichee, "prise": n, "dispo": dispo,
                       "ici": str(e.id) == choisie, "petite": bool(places and e.capacite_affichee and places > e.capacite_affichee)})
    if len(salles) > MAX_SALLES:
        salles.sort(key=lambda s: (not s["ici"], s["prise"] > 0, s["petite"], s["places"] or 9999, s["nom"].lower()))
    return salles, genes.get(int(choisie), {}) if choisie.isdigit() else {}


# -------------------------------------------------------------- un atelier

def _jour(s) -> date | None:
    return s.rdv_date or s.date_session


def _debut(s) -> int:
    return _parse_time_minutes(s.rdv_debut or s.heure_debut) or 0


def _annulee(s) -> bool:
    return (s.statut or "").strip().lower() == "annulee"


def dire_date(jour: date, *, annee: bool = False) -> str:
    texte = _majuscule(jour_en_toutes_lettres(jour))
    return f"{texte} {jour.year}" if annee or jour.year != date.today().year else texte


def liste_jours(numeros) -> str:
    """« Le lundi et le jeudi »."""
    mots = [f"le {JOURS_FR[n]}" for n in sorted(numeros)]
    return _majuscule(" et ".join([", ".join(mots[:-1]), mots[-1]] if len(mots) > 1 else mots))


def habitude(seances) -> dict:
    """Jour, heures et salle qui reviennent le plus souvent aux dernières séances."""
    suites = [(_jour(s).weekday(), s.heure_debut or "", s.heure_fin or "", s.espace_id)
              for s in seances if _jour(s) and not _annulee(s)]
    if not suites:
        return {}
    (jour, debut, fin, espace_id), _n = Counter(suites).most_common(1)[0]
    autres = {j for j, d, f, _e in suites if (d, f) == (debut, fin) and
              sum(1 for x in suites if x[0] == j) * 3 >= len(suites)}
    return {"jours": sorted(autres | {jour}), "debut": debut, "fin": fin, "espace_id": espace_id}


def _phrase(atelier, h: dict, salles: dict) -> str:
    if atelier.type_atelier == "INDIVIDUEL_MENSUEL":
        return "En rendez-vous, une personne à la fois"
    if not h:
        return "Pas encore de séance"
    debut, fin = _parse_time_minutes(h["debut"]), _parse_time_minutes(h["fin"])
    heures = f" de {heure(debut)} à {heure(fin)}" if debut is not None and fin is not None else ""
    salle = salles.get(h["espace_id"], "")
    return liste_jours(h["jours"]) + heures + (f", {salle[:1].lower()}{salle[1:]}" if salle else "")


def _ligne(s, salles: dict, presents: dict, notees: set, aujourd_hui: date) -> dict:
    from app.activite.helpers import _can_access_activity_secteur

    f, jour, annulee = _fiche_seance(s, set(), salles), _jour(s), _annulee(s)
    passee, nb = bool(jour and jour < aujourd_hui), presents.get(s.id, 0)
    oubliee = passee and not annulee and s.id not in notees
    etat = "Annulée" if annulee else "" if not passee else "Appel oublié" if oubliee else \
        f"{nb} venu{'s' if nb > 1 else ''}" if nb else "Personne n'est venu"
    # « Titre : corriger » : le lien doit se comprendre lu tout seul.
    return {"id": s.id, "jour": dire_date(jour) if jour else "Sans date",
            "detail": ", ".join(x for x in (f["horaire"], f["salle"] or ("" if passee else "sans salle")) if x),
            "etat": etat, "fort": annulee or oubliee, "annulee": annulee, "vide": oubliee, "salle": s.espace_id or 0,
            "cochable": _can_access_activity_secteur(s.secteur), "feuille": f["lien"],
            "corriger": url_for("activite.session_edit_schedule", session_id=s.id),
            "competences": url_for("activite.session_skills", session_id=s.id),
            "questionnaire": url_for("questionnaires.respond", session_id=s.id) if can("questionnaires:respond") else ""}


def _notees(seances) -> set[int]:
    """Séances où au moins une présence ou une absence est écrite : l'appel a été fait."""
    from app.models import PresenceActivite

    ids = [s.id for s in seances]
    return {i for (i,) in db.session.query(PresenceActivite.session_id).filter(
        PresenceActivite.session_id.in_(ids)).distinct()} if ids else set()


def _prochaine(a_venir, salles, aujourd_hui) -> dict | None:
    s = next((x for x in a_venir if not _annulee(x)), None)
    if s is None:
        return None
    from app.services.inscriptions import capacite_cible

    f, jour, inscrits = _fiche_seance(s, set(), salles), _jour(s), len(_attendus([s])[s.id])
    places = capacite_cible(s.atelier, s)
    quand = "Aujourd'hui" if jour == aujourd_hui else "Demain" if jour == aujourd_hui + timedelta(days=1) else dire_date(jour)
    if not inscrits:
        qui = "Personne n'est encore inscrit"
    else:
        qui = f"{inscrits} inscrit{'s' if inscrits > 1 else ''}"
        qui += "" if not places else ", toutes les places sont prises" if inscrits >= places else f" pour {places} places"
    return {"quand": quand + (f", {heure(f['debut'])}" if f["debut"] is not None else ""), "qui": qui, "lien": f["lien"]}


def _inscrits(atelier) -> dict | None:
    from app.services.inscriptions import compteurs

    if not can("inscriptions:view"):
        return None
    return {**compteurs(atelier), "lien": url_for("activite.inscriptions_atelier", atelier_id=atelier.id),
            "peut_inscrire": can("inscriptions:edit")}


def _frequentation(passees, presents, notees) -> dict | None:
    """Les huit dernières séances où l'appel a été fait : un oubli n'est pas un zéro."""
    tenues = [s for s in passees if not _annulee(s) and s.id in notees][:DERNIERES][::-1]
    if len(tenues) < 2:
        return None
    nombres = [presents.get(s.id, 0) for s in tenues]
    haut, places = max(nombres) or 1, {s.capacite for s in tenues}
    combien = f"{'huit' if len(tenues) == DERNIERES else len(tenues)} dernières séances"
    pour = f", pour {places.copy().pop()} places" if len(places) == 1 and None not in places and 0 not in places else ""
    return {"moyenne": round(sum(nombres) / len(nombres)), "phrase": f"Aux {combien}{pour}",
            "dit": f"Présents aux {combien}{pour} : {', '.join(map(str, nombres))}.",
            "barres": [{"nb": n, "part": round(n / haut, 3), "nom": f"{_jour(s).day}/{_jour(s).month}"}
                       for s, n in zip(tenues, nombres)]}


def page(atelier) -> dict:
    aujourd_hui, passees_ici = date.today(), request.args.get("quand") == "passees"
    toutes = SessionActivite.query.filter_by(atelier_id=atelier.id, is_deleted=False).order_by(
        date_seance().desc(), SessionActivite.id.desc()).all()
    a_venir = sorted((s for s in toutes if not _jour(s) or _jour(s) >= aujourd_hui),
                     key=lambda s: (_jour(s) or date.max, _debut(s), s.id))
    passees = sorted((s for s in toutes if _jour(s) and _jour(s) < aujourd_hui),
                     key=lambda s: (_jour(s), _debut(s), s.id), reverse=True)
    # Rien à venir : on ouvre sur ce qui a eu lieu, plutôt que sur une liste vide.
    passees_ici = passees_ici or (not a_venir and bool(passees) and request.args.get("quand") != "a_venir")
    liste = passees if passees_ici else a_venir
    limite = len(liste) if request.args.get("tout") == "1" else MAX_LIGNES
    presents, notees, salles = _presents(passees), _notees(passees), _salles(toutes)
    individuel, modifier = atelier.type_atelier == "INDIVIDUEL_MENSUEL", can("ateliers:edit")
    liens = []
    if modifier:
        liens.append(("Modifier l'atelier", url_for("activite.atelier_edit", atelier_id=atelier.id)))
    if can("pedagogie:view"):
        liens.append(("Compétences visées", url_for("pedagogie.objectifs", atelier_id=atelier.id)))
    if individuel:
        liens.append(("Documents du mois", url_for(PAGE, atelier_id=atelier.id, vue="complete")))
    if can("activite:restore") or can("activite:delete"):
        liens.append(("Corbeille", url_for(PAGE, atelier_id=atelier.id, corbeille=1)))
    liens.append(("Écran complet", url_for(PAGE, atelier_id=atelier.id, vue="complete")))
    if can("participants:view") and can("emargement:view"):
        liens.append(("Écrire un courriel au groupe", url_for("nouvelle.atelier_courriels", atelier_id=atelier.id)))
    if can("participants:view"):
        liens.append(("Envoyer à CSAT", url_for("participants.export_csat", atelier_id=atelier.id)))
    ici = {"atelier_id": atelier.id}
    return {
        "id": atelier.id, "nom": atelier.nom, "individuel": individuel, "modifier": modifier,
        "phrase": _phrase(atelier, habitude(a_venir or passees[:10]), salles),
        "ajouter": url_for("activite.session_new" if individuel else "activite.session_bulk_new", **ici),
        "prochaine": _prochaine(a_venir, salles, aujourd_hui), "passees": passees_ici,
        "onglets": [{"nom": f"À venir : {len(a_venir)}", "ici": not passees_ici, "lien": url_for(PAGE, quand="a_venir", **ici)},
                    {"nom": f"Passées : {len(passees)}", "ici": passees_ici, "lien": url_for(PAGE, quand="passees", **ici)}],
        "lignes": [_ligne(s, salles, presents, notees, aujourd_hui) for s in liste[:limite]],
        "encore": max(0, len(liste) - limite),
        "tout": url_for(PAGE, quand="passees" if passees_ici else "a_venir", tout=1, **ici),
        "retour": url_for(PAGE, quand="passees" if passees_ici else None, **ici),
        "salles": salles_a_choisir() if modifier and not passees_ici else [],
        "inscrits": _inscrits(atelier), "frequentation": _frequentation(passees, presents, notees), "liens": liens,
    }


# ------------------------------------------------- les dates, avant de créer

def _lire_date(texte) -> date | None:
    try:
        return date.fromisoformat((texte or "").strip())
    except ValueError:
        return None


def fins(debut: date) -> list[tuple[str, str, date]]:
    """Fins de trimestre jusqu'à la fin de l'année scolaire de ``debut``."""
    sortie, annee = [], debut.year
    for mois, jour in ((12, 31), (3, 31), (6, 30)):
        quand = date(annee, mois, jour)
        if quand < debut + timedelta(days=14):  # « Fin décembre » choisie le 29 ne ferait qu'une séance
            quand = date(annee + 1, mois, jour)
        sortie.append((str(mois), f"Fin {MOIS_FR[mois - 1]}", quand))
    juin = next(q for cle, _nom, q in sortie if cle == "6")
    return sorted((f for f in sortie if f[2] <= juin), key=lambda f: f[2])


def _regle(v, debut: date, fin: date | None, une: bool) -> list[date]:
    if une:
        return [debut]
    jours = {int(j) for j in v.getlist("weekday") if j in "0123456" and len(j) == 1}
    if not fin or not jours:
        return []
    return [d for i in range((fin - debut).days + 1) if (d := debut + timedelta(days=i)).weekday() in jours]


def _reprises(v) -> dict[date, tuple[bool, bool]]:
    """Les dates déjà montrées : (proposée d'office ?, cochée ?). Ce que la personne
    a retiré ou remis à la main survit à un changement de salle ou d'heure."""
    cochees, sortie = set(v.getlist("seance")), {}
    for brut in v.getlist("proposee"):
        iso, _, office = brut.partition(":")
        jour = _lire_date(iso)
        if jour:
            sortie[jour] = (office == "1", iso in cochees)
    return sortie


def depart(atelier=None) -> MultiDict:
    """Le formulaire tel qu'il s'ouvre : rien d'inventé, sauf ce que l'atelier fait déjà."""
    v = MultiDict({"type_atelier": "COLLECTIF", "date_debut": date.today().isoformat(), "sauter_feries": "1",
                   "sauter_vacances": "1", "espace_id": SANS_SALLE})
    v.setlist("fin", [fins(date.today())[-1][0]])
    if atelier is None:
        return v
    seances = SessionActivite.query.filter_by(atelier_id=atelier.id, is_deleted=False).order_by(
        date_seance().desc()).limit(12).all()
    h, derniere = habitude(seances), next((_jour(s) for s in seances if _jour(s)), None)
    debut = max(date.today(), derniere + timedelta(days=1)) if derniere else date.today()
    v["date_debut"], v["capacite"] = debut.isoformat(), str(atelier.capacite_defaut or "")
    v["espace_id"] = str(h.get("espace_id") or atelier.espace_id or SANS_SALLE)
    for champ, texte in (("heure_debut", h.get("debut")), ("heure_fin", h.get("fin"))):
        minutes = _parse_time_minutes(texte)  # « 14h » dans d'anciennes séances ; le champ veut « 14:00 »
        v[champ] = f"{minutes // 60:02d}:{minutes % 60:02d}" if minutes is not None else ""
    v.setlist("weekday", [str(j) for j in h.get("jours", [])])
    v["fin"] = fins(debut)[-1][0]
    return v


def _seances(n: int) -> str:
    return f"{n} séance{'s' if n > 1 else ''}"


def plan(v, atelier=None) -> dict:
    """Tout ce que le formulaire veut dire : les dates, l'état des salles, ce qui manque."""
    from app.services import vacances
    from app.services.salles import espaces_reservables

    aujourd_hui = date.today()
    rdv = atelier is None and v.get("type_atelier") == "INDIVIDUEL_MENSUEL"
    debut = _lire_date(v.get("date_debut"))
    choix_fins = fins(debut or aujourd_hui)
    cle = v.get("fin") if v.get("fin") in ("une", "date", *(c for c, *_ in choix_fins)) else choix_fins[-1][0]
    fin = _lire_date(v.get("date_fin")) if cle == "date" else next((q for c, _nom, q in choix_fins if c == cle), None)
    h1, h2 = _parse_time_minutes(v.get("heure_debut")), _parse_time_minutes(v.get("heure_fin"))
    heures = h1 is not None and h2 is not None and h1 < h2

    trop_loin = bool(debut and fin and (fin - debut).days > MAX_JOURS)
    dates = [] if rdv or not debut or trop_loin else _regle(v, debut, fin, cle == "une")
    sautes = vacances.jours_a_sauter(dates[0], dates[-1], feries=v.get("sauter_feries") == "1",
                                     vacances=v.get("sauter_vacances") == "1") if dates and cle != "une" else {}
    deja = {j for (j,) in db.session.query(SessionActivite.date_session).filter(
        SessionActivite.atelier_id == atelier.id, SessionActivite.is_deleted.is_(False),
        SessionActivite.date_session.isnot(None))} if atelier is not None else set()
    reprises, lignes = _reprises(v), []
    for d in dates:
        office = d not in sautes and d not in deja
        montree = reprises.get(d)
        on = montree[1] if montree and montree[0] == office else office
        lignes.append({"jour": d, "office": office, "on": on,
                       "raison": "déjà une séance ce jour-là" if d in deja else sautes.get(d, "")})
    bonnes = [x["jour"] for x in lignes if x["on"]]

    salles, prises = [], {}
    if not rdv:
        places = int(v.get("capacite") or v.get("capacite_defaut") or 0) if _entier(v) else 0
        salles, prises = etat_des_salles(espaces_reservables(), bonnes if heures else [], h1, h2, v.get("espace_id"), places)
    la_salle = next((s for s in salles if s["ici"]), None)

    mois: list[dict] = []
    for x in lignes:
        nom = _majuscule(MOIS_FR[x["jour"].month - 1])
        if not mois or mois[-1]["cle"] != (x["jour"].year, x["jour"].month):
            mois.append({"cle": (x["jour"].year, x["jour"].month), "nom": nom, "dates": []})
        prise = x["on"] and x["jour"] in prises
        pourquoi = "salle déjà prise" if prise else "" if x["on"] else f"pas de séance{' (' + x['raison'] + ')' if x['raison'] else ''}"
        mois[-1]["dates"].append({"iso": x["jour"].isoformat(), "n": x["jour"].day, "on": x["on"], "office": x["office"], "prise": prise,
                                  "dit": jour_en_toutes_lettres(x["jour"]) + (f", {pourquoi}" if pourquoi else ""), "raison": x["raison"]})

    manque = _manque(v, atelier, rdv=rdv, debut=debut, fin=fin, cle=cle, heures=heures, bonnes=bonnes, trop_loin=trop_loin)
    genantes = sorted(d for d in prises if d in set(bonnes))
    return {
        "rdv": rdv, "fins": choix_fins, "fin": cle, "salles": salles[:MAX_SALLES], "autres_salles": salles[MAX_SALLES:],
        "sans_salle": la_salle is None, "salle": la_salle, "mois": mois, "dates": bonnes, "manque": manque,
        "total": _seances(len(bonnes)) if bonnes else "Aucune séance", "nb": len(bonnes),
        "resume": _resume(bonnes, h1, h2) if bonnes and heures else "",
        "conflit": {"titre": f"{la_salle['nom']} est déjà prise {'une fois' if len(genantes) == 1 else f'{len(genantes)} fois'}",
                    "detail": "Le " + ", le ".join(jour_mois(d) for d in genantes) + ". Changez de salle ou retirez ces dates."}
        if genantes and la_salle else None,
        "petite": f"{la_salle['nom']} a {la_salle['places']} places seulement." if la_salle and la_salle["petite"] else "",
        "bouton": _bouton(atelier, rdv, len(bonnes)),
        "vacances_inconnues": v.get("sauter_vacances") == "1" and bool(bonnes) and cle != "une"
        and (vacances.dates_connues_jusqu_au() or date.min) < bonnes[-1],
        "duree": h2 - h1 if heures else None,
    }


def _entier(v) -> bool:
    brut = (v.get("capacite") or v.get("capacite_defaut") or "").strip()
    return not brut or (brut.isascii() and brut.isdigit() and len(brut) <= 4)


def _manque(v, atelier, *, rdv, debut, fin, cle, heures, bonnes, trop_loin) -> str:
    if atelier is None and not (v.get("nom") or "").strip():
        return "Donnez un nom à l'atelier."
    if atelier is None and secteur_a_choisir() and not v.get("secteur"):
        return "Choisissez le secteur de l'atelier."
    if not _entier(v):
        return "Le nombre de places s'écrit en chiffres."
    if rdv:
        return ""
    if not debut:
        return "Indiquez la date de la première séance."
    if cle == "date" and not fin:
        return "Indiquez la dernière date."
    if cle == "date" and fin < debut:
        return "La dernière date vient avant la première."
    if trop_loin:
        return "La dernière date est trop loin : un an au plus."
    if cle != "une" and not v.getlist("weekday"):
        return "Choisissez au moins un jour."
    if not heures:
        return "Vérifiez les heures : la fin vient après le début."
    return "" if bonnes else "Il ne reste aucune date : remettez-en une."


def _resume(bonnes, h1, h2) -> str:
    heures = f"de {heure(h1)} à {heure(h2)}"
    fin = jour_mois(bonnes[-1]) + (f" {bonnes[-1].year}" if bonnes[-1].year != date.today().year else "")
    if len(bonnes) == 1:
        return f"Le {JOURS_FR[bonnes[0].weekday()]} {fin}, {heures}"
    return f"{liste_jours({d.weekday() for d in bonnes})}, {heures}, du {jour_mois(bonnes[0])} au {fin}"


def _bouton(atelier, rdv: bool, n: int) -> str:
    if atelier is not None:
        return f"Ajouter {_seances(n)}" if n else "Ajouter les séances"
    return "Créer l'atelier" if rdv or not n else "Créer l'atelier et sa séance" if n == 1 else f"Créer l'atelier et ses {_seances(n)}"


# ----------------------------------------------------------- créer, ajouter

def secteur_a_choisir() -> bool:
    """Un compte sans secteur (direction) doit dire à quel secteur va l'atelier."""
    from app.activite.helpers import _user_secteur

    return not _user_secteur()


def page_saisie(v=None, atelier=None, probleme: str = "") -> dict:
    from app.activite.helpers import _atelier_model_context, _available_secteur_labels, _has_all_secteurs_scope, _is_admin_global, _secteurs_imputation_possibles, _user_secteur
    from app.services.consumption import list_materiels_actifs
    from app.services.types_public import TYPES_PUBLIC
    from app.services.vacances import dates_connues_jusqu_au

    v = v if v is not None else depart(atelier)
    secteur = v.get("secteur") or _user_secteur() or ""
    connues = dates_connues_jusqu_au()
    return {
        "v": v, "atelier": atelier, "probleme": probleme, "plan": plan(v, atelier), "types_public": TYPES_PUBLIC,
        "publics": set(v.getlist("types_public")), "jours": [(str(i), _majuscule(JOURS_FR[i])) for i in range(7)],
        "jours_coches": set(v.getlist("weekday")),
        "secteurs": _available_secteur_labels() if _is_admin_global() or _has_all_secteurs_scope() else [],
        "secteurs_imputation": _secteurs_imputation_possibles(atelier) if atelier else [],
        "secteur": secteur, "secteur_a_choisir": secteur_a_choisir(), "materiels": list_materiels_actifs(),
        "modeles": _atelier_model_context(atelier.secteur if atelier else secteur, atelier),
        "vacances_connues": f"Dates connues jusqu'au {jour_mois(connues)} {connues.year}." if connues else "",
        "envoi": url_for("activite.session_bulk_new", atelier_id=atelier.id) if atelier else url_for("activite.atelier_new"),
        "suivi": url_for("nouvelle.atelier_dates", atelier_id=atelier.id if atelier else None),
        "retour": url_for(PAGE, atelier_id=atelier.id) if atelier else url_for("nouvelle.seances"),
        "complet": url_for("activite.session_bulk_new", atelier_id=atelier.id, vue="complete") if atelier
        else url_for("activite.atelier_new", vue="complete"),
        "plus": any(v.get(c) for c in ("description", "est_intersecteur")) or any(
            x.startswith("quantite_") and y not in ("", "0") for x, y in v.items()),
    }


def creer_seances(atelier, p: dict, form) -> int:
    """Ajoute les séances du plan, sans valider la transaction."""
    from app.activite.helpers import _secteur_imputation_depuis_formulaire
    from app.services.consumption import assign_session_config, save_session_materiels_from_form

    capacite = (form.get("capacite") or form.get("capacite_defaut") or "").strip()
    secteur = _secteur_imputation_depuis_formulaire(atelier, form)
    materiel = any(cle.startswith("quantite_") and valeur.strip() not in ("", "0") for cle, valeur in form.items())
    seances = [SessionActivite(
        atelier=atelier, secteur=secteur, session_type="COLLECTIF", date_session=jour,
        heure_debut=form.get("heure_debut"), heure_fin=form.get("heure_fin"),
        capacite=int(capacite) if capacite else atelier.capacite_defaut,
        espace_id=int(p["salle"]["id"]) if p["salle"] else None) for jour in p["dates"]]
    db.session.add_all(seances)
    if materiel:
        db.session.flush()
        for s in seances:
            assign_session_config(s)
            save_session_materiels_from_form(s, form)
    return len(seances)


def page_creee(atelier) -> dict:
    n = SessionActivite.query.filter_by(atelier_id=atelier.id, is_deleted=False).count()
    rdv = atelier.type_atelier == "INDIVIDUEL_MENSUEL"
    return {
        "phrase": f"{atelier.nom} : atelier créé{f' avec {_seances(n)}' if n else ''}",
        "detail": "Ajoutez maintenant les rendez-vous, un par un." if rdv else
        ("La salle est réservée à chaque date. " if atelier.espace_id and n > 1 else "")
        + "Il ne reste qu'à inscrire les participants.",
        "atelier": url_for(PAGE, atelier_id=atelier.id), "rdv": rdv,
        "inscrire": url_for("activite.inscriptions_atelier", atelier_id=atelier.id) if can("inscriptions:view") else "",
        "ajouter_rdv": url_for("activite.session_new", atelier_id=atelier.id),
    }
