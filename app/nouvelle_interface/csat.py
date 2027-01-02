"""Envoyer à CSAT : qui n'y est pas encore, et les séances à y déposer.

Même adresse que l'écran habituel, ouvert avec ``?vue=complete`` (choix séance
par séance, absences excusées). Les personnes, le périmètre et les fichiers
viennent des mêmes fonctions : ce qui est compté ici est ce qui part.
"""
from __future__ import annotations

from datetime import date, timedelta

from flask import render_template, request, url_for

from app.aide.contenu import AIDE_NOUVELLE
from app.models import AtelierActivite, SessionActivite
from app.nouvelle_interface import active
from app.nouvelle_interface.accueil import jour_mois
from app.rbac import can
from app.services.cotisations import annee_scolaire_courante
from app.services.inscriptions_annuelles import bornes_annee_scolaire

PAGE = "participants.export_csat"
#: Aucune séance n'est plus ancienne. Sans date du tout, l'export enverrait
#: tout l'annuaire, y compris qui n'est jamais venu.
DEPUIS_LE_DEBUT = date(2000, 1, 1)
MAX_NOMS = 200


def demandee() -> bool:
    return active() and request.values.get("vue") != "complete"


def montrer(f: dict, rapprochement: dict | None = None) -> str:
    return render_template("nouvelle/csat.html", page=page(f, rapprochement), AIDE_PAGE=AIDE_NOUVELLE["csat"])


def _dire(jour: date) -> str:
    return f"{jour_mois(jour)} {jour.year}"


def _periode(f: dict) -> tuple[dict, list[dict]]:
    """Le filtre, daté, et les périodes proposées."""
    annee = annee_scolaire_courante()
    choix = [("Cette année scolaire", *bornes_annee_scolaire(annee)),
             ("L'année dernière", *bornes_annee_scolaire(annee - 1)),
             ("Depuis le début", DEPUIS_LE_DEBUT, None)]
    du, au = f["du"], f["au"]
    if not du and not au:
        du, au = choix[0][1:]
    if not any((d, a) == (du, au) for _n, d, a in choix):
        nom = f"Du {_dire(du)} au {_dire(au)}" if du and au else f"Depuis le {_dire(du)}" if du else f"Jusqu'au {_dire(au)}"
        choix.append((nom, du, au))
    return dict(f, du=du, au=au, seances=[], excuses=False, nouveaux=True), [
        {"nom": nom, "ici": (d, a) == (du, au), "lien": url_for(PAGE, du=d, au=a, atelier_id=f["ateliers"])} for nom, d, a in choix]


def _ateliers(f: dict) -> list[dict]:
    """Les ateliers qui ont eu une séance sur la période."""
    from app.participants.routes import _csat_seances_query

    ids = _csat_seances_query(dict(f, ateliers=[])).with_entities(SessionActivite.atelier_id).distinct()
    return [{"id": a.id, "nom": a.nom, "secteur": a.secteur, "ici": a.id in f["ateliers"]}
            for a in AtelierActivite.query.filter(AtelierActivite.id.in_(ids)).order_by(AtelierActivite.nom, AtelierActivite.id)]


def _seances(f: dict, noms: dict[int, str]) -> list[dict]:
    """Par atelier, les séances jamais déposées. CSAT les importe atelier par atelier."""
    from app.participants.routes import _csat_seances_query
    from app.services.presences_comptees import date_seance

    # Jusqu'à aujourd'hui : une séance à venir peut encore être déplacée, et
    # elle ne repartirait pas.
    au = min(f["au"] or date.today(), date.today())
    groupes: dict[int, list[int]] = {}
    for sid, aid in (_csat_seances_query(dict(f, au=au)).filter(SessionActivite.exported_csat_at.is_(None))
                     .with_entities(SessionActivite.id, SessionActivite.atelier_id).order_by(date_seance(), SessionActivite.id)):
        groupes.setdefault(aid, []).append(sid)
    return [{"id": aid, "nom": noms[aid], "seances": groupes[aid], "nb": len(groupes[aid])} for aid in noms if aid in groupes]


def page(f: dict, rapprochement: dict | None = None) -> dict:
    from app.participants.routes import _csat_participants, _csat_sans_filtre
    from app.models import Participant

    f, periodes = _periode(f)
    ateliers = _ateliers(f)
    personnes = _csat_participants(f).all()
    deja = _csat_participants(dict(f, nouveaux=False)).filter(Participant.exported_csat_at.isnot(None)).count()
    choisis = [a["nom"] for a in ateliers if a["ici"]]
    peut_seances = can("ateliers:view") or can("emargement:view")
    fin = f["au"] and f["au"] < date.today() - timedelta(days=1)
    return {
        "du": f["du"], "au": f["au"], "choisis": f["ateliers"], "periodes": periodes, "ateliers": ateliers,
        "dit_ateliers": ", ".join(choisis) if 0 < len(choisis) <= 3 else f"{len(choisis)} ateliers" if choisis else "Tous les ateliers",
        "nb": len(personnes), "deja": deja, "sans_naissance": sum(1 for p in personnes if not p.date_naissance),
        "noms": [{"nom": f"{p.prenom} {p.nom}".strip(), "naissance": bool(p.date_naissance),
                  "fiche": url_for("participants.edit_participant", participant_id=p.id)} for p in personnes[:MAX_NOMS]],
        "encore": max(0, len(personnes) - MAX_NOMS),
        "quand": "" if f["du"] == DEPUIS_LE_DEBUT else
        (f"du {_dire(f['du'])} au {_dire(f['au'])}" if fin and f["du"] else f"jusqu'au {_dire(f['au'])}" if not f["du"]
         else f"depuis le {_dire(f['du'])}"),
        "seances": _seances(f, {a["id"]: a["nom"] for a in ateliers if a["ici"] or not choisis}) if peut_seances else None,
        "connues": _csat_participants(_csat_sans_filtre()).filter(Participant.exported_csat_at.isnot(None)).count(),
        "rapprochement": rapprochement,
        "ici": url_for(PAGE, du=f["du"], au=f["au"], atelier_id=f["ateliers"]),
        "complet": url_for(PAGE, vue="complete", du=f["du"], au=f["au"], atelier_id=f["ateliers"], filtre=1, nouveaux=1),
    }
