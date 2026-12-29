"""Les gestes de « Mon espace », « Équipe », « Partenaires » et « Bénévoles »."""
from __future__ import annotations

from datetime import date, timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Partenaire
from app.nouvelle_interface import appel, benevoles, equipe, mon_espace, partenaires
from app.nouvelle_interface.finances import dire_date
from app.nouvelle_interface.paiements import euros
from app.nouvelle_interface.routes import bp
from app.rbac import can, require_perm
from app.salaries.commun import ma_fiche_ou_explication
from app.services import courriels_rh
from app.services import espace_salarie as es
from app.services.access_scope import own_sector
from app.services.audit import journaliser
from app.utils.dates import utcnow

RIEN = " Rien n'a été enregistré."


# ------------------------------------------------------------ mes heures

@bp.post("/mes-heures/relire")
@login_required
@require_perm("salarie:espace")
@ma_fiche_ou_explication
def heures_relire(salarie):
    quoi = "recup" if request.form.get("quoi") == "recup" else "plus"
    p = mon_espace.partie_recup(salarie, request.form) if quoi == "recup" else mon_espace.partie_plus(request.form)
    return render_template("nouvelle/_mes_heures_parts.html", quoi=quoi, p=p)


@bp.post("/mes-heures/noter")
@login_required
@require_perm("salarie:espace")
@ma_fiche_ou_explication
def heures_noter(salarie):
    from app.salaries.recup import noter_heures

    lien = request.form.get("lien") or ""
    try:
        ligne = noter_heures(salarie, mon_espace._jour_choisi(request.form), request.form.get("duree"),
                             "" if lien == "autre" else lien, request.form.get("motif") if lien == "autre" else "")
    except ValueError as erreur:
        db.session.rollback()
        return mon_espace.repondre_heures(salarie, plus=request.form, probleme=f"{erreur}{RIEN}"), 400
    flash(f"{mon_espace.duree(ligne.minutes)} en plus : c'est noté.", "success")
    return redirect(url_for(mon_espace.HEURES))


@bp.post("/mes-heures/recuperer")
@login_required
@require_perm("salarie:espace")
@ma_fiche_ou_explication
def recup_demander(salarie):
    from app.salaries.recup import preparer_demande, soumettre, tracer_demande

    try:
        if not (request.form.get("signature_data") or "").strip():
            raise ValueError("Signez votre demande avant de l'envoyer.")
        demande = preparer_demande(salarie, mon_espace._jour_choisi(request.form), request.form.get("duree"), request.form.get("motif"))
        soumettre(demande, request.form.get("signature_data"))
    except ValueError as erreur:
        # Contrairement à l'écran complet, pas de brouillon : une demande qu'on
        # croit partie et qui dort est pire qu'une demande à refaire.
        db.session.rollback()
        return mon_espace.repondre_heures(salarie, recup=request.form, probleme=f"{erreur}{RIEN}"), 400
    db.session.commit()
    courriels_rh.expedier_en_attente()
    tracer_demande(demande)
    flash("Votre demande est partie. Sa réponse s'affichera ici.", "success")
    return redirect(url_for(mon_espace.HEURES))


# ------------------------------------------------------ mes déplacements

@bp.post("/mes-deplacements/relire")
@login_required
@require_perm("salarie:espace")
@ma_fiche_ou_explication
def trajet_relire(salarie):
    return render_template("nouvelle/_deplacement_parts.html", p=mon_espace.partie_prix(salarie, request.form))


@bp.post("/mes-deplacements/noter")
@login_required
@require_perm("salarie:espace")
@ma_fiche_ou_explication
def trajet_noter(salarie):
    from app.salaries.km import noter_trajet

    try:
        note = noter_trajet(salarie, mon_espace.lire_trajet(salarie, request.form), request.files.get("justificatif"))
    except ValueError as erreur:
        db.session.rollback()
        return mon_espace.repondre_deplacements(salarie, request.form, f"{erreur}{RIEN}"), 400
    flash(f"{euros(note.montant_centimes / 100)} : c'est noté.", "success")
    return redirect(url_for(mon_espace.DEPLACEMENTS))


# ------------------------------------------------------------- l'équipe

@bp.post("/equipe/repondre")
@login_required
@require_perm("salarie:espace")
def equipe_repondre():
    """Plusieurs réponses, une signature : gardée sur chaque demande. Tout passe, ou rien."""
    from app.salaries import recup

    if not (can("recup:decider") or can("recup:transmettre")):
        abort(403)
    decide, faites = can("recup:decider"), []
    signature = (request.form.get("signature_data") or "").strip()
    try:
        choix = [(d, request.form.get(f"rep_{d.id}"), (request.form.get(f"raison_{d.id}") or "").strip())
                 for d in equipe.demandes_a_traiter()]
        choix = [c for c in choix if c[1] in ("refuser", "accepter" if decide else "transmettre")]
        if not choix:
            raise ValueError("Répondez au moins à une demande.")
        if any(rep == "refuser" and not raison for _, rep, raison in choix):
            raise ValueError("Un refus doit être expliqué : écrivez la raison.")
        if not signature:
            raise ValueError("Signez avant d'envoyer.")
        for d, rep, raison in choix:
            # La raison d'un refus sur lequel on est revenu ne part pas avec l'accord.
            raison = raison if rep == "refuser" else ""
            if decide:
                recup.decider(d, rep == "accepter", raison, signature)
            else:
                recup.transmettre(d, rep == "refuser", raison, signature)
            faites.append(d)
    except ValueError as erreur:
        db.session.rollback()
        return equipe.repondre(request.form, f"{erreur}{RIEN}"), 400
    db.session.commit()
    courriels_rh.expedier_en_attente()
    for d in faites:
        (recup.tracer_decision if decide else recup.tracer_transmission)(d)
    flash("Votre réponse est partie. La personne est prévenue." if len(faites) == 1
          else f"Vos {len(faites)} réponses sont parties. Tout le monde est prévenu.", "success")
    return redirect(url_for(equipe.arrivee()))


@bp.post("/equipe/pris-connaissance")
@login_required
@require_perm("recup:transmettre")
def equipe_lu():
    """Le relais atteste avoir vu les décisions de la direction, toutes à la fois."""
    demandes = equipe.a_lire().all()
    for d in demandes:
        d.notifiee_par_user_id, d.notifiee_le = current_user.id, utcnow()
    db.session.commit()
    for d in demandes:
        journaliser("rh.recup_pris_connaissance", cible=f"demande_recuperation#{d.id}")
    flash("C'est noté.", "success")
    return redirect(url_for(equipe.arrivee()))


# ---------------------------------------------------------- partenaires

@bp.get("/partenaires/chercher")
@login_required
@require_perm("partenaires:view")
def partenaires_chercher():
    q, filtre = request.args.get("q") or "", partenaires._filtre()
    if not request.headers.get("X-Appel"):
        return redirect(url_for(partenaires.PAGE, q=q or None, filtre=filtre or None))
    return render_template("nouvelle/_partenaires_liste.html", r=partenaires.chercher(q, filtre))


@bp.get("/partenaires/<int:partenaire_id>")
@login_required
@require_perm("partenaires:view")
def partenaire_resume(partenaire_id: int):
    filtre = partenaires._filtre()
    if not request.headers.get("X-Appel"):
        return redirect(url_for(partenaires.PAGE, i=partenaire_id, filtre=filtre or None))
    return render_template("nouvelle/_partenaire_fiche.html", p=partenaires.fiche(db.get_or_404(Partenaire, partenaire_id), filtre))


@bp.post("/partenaires/<int:partenaire_id>/orienter")
@login_required
@require_perm("partenaires:orienter")
def partenaire_orienter(partenaire_id: int):
    from app.nouvelle_interface.personnes import retrouver
    from app.partenaires.routes import noter_orientation

    p, qui = db.get_or_404(Partenaire, partenaire_id), " ".join((request.form.get("qui") or "").split())
    delai = request.form.get("delai", type=int)
    delai = delai if delai in dict(partenaires.DELAIS) else partenaires.DELAI
    reprise = date.today() + timedelta(days=delai)
    try:
        if not qui:
            raise ValueError("Indiquez la personne.")
        if not (request.form.get("demande") or "").strip():
            raise ValueError("Indiquez pour quoi.")
        fiches = retrouver(qui)
        connue = fiches[0] if len(fiches) == 1 else None
        noter_orientation({"demande": request.form.get("demande"), "domaine": request.form.get("domaine"), "partenaire_id": p.id,
                           "suite_prevue": reprise.isoformat(), "participant_id": connue.id if connue else None,
                           "demandeur_libre": "" if connue else qui})
    except ValueError as erreur:
        db.session.rollback()
        return partenaires.repondre_annuaire(partenaire=p, v=request.form, probleme=f"{erreur}{RIEN}"), 400
    flash(f"C'est noté pour {appel.nom_de(connue) if connue else qui}. À retrouver dans « Suites à donner » le {dire_date(reprise)}."
          + ("" if connue else " Plusieurs fiches portent ce nom : l'orientation n'est reliée à aucune." if fiches
             else " Votre compte n'a pas de secteur : l'orientation est gardée avec le nom seul, et vous êtes seul·e à la suivre ici."
             if not can("scope:all_secteurs") and not own_sector() else " Aucune fiche à ce nom : l'orientation est gardée avec le nom seul."), "success")
    return redirect(url_for(partenaires.PAGE, i=p.id, filtre=partenaires._filtre() or None))


@bp.post("/partenaires/suites/<int:orientation_id>")
@login_required
@require_perm("partenaires:orienter")
def suite_repondre(orientation_id: int):
    from app.partenaires.routes import orientation_ou_refus

    o, reponse = orientation_ou_refus(orientation_id), request.form.get("reponse") or ""
    if reponse not in dict(partenaires.REPONSES):
        abort(400)
    suite = None
    if reponse == "a_rappeler":
        suite = date.today() + timedelta(days=7)
    elif reponse == "rdv_pris":
        suite = es.parse_date(request.form.get("jour"))
        if suite is None:
            flash("Indiquez le jour du rendez-vous." + RIEN, "danger")
            return redirect(url_for(partenaires.SUITES))
    avant, date_avant = o.statut, o.suite_prevue
    o.statut, o.suite_prevue = reponse, suite
    db.session.commit()
    return redirect(url_for(partenaires.SUITES, fait=o.id, avant=avant, suite=date_avant.isoformat() if date_avant else None))


@bp.post("/partenaires/suites/<int:orientation_id>/revenir")
@login_required
@require_perm("partenaires:orienter")
def suite_revenir(orientation_id: int):
    from app.partenaires.routes import ORIENTATION_STATUTS, orientation_ou_refus

    o, avant = orientation_ou_refus(orientation_id), request.form.get("avant") or ""
    if avant not in ORIENTATION_STATUTS:
        abort(400)
    o.statut, o.suite_prevue = avant, es.parse_date(request.form.get("suite"))
    db.session.commit()
    flash("Réponse annulée.", "info")
    return redirect(url_for(partenaires.SUITES))


# ------------------------------------------------------------- bénévoles

@bp.post("/benevoles/noter")
@login_required
@require_perm("participants:edit")
def benevoles_noter():
    """La même durée pour tous ceux qu'on a cochés, en une seule fois."""
    from app.main.benevoles import ajouter_heures, tracer_heures

    try:
        gens, jour, minutes, mission = benevoles.lire(request.form)
    except ValueError as erreur:
        db.session.rollback()
        return benevoles.repondre(request.form, f"{erreur}{RIEN}"), 400
    lignes = [ajouter_heures(p, jour, minutes / 60, mission) for p in gens]
    db.session.commit()
    for ligne in lignes:
        tracer_heures(ligne)
    flash(f"{mon_espace.duree(minutes * len(gens))} de bénévolat ajoutées pour « {mission} ».", "success")
    return redirect(url_for(benevoles.PAGE))
