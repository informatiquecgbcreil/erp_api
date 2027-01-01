"""Vue globale des impayés : qui doit quoi, tous participants confondus.

Complète le suivi par fiche (module cotisations) par un tableau de bord
transversal : la liste triée des cotisations non soldées, filtrable par
année scolaire et par secteur, avec le total du reste à recouvrer et la
relance en un clic.

Portée : les rôles à vue globale (scope:all_secteurs ou
participants:view_all) voient tout, avec un filtre secteur ; un rôle borné
ne voit que les impayés de son secteur — même logique que la liste des
participants et l'export e-mailing.
"""
from flask import render_template, request
from flask_login import current_user, login_required

from sqlalchemy.orm import joinedload, lazyload

from app.extensions import db
from app.main.common import bp
from app.models import Cotisation, Paiement, Participant
from app.rbac import require_perm
from app.services.cotisations import (
    annee_scolaire_courante,
    annees_scolaires_disponibles,
    libelle_annee_scolaire,
)
from app.secteurs import get_secteur_labels


def _a_vue_globale() -> bool:
    return current_user.has_perm("scope:all_secteurs")


def cotisations_et_reglements(annee: int):
    """(cotisation, déjà réglé) de l'année, en une seule requête (pas de N+1).
    Renvoie aussi la colonne « réglé », pour filtrer."""
    regle_subq = (
        db.session.query(
            Paiement.cotisation_id.label("cid"),
            db.func.coalesce(db.func.sum(Paiement.montant), 0.0).label("regle"),
        )
        .group_by(Paiement.cotisation_id)
        .subquery()
    )
    regle_col = db.func.coalesce(regle_subq.c.regle, 0.0)
    q = (
        db.session.query(Cotisation, regle_col.label("regle"))
        .outerjoin(regle_subq, regle_subq.c.cid == Cotisation.id)
        .filter(Cotisation.annee_scolaire == annee)
    )
    return q, regle_col


def _membres_des_foyers(annee: int) -> dict[int, list[Participant]]:
    """{foyer: ses membres, par ordre alphabétique} pour les adhésions familiales de l'année.

    Lus d'un bloc : une question par famille et par page coûtait 3 à 4
    secondes d'attente avec 600 foyers."""
    foyers = (db.select(Cotisation.foyer_id)
              .where(Cotisation.annee_scolaire == annee, Cotisation.participant_id.is_(None),
                     Cotisation.foyer_id.isnot(None)))
    membres: dict[int, list[Participant]] = {}
    for p in (Participant.query.options(lazyload(Participant.inscriptions_annuelles))
              .filter(Participant.foyer_id.in_(foyers)).order_by(Participant.nom.asc(), Participant.id.asc())):
        membres.setdefault(p.foyer_id, []).append(p)
    return membres


@bp.route("/impayes")
@login_required
@require_perm("cotisations:view")
def impayes():
    from app.nouvelle_interface import paiements as nouvelle_vue
    if nouvelle_vue.demandee():
        from app.aide.contenu import AIDE_PAGES
        return render_template("nouvelle/paiements.html", page=nouvelle_vue.page(),
                               AIDE_PAGE=AIDE_PAGES["nouvelle.paiements_chercher"])

    try:
        annee = int(request.args.get("annee") or annee_scolaire_courante())
    except Exception:
        annee = annee_scolaire_courante()
    secteur_filtre = (request.args.get("secteur") or "").strip() or None

    q, regle_col = cotisations_et_reglements(annee)
    q = q.filter(Cotisation.montant_du - regle_col > 0.009)  # non soldé (tolérance centime)
    q = q.options(joinedload(Cotisation.participant).lazyload(Participant.inscriptions_annuelles))

    # Bornage secteur : un rôle sans vue globale ne voit que son secteur.
    if not _a_vue_globale():
        sec = (getattr(current_user, "secteur_assigne", "") or "").strip()
        if not sec:
            return render_template("impayes.html", lignes=[], total=0.0, nb=0,
                                   annee=annee, libelle_annee=libelle_annee_scolaire(annee),
                                   annees=[annee], secteurs=[], secteur_filtre=None,
                                   peut_choisir_secteur=False, sans_secteur=True)
        secteur_filtre = sec

    familles = _membres_des_foyers(annee)
    lignes = []
    total = 0.0
    for cot, regle in q.all():
        # Personne représentative : le participant, ou un membre du foyer.
        if cot.participant_id:
            personne = cot.participant
        else:
            personne = next(iter(familles.get(cot.foyer_id, ())), None)
        if personne is None:
            continue
        secteur_ligne = personne.created_secteur or "—"
        if secteur_filtre:
            # Pour un foyer, on regarde tous ses membres.
            if cot.foyer_id and not cot.participant_id:
                membres_secteurs = {(m.created_secteur or "").strip() for m in familles[cot.foyer_id]}
                if secteur_filtre not in membres_secteurs:
                    continue
            elif (personne.created_secteur or "").strip() != secteur_filtre:
                continue
        reste = round(float(cot.montant_du or 0) - float(regle or 0), 2)
        total += reste
        lignes.append({
            "cotisation": cot,
            "personne": personne,
            "est_foyer": bool(cot.foyer_id and not cot.participant_id),
            "secteur": secteur_ligne,
            "regle": round(float(regle or 0), 2),
            "reste": reste,
        })

    lignes.sort(key=lambda x: -x["reste"])

    return render_template(
        "impayes.html",
        lignes=lignes,
        total=round(total, 2),
        nb=len(lignes),
        annee=annee,
        libelle_annee=libelle_annee_scolaire(annee),
        annees=sorted(set(annees_scolaires_disponibles()) | {annee}, reverse=True),
        secteurs=get_secteur_labels(active_only=True),
        secteur_filtre=secteur_filtre,
        peut_choisir_secteur=_a_vue_globale(),
        sans_secteur=False,
    )
