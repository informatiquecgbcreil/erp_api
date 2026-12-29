"""Salles : trouver une salle libre, la réserver, voir la semaine.

Version nouvelle de ``salles.planning``. La réservation part à la route
habituelle (``salles.occuper_form``) ; une location passe par son dossier,
parce qu'elle a un nom, un prix et une convention.
"""
from __future__ import annotations

from datetime import date, timedelta

from flask import render_template, request, url_for

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import Occupation, Reservation, SessionActivite, Site
from app.nouvelle_interface import active
from app.nouvelle_interface.accueil import _majuscule, heure, jour_en_toutes_lettres, jour_mois
from app.nouvelle_interface.ateliers import _lire_date, noms_salles
from app.rbac import can
from app.services.poste_travail import JOURS_FR
from app.statsimpact.engine import _parse_time_minutes

PAGE = "salles.planning"
NATURES = (("interne", "Un atelier"), ("reunion", "Une réunion"), ("location", "Une location"), ("blocage", "Salle inutilisable"))
#: Ce que propose un clic sur une case : le premier de ces créneaux qui est libre.
CRENEAUX = ((840, 960), (540, 660), (960, 1080), (1080, 1200), (660, 780), (780, 840))


def demandee() -> bool:
    return active() and request.args.get("vue") != "complete" and request.args.get("impression") != "1"


def montrer(site, donnees=None, v=None) -> str:
    return render_template("nouvelle/salles.html", page=page(site, donnees, v), AIDE_PAGE=AIDE_NOUVELLE["salles"])


def onglets(ici: str) -> list[dict]:
    choix = [("La semaine", PAGE, "salles:view"), ("Les locations", "salles.reservations", "locations:view")]
    return [{"nom": nom, "lien": url_for(bout), "ici": bout == ici} for nom, bout, droit in choix if can(droit)]


def hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


# ------------------------------------------------- « Il vous faut une salle ? »

def recherche(v, site, lundi: date | None = None) -> dict:
    """Les salles libres au moment demandé, et celle qu'on vient de choisir."""
    from app.services.salles import espaces_reservables, occupations_genantes
    from app.services.temps_ouverture import lundi_de

    lundi = lundi or lundi_de(_lire_date(v.get("semaine")) or date.today())
    semaine = [lundi + timedelta(days=i) for i in range(6)]
    aujourd_hui = date.today()
    if v.get("jour") == "autre":
        jour, autre = _lire_date(v.get("autre_jour")), True
    else:
        jour = _lire_date(v.get("jour")) or (aujourd_hui if aujourd_hui in semaine else lundi)
        autre = jour not in semaine
    debut, fin = v.get("heure_debut", "14:00"), v.get("heure_fin", "16:00")
    m1, m2 = _parse_time_minutes(debut), _parse_time_minutes(fin)
    ok = jour is not None and m1 is not None and m2 is not None and m1 < m2
    brut = (v.get("effectif_prevu") or "").strip()
    nb = int(brut) if brut.isascii() and brut.isdigit() and len(brut) < 6 else 0

    noms, libres, petites, prises = noms_salles(), [], [], {}
    salles = [e for e in espaces_reservables() if e.site_id == site.id]
    if ok:
        genes = occupations_genantes(salles, [jour], debut, fin)
        for e in sorted(salles, key=lambda e: (e.capacite_affichee or 9999, e.nom.lower())):
            if genes[e.id]:
                prises[e.id] = genes[e.id][jour][0]
            elif nb and e.capacite_affichee and e.capacite_affichee < nb:
                petites.append(e)
            else:
                libres.append(e)
    quand = f"{JOURS_FR[jour.weekday()]} {jour_mois(jour)}" if jour else ""
    voulue = v.get("prendre") or ("" if v.get("laisser") else v.get("espace_id")) or ""
    choisie = next((e for e in salles if str(e.id) == voulue), None)
    probleme = ""
    if choisie is not None and choisie.id in prises:
        o = prises[choisie.id]
        probleme = f"{noms[choisie.id]} est prise de {heure(o.minute_debut)} à {heure(o.minute_fin)} : {o.titre or o.origine_label}."
        choisie = None
    if not ok:
        titre, choisie = ("Quel jour ?" if jour is None else "Vérifiez les heures"), None
    else:
        n = len(libres)
        titre = (f"{n} salles libres" if n > 1 else "Une salle libre" if n else "Aucune salle libre") + f" {quand}"
    # Deux droits distincts : on peut louer sans noter de réunion, et l'inverse.
    noter, louer = can("salles:reserver"), can("locations:edit")
    natures = [(cle, nom) for cle, nom in NATURES if (louer if cle == "location" else noter)]
    decrire = lambda e: {"id": e.id, "nom": noms[e.id], "places": e.capacite_affichee}  # noqa: E731
    return {
        "jours": [{"iso": d.isoformat(), "nom": _majuscule(JOURS_FR[d.weekday()]), "ici": d == jour and not autre} for d in semaine],
        "autre": autre, "autre_jour": jour.isoformat() if autre and jour else "", "jour": jour.isoformat() if jour else "",
        "debut": debut, "fin": fin, "nb": brut, "titre": titre, "probleme": probleme, "libres": [decrire(e) for e in libres],
        "petites": _petites(petites, noms), "choisie": decrire(choisie) if choisie else None,
        "choix": f"{noms[choisie.id]}, {quand} de {heure(m1)} à {heure(m2)}" if choisie else "",
        "trop_petite": bool(choisie and nb and choisie.capacite_affichee and choisie.capacite_affichee < nb),
        "natures": natures, "nature": v["origine"] if v.get("origine") in dict(natures) else "reunion" if noter else "location", "pour_quoi": v.get("titre") or "",
        "louer": url_for("salles.reservation_nouvelle", espace_id=choisie.id, date_debut=jour.isoformat(), heure_debut=debut,
                         heure_fin=fin, effectif=brut or None) if choisie and louer else "",
        "retour": url_for(PAGE, semaine=jour.isoformat(), site_id=site.id) if jour else "",
        "semaine": lundi.isoformat(), "site": site.id, "peut": noter or louer,
    }


def _petites(espaces, noms) -> str:
    if not espaces:
        return ""
    debut = "Libres aussi, mais trop petites : " if len(espaces) > 1 else "Libre aussi, mais trop petite : "
    return debut + ", ".join(f"{noms[e.id]} ({e.capacite_affichee} places)" for e in espaces) + "."


# ------------------------------------------------------------- la semaine

def _sources(occupations) -> tuple[dict, dict]:
    """Atelier de chaque séance, statut de chaque location : en deux requêtes."""
    seances = {o.session_id for o in occupations if o.session_id}
    locations = {o.reservation_id for o in occupations if o.reservation_id}
    return (
        dict(db.session.query(SessionActivite.id, SessionActivite.atelier_id).filter(SessionActivite.id.in_(seances)).all()) if seances else {},
        dict(db.session.query(Reservation.id, Reservation.statut).filter(Reservation.id.in_(locations)).all()) if locations else {},
    )


def _bloc(o, salle, ateliers: dict, locations: dict, lundi: date) -> dict:
    genre = {"seance": "atelier", "interne": "atelier", "reunion": "reunion", "creneau": "reunion", "location": "location",
             "blocage": "ferme"}.get(o.origine, "reunion")
    if genre == "location" and locations.get(o.reservation_id) == "option":
        genre = "option"
    lien = ""
    if o.session_id and can("ateliers:view") and o.session_id in ateliers:
        lien = url_for("activite.sessions", atelier_id=ateliers[o.session_id])
    elif o.reservation_id and can("locations:view"):
        lien = url_for("salles.reservations", i=o.reservation_id)
    elif not o.session_id and not o.reservation_id:
        lien = url_for(PAGE, semaine=lundi.isoformat(), site_id=salle.site_id, note=o.id) + "#ni-note"
    ferme = genre == "ferme" and o.minute_debut <= 480 and o.minute_fin >= 1080
    return {"genre": genre, "lien": lien, "titre": o.titre or o.origine_label,
            "quand": "Fermée" if ferme else f"{heure(o.minute_debut)} à {heure(o.minute_fin)}",
            "dit": {"option": "en option", "ferme": "salle inutilisable"}.get(genre, ""),
            # La grande salle est prise parce qu'une de ses moitiés l'est : le dire.
            "via": "" if o.espace_id == salle.id else o.espace.nom}


def _creneau_libre(occupations) -> tuple[int, int] | None:
    return next(((a, b) for a, b in CRENEAUX if not any(o.minute_debut < b and o.minute_fin > a for o in occupations)), None)


def _note(site) -> dict | None:
    """Ce qui a été noté à la main (réunion, salle fermée) : le lire, et le lever."""
    o = db.session.get(Occupation, request.args.get("note", type=int) or 0)
    if o is None or o.statut == "annule" or o.session_id or o.reservation_id or o.espace.site_id != site.id:
        return None
    return {"titre": o.titre or o.origine_label, "note": o.note or "", "agenda": o.pilotee,
            "detail": f"{_majuscule(jour_en_toutes_lettres(o.date_jour))}, de {heure(o.minute_debut)} à {heure(o.minute_fin)}, {o.espace.nom}",
            "liberer": url_for("salles.occupation_supprimer", occupation_id=o.id) if can("salles:reserver") and not o.pilotee else ""}


def page(site, donnees=None, v=None) -> dict:
    from app.services.salles import planning_semaine

    v = v if v is not None else request.args
    aujourd_hui = date.today()
    donnees = donnees or planning_semaine(site.id, _lire_date(v.get("semaine")) or aujourd_hui)
    lundi, noms = donnees["debut"], noms_salles()
    toutes = {ev["occupation"].id: ev["occupation"] for li in donnees["lignes"] for c in li["cellules"] for ev in c["evenements"]}
    ateliers, locations = _sources(toutes.values())
    dimanche = any(c["evenements"] for li in donnees["lignes"] for c in li["cellules"] if c["jour"].weekday() == 6)
    jours = donnees["jours"] if dimanche else donnees["jours"][:6]
    noter = can("salles:reserver")
    peut = noter or can("locations:edit")

    lignes = []
    for ligne in donnees["lignes"]:
        salle, cases = ligne["espace"], []
        for c in ligne["cellules"][:len(jours)]:
            occupations = [ev["occupation"] for ev in c["evenements"]]
            libre = _creneau_libre(occupations) if peut and c["jour"] >= aujourd_hui else None
            cases.append({
                "jour": _majuscule(JOURS_FR[c["jour"].weekday()]) + f" {c['jour'].day}",
                "blocs": [_bloc(o, salle, ateliers, locations, lundi) for o in occupations],
                "libre": url_for(PAGE, semaine=lundi.isoformat(), site_id=site.id, jour=c["jour"].isoformat(), espace_id=salle.id,
                                 heure_debut=hhmm(libre[0]), heure_fin=hhmm(libre[1])) + "#ni-trouver" if libre else "",
            })
        lignes.append({"nom": noms.get(salle.id, salle.nom), "places": salle.capacite_affichee, "cases": cases})

    ici = {"site_id": site.id}
    fin = jours[-1]
    debut_dit = str(lundi.day) if lundi.month == fin.month else jour_mois(lundi)
    liens = [("Voir le mois", url_for("salles.planning_mensuel", **ici)), ("Écran du hall", url_for("salles.planning_jour", **ici)),
             ("Imprimer la semaine", url_for(PAGE, semaine=lundi.isoformat(), impression=1, **ici))]
    if noter:
        liens.append(("Fermer une salle pour travaux", url_for("salles.occuper_form", jour=max(lundi, aujourd_hui).isoformat())))
    if can("salles:edit"):
        liens.append(("Régler les salles", url_for("salles.index")))
    if can("salles:tarifs"):
        liens.append(("Tarifs", url_for("salles.tarifs")))
    liens += [("Bilan d'occupation", url_for("salles.bilan")), ("Écran complet", url_for(PAGE, semaine=lundi.isoformat(), vue="complete", **ici))]
    return {
        "onglets": onglets(PAGE), "trouver": recherche(v, site, lundi), "note": _note(site), "lignes": lignes,
        "titre": f"Du {debut_dit} au {jour_mois(fin)}" + (f" {fin.year}" if fin.year != aujourd_hui.year else ""),
        "jours": [{"nom": f"{_majuscule(JOURS_FR[j.weekday()])} {j.day}", "ici": j == aujourd_hui, "ferie": donnees["feries"].get(j, "")} for j in jours],
        "avant": url_for(PAGE, semaine=(lundi - timedelta(days=7)).isoformat(), **ici),
        "apres": url_for(PAGE, semaine=(lundi + timedelta(days=7)).isoformat(), **ici),
        "maintenant": url_for(PAGE, **ici), "cette_semaine": lundi <= aujourd_hui <= lundi + timedelta(days=6),
        "sites": [{"nom": s.nom, "ici": s.id == site.id, "lien": url_for(PAGE, semaine=lundi.isoformat(), site_id=s.id)}
                  for s in Site.query.filter(Site.actif.is_(True)).order_by(Site.nom)],
        "liens": liens, "louer": url_for("salles.reservation_nouvelle") if can("locations:edit") else "",
    }
