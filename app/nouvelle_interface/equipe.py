"""L'équipe : répondre aux demandes de récupération, en signant une seule fois.

Même adresse que « Équipe salariée » et que les demandes de récupération, qui
restent ouvertes avec ``?vue=complete``. Le circuit (transmettre, décider,
prévenir) est dans ``app/salaries/recup`` ; aucun salaire n'est lu ici.
"""
from __future__ import annotations

from datetime import date, timedelta

from flask import render_template, request, url_for
from flask_login import current_user
from sqlalchemy.orm import joinedload

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import DemandeRecuperation, FraisKilometrique, Salarie
from app.nouvelle_interface import active
from app.nouvelle_interface.finances import compter, dire_date, liens
from app.nouvelle_interface.mon_espace import dire_jour, duree, occupations
from app.nouvelle_interface.paiements import euros
from app.rbac import can
from app.services import espace_salarie as es

PAGE, FICHES = "salaries.equipe_recuperations", "main.rh"
JOURS_BIENTOT, JOURS_FIN_CONTRAT = 30, 60
MAX_BIENTOT = 6
#: Un temps plein, pour dire « 28 h » plutôt que « 0,8 ETP ».
MINUTES_TEMPS_PLEIN = 35 * 60


def demandee() -> bool:
    """Un lien qui porte un filtre (« décidées par l'intéressé·e ») veut l'écran complet."""
    return (active() and request.args.get("vue") != "complete"
            and not any(request.args.get(c) for c in ("salarie_id", "statut", "periode")))


def arrivee() -> str:
    """La page Équipe que cette personne peut ouvrir."""
    return FICHES if can("rh:view") else PAGE


def demandes_a_traiter() -> list[DemandeRecuperation]:
    """Direction : tout ce qui attend, transmis ou non. Relais : ce qui n'est pas encore transmis."""
    if can("recup:decider"):
        statuts = es.EN_ATTENTE
    elif can("recup:transmettre"):
        statuts = ("soumise",)
    else:
        return []
    return (DemandeRecuperation.query.options(joinedload(DemandeRecuperation.salarie))
            .filter(DemandeRecuperation.statut.in_(statuts))
            .order_by(DemandeRecuperation.date_recuperation.asc(), DemandeRecuperation.id.asc()).all())


def a_lire():
    """Les décisions dont le relais n'a pas encore pris connaissance."""
    return DemandeRecuperation.query.filter(DemandeRecuperation.statut.in_(es.DECIDEES), DemandeRecuperation.notifiee_le.is_(None))


def _demandes(v) -> list[dict]:
    from app.services.calendrier import _secteur_du_flux

    soldes, lignes = dict(es.soldes_par_salarie()), []
    for d in demandes_a_traiter():
        s, compte = d.salarie, d.salarie.compte
        # Deux demandes de la même personne : la seconde part de ce que laisse la première.
        soldes[s.id] = reste = soldes.get(s.id, 0) - d.minutes
        occupe = occupations(compte, d.date_recuperation, pour_soi=False)
        lignes.append({
            "id": d.id, "qui": s.nom_complet, "prenom": s.prenom or s.nom_complet, "duree": duree(d.minutes),
            "quand": dire_jour(d.date_recuperation), "motif": d.motif or "", "transmise": d.statut == "transmise",
            "reste": f"Il lui restera {duree(reste)} à récupérer." if reste > 0 else "Il ne lui restera rien à récupérer." if reste == 0
            else f"Prend {duree(reste)} par avance.",
            "occupe": occupe, "libre": not occupe and compte is not None and bool(_secteur_du_flux(compte)),
            "soi": es.est_l_interesse(d, current_user), "reponse": v.get(f"rep_{d.id}") or "", "raison": v.get(f"raison_{d.id}") or ""})
    return lignes


def _bientot() -> list[dict]:
    aujourd_hui = date.today()
    q = (DemandeRecuperation.query.options(joinedload(DemandeRecuperation.salarie))
         .filter(DemandeRecuperation.statut == "acceptee", DemandeRecuperation.date_recuperation >= aujourd_hui,
                 DemandeRecuperation.date_recuperation <= aujourd_hui + timedelta(days=JOURS_BIENTOT))
         .order_by(DemandeRecuperation.date_recuperation.asc(), DemandeRecuperation.id.asc()).limit(MAX_BIENTOT))
    return [{"qui": d.salarie.nom_complet, "quand": dire_jour(d.date_recuperation), "duree": duree(d.minutes)} for d in q]


def _dans(jour: date) -> str:
    n = (jour - date.today()).days
    return "aujourd'hui" if n < 1 else "demain" if n == 1 else f"dans {n} jours" if n < 14 else f"dans {n // 7} semaines"


def _actifs() -> list[Salarie]:
    aujourd_hui = date.today()
    return (Salarie.query.filter(db.or_(Salarie.date_sortie.is_(None), Salarie.date_sortie >= aujourd_hui),
                                 db.or_(Salarie.date_entree.is_(None), Salarie.date_entree <= aujourd_hui))
            .order_by(Salarie.nom.asc(), Salarie.prenom.asc()).all())


def _points(actifs) -> list[dict]:
    points, limite = [], date.today() + timedelta(days=JOURS_FIN_CONTRAT)
    # Les fiches ne sont modifiables que dans l'écran complet.
    fiches = url_for(FICHES, vue="complete") if can("rh:view") else ""
    if fiches:
        for s in sorted((s for s in actifs if s.date_sortie and s.date_sortie <= limite), key=lambda s: s.date_sortie):
            points.append({"quoi": f"Le contrat de {s.nom_complet} finit {_dans(s.date_sortie)}",
                           "dit": f"{s.contrat_label}, jusqu'au {dire_date(s.date_sortie)}", "geste": "Voir sa fiche", "lien": fiches})
    if can("frais_km:suivi"):
        n, total = db.session.query(db.func.count(FraisKilometrique.id), db.func.coalesce(db.func.sum(FraisKilometrique.montant_centimes), 0)
                                    ).filter(FraisKilometrique.depense_id.is_(None)).one()
        if n:
            points.append({"quoi": f"{compter(n, 'trajet')} à rembourser", "dit": f"{euros(total / 100)} au total",
                           "geste": "Passer en dépense", "lien": url_for("salaries.equipe_frais_km")})
    if can("rh:edit"):
        for s in [s for s in actifs if not s.user_id][:3]:
            points.append({"quoi": f"{s.nom_complet} n'a pas encore son espace", "dit": "Sa fiche n'est reliée à aucun compte",
                           "geste": "Relier", "lien": fiches})
    return points


def _equipe(actifs) -> list[dict]:
    soldes = es.soldes_par_salarie()
    lignes = []
    for s in actifs:
        solde = soldes.get(s.id, 0)
        temps = int(round(float(s.etp if s.etp is not None else 1) * MINUTES_TEMPS_PLEIN))
        lignes.append({"qui": s.nom_complet, "metier": s.poste or "", "temps": duree(temps),
                       "solde": f"−\u00a0{duree(solde)}" if solde < 0 else duree(solde) if solde else "Aucune"})
    return lignes


def page_equipe(v=None, probleme: str = "") -> dict:
    v = v or {}
    demandes, actifs, decide = _demandes(v), _actifs(), can("recup:decider")
    repond = decide or can("recup:transmettre")
    n = len(demandes)
    choix = [("accepter", "Accepter") if decide else ("transmettre", "Transmettre"), ("refuser", "Refuser"), ("", "Plus tard")]
    return {
        "titre": f"{n} demandes attendent votre réponse" if n > 1 else "Une demande attend votre réponse" if n
        else "Toutes les demandes ont une réponse",
        "sous": "" if not n else "Répondez, signez une fois, tout le monde est prévenu." if decide
        else "Transmettez-les à la direction, signez une fois, tout le monde est prévenu.",
        "repond": repond, "demandes": demandes, "choix": choix, "probleme": probleme,
        "lire": a_lire().count() if can("recup:transmettre") and not decide else 0,
        "bientot": _bientot(), "points": _points(actifs), "equipe": _equipe(actifs) if can("rh:view") or repond else [],
        "exporter": url_for("salaries.exports_rh") if can("rh:view") or can("frais_km:suivi") else "",
        "liens": liens(("Ajouter une personne à l'équipe", FICHES, "rh:edit", {"vue": "complete"}),
                       *([("Corriger des heures", PAGE, "", {"vue": "complete"})] if repond else []),
                       ("Les papiers de l'équipe", "salaries.documents", "", {}),
                       ("Barèmes kilométriques", "salaries.baremes_km", "frais_km:baremes", {}),
                       ("Écran complet : les fiches", FICHES, "rh:view", {"vue": "complete"}),
                       *([("Écran complet : les demandes", PAGE, "", {"vue": "complete"})] if repond else [])),
    }


def repondre(v=None, probleme: str = "") -> str:
    return render_template("nouvelle/equipe.html", page=page_equipe(v, probleme), AIDE_PAGE=AIDE_NOUVELLE["equipe"])
