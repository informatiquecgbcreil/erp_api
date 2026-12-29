"""Les gestes des écrans « Finances » : versement, réponse, dépense, facture, étape, carnet."""
from __future__ import annotations

from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Subvention, SubventionVersement
from app.nouvelle_interface import depenses, finances, projets
from app.nouvelle_interface.paiements import euros
from app.nouvelle_interface.routes import bp
from app.rbac import require_perm
from app.services import financements as argent
from app.services.audit import journaliser
from app.utils.montants import MontantIllisible


def _jour(champ: str) -> date | None:
    try:
        return date.fromisoformat((request.form.get(champ) or "").strip())
    except ValueError:
        return None


def _dossier(subvention_id: int, ancre: str = ""):
    return redirect(url_for("main.subvention_pilotage", subvention_id=subvention_id, _anchor=ancre or None))


# ------------------------------------------------------ un financement

@bp.post("/financements/<int:subvention_id>/versement")
@login_required
@require_perm("subventions:edit")
def financement_versement(subvention_id: int):
    sub = finances.ou_refus(subvention_id)
    try:
        v = argent.noter_versement(sub, request.form.get("montant") or "", _jour("recu_le"),
                                   deja_compte=request.form.get("deja_compte") == "1", user_id=current_user.id)
    except MontantIllisible as erreur:
        db.session.rollback()
        return finances.repondre_financement(subvention_id, request.form, f"{erreur} Rien n'a été enregistré."), 400
    attendu = argent.a_recevoir(sub)
    flash(f"{euros(v.montant)} notés, reçus le {finances.dire_date(v.recu_le)}. "
          + (f"Il manque encore {euros(attendu)}." if attendu > 0.009 else "Tout est arrivé."), "success")
    return _dossier(sub.id)


@bp.post("/financements/versement/<int:versement_id>/retirer")
@login_required
@require_perm("subventions:edit")
def financement_versement_retirer(versement_id: int):
    v = db.get_or_404(SubventionVersement, versement_id)
    sub, dit = finances.ou_refus(v.subvention_id), euros(v.montant)
    argent.retirer_versement(v)
    flash(f"Versement de {dit} retiré.", "warning")
    return _dossier(sub.id)


@bp.post("/financements/<int:subvention_id>/reponse")
@login_required
@require_perm("subventions:edit")
def financement_reponse(subvention_id: int):
    sub = finances.ou_refus(subvention_id)
    try:
        argent.noter_reponse(sub, request.form.get("reponse") or "", request.form.get("montant") or "", _jour("date_decision"))
    except MontantIllisible as erreur:
        db.session.rollback()
        return finances.repondre_financement(subvention_id, request.form, f"{erreur} Rien n'a été enregistré."), 400
    flash(f"{euros(sub.montant_attribue)} accordés : c'est noté." if sub.montant_attribue else "Refus noté.", "success")
    return _dossier(sub.id)


@bp.post("/financements/<int:subvention_id>/terminer")
@login_required
@require_perm("subventions:edit")
def financement_terminer(subvention_id: int):
    sub = finances.ou_refus(subvention_id)
    if argent.etat(sub) == "en_cours":
        sub.statut_cycle = "soldee"
        db.session.commit()
        journaliser("subvention.dossier", cible=f"subvention#{sub.id}", details={"statut": "soldee"})
    flash("Bilan rendu : le dossier est rangé dans « Terminés ».", "success")
    return _dossier(sub.id)


@bp.post("/financements/<int:subvention_id>/reconduire")
@login_required
@require_perm("subventions:edit")
def financement_reconduire(subvention_id: int):
    from app.main.subventions import reconduire

    sub = finances.ou_refus(subvention_id)
    annee = (sub.annee_exercice or date.today().year) + 1
    existe = next((s for s in Subvention.query.filter_by(annee_exercice=annee, secteur=sub.secteur)
                   if (s.nom or "").strip().lower() == sub.nom.strip().lower()
                   and (s.financeur or "").strip().lower() == (sub.financeur or "").strip().lower()), None)
    if existe:
        flash(f"Ce dossier existe déjà pour {annee} : le voici.", "info")
        return _dossier(existe.id)
    copie = reconduire(sub, annee)
    db.session.commit()
    journaliser("subvention.reconduire", cible=f"subvention#{copie.id}", details={"source": sub.id, "cible": annee})
    flash(f"Dossier préparé pour {annee}, avec les mêmes postes. Changez les sommes avant de le déposer.", "success")
    return _dossier(copie.id)


@bp.post("/financements/<int:subvention_id>/mot")
@login_required
@require_perm("subventions:edit")
def justificatif_mot(subvention_id: int):
    sub = finances.ou_refus(subvention_id)
    sub.mot_financeur = (request.form.get("mot") or "").strip()[:4000] or None
    db.session.commit()
    flash("Le mot au financeur est gardé.", "success")
    return redirect(url_for("main.subvention_justificatif", subvention_id=sub.id, choisi=1, b=request.form.getlist("b")))


# ------------------------------------------------------------ dépenses

@bp.post("/depenses/relire")
@login_required
@require_perm("depenses:create")
def depense_relire():
    """Le formulaire en cours, relu : ce qui reste, ce qu'il manque, qui peut payer."""
    if not request.headers.get("X-Appel"):
        return depenses.repondre_saisie(request.form)
    return render_template("nouvelle/_depense_parts.html", page=depenses.page_saisie(request.form))


@bp.post("/depenses/enregistrer")
@login_required
@require_perm("depenses:create")
def depense_enregistrer():
    try:
        d = depenses.enregistrer(request.form, request.files.get("facture"))
    except depenses.Refus as erreur:
        db.session.rollback()
        return depenses.repondre_saisie(request.form, f"{erreur} Rien n'a été enregistré."), 400
    return redirect(url_for(depenses.SAISIE, faite=d.id))


@bp.get("/depenses/chercher")
@login_required
@require_perm("depenses:view")
def depenses_chercher():
    return render_template("nouvelle/_depenses_liste.html", r=depenses.chercher())


@bp.get("/depenses/<int:depense_id>/resume")
@login_required
@require_perm("depenses:view")
def depense_resume(depense_id: int):
    return render_template("nouvelle/_depense_resume.html", f=depenses.panneau(depenses.ou_refus(depense_id)))


@bp.post("/depenses/<int:depense_id>/facture")
@login_required
@require_perm("depenses:create")
def depense_facture(depense_id: int):
    from app.budget.routes import allowed_file, enregistrer_document

    d, fichier = depenses.ou_refus(depense_id), request.files.get("facture")
    if fichier is None or not fichier.filename:
        flash("Choisissez d'abord la photo ou le fichier.", "warning")
    elif not allowed_file(fichier.filename):
        flash("Ce fichier n'est pas accepté : prenez une photo, ou choisissez un PDF.", "danger")
    else:
        enregistrer_document(d, fichier)
        db.session.commit()
        flash("Facture jointe.", "success")
    return redirect(url_for(depenses.LISTE, i=d.id))


# ------------------------------------------------------------- projets

@bp.post("/projets/<int:projet_id>/etape-faite")
@login_required
@require_perm("projets:edit")
def projet_etape_faite(projet_id: int):
    p = projets.ou_refus(projet_id)
    nom = projets.etape_faite(p, request.form.get("jalon_id", type=int))
    if not nom:
        abort(404)
    flash(f"« {nom} » : c'est fait.", "success")
    return redirect(url_for(projets.FICHE, projet_id=p.id))


@bp.post("/projets/<int:projet_id>/note")
@login_required
@require_perm("projets:edit")
def projet_note(projet_id: int):
    p = projets.ou_refus(projet_id)
    if projets.garder_note(p, request.form.get("contenu") or ""):
        flash("Noté dans le carnet.", "success")
    else:
        flash("Écrivez d'abord une phrase.", "warning")
    return redirect(url_for(projets.FICHE, projet_id=p.id))
