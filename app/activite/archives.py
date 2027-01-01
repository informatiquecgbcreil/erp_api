import os

from app.utils.dates import utcnow

from flask import (
    request,
    redirect,
    render_template,
    url_for,
    flash,
    current_app,
    send_file,
    abort,
)
from werkzeug.utils import secure_filename
from flask_login import login_required

from app.extensions import db
from app.models import (
    AtelierActivite,
    SessionActivite,
    AtelierCapaciteMois,
    ArchiveEmargement,
)
from app.services.emargement import (
    presences_sans_signature,
    resume_signatures,
    retirer_les_non_signees,
)

from ..rbac import require_perm
from . import bp
from .services.docx_utils import (
    generate_collectif_docx_pdf,
    generate_individuel_mensuel_docx,
    finalize_individuel_mensuel_pdf,
    message_pdf_absent,
)
from .services.mail_utils import send_email_with_attachment
from app.activite.helpers import (
    _best_archive_path,
    _can_access_activity_secteur,
    _consumption_period_request_args,
    _deny_activity_access,
    _redirect_emargement_with_period,
)



def _message_document_absent(kind: str) -> str:
    if kind == "pdf":
        return message_pdf_absent()
    return "La feuille n'a pas pu être fabriquée. Réessayez, et signalez-le à l'administrateur."


# ------------------ Archives collectives ------------------


@bp.route("/session/<int:session_id>/generate_collectif", methods=["POST"])
@login_required
def generate_collectif(session_id: int):
    """Génère ET verrouille l'archive de la feuille : action en POST, jamais
    par un simple lien qu'un aperçu ou un préchargement déclencherait (audit,
    mineur sécurité « liens GET qui modifient »)."""
    require_perm("ateliers:edit")(lambda: None)()
    s = db.get_or_404(SessionActivite, session_id)
    atelier = db.get_or_404(AtelierActivite, s.atelier_id)
    if s.session_type != "COLLECTIF":
        flash("Uniquement pour les séances collectives.", "warning")
        return _redirect_emargement_with_period(session_id)
    if not _can_access_activity_secteur(s.secteur):
        return _deny_activity_access()

    # Garde-fou du pré-émargement. On pointe les inscrits avant la séance,
    # puis on fait signer — au kiosque ou par lien personnel. Si quelqu'un
    # n'est pas venu, sa ligne reste et ressort sur la feuille avec une
    # case de signature VIDE : c'est la première chose qu'un financeur
    # regarde. On s'arrête donc pour demander, plutôt que d'imprimer en
    # silence une feuille trouée.
    #
    # « confirme=1 » veut dire que la question a été posée et tranchée.
    manquantes = presences_sans_signature(s)
    if manquantes and request.values.get("confirme") != "1":
        return render_template(
            "activite/emargement_avant_impression.html",
            session=s,
            atelier=atelier,
            manquantes=manquantes,
            resume=resume_signatures(s),
            conso_args=_consumption_period_request_args(),
        )

    conso_period_args = _consumption_period_request_args()
    out_docx, out_pdf = generate_collectif_docx_pdf(
        app=current_app,
        atelier=atelier,
        session=s,
        period_mode=conso_period_args["period_mode"],
        period_start=conso_period_args["period_start"],
        period_end=conso_period_args["period_end"],
    )

    annee = (s.date_session.year if s.date_session else utcnow().year)
    mois = (s.date_session.month if s.date_session else utcnow().month)
    arch = ArchiveEmargement.query.filter_by(atelier_id=atelier.id, session_id=s.id, annee=annee, mois=mois).first()
    if not arch:
        arch = ArchiveEmargement(secteur=atelier.secteur, atelier_id=atelier.id, session_id=s.id, annee=annee, mois=mois)
        db.session.add(arch)
    arch.docx_path = out_docx
    arch.pdf_path = out_pdf
    arch.status = "locked"
    db.session.commit()

    if out_pdf and os.path.exists(out_pdf):
        return send_file(out_pdf, as_attachment=True)
    if out_docx and os.path.exists(out_docx):
        return send_file(out_docx, as_attachment=True)
    flash("Génération échouée.", "danger")
    return _redirect_emargement_with_period(session_id)


@bp.route("/session/<int:session_id>/retirer-non-signees", methods=["POST"])
@login_required
def retirer_presences_non_signees(session_id: int):
    """Retire d'un coup les personnes pré-émargées qui ne sont pas venues.

    Proposé juste avant l'impression, quand la feuille allait sortir avec
    des cases de signature vides. Chaque retrait est tracé au journal —
    supprimer une ligne d'émargement n'est pas anodin.
    """
    require_perm("emargement:edit")(lambda: None)()
    from app.services.audit import journaliser

    s = db.get_or_404(SessionActivite, session_id)
    if not _can_access_activity_secteur(s.secteur):
        return _deny_activity_access()

    retires = retirer_les_non_signees(
        s,
        journaliser_action=lambda nom: journaliser(
            "presence.delete", cible=f"session #{session_id} · {nom} (non signée, avant impression)"
        ),
    )
    if not retires:
        flash("Aucune présence à retirer : tout est signé.", "info")
        return _redirect_emargement_with_period(session_id)

    flash(
        f"{len(retires)} présence(s) retirée(s) : {', '.join(retires[:5])}"
        + (f" et {len(retires) - 5} autre(s)." if len(retires) > 5 else "."),
        "success",
    )
    # On enchaîne sur la génération : c'est le geste que la personne venait
    # faire, la question de la signature est réglée.
    if (request.form.get("puis_generer") or "") == "1":
        # 307 : le navigateur rejoue le même POST (jeton CSRF compris).
        return redirect(url_for("activite.generate_collectif", session_id=session_id, confirme=1), code=307)
    return _redirect_emargement_with_period(session_id)


@bp.route("/session/<int:session_id>/archive/<string:kind>")
@login_required
def download_collectif_archive(session_id: int, kind: str):
    require_perm("emargement:view")(lambda: None)()
    if kind not in {"docx", "pdf"}:
        abort(404)

    s = db.get_or_404(SessionActivite, session_id)
    atelier = db.get_or_404(AtelierActivite, s.atelier_id)

    if not _can_access_activity_secteur(s.secteur):
        return _deny_activity_access()

    conso_period_args = _consumption_period_request_args()
    period_requested = any([
        request.args.get("conso_period_mode"),
        request.args.get("conso_period_start"),
        request.args.get("conso_period_end"),
    ])
    if period_requested:
        out_docx, out_pdf = generate_collectif_docx_pdf(
            app=current_app,
            atelier=atelier,
            session=s,
            period_mode=conso_period_args["period_mode"],
            period_start=conso_period_args["period_start"],
            period_end=conso_period_args["period_end"],
        )
        direct_path = out_pdf if kind == "pdf" else out_docx
        if direct_path and os.path.exists(direct_path):
            return send_file(direct_path, as_attachment=True)
        flash(_message_document_absent(kind), "warning")
        return _redirect_emargement_with_period(session_id)

    annee = (s.date_session.year if s.date_session else utcnow().year)
    mois = (s.date_session.month if s.date_session else utcnow().month)

    arch = ArchiveEmargement.query.filter_by(atelier_id=atelier.id, session_id=s.id, annee=annee, mois=mois).first()
    if not arch:
        arch = ArchiveEmargement(secteur=atelier.secteur, atelier_id=atelier.id, session_id=s.id, annee=annee, mois=mois)
        db.session.add(arch)

    need_pdf = (kind == "pdf")

    best_docx = arch.corrected_docx_path or arch.docx_path
    if not best_docx or not os.path.exists(best_docx):
        out_docx, _ = generate_collectif_docx_pdf(app=current_app, atelier=atelier, session=s)
        arch.docx_path = out_docx

    best_pdf = arch.corrected_pdf_path or arch.pdf_path
    if need_pdf and (not best_pdf or not os.path.exists(best_pdf)):
        out_docx, out_pdf = generate_collectif_docx_pdf(app=current_app, atelier=atelier, session=s)
        arch.docx_path = out_docx
        arch.pdf_path = out_pdf

    db.session.commit()

    path = _best_archive_path(arch, kind)
    if path and os.path.exists(path):
        return send_file(path, as_attachment=True)

    flash(_message_document_absent(kind), "warning")
    return _redirect_emargement_with_period(session_id)


@bp.route("/session/<int:session_id>/archive/upload", methods=["POST"])
@login_required
def upload_collectif_corrected(session_id: int):
    require_perm("ateliers:edit")(lambda: None)()
    s = db.get_or_404(SessionActivite, session_id)
    atelier = db.get_or_404(AtelierActivite, s.atelier_id)
    if not _can_access_activity_secteur(s.secteur):
        return _deny_activity_access()

    f = request.files.get("file")
    if not f or not f.filename:
        flash("Aucun fichier.", "warning")
        return _redirect_emargement_with_period(session_id)

    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in {".docx", ".pdf"}:
        flash("Uniquement .docx ou .pdf", "warning")
        return _redirect_emargement_with_period(session_id)

    annee = (s.date_session.year if s.date_session else utcnow().year)
    mois = (s.date_session.month if s.date_session else utcnow().month)
    arch = ArchiveEmargement.query.filter_by(atelier_id=atelier.id, session_id=s.id, annee=annee, mois=mois).first()
    if not arch:
        arch = ArchiveEmargement(secteur=atelier.secteur, atelier_id=atelier.id, session_id=s.id, annee=annee, mois=mois)
        db.session.add(arch)
        db.session.commit()

    base_doc = arch.docx_path or ""
    if base_doc and os.path.exists(base_doc):
        base_dir = os.path.dirname(base_doc)
    else:
        base_dir = os.path.join(current_app.instance_path, "archives_emargements")
        os.makedirs(base_dir, exist_ok=True)

    safe = secure_filename(os.path.splitext(f.filename)[0])
    out_name = f"CORRIGE__{safe}{ext}"
    out_path = os.path.join(base_dir, out_name)
    f.save(out_path)

    if ext == ".docx":
        arch.corrected_docx_path = out_path
    else:
        arch.corrected_pdf_path = out_path
    db.session.commit()

    flash("Version corrigée enregistrée.", "success")
    return _redirect_emargement_with_period(session_id)


@bp.route("/session/<int:session_id>/archive/email", methods=["POST"])
@login_required
def email_collectif_archive(session_id: int):
    require_perm("ateliers:edit")(lambda: None)()
    s = db.get_or_404(SessionActivite, session_id)
    atelier = db.get_or_404(AtelierActivite, s.atelier_id)
    if not _can_access_activity_secteur(s.secteur):
        return _deny_activity_access()

    to = (request.form.get("to") or "").strip()
    if not to:
        flash("Email destinataire manquant.", "warning")
        return _redirect_emargement_with_period(session_id)

    conso_period_args = _consumption_period_request_args()
    period_requested = any([
        request.form.get("conso_period_mode"),
        request.form.get("conso_period_start"),
        request.form.get("conso_period_end"),
    ])

    annee = (s.date_session.year if s.date_session else utcnow().year)
    mois = (s.date_session.month if s.date_session else utcnow().month)
    arch = ArchiveEmargement.query.filter_by(atelier_id=atelier.id, session_id=s.id, annee=annee, mois=mois).first()

    if period_requested:
        out_docx, out_pdf = generate_collectif_docx_pdf(
            app=current_app,
            atelier=atelier,
            session=s,
            period_mode=conso_period_args["period_mode"],
            period_start=conso_period_args["period_start"],
            period_end=conso_period_args["period_end"],
        )
        attachment = out_pdf or out_docx
    else:
        if not arch or not arch.docx_path:
            out_docx, out_pdf = generate_collectif_docx_pdf(app=current_app, atelier=atelier, session=s)
            if not arch:
                arch = ArchiveEmargement(secteur=atelier.secteur, atelier_id=atelier.id, session_id=s.id, annee=annee, mois=mois)
                db.session.add(arch)
            arch.docx_path = out_docx
            arch.pdf_path = out_pdf
            db.session.commit()

        attachment = _best_archive_path(arch, "pdf") or _best_archive_path(arch, "docx")
    if not attachment or not os.path.exists(attachment):
        flash("Aucun document à envoyer.", "warning")
        return _redirect_emargement_with_period(session_id)

    cfg = current_app.config
    if not cfg.get("MAIL_HOST") or not cfg.get("MAIL_SENDER"):
        flash("SMTP non configuré (MAIL_HOST/MAIL_SENDER).", "warning")
        return _redirect_emargement_with_period(session_id)

    subject = request.form.get("subject") or f"Émargement - {atelier.secteur} - {atelier.nom} - {annee}-{mois:02d}"
    body = request.form.get("body") or "Ci-joint le document d'émargement."

    try:
        send_email_with_attachment(
            host=cfg.get("MAIL_HOST"),
            port=int(cfg.get("MAIL_PORT", 587)),
            username=cfg.get("MAIL_USERNAME") or None,
            password=cfg.get("MAIL_PASSWORD") or None,
            use_tls=bool(cfg.get("MAIL_USE_TLS", True)),
            sender=cfg.get("MAIL_SENDER"),
            to=to,
            subject=subject,
            body=body,
            attachment_path=attachment,
        )
        arch.last_emailed_to = to
        arch.last_emailed_at = utcnow()
        db.session.commit()
        flash("Email envoyé.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Échec envoi mail : {e}", "danger")
    return _redirect_emargement_with_period(session_id)


# ------------------ Archives individuels (mensuel) ------------------


@bp.route("/atelier/<int:atelier_id>/individuel/<int:annee>/<int:mois>/docx")
@login_required
def download_individuel_docx(atelier_id: int, annee: int, mois: int):
    require_perm("emargement:view")(lambda: None)()
    return download_individuel_archive(atelier_id=atelier_id, annee=annee, mois=mois, kind="docx")


@bp.route("/atelier/<int:atelier_id>/individuel/<int:annee>/<int:mois>/archive/<string:kind>")
@login_required
def download_individuel_archive(atelier_id: int, annee: int, mois: int, kind: str):
    require_perm("emargement:view")(lambda: None)()
    if kind not in {"docx", "pdf"}:
        abort(404)

    atelier = db.get_or_404(AtelierActivite, atelier_id)

    if atelier.type_atelier != "INDIVIDUEL_MENSUEL":
        flash("Atelier non individuel mensuel.", "warning")
        return redirect(url_for("activite.index"))

    if not _can_access_activity_secteur(atelier.secteur):
        return _deny_activity_access()

    arch = ArchiveEmargement.query.filter_by(atelier_id=atelier.id, session_id=None, annee=annee, mois=mois).first()
    if not arch:
        arch = ArchiveEmargement(secteur=atelier.secteur, atelier_id=atelier.id, session_id=None, annee=annee, mois=mois)
        db.session.add(arch)

    need_pdf = (kind == "pdf")

    best_docx = arch.corrected_docx_path or arch.docx_path
    if not best_docx or not os.path.exists(best_docx):
        arch.docx_path = generate_individuel_mensuel_docx(app=current_app, atelier=atelier, annee=annee, mois=mois)

    best_pdf = arch.corrected_pdf_path or arch.pdf_path
    if need_pdf and (not best_pdf or not os.path.exists(best_pdf)):
        arch.pdf_path = finalize_individuel_mensuel_pdf(app=current_app, atelier=atelier, annee=annee, mois=mois)

    db.session.commit()

    path = _best_archive_path(arch, kind)
    if path and os.path.exists(path):
        return send_file(path, as_attachment=True)

    flash("Document introuvable : génération échouée.", "warning")
    return redirect(url_for("activite.sessions", atelier_id=atelier_id))


@bp.route("/atelier/<int:atelier_id>/individuel/<int:annee>/<int:mois>/archive/upload", methods=["POST"])
@login_required
def upload_individuel_corrected(atelier_id: int, annee: int, mois: int):
    require_perm("ateliers:edit")(lambda: None)()
    atelier = db.get_or_404(AtelierActivite, atelier_id)
    if atelier.type_atelier != "INDIVIDUEL_MENSUEL":
        flash("Atelier non individuel mensuel.", "warning")
        return redirect(url_for("activite.index"))
    if not _can_access_activity_secteur(atelier.secteur):
        return _deny_activity_access()

    f = request.files.get("file")
    if not f or not f.filename:
        flash("Aucun fichier.", "warning")
        return redirect(url_for("activite.sessions", atelier_id=atelier_id))
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in {".docx", ".pdf"}:
        flash("Uniquement .docx ou .pdf", "warning")
        return redirect(url_for("activite.sessions", atelier_id=atelier_id))

    arch = ArchiveEmargement.query.filter_by(atelier_id=atelier.id, session_id=None, annee=annee, mois=mois).first()
    if not arch:
        arch = ArchiveEmargement(secteur=atelier.secteur, atelier_id=atelier.id, session_id=None, annee=annee, mois=mois)
        db.session.add(arch)
        db.session.commit()

    base_doc = arch.docx_path or ""
    if base_doc and os.path.exists(base_doc):
        base_dir = os.path.dirname(base_doc)
    else:
        base_dir = os.path.join(current_app.instance_path, "archives_emargements")
        os.makedirs(base_dir, exist_ok=True)

    safe = secure_filename(os.path.splitext(f.filename)[0])
    out_name = f"CORRIGE__{safe}{ext}"
    out_path = os.path.join(base_dir, out_name)
    f.save(out_path)

    if ext == ".docx":
        arch.corrected_docx_path = out_path
    else:
        arch.corrected_pdf_path = out_path
    db.session.commit()
    flash("Version corrigée enregistrée.", "success")
    return redirect(url_for("activite.sessions", atelier_id=atelier_id))


@bp.route("/atelier/<int:atelier_id>/individuel/<int:annee>/<int:mois>/archive/email", methods=["POST"])
@login_required
def email_individuel_archive(atelier_id: int, annee: int, mois: int):
    require_perm("ateliers:edit")(lambda: None)()
    atelier = db.get_or_404(AtelierActivite, atelier_id)
    if atelier.type_atelier != "INDIVIDUEL_MENSUEL":
        flash("Atelier non individuel mensuel.", "warning")
        return redirect(url_for("activite.index"))
    if not _can_access_activity_secteur(atelier.secteur):
        return _deny_activity_access()

    to = (request.form.get("to") or "").strip()
    if not to:
        flash("Email destinataire manquant.", "warning")
        return redirect(url_for("activite.sessions", atelier_id=atelier_id))

    arch = ArchiveEmargement.query.filter_by(atelier_id=atelier.id, session_id=None, annee=annee, mois=mois).first()
    if not arch or not arch.docx_path:
        out_docx = generate_individuel_mensuel_docx(app=current_app, atelier=atelier, annee=annee, mois=mois)
        out_pdf = finalize_individuel_mensuel_pdf(app=current_app, atelier=atelier, annee=annee, mois=mois)
        if not arch:
            arch = ArchiveEmargement(secteur=atelier.secteur, atelier_id=atelier.id, session_id=None, annee=annee, mois=mois)
            db.session.add(arch)
        arch.docx_path = out_docx
        arch.pdf_path = out_pdf
        db.session.commit()

    attachment = _best_archive_path(arch, "pdf") or _best_archive_path(arch, "docx")
    if not attachment or not os.path.exists(attachment):
        flash("Aucun document à envoyer.", "warning")
        return redirect(url_for("activite.sessions", atelier_id=atelier_id))

    cfg = current_app.config
    if not cfg.get("MAIL_HOST") or not cfg.get("MAIL_SENDER"):
        flash("SMTP non configuré (MAIL_HOST/MAIL_SENDER).", "warning")
        return redirect(url_for("activite.sessions", atelier_id=atelier_id))

    subject = request.form.get("subject") or f"Émargement - {atelier.secteur} - {atelier.nom} - {annee}-{mois:02d}"
    body = request.form.get("body") or "Ci-joint le document d'émargement."

    try:
        send_email_with_attachment(
            host=cfg.get("MAIL_HOST"),
            port=int(cfg.get("MAIL_PORT", 587)),
            username=cfg.get("MAIL_USERNAME") or None,
            password=cfg.get("MAIL_PASSWORD") or None,
            use_tls=bool(cfg.get("MAIL_USE_TLS", True)),
            sender=cfg.get("MAIL_SENDER"),
            to=to,
            subject=subject,
            body=body,
            attachment_path=attachment,
        )
        arch.last_emailed_to = to
        arch.last_emailed_at = utcnow()
        db.session.commit()
        flash("Email envoyé.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Échec envoi mail : {e}", "danger")
    return redirect(url_for("activite.sessions", atelier_id=atelier_id))


@bp.route("/atelier/<int:atelier_id>/individuel/<int:annee>/<int:mois>/finalize", methods=["POST"])
@login_required
def finalize_individuel(atelier_id: int, annee: int, mois: int):
    require_perm("ateliers:edit")(lambda: None)()
    atelier = db.get_or_404(AtelierActivite, atelier_id)
    if atelier.type_atelier != "INDIVIDUEL_MENSUEL":
        flash("Atelier non individuel mensuel.", "warning")
        return redirect(url_for("activite.index"))
    if not _can_access_activity_secteur(atelier.secteur):
        return _deny_activity_access()

    out_docx = generate_individuel_mensuel_docx(app=current_app, atelier=atelier, annee=annee, mois=mois)
    out_pdf = finalize_individuel_mensuel_pdf(app=current_app, atelier=atelier, annee=annee, mois=mois)

    cap = AtelierCapaciteMois.query.filter_by(atelier_id=atelier.id, annee=annee, mois=mois).first()
    if cap:
        cap.locked = True

    arch = ArchiveEmargement.query.filter_by(atelier_id=atelier.id, session_id=None, annee=annee, mois=mois).first()
    if not arch:
        arch = ArchiveEmargement(secteur=atelier.secteur, atelier_id=atelier.id, session_id=None, annee=annee, mois=mois)
        db.session.add(arch)
    arch.docx_path = out_docx
    arch.pdf_path = out_pdf
    arch.status = "locked" if out_pdf else "open"
    db.session.commit()

    if out_pdf and os.path.exists(out_pdf):
        return send_file(out_pdf, as_attachment=True)
    if out_docx and os.path.exists(out_docx):
        flash(message_pdf_absent(), "warning")
        return send_file(out_docx, as_attachment=True)
    flash("Finalisation échouée.", "danger")
    return redirect(url_for("activite.sessions", atelier_id=atelier_id))
