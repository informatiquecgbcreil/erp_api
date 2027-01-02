"""Un projet sur une page : la prochaine étape, les résultats, l'argent, les actions, le carnet.

Les chiffres viennent des indicateurs du projet (``app/services/indicators``) et
des règles de financement ; rien n'est recalculé autrement ici.
"""
from __future__ import annotations

from datetime import date

from flask import render_template, request, url_for
from flask_login import current_user

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import AtelierActivite, Projet, ProjetAtelier, ProjetJalon, ProjetJournalEntry
from app.nouvelle_interface import active
from app.nouvelle_interface.finances import compter, dire_date, liens, onglets, part, visibles
from app.nouvelle_interface.paiements import euros
from app.rbac import can, can_access_secteur
from app.services import financements as argent

LISTE, FICHE = "projets.projets_list", "projets.projets_edit"
#: Au-delà, les boutons ne tiennent plus : on choisit dans une liste.
MAX_ONGLETS = 5
MAX_NOTES = 5
ETATS = {"prevue": "Prévue", "en_cours": "En cours", "realisee": "Faite", "annulee": "Annulée"}


def demandee() -> bool:
    return active() and request.args.get("vue") != "complete" and request.args.get("archives") != "1"


def _miens():
    q = Projet.query.filter(Projet.is_archive.is_(False))
    if not can("scope:all_secteurs"):
        q = q.filter(Projet.secteur == current_user.secteur_assigne)
    return q.order_by(Projet.created_at.desc(), Projet.id.desc())


def ou_refus(projet_id: int) -> Projet:
    from flask import abort

    p = db.get_or_404(Projet, projet_id)
    if not can_access_secteur(p.secteur):
        abort(403)
    return p


def _nombre(valeur) -> str:
    return f"{float(valeur):,.1f}".replace(",", "\u202f").replace(".", ",").removesuffix(",0")


def _resultats(p: Projet, annee: int) -> list[dict]:
    """Les objectifs que l'équipe a choisis de suivre, dans ses mots."""
    from app.services.indicators import compute_project_indicators, indicator_gauge_pct

    lignes = []
    for r in compute_project_indicators(p, annee, [x.subvention for x in p.subventions if x.subvention.annee_exercice == annee]):
        unite = (r["unit"] or "").strip()
        def dire(n):
            return euros(n) if unite == "€" else _nombre(n) + (f"\u00a0{unite}" if unite else "")
        if r["value_type"] == "check":
            lignes.append({"nb": "Fait" if r["value"] else "Pas encore", "nom": r["label"], "but": "", "part": None})
            continue
        cible, valeur = r["target"], r["value"]
        but = ""
        if cible is not None and valeur is not None:
            plafond = r["target_op"] in ("le", "lt")
            atteint = r["status"] == "ok"
            but = ("dans la limite de " if atteint else "au-dessus de la limite : ") + dire(cible) if plafond else \
                "objectif atteint" if atteint else f"objectif : {dire(cible)}"
        if r["detail"]:
            but = ". ".join(x[:1].upper() + x[1:] for x in (r["detail"], but) if x)
        jauge = indicator_gauge_pct(r)
        lignes.append({"nb": dire(valeur) if valeur is not None else "À remplir", "nom": r["label"], "but": but,
                       "part": round(jauge / 100, 4) if jauge is not None else None})
    return lignes


def _publics(ids: list[int], annee: int) -> str:
    from app.nouvelle_interface.finances import _publics as compter_les_publics

    d = compter_les_publics(ids, date(annee, 1, 1), date(annee, 12, 31))
    if d is None:
        return "Aucune présence notée cette année." if ids else ""
    phrase = f"{compter(d['total'], 'personne est venue', 'personnes sont venues')}"
    if d["petit"]:
        return phrase + "."
    return phrase + f" : {', '.join(d['genres'])}." + (
        f" En quartier prioritaire : {d['qpv_dit']}." if d["qpv"] else "")


def _action(a, p: Projet, annee: int) -> dict:
    du, au = a.date_debut, a.date_fin
    quand = f"Du {dire_date(du)} au {dire_date(au)}" if du and au and du != au else dire_date(du or au)
    ateliers = ", ".join(x.atelier.nom for x in a.atelier_links if x.atelier)
    return {"nom": a.titre, "dit": ", ".join(x for x in (quand, ateliers if ateliers != a.titre else "", a.lieu or "") if x),
            "etat": ETATS.get(a.statut, a.statut), "lien": url_for("projets.projet_action_detail", projet_id=p.id, action_id=a.id, year=annee)}


def _annee(p: Projet) -> tuple[int, list[int]]:
    annees = sorted({x.subvention.annee_exercice for x in p.subventions if x.subvention} | {date.today().year}, reverse=True)
    voulue = request.args.get("year", type=int)
    return (voulue if voulue in annees else date.today().year), annees


def page(p: Projet | None) -> dict:
    tous = _miens().with_entities(Projet.id, Projet.nom).all()
    commun = {"onglets": onglets(LISTE), "creer": can("projets:edit"), "choix": [
        {"id": i, "nom": nom, "ici": p is not None and i == p.id, "lien": url_for(FICHE, projet_id=i)} for i, nom in tous],
        "en_liste": len(tous) > MAX_ONGLETS}
    if p is None:
        return {**commun, "p": None, "liens": liens(("Écran complet", LISTE, "", {"vue": "complete"}))}
    annee, annees = _annee(p)
    peut = can("projets:edit")
    jalons = [j for j in p.jalons if j.statut != "fait"]
    jalons.sort(key=lambda j: (j.date_echeance or date.max, j.ordre or 0, j.id))
    suite = jalons[0] if jalons else None
    if suite and suite.date_echeance:
        retard = suite.date_echeance < date.today()
        quand = ("En retard, c'était pour le " if retard else "Avant le ") + dire_date(suite.date_echeance)
    else:
        retard, quand = False, "Sans date"
    ids = [x for (x,) in db.session.query(ProjetAtelier.atelier_id).join(AtelierActivite, AtelierActivite.id == ProjetAtelier.atelier_id)
           .filter(ProjetAtelier.projet_id == p.id)]
    liees = {x.subvention_id for x in p.subventions}
    subs = [s for s in visibles() if s.id in liees and s.annee_exercice == annee] if liees and can("subventions:view") else []
    subs.sort(key=lambda s: s.nom.lower())
    sources = []
    for s in subs:
        accorde, depense, reste = argent.accorde(s), argent.depense(s), argent.reste(s)
        sources.append({"nom": s.nom, "qui": s.financeur or "", "lien": url_for("main.subvention_pilotage", subvention_id=s.id),
                        "gros": ("Reste " + euros(reste) if reste > 0.009 else "Tout est dépensé" if reste > -0.01 else "Dépassé de " + euros(-reste))
                        if accorde else "Refusé" if s.statut_cycle == "refusee" else "Sans réponse",
                        "part": part(depense, accorde), "dit": f"{euros(depense)} dépensés sur {euros(accorde)}" if accorde else ""})
    accorde, depense = sum(argent.accorde(s) for s in subs), sum(argent.depense(s) for s in subs)
    ordre = {"en_cours": 0, "prevue": 1, "realisee": 2, "annulee": 3}
    actions = sorted(p.actions_detaillees, key=lambda a: (ordre.get(a.statut, 4), a.date_debut or date.max, a.id))
    notes = sorted(p.journal_entries, key=lambda n: (n.entry_date, n.id), reverse=True)
    return {
        **commun, "peut": peut, "annee": annee, "annees": [(a, str(a)) for a in annees],
        "p": {"id": p.id, "nom": p.nom, "but": (p.description or "").strip()},
        "suite": {"id": suite.id, "nom": suite.libelle, "quand": quand, "retard": retard, "apres": len(jalons) - 1} if suite else None,
        "etapes": url_for("projets.projet_jalons", projet_id=p.id), "eu_des_etapes": bool(p.jalons),
        "resultats": _resultats(p, annee), "indicateurs": url_for("projets.projet_indicateurs", projet_id=p.id), "publics": _publics(ids, annee),
        "argent": f"{euros(depense)} dépensés sur {euros(accorde)} accordés." if accorde else "", "sources": sources,
        "actions": [_action(a, p, annee) for a in actions], "aujourd_hui": date.today().isoformat(),
        "carnet": [{"quand": dire_date(n.entry_date), "titre": n.titre or "", "quoi": n.contenu} for n in notes[:MAX_NOTES]],
        "notes_en_plus": max(0, len(notes) - MAX_NOTES), "journal": url_for("projets.projet_synthese", projet_id=p.id, year=annee),
        "liens": liens(("Imprimer la fiche projet", "projets.projet_fiche_document", "projets:view", {"projet_id": p.id, "year": annee}),
                       ("Objectifs et indicateurs", "projets.projet_indicateurs", "projets:view", {"projet_id": p.id}),
                       ("Budget prévisionnel", "projets.projet_budget_home", "projets:view", {"projet_id": p.id}),
                       ("Toutes les étapes", "projets.projet_jalons", "projets:view", {"projet_id": p.id}),
                       ("Écran complet", FICHE, "", {"projet_id": p.id, "vue": "complete"})),
    }


def _rendre(p: Projet | None) -> str:
    return render_template("nouvelle/projet.html", page=page(p), AIDE_PAGE=AIDE_NOUVELLE["projet"])


def repondre_liste() -> str:
    """Le projet choisi dans la liste, sinon le plus récent."""
    voulu = request.args.get("p", type=int)
    return _rendre(ou_refus(voulu) if voulu else _miens().first())


def repondre_projet(projet_id: int) -> str:
    return _rendre(ou_refus(projet_id))


def etape_faite(p: Projet, jalon_id: int | None) -> str:
    j = db.session.get(ProjetJalon, jalon_id or 0)
    if j is None or j.projet_id != p.id:
        return ""
    j.statut = "fait"  # jamais une bascule : un double appui ne doit pas la rouvrir
    db.session.commit()
    return j.libelle


def garder_note(p: Projet, texte: str) -> bool:
    texte = (texte or "").strip()
    if not texte:
        return False
    derniere = max((n for n in p.journal_entries if n.entry_date == date.today()), key=lambda n: n.id, default=None)
    if derniere is None or derniere.contenu != texte:
        db.session.add(ProjetJournalEntry(projet_id=p.id, entry_date=date.today(), contenu=texte, created_by_user_id=current_user.id))
        db.session.commit()
    return True
