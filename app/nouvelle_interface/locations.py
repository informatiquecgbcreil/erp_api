"""Louer une salle, et suivre chaque location jusqu'à la caution rendue.

``salles.reservation_nouvelle`` et ``salles.reservations`` gardent leur
adresse. Le prix et les points à vérifier montrés avant de confirmer viennent
des mêmes moteurs que l'enregistrement, appliqués à une réservation qui n'est
jamais enregistrée (``brouillon``) : l'écran ne peut pas promettre autre chose.

Un dossier n'a qu'une « prochaine étape ». L'assurance qui manque n'arrête
rien avant le jour de la remise des clés, sauf si le centre l'exige.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from flask import render_template, request, url_for
from sqlalchemy.orm import joinedload, selectinload

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import (
    CategoriePreneur,
    Espace,
    Occupation,
    Preneur,
    PrestationSalle,
    Reservation,
    ReservationPrestation,
)
from app.nouvelle_interface import active
from app.nouvelle_interface.accueil import heure, jour_mois
from app.nouvelle_interface.ateliers import MAX_SALLES, _lire_date, dire_date, etat_des_salles, noms_salles
from app.nouvelle_interface.paiements import euros, modes, pour_un_champ
from app.rbac import can
from app.services.poste_travail import JOURS_FR
from app.statsimpact.engine import _parse_time_minutes
from app.utils.montants import MontantIllisible, lire_montant_strict

LISTE = "salles.reservations"
MOMENTS = (("matin", "La matinée", 540, 720), ("apres_midi", "L'après-midi", 840, 1080),
           ("journee", "La journée", 540, 1080), ("soiree", "La soirée", 1080, 1320))
MAX_PRENEURS = 6
MAX_LIGNES = 40


def demandee() -> bool:
    return active() and request.args.get("vue") != "complete"


saisie_demandee = demandee


def vient_d_ici() -> bool:
    return request.form.get("ecran") == "simple"


# ---------------------------------------------------------- louer une salle

def heures(v) -> tuple[str, str]:
    """Les heures du moment choisi, ou celles écrites à la main."""
    for cle, _nom, debut, fin in MOMENTS:
        if _moment(v) == cle:
            return f"{debut // 60:02d}:{debut % 60:02d}", f"{fin // 60:02d}:{fin % 60:02d}"
    return (v.get("heure_debut") or "").strip(), (v.get("heure_fin") or "").strip()


def _moment(v) -> str:
    if v.get("moment"):
        return v["moment"]
    debut, fin = _parse_time_minutes(v.get("heure_debut")), _parse_time_minutes(v.get("heure_fin"))
    if debut is None or fin is None:
        return "journee"
    return next((cle for cle, _nom, a, b in MOMENTS if (a, b) == (debut, fin)), "heures")


def fin_option(jour: date) -> date:
    """Deux semaines pour répondre, et la réponse au plus tard cinq jours avant."""
    demain = date.today() + timedelta(days=1)
    return min(max(demain, min(date.today() + timedelta(days=14), jour - timedelta(days=5))), max(jour, date.today()))


def nouveau_preneur(v) -> Preneur | None:
    """« Quelqu'un de nouveau », non enregistré : la route l'ajoute avec la location."""
    if v.get("preneur_id") != "nouveau":
        return None
    categorie = (v.get("nouveau_categorie") or "").strip()
    return Preneur(nom=(v.get("nouveau_nom") or "").strip()[:180], telephone=(v.get("nouveau_telephone") or "").strip()[:60] or None,
                   email=(v.get("nouveau_email") or "").strip()[:180] or None, actif=True,
                   categorie_id=int(categorie) if categorie.isdigit() else None,
                   assurance_rc_fin=_lire_date(v.get("nouveau_assurance")))


def _deja(nom: str) -> Preneur | None:
    from app.services.doublons import normaliser_nom

    cle = normaliser_nom(nom)
    return next((p for p in Preneur.query.filter(Preneur.actif.is_(True)) if normaliser_nom(p.nom) == cle), None)


def _entier(texte) -> int | None:
    texte = (texte or "").strip()
    return int(texte) if texte.isascii() and texte.isdigit() and len(texte) < 6 else None


def manque(v) -> str:
    """Ce qui empêche même de garder la salle. Le reste se dit sans bloquer."""
    if v.get("preneur_id") == "nouveau":
        if not (v.get("nouveau_nom") or "").strip():
            return "Écrivez le nom de l'association ou de la personne."
        deja = _deja(v["nouveau_nom"])
        if deja is not None:
            return f"« {deja.nom} » est déjà dans la liste : choisissez ce nom, ou précisez le nouveau."
        if not v.get("nouveau_categorie") and CategoriePreneur.query.filter_by(actif=True).count():
            return "Dites si c'est une association, une entreprise ou un particulier : le prix en dépend."
    elif not _entier(v.get("preneur_id")):
        return "Choisissez qui loue."
    if not _entier(v.get("espace_id")):
        return "Choisissez une salle."
    debut, fin = _lire_date(v.get("date_debut")), _lire_date(v.get("date_fin"))
    if debut is None:
        return "Indiquez la date."
    if fin and fin < debut:
        return "La dernière date vient avant la première."
    m1, m2 = (_parse_time_minutes(x) for x in heures(v))
    if m1 is None or m2 is None or m1 >= m2:
        return "Vérifiez les heures : la fin vient après le début."
    if (v.get("effectif") or "").strip() and _entier(v.get("effectif")) is None:
        return "Le nombre de personnes s'écrit en chiffres."
    for champ, nom in (("caution_montant", "La caution"), ("acompte_montant", "L'acompte")):
        try:
            if (v.get(champ) or "").strip():
                lire_montant_strict(v.get(champ), nom=nom)
        except MontantIllisible as erreur:
            return str(erreur)
    if v.get("gratuite") == "1" and not (v.get("motif_gratuite") or "").strip():
        return "Dites pourquoi c'est gratuit : la raison figure sur la convention."
    return ""


def refus(v) -> str:
    """Au moment d'enregistrer : ce qui manque, ou une salle prise entre-temps."""
    if manque(v):
        return manque(v)
    pris = [p for p in (_prix(v) or {"points": []})["points"] if p.get("cle") == "conflit"]
    return f"La salle est déjà prise. {pris[0]['suite']}" if pris else ""


def jours_retenus(v, debut: date, fin: date) -> set[int] | None:
    """Une date seule compte telle quelle, même si une autre journée est restée
    cochée ; une location qui se répète suit les jours cochés, sinon celui du début."""
    if fin == debut:
        return None
    return {int(j) for j in v.getlist("jour_semaine") if j in list("0123456")} or {debut.weekday()}


def _dates(v) -> list[date]:
    from app.services.reservations import dates_recurrentes

    debut = _lire_date(v.get("date_debut"))
    fin = _lire_date(v.get("date_fin")) or debut
    if debut is None or fin < debut:
        return []
    return dates_recurrentes(debut, fin, jours_retenus(v, debut, fin),
                             sauter_feries=v.get("sauter_feries") == "1" and fin != debut)


def brouillon(v) -> Reservation | None:
    """La réservation telle qu'elle serait créée. Elle n'entre jamais dans la session."""
    nouveau = v.get("preneur_id") == "nouveau"
    preneur = nouveau_preneur(v) if nouveau else db.session.get(Preneur, _entier(v.get("preneur_id")) or 0)
    espace = db.session.get(Espace, _entier(v.get("espace_id")) or 0)
    m1, m2 = (_parse_time_minutes(x) for x in heures(v))
    dates = _dates(v)
    if preneur is None or espace is None or not dates or m1 is None or m2 is None or m1 >= m2:
        return None
    categorie = db.session.get(CategoriePreneur, preneur.categorie_id) if preneur.categorie_id else None
    r = Reservation(titre=v.get("titre") or "", statut="confirmee", effectif=_entier(v.get("effectif")), espace_id=espace.id,
                    categorie_id=preneur.categorie_id, montant_calcule=0.0,
                    gratuite=v.get("gratuite") == "1" or bool(categorie and categorie.gratuit_par_defaut),
                    motif_gratuite=(v.get("motif_gratuite") or "").strip() or (categorie.libelle if categorie and categorie.gratuit_par_defaut else None))
    r.espace, r.preneur = espace, preneur
    r.occupations = [Occupation(date_jour=d, minute_debut=m1, minute_fin=m2, espace_id=espace.id) for d in dates]
    r.prestations = [ReservationPrestation(libelle=p.libelle, montant_unitaire=p.montant, unite=p.unite, quantite=1)
                     for p in _catalogue() if v.get(f"prestation_{p.id}")]
    return r


def _catalogue():
    return PrestationSalle.query.filter_by(actif=True).order_by(PrestationSalle.ordre, PrestationSalle.libelle).all()


def _economie(detail) -> str:
    """Le moteur retient toujours le tarif le moins cher : dire combien on y gagne."""
    trouve = re.search(r"économie (\d+\.\d\d) €", detail or "")
    return f"Forfait le moins cher retenu : {euros(float(trouve[1]))} de moins." if trouve else ""


def _somme(texte) -> str:
    try:
        montant = lire_montant_strict(texte)
    except MontantIllisible:
        return ""
    return euros(montant) if montant else ""


def _prix(v) -> dict | None:
    """Prix ligne par ligne et points à vérifier. Rien n'est écrit."""
    with db.session.no_autoflush:
        r = brouillon(v)
        if r is None:
            return None
        try:
            return _montrer_prix(r, v)
        finally:  # le brouillon quitte les listes de la salle et du locataire : rien ne doit partir en base
            r.espace = r.preneur = None


def _montrer_prix(r: Reservation, v) -> dict:
    from app.services.reservations import controles, recalculer

    resultat, points = recalculer(r), controles(r)
    jours = [o.date_jour for o in r.occupations]
    lignes = [x for x in resultat["lignes"] if x["type"] != "occurrence" or len(jours) <= 5]
    occurrences = [x for x in resultat["lignes"] if x["type"] == "occurrence"]
    if len(jours) > 5 and occurrences:
        lignes.insert(0, {"libelle": f"La salle, {len(jours)} dates", "montant": sum(x["montant"] for x in occurrences), "type": "total"})
    detail = [{"nom": f"La salle, {dire_date(date.fromisoformat(x['jour'])).lower()}" if x["type"] == "occurrence" else x["libelle"],
               "prix": euros(x["montant"]), "note": _economie(x.get("detail"))}
              for x in lignes]
    titres = {"assurance": "L'assurance n'est pas encore là", "places": "Beaucoup de monde pour cette salle", "conflit": "La salle est déjà prise",
              "droit": "Droit de louer cette salle"}
    vus = {p.get("cle") for p in points}
    bons = []
    if "conflit" not in vus:
        bons.append(("La salle est libre", ""))
    if r.effectif and "places" not in vus and r.espace.capacite_affichee:
        bons.append(("La salle est assez grande", f"{r.effectif} personnes pour {r.espace.capacite_affichee} places"))
    if "assurance" not in vus:
        bons.append(("Assurance valable", f"Jusqu'au {jour_mois(r.preneur.assurance_rc_fin)} {r.preneur.assurance_rc_fin.year}"))
    m1, m2 = r.occupations[0].minute_debut, r.occupations[0].minute_fin
    quand = dire_date(jours[0]) if len(jours) == 1 else f"{len(jours)} dates, du {jour_mois(jours[0])} au {jour_mois(jours[-1])}"
    return {
        "total": "Gratuit" if r.gratuite else euros(resultat["total"]) if resultat["lignes"] and not resultat["avertissements"] or resultat["total"] else "Prix à préciser",
        "quoi": f"{noms_salles().get(r.espace_id, r.espace.nom)}, {quand[:1].lower()}{quand[1:]}, de {heure(m1)} à {heure(m2)}",
        "gratuite": r.gratuite, "valeur": euros(resultat["total"]), "detail": detail, "avertissements": resultat["avertissements"],
        "conflit": "conflit" in vus, "caution": _somme(v.get("caution_montant")),
        "points": [{"ok": True, "titre": t, "suite": s} for t, s in bons] + [
            {"ok": False, "cle": p.get("cle"), "bloque": p["niveau"] == "bloquant", "titre": titres.get(p.get("cle"), "À vérifier"), "suite": p["message"]} for p in points],
        "bloque": any(p["niveau"] == "bloquant" for p in points),
    }


def _preneurs(v) -> tuple[list[dict], int]:
    """Ceux qui louent le plus récemment d'abord ; tous, dès qu'on tape un nom."""
    from app.services.recherche_texte import sans_accent

    cherche = (sans_accent(v.get("qui")) or "").strip().lower()
    recents = dict(db.session.query(Reservation.preneur_id, db.func.max(Reservation.id)).group_by(Reservation.preneur_id).all())
    choisi = _entier(v.get("preneur_id"))
    tous = Preneur.query.options(joinedload(Preneur.categorie)).filter(Preneur.actif.is_(True)).all()
    vus = [p for p in tous if not cherche or cherche in (sans_accent(f"{p.nom} {p.contact_nom or ''}") or "").lower() or p.id == choisi]
    vus.sort(key=lambda p: (p.id != choisi, -recents.get(p.id, 0), p.nom.lower()))
    return [{"id": str(p.id), "nom": p.nom, "ici": p.id == choisi, "detail": ", ".join(x for x in (
        p.categorie.libelle if p.categorie else "Catégorie à préciser",
        f"assurance valable jusqu'au {jour_mois(p.assurance_rc_fin)} {p.assurance_rc_fin.year}" if p.assurance_ok(date.today())
        else "pas d'assurance à jour") if x)} for p in vus[:MAX_PRENEURS]], max(0, len(vus) - MAX_PRENEURS)


def page_saisie(v, probleme: str = "") -> dict:
    from app.services.salles import espaces_louables

    espaces = espaces_louables()
    m1, m2 = (_parse_time_minutes(x) for x in heures(v))
    dates = _dates(v) if m1 is not None and m2 is not None and m1 < m2 else []
    salles, _genes = etat_des_salles(espaces, dates, m1, m2, v.get("espace_id"), _entier(v.get("effectif")) or 0)
    preneurs, autres = _preneurs(v)
    debut, ce_qui_manque, prix = _lire_date(v.get("date_debut")), manque(v), _prix(v)
    option = _lire_date(v.get("option_expire_le")) or (fin_option(debut) if debut else None)
    choisi = f"{int(debut.weekday())}" if debut else ""
    return {
        "v": v, "probleme": probleme, "moment": _moment(v),
        "moments": [(cle, nom, f"{heure(a)} à {heure(b)}") for cle, nom, a, b in MOMENTS],
        "salles": salles[:MAX_SALLES], "autres_salles": salles[MAX_SALLES:], "preneurs": preneurs, "autres_preneurs": autres,
        "categories": CategoriePreneur.query.filter_by(actif=True).order_by(CategoriePreneur.ordre, CategoriePreneur.libelle).all(),
        "catalogue": [{"id": p.id, "nom": p.libelle, "prix": euros(p.montant)} for p in _catalogue()],
        "prix": prix, "manque": ce_qui_manque, "option": f"{jour_mois(option)}" if option else "",
        "jours": [(str(i), JOURS_FR[i].capitalize()) for i in range(7)], "jours_coches": set(v.getlist("jour_semaine")) or {choisi},
        "sauter_feries": v.get("sauter_feries") == "1" or not v.get("ecran"),
        "plus": any(v.get(c) for c in ("date_fin", "gratuite", "conditions_particulieres", "acompte_montant", "referent", "option_expire_le")),
        "envoi": url_for("salles.reservation_nouvelle"), "suivi": url_for("nouvelle.location_prix"),
    }


def montrer_saisie(v, probleme: str = "") -> str:
    return render_template("nouvelle/louer.html", page=page_saisie(v, probleme), AIDE_PAGE=AIDE_NOUVELLE["louer"])


def phrase_creation(r: Reservation) -> str:
    if r.statut == "option":
        return f"{r.preneur.nom} : salle gardée jusqu'au {jour_mois(r.option_expire_le)}."
    return f"{r.preneur.nom} : location confirmée" + ("." if r.gratuite else f", {euros(r.montant_du)}.")


# ------------------------------------------------------------ les étapes

def _jours(r: Reservation) -> list[date]:
    return sorted(o.date_jour for o in r.occupations or [])


def etapes(r: Reservation, *, exigee: bool) -> list[dict]:
    """Les étapes qui concernent CETTE location, dans l'ordre où elles se présentent."""
    jours = _jours(r)
    fin = jours[-1] if jours else date.today()
    le_convention = "la convention" if r.gratuite else "le contrat"
    caution = euros(r.caution_montant)
    assurance = {
        "cle": "assurance", "nom": "Assurance reçue", "fait": r.preneur.assurance_ok(fin), "quand": None, "geste": "Assurance reçue",
        "suivant": "Il manque l'assurance", "aide": "Demandez une attestation de responsabilité civile valable ce jour-là.",
    }
    liste = [{
        "cle": "confirmer", "nom": "Location confirmée", "fait": r.statut != "option", "quand": None, "geste": "Confirmer la location",
        "suivant": "Attendre la réponse", "aide": f"La salle est gardée jusqu'au {jour_mois(r.option_expire_le)}, puis elle se libère toute seule."
        if r.option_expire_le else "La salle est gardée en option, sans date limite.",
    }]
    if exigee:  # sans elle, on ne peut même pas confirmer
        liste.insert(0, assurance)
    liste.append({
        "cle": "convention", "nom": "Convention signée" if r.gratuite else "Contrat signé", "fait": bool(r.contrat_signe_le), "quand": r.contrat_signe_le,
        "geste": "C'est signé", "suivant": f"Faire signer {le_convention}", "aide": "Le document est prêt, il reprend la salle, la date et le prix.",
        "doc": "contrat", "doc_nom": f"Imprimer {le_convention}",
    })
    if r.montant_du > 0.009:
        liste.append({"cle": "paiement", "nom": "Location payée", "fait": r.reste_du <= 0.009, "quand": None, "geste": "Encaisser",
                      "suivant": "Recevoir le paiement", "aide": "La somme rejoint la caisse toute seule."})
    if r.caution_montant:
        liste.append({"cle": "caution", "nom": "Caution reçue", "fait": r.caution_encaissee, "quand": None, "geste": "Caution reçue",
                      "suivant": "Recevoir la caution", "aide": f"{caution}, à garder jusqu'à la fin de la location."})
    if not exigee:
        liste.append(assurance)
    liste += [
        {"cle": "cles", "nom": "Clés remises, état des lieux fait", "fait": bool(r.cles_remises_le), "quand": r.cles_remises_le, "geste": "Clés remises",
         "suivant": "Remettre les clés", "aide": "Faites le tour de la salle ensemble et notez ce qui est abîmé.",
         "doc": "etat_lieux_entree", "doc_nom": "Imprimer l'état des lieux"},
        {"cle": "retour", "nom": "Clés rendues, salle vérifiée", "fait": bool(r.cles_rendues_le), "quand": r.cles_rendues_le, "geste": "Clés rendues",
         "suivant": "Récupérer les clés", "aide": "Vérifiez la salle" + (" avant de rendre la caution." if r.caution_montant else "."),
         "doc": "etat_lieux_sortie", "doc_nom": "Imprimer l'état des lieux de sortie"},
    ]
    if r.caution_montant:
        liste.append({"cle": "caution_rendue", "nom": "Caution rendue", "fait": bool(r.caution_restituee_le), "quand": r.caution_restituee_le,
                      "geste": "Caution rendue", "suivant": "Rendre la caution",
                      "aide": f"Des dégâts sont notés : « {r.degradations_constatees} ». Décidez avant de rendre les {caution}." if r.degradations_constatees
                      else f"La salle est en ordre ? Rendez les {caution}."})
    return liste


def prochaine(liste: list[dict]) -> dict | None:
    return next((e for e in liste if not e["fait"]), None)


def _finie(r: Reservation, liste: list[dict]) -> bool:
    return r.statut == "realisee" or prochaine(liste) is None


def _quand(r: Reservation) -> str:
    occupations = sorted(r.occupations or [], key=lambda o: (o.date_jour, o.minute_debut))
    if not occupations:
        return "Aucune date"
    o = occupations[0]
    if len(occupations) == 1:
        return f"{dire_date(o.date_jour)}, {heure(o.minute_debut)} à {heure(o.minute_fin)}"
    return f"{len(occupations)} dates, du {jour_mois(o.date_jour)} au {jour_mois(occupations[-1].date_jour)} {occupations[-1].date_jour.year}"


def _tout():
    return Reservation.query.options(selectinload(Reservation.occupations), selectinload(Reservation.encaissements),
                                     joinedload(Reservation.preneur))


# ------------------------------------------------------------- la liste

FILTRES = (("en_cours", "En cours"), ("option", "En option"), ("terminees", "Terminées"), ("annulees", "Annulées"))


def page_liste() -> dict:
    from app.services.vacances import assurance_exigee

    exigee, aujourd_hui = assurance_exigee(), date.today()
    vivantes = [(r, etapes(r, exigee=exigee)) for r in _tout().filter(Reservation.statut.in_(["option", "confirmee"]))]

    def ordre(paire):  # ce qui arrive d'abord, puis ce qui est passé, du plus récent au plus ancien
        jours = _jours(paire[0]) or [date.max]
        return (0, (jours[0] - aujourd_hui).days) if jours[-1] >= aujourd_hui else (1, (aujourd_hui - jours[-1]).days)

    vivantes.sort(key=ordre)
    par_filtre = {"en_cours": [p for p in vivantes if not _finie(*p)], "option": [p for p in vivantes if p[0].statut == "option"]}
    finies = [p for p in vivantes if _finie(*p)]
    nombres = {**{k: len(x) for k, x in par_filtre.items()},
               "terminees": len(finies) + Reservation.query.filter_by(statut="realisee").count(),
               "annulees": Reservation.query.filter_by(statut="annulee").count()}

    choisie = db.session.get(Reservation, request.args.get("i", type=int) or 0)
    filtre = request.args.get("filtre")
    if filtre not in nombres:
        filtre = "en_cours"
        if choisie is not None and choisie.statut in ("annulee", "realisee"):
            filtre = "annulees" if choisie.statut == "annulee" else "terminees"
    tout = request.args.get("tout") == "1"
    if filtre in par_filtre:
        liste = par_filtre[filtre]
    else:
        statut = "annulee" if filtre == "annulees" else "realisee"
        anciennes = _tout().filter(Reservation.statut == statut).order_by(Reservation.id.desc())
        liste = (finies if filtre == "terminees" else []) + [(r, []) for r in (anciennes if tout else anciennes.limit(MAX_LIGNES))]
    visibles = liste if tout else liste[:MAX_LIGNES]

    def ligne(r, e):
        suite = prochaine(e) if e else None
        return {"id": r.id, "nom": r.preneur.nom, "quand": _quand(r), "ici": choisie is not None and r.id == choisie.id,
                "etat": "Annulée" if r.statut == "annulee" else suite["suivant"] if suite else "Terminée",
                "lien": url_for(LISTE, filtre=filtre, i=r.id)}

    liens = [("Associations et personnes qui louent", "salles.preneurs", "locations:view"), ("Impayés et cautions", "salles.impayes", "locations:view"),
             ("Tarifs", "salles.tarifs", "salles:tarifs")]
    from app.nouvelle_interface.salles import onglets
    return {
        "onglets": onglets(LISTE), "filtre": filtre, "louer": url_for("salles.reservation_nouvelle") if can("locations:edit") else "",
        "filtres": [{"nom": f"{nom} : {nombres[cle]}", "ici": cle == filtre, "lien": url_for(LISTE, filtre=cle)}
                    for cle, nom in FILTRES if cle != "annulees" or nombres[cle]],
        "lignes": [ligne(r, e) for r, e in visibles], "encore": max(0, nombres[filtre] - len(visibles)),
        "tout": url_for(LISTE, filtre=filtre, tout=1), "retour": url_for(LISTE, filtre=filtre),
        "dossier": dossier(choisie, exigee) if choisie is not None else None, "numero": request.args.get("i"), "modes": modes(),
        "liens": [(nom, url_for(bout)) for nom, bout, droit in liens if can(droit)] + [("Écran complet", url_for(LISTE, vue="complete"))],
    }


def montrer_liste() -> str:
    return render_template("nouvelle/locations.html", page=page_liste(), AIDE_PAGE=AIDE_NOUVELLE["locations"])


def dossier(r: Reservation, exigee: bool) -> dict:
    from app.services.reservations import controles

    liste, jours, aujourd_hui = etapes(r, exigee=exigee), _jours(r), date.today()
    vivante, peut = r.statut in ("option", "confirmee"), can("locations:edit")
    suite = prochaine(liste) if vivante else None
    fin = jours[-1] if jours else aujourd_hui
    points = controles(r) if vivante else []
    papier = next((e for e in liste if e["cle"] == "assurance" and not e["fait"]), None) if vivante else None
    if papier:  # déjà dit par l'étape, ou par la ligne « Attendre la réponse »
        points = [p for p in points if p.get("cle") != "assurance" and "Option sans date" not in p["message"]]
    return {
        "id": r.id, "nom": r.preneur.nom, "quand": _quand(r), "statut": r.statut, "option": r.statut == "option", "vivante": vivante, "peut": peut,
        "quoi": ", ".join(x for x in (noms_salles().get(r.espace_id, r.espace.nom), r.titre if r.titre != r.preneur.nom else "",
                                      f"{r.effectif} personnes" if r.effectif else "") if x),
        "telephone": r.preneur.telephone, "appeler": re.sub(r"[^\d+]", "", r.preneur.telephone or ""),
        "etapes": [{**e, "dit": (dire_date(e["quand"]) if e["quand"] else "Fait") if e["fait"] else "À faire" if e is suite else ""} for e in liste],
        "suite": suite, "autres": [e for e in liste if not e["fait"] and e is not suite and e["cle"] != "paiement"] if vivante and r.statut != "option"
        else [papier] if papier and papier is not suite else [],
        "rappel": f"L'assurance n'est pas encore là : à recevoir au plus tard le {dire_date(jours[0]).lower()}."
        if papier and papier is not suite and jours else "",
        "points": points, "bloque": any(p["niveau"] == "bloquant" for p in points),
        "finie": r.statut == "realisee" or (vivante and suite is None), "a_classer": r.statut == "confirmee" and suite is not None and fin < aujourd_hui,
        "gratuite": r.gratuite, "a_recu": r.montant_regle > 0.009, "du": r.montant_du, "reste": r.reste_du, "reste_dit": euros(r.reste_du), "regle_dit": euros(r.montant_regle),
        "du_dit": euros(r.montant_du), "part": round(min(1.0, r.montant_regle / r.montant_du), 3) if r.montant_du else 1,
        "reste_champ": pour_un_champ(r.reste_du), "annee": "", "action": url_for("salles.reservation_encaisser", reservation_id=r.id),
        "facture": r.facture_numero, "avoir": r.avoir_numero, "fin_iso": fin.isoformat(),
        "dates": [{"id": o.id, "nom": f"{dire_date(o.date_jour)}, {heure(o.minute_debut)} à {heure(o.minute_fin)}", "jour": o.date_jour.isoformat(),
                   "debut": f"{o.minute_debut // 60:02d}:{o.minute_debut % 60:02d}", "fin": f"{o.minute_fin // 60:02d}:{o.minute_fin % 60:02d}"}
                  for o in sorted(r.occupations, key=lambda o: (o.date_jour, o.minute_debut))] if vivante and not r.facture_numero and peut else [],
    }


# ---------------------------------------------------- avancer, déplacer

class Refus(Exception):
    """Une phrase à montrer telle quelle."""


def avancer(r: Reservation, cle: str, v) -> str:
    """Note une étape comme faite aujourd'hui. Ne touche à rien d'autre."""
    from app.services.vacances import assurance_exigee

    aujourd_hui = date.today()
    etape = next((e for e in etapes(r, exigee=assurance_exigee()) if e["cle"] == cle), None)
    if etape is None or cle in ("confirmer", "paiement") or r.statut not in ("option", "confirmee"):
        raise Refus("Cette étape ne se note pas ici.")
    if r.statut == "option" and cle != "assurance":
        raise Refus("Confirmez d'abord la location.")
    if etape["fait"]:
        return f"{etape['nom']} : c'était déjà noté."
    if cle == "assurance":
        jusqu_au, fin = _lire_date(v.get("assurance_fin")), (_jours(r) or [aujourd_hui])[-1]
        if jusqu_au is None:
            raise Refus("Indiquez jusqu'à quand l'attestation est valable.")
        if jusqu_au < fin:
            raise Refus(f"Cette attestation s'arrête le {jour_mois(jusqu_au)} {jusqu_au.year}, avant la fin de la location : demandez-en une plus récente.")
        r.preneur.assurance_rc_fin = jusqu_au
    elif cle == "convention":
        r.contrat_signe_le = aujourd_hui
    elif cle == "caution":
        r.caution_encaissee = True
    elif cle == "cles":
        r.cles_remises_le = aujourd_hui
        r.etat_lieux_entree_le = r.etat_lieux_entree_le or aujourd_hui
    elif cle == "retour":
        r.cles_rendues_le = aujourd_hui
        r.etat_lieux_sortie_le = r.etat_lieux_sortie_le or aujourd_hui
        r.degradations_constatees = (v.get("degradations") or "").strip() or r.degradations_constatees
    elif cle == "caution_rendue":
        r.caution_restituee_le = aujourd_hui
    return f"{etape['nom']} : c'est noté."


def clore_si_fini(r: Reservation) -> bool:
    """Dernière étape faite et date passée : le dossier se range tout seul."""
    from app.services.reservations import synchroniser_statut_occupations
    from app.services.vacances import assurance_exigee

    jours = _jours(r)
    if r.statut != "confirmee" or not jours or jours[-1] > date.today() or prochaine(etapes(r, exigee=assurance_exigee())):
        return False
    r.statut = "realisee"
    synchroniser_statut_occupations(r)
    return True


def deplacer(r: Reservation, v) -> list[str]:
    """Change une date. Le prix suit ; une convention signée pour l'ancienne date est à refaire."""
    from app.services.reservations import recalculer
    from app.services.salles import SalleErreur, appliquer_ressources, conflits, message_conflit, normaliser_plage

    if r.statut not in ("option", "confirmee") or r.facture_numero:
        raise Refus("Cette location ne se déplace plus : elle est facturée ou terminée.")
    o = next((x for x in r.occupations if x.id == _entier(v.get("occupation_id"))), None)
    jour = _lire_date(v.get("date"))
    if o is None or jour is None:
        raise Refus("Indiquez la nouvelle date.")
    try:
        debut, fin = normaliser_plage(v.get("heure_debut"), v.get("heure_fin"))
    except SalleErreur as erreur:
        raise Refus(str(erreur)) from erreur
    if (jour, debut, fin) == (o.date_jour, o.minute_debut, o.minute_fin):
        return ["Rien n'a changé."]
    miennes = {x.id for x in r.occupations}
    genes = [c for c in conflits(r.espace, jour, v.get("heure_debut"), v.get("heure_fin")) if c.id not in miennes]
    if genes:
        raise Refus(f"La salle est déjà prise. {message_conflit(genes[0], r.espace)}")
    avant = r.montant_du
    o.date_jour, o.minute_debut, o.minute_fin = jour, debut, fin
    db.session.flush()
    messages = [f"Nouvelle date : {dire_date(jour).lower()}, de {heure(debut)} à {heure(fin)}."]
    if o.ressources:
        messages += appliquer_ressources(o, {x.ressource_id: x.quantite for x in o.ressources})
    recalculer(r)
    if r.montant_du != avant:
        messages.append(f"Le prix passe de {euros(avant)} à {euros(r.montant_du)}.")
    if r.contrat_signe_le:
        r.contrat_signe_le = None
        messages.append("Le document signé portait l'ancienne date : faites signer le nouveau.")
    return messages
