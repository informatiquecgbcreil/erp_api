"""Les bénévoles : noter les heures de tout un groupe en une fois.

Même adresse que « Bénévolat », ouvert avec ``?vue=complete`` (une ligne à la
fois, corrections, tarif). Le total et sa valeur viennent de
``app/services/benevolat`` : ce sont ceux du bilan de la CAF.
"""
from __future__ import annotations

from datetime import date, timedelta

from flask import render_template, request
from sqlalchemy import func

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import BenevoleHeures, Participant
from app.nouvelle_interface import active
from app.nouvelle_interface.appel import nom_de
from app.nouvelle_interface.finances import liens, part
from app.nouvelle_interface.mon_espace import duree, durees
from app.nouvelle_interface.paiements import euros, pour_un_champ
from app.rbac import can
from app.services import espace_salarie as es

PAGE = "main.benevolat"
MAX_MISSIONS, MAX_BARRES = 6, 6
AUTRE = "autre"


def demandee() -> bool:
    return active() and request.args.get("vue") != "complete" and not request.args.get("secteur")


def _secteur() -> str | None:
    from app.services.access_scope import effective_sector
    return None if can("scope:all_secteurs") else effective_sector()


def missions(secteur: str | None) -> list[str]:
    """Ce pour quoi on note le plus souvent des heures, depuis un an."""
    q = db.session.query(BenevoleHeures.mission).filter(BenevoleHeures.date_action >= date.today() - timedelta(days=365),
                                                        func.coalesce(BenevoleHeures.mission, "") != "")
    if secteur:
        q = q.filter(BenevoleHeures.secteur == secteur)
    return [m for (m,) in q.group_by(BenevoleHeures.mission).order_by(func.count(BenevoleHeures.id).desc(), BenevoleHeures.mission)
            .limit(MAX_MISSIONS)]


def benevoles():
    from app.services.access_scope import participant_filter

    return (Participant.query.filter(Participant.est_benevole.is_(True), participant_filter(), ~Participant.nom.like("ANONYME%"))
            .order_by(func.lower(Participant.prenom), func.lower(Participant.nom), Participant.id).all())


def lire(form) -> tuple[list[Participant], date, int, str]:
    """Qui, quand, combien de minutes, pour quoi. ``ValueError`` : la phrase à montrer."""
    from app.nouvelle_interface.personnes import retrouver

    choix = form.get("mission") or ""
    mission = (form.get("mission_autre") if choix == AUTRE else choix or "").strip()
    if not mission:
        raise ValueError("Indiquez pour quoi.")
    jour = es.parse_date(form.get("jour"))
    if jour is None:
        raise ValueError("Indiquez la date.")
    if jour > date.today():
        raise ValueError("On ne note pas des heures à l'avance.")
    minutes = es.parse_heures(form.get("duree"))
    if minutes <= 0:
        raise ValueError("Indiquez une durée.")
    coches = {int(i) for i in form.getlist("qui") if i.isdigit()}
    # Une fiche qui n'est pas dans la liste n'a pas pu être cochée ici.
    gens = [p for p in benevoles() if p.id in coches]
    en_plus = (form.get("en_plus") or "").strip()
    if en_plus:
        fiches = retrouver(en_plus)
        if len(fiches) != 1:
            raise ValueError(f"Aucune fiche au nom de {en_plus} : vérifiez son prénom et son nom, ou créez d'abord sa fiche." if not fiches
                             else f"Plusieurs fiches s'appellent {en_plus} : passez par l'écran complet pour choisir la bonne.")
        gens += [p for p in fiches if p.id not in coches]
    if not gens:
        raise ValueError("Cochez au moins une personne.")
    return gens, jour, minutes, mission[:180]


def page_benevoles(v=None, probleme: str = "") -> dict:
    from app.services.benevolat import stats_annee

    annee, secteur = date.today().year, _secteur()
    stats, habituelles = stats_annee(annee, secteur), missions(secteur)
    premiere = v is None
    v = v or {"jour": date.today().isoformat(), "duree": "3h00", "mission": habituelles[0] if habituelles else AUTRE}
    coches = set() if premiere else set(v.getlist("qui"))
    heures, usages = stats["total_heures"], list(stats["par_mission"].items())
    if len(usages) > MAX_BARRES:
        usages = usages[:MAX_BARRES - 1] + [("Le reste", sum(h for _, h in usages[MAX_BARRES - 1:]))]
    haut = max([h for _, h in usages] or [1])
    return {
        "peut": can("participants:edit"), "probleme": probleme, "v": v, "aujourd_hui": date.today().isoformat(), "durees": durees(),
        "missions": [{"nom": m, "ici": m == v.get("mission")} for m in habituelles],
        "autre": v.get("mission") == AUTRE or v.get("mission") not in habituelles,
        "gens": [{"id": p.id, "nom": nom_de(p), "coche": str(p.id) in coches} for p in benevoles()],
        "chiffres": [(duree(round(heures * 60)), "données au centre"), (stats["nb_actifs"], "bénévole" if stats["nb_actifs"] == 1 else "bénévoles"),
                     (euros(stats["valorisation"]), "de valeur")],
        "usages": [{"nom": m, "dit": duree(round(h * 60)), "part": part(h, haut)} for m, h in usages], "vide": not heures,
        "taux": pour_un_champ(stats["taux_horaire"]),
        "liens": liens(("Toutes les heures notées", PAGE, "", {"vue": "complete"}),
                       ("Changer la valeur de l'heure", PAGE, "benevolat:taux", {"vue": "complete"}),
                       ("Exporter en Excel", "main.benevolat_export_xlsx", "", {"annee": annee}),
                       ("Écran complet", PAGE, "", {"vue": "complete"})),
    }


def repondre(v=None, probleme: str = "") -> str:
    return render_template("nouvelle/benevoles.html", page=page_benevoles(v, probleme), AIDE_PAGE=AIDE_NOUVELLE["benevoles"])
