"""Le centre : son nom, son logo, ses vacances, ses secteurs, ses outils.

Chaque bloc s'enregistre seul : renommer un secteur n'envoie pas la messagerie.
Les dates officielles sont proposées, relues, puis gardées
(``app/services/vacances_officielles.py``).
"""
from __future__ import annotations

from datetime import date

from flask import render_template, request, url_for
from flask_login import current_user
from werkzeug.datastructures import MultiDict

from app.aide.contenu import AIDE_NOUVELLE
from app.models import Secteur, User
from app.nouvelle_interface import active
from app.nouvelle_interface.finances import compter, liens
from app.nouvelle_interface.accueil import jour_mois
from app.nouvelle_interface.reglages import la_ligne, onglets
from app.rbac import can
from app.services import vacances
from app.services.departements import du_centre
from app.services.vacances_officielles import AIDE_ZONES, ZONES, annee_scolaire

PAGE = "admin.instance_settings"
LIGNES_DE_PLUS = 3


def demandee() -> bool:
    return active() and request.method == "GET" and request.args.get("vue") != "complete"


def dire_periode(p: vacances.Periode) -> str:
    if p.du == p.au:
        return f"Le {jour_mois(p.du)} {p.du.year}"
    return f"Du {jour_mois(p.du)}{f' {p.du.year}' if p.du.year != p.au.year else ''} au {jour_mois(p.au)} {p.au.year}"


def _notees(annee: int) -> list[vacances.Periode]:
    ligne = la_ligne()
    return [p for p in vacances.lire(ligne.vacances_scolaires_json if ligne else None) if annee_scolaire(p.du) == annee]


def annee_demandee(brut) -> int:
    """Cette année scolaire ou la suivante : rien d'autre ne sert ici."""
    ici = annee_scolaire()
    return ici + 1 if str(brut or "") == str(ici + 1) else ici


def _vacances(annee: int, zone: str = "", proposees=None, probleme: str = "", saisie=None) -> dict:
    ligne, notees = la_ligne(), _notees(annee)
    main = request.args.get("vacances") == "main" or saisie is not None
    lignes = []
    if saisie is not None:
        lignes = saisie
    elif proposees is not None or main:
        lignes = [{"nom": p.nom, "du": p.du.isoformat(), "au": p.au.isoformat(), "garder": True, "dit": dire_periode(p)}
                  for p in (proposees if proposees is not None else notees)]
        if main and proposees is None:
            lignes += [{"nom": "", "du": "", "au": "", "garder": True, "dit": ""} for _ in range(LIGNES_DE_PLUS)]
    ici = annee_scolaire()
    # Personne ne connaît sa zone par cœur : celle du département est cochée d'avance.
    departement = du_centre()
    retenue = zone or (ligne.vacances_zone if ligne else "") or (departement.zone_vacances if departement else "")
    return {
        "annee": annee, "nom_annee": f"{annee}-{annee + 1}", "notees": [{"nom": p.nom, "dit": dire_periode(p)} for p in notees],
        "annees": [{"nom": f"{a}-{a + 1}", "ici": a == annee, "lien": url_for(PAGE, annee=a, _anchor="vacances")} for a in (ici, ici + 1)],
        "zones": [{"nom": z, "aide": AIDE_ZONES.get(z, ""), "ici": z == retenue} for z in ZONES],
        "lignes": lignes, "officielles": proposees is not None, "probleme": probleme, "zone": zone,
        "main": url_for(PAGE, annee=annee, vacances="main", _anchor="vacances"),
    }


def _secteurs() -> dict:
    tous = Secteur.query.filter(Secteur.is_active.is_(True)).order_by(Secteur.label).all()
    gens: dict[str, int] = {}
    for (nom,) in User.query.filter(User.actif.is_(True)).with_entities(User.secteur_assigne):
        gens[nom] = gens.get(nom, 0) + 1
    fermes = Secteur.query.filter(Secteur.is_active.isnot(True)).count()
    return {"peut": can("secteurs:edit"),
            "liste": [{"id": s.id, "nom": s.label, "dit": f"{compter(gens[s.label], 'personne')} de l'équipe" if gens.get(s.label) else "Aucune personne de l'équipe",
                       "renomme": request.args.get("renommer") == str(s.id)} for s in tous],
            "fermes": compter(fermes, "secteur fermé", "secteurs fermés") if fermes else ""}


def _outils() -> list[dict]:
    from app.services.modules import CATALOG, SOCLE, can_manage_modules, enabled_modules

    if not can_manage_modules(current_user):
        return []
    allumes = enabled_modules()
    return [{"cle": cle, "nom": nom, "dit": dit, "ici": cle in allumes, "toujours": cle == SOCLE} for cle, (nom, dit) in CATALOG.items()]


def contexte(*, identite=None, probleme: str = "", annee: int | None = None, probleme_vacances: str = "", **pour_vacances) -> dict:
    from app.services.territoire import depuis_reglages

    ligne = la_ligne()
    lieu = depuis_reglages(ligne)
    return {
        "onglets": onglets(PAGE), "probleme": probleme,
        "identite": identite or {"nom": (ligne.organization_name if ligne else "") or "", "ville": lieu.ville_siege or "",
                                 "code_postal": lieu.code_postal or ""},
        "vacances": _vacances(annee if annee is not None else annee_demandee(request.args.get("annee")),
                              probleme=probleme_vacances, **pour_vacances),
        "secteurs": _secteurs(), "outils": _outils(),
        "liens": liens(("Quartiers et bilans", PAGE, "admin:rbac", {"vue": "complete", "_anchor": "territoire"}),
                       ("Assurance des locations", PAGE, "admin:rbac", {"vue": "complete", "_anchor": "locations"}),
                       ("Fermer un secteur", "admin.secteurs", "secteurs:edit", {}),
                       ("Écran complet", PAGE, "admin:rbac", {"vue": "complete"})),
    }


def afficher(code: int = 200, **quoi):
    return render_template("nouvelle/reglages_centre.html", page=contexte(**quoi), AIDE_PAGE=AIDE_NOUVELLE["reglages_centre"]), code


def repondre():
    return afficher()


# --------------------------------------------------------------- vacances

def lire_lignes(form) -> list[dict]:
    """Les lignes du formulaire, avec leur case. Sans la case, la période n'est pas gardée."""
    gardees = set(form.getlist("garder"))
    return [{"nom": nom, "du": du, "au": au, "garder": str(i) in gardees, "dit": ""}
            for i, (nom, du, au) in enumerate(zip(form.getlist("vacances_nom"), form.getlist("vacances_du"), form.getlist("vacances_au")))]


def garder_vacances(ligne, annee: int, lignes: list[dict]) -> str:
    """Remplace les vacances de cette année scolaire, sans toucher aux autres. Rend le problème, ou rien."""
    choisies = [x for x in lignes if x["garder"]]
    faux = MultiDict([(f"vacances_{champ}", x[champ]) for x in choisies for champ in ("nom", "du", "au")])
    periodes, probleme = vacances.depuis_formulaire(faux)
    if probleme:
        return probleme
    ailleurs = next((p for p in periodes if annee_scolaire(p.du) != annee), None)
    if ailleurs:
        return f"« {ailleurs.nom} » ({dire_periode(ailleurs).lower()}) n'est pas dans l'année {annee}-{annee + 1}. Vérifiez l'année."
    autres = [p for p in vacances.lire(ligne.vacances_scolaires_json) if annee_scolaire(p.du) != annee]
    ligne.vacances_scolaires_json = vacances.ecrire(autres + periodes)
    return ""


def seances_pendant(depuis: date | None = None) -> int:
    """Les séances déjà posées un jour de vacances : elles ne se retirent pas toutes seules."""
    from app.models import SessionActivite

    depuis = depuis or date.today()
    periodes = [p for p in vacances.du_centre() if p.au >= depuis]
    if not periodes:
        return 0
    from sqlalchemy import and_, func, or_

    jour = func.coalesce(SessionActivite.rdv_date, SessionActivite.date_session)
    return (SessionActivite.query.filter(SessionActivite.is_deleted.is_(False), SessionActivite.statut != "annulee", jour >= depuis,
                                         or_(*(and_(jour >= p.du, jour <= p.au) for p in periodes))).count())
