from datetime import date
from io import BytesIO

from app.utils.dates import utcnow

from flask import (
    render_template,
    request,
    redirect,
    url_for,
    flash,
    send_file,
)
from flask_login import login_required
from sqlalchemy import false

from app.extensions import db
from app.models import (
    AtelierActivite,
    SessionActivite,
    PresenceActivite,
    Competence,
    ArchiveEmargement,
)

from ..rbac import require_perm
from . import bp
from .services.emargement_models import (
    encode_storage_value,
)
from app.nouvelle_interface import ateliers as simple
from app.utils.delete_guard import commit_delete
from app.services.types_public import (
    LIBELLES as LIBELLES_TYPES_PUBLIC,
    TYPES_PUBLIC,
    enregistrer_types,
    suggestion_recente,
)
from app.activite.helpers import (
    _atelier_model_context,
    _can_access_activity_secteur,
    _deny_activity_access,
    _ensure_activity_secteur_context,
    _ensure_seed_ateliers,
    _has_all_secteurs_scope,
    _is_admin_global,
    _load_referentiels,
    _require_any_perm,
    _safe_unlink,
    _user_secteur,
)



# ------------------ Home (ateliers) ------------------


@bp.route("/")
@login_required
def index():
    _require_any_perm("ateliers:view", "emargement:view")
    secteur = _user_secteur()
    _ensure_seed_ateliers(secteur)
    corbeille = (request.args.get("corbeille") == "1")
    show_inactive = (request.args.get("inactifs") == "1")
    if secteur:
        # Son secteur + les ateliers intersecteur (visibles par tous).
        q = AtelierActivite.query.filter(db.or_(
            AtelierActivite.secteur == secteur,
            AtelierActivite.est_intersecteur.is_(True),
        ))
    elif _is_admin_global() or _has_all_secteurs_scope():
        q = AtelierActivite.query
    else:
        flash("Aucun secteur n'est associé à votre compte pour l'activité.", "warning")
        q = AtelierActivite.query.filter(false())
    if corbeille:
        q = q.filter(AtelierActivite.is_deleted.is_(True))
    else:
        q = q.filter(AtelierActivite.is_deleted.is_(False))
        if not show_inactive:
            q = q.filter(AtelierActivite.is_active.is_(True))
    ateliers = q.order_by(AtelierActivite.nom.asc()).all()
    from app.activite.helpers import _available_secteur_labels
    peut_choisir_secteur = _is_admin_global() or _has_all_secteurs_scope()
    return render_template(
        "activite/index.html",
        secteur=secteur,
        ateliers=ateliers,
        is_admin_global=_is_admin_global(),
        corbeille=corbeille,
        show_inactive=show_inactive,
        peut_choisir_secteur=peut_choisir_secteur,
        secteurs_disponibles=_available_secteur_labels() if peut_choisir_secteur else [],
    )


# ------------------ Gestion Ateliers ------------------


def _types_public_context(atelier, coches=None) -> dict:
    """Cases « type de public » du formulaire, et suggestion calculée."""
    if coches is None:
        coches = atelier.types_public if atelier else []
    return {
        "types_public_choix": TYPES_PUBLIC,
        "types_public_coches": set(coches),
        "types_public_suggestion": suggestion_recente(atelier) if atelier else {},
        "types_public_libelles": LIBELLES_TYPES_PUBLIC,
    }


@bp.route("/atelier/new", methods=["GET", "POST"])
@login_required
def atelier_new():
    require_perm("ateliers:edit")(lambda: None)()
    from app.activite.helpers import _available_secteur_labels

    peut_choisir_secteur = _is_admin_global() or _has_all_secteurs_scope()
    secteurs_disponibles = _available_secteur_labels() if peut_choisir_secteur else []
    secteur = _user_secteur()

    if request.method == "POST" and peut_choisir_secteur:
        # Un profil à portée globale (ex. direction sans secteur assigné)
        # choisit le secteur dans le formulaire, à chaque création.
        form_secteur = (request.form.get("secteur") or "").strip()
        if form_secteur and (not secteurs_disponibles or form_secteur in secteurs_disponibles):
            secteur = form_secteur

    # Atelier intersecteur : ouvert à tous les secteurs, et le créateur
    # (même borné à son secteur) choisit le secteur d'IMPUTATION des stats.
    est_intersecteur = request.method == "POST" and request.form.get("est_intersecteur") == "1"
    if est_intersecteur:
        tous_secteurs = _available_secteur_labels()
        secteur_stats = (request.form.get("secteur_stats") or "").strip()
        if secteur_stats and (not tous_secteurs or secteur_stats in tous_secteurs):
            secteur = secteur_stats

    if not secteur and not peut_choisir_secteur:
        flash("Aucun secteur n'est associé à votre compte.", "warning")
        return redirect(url_for("activite.index"))

    prevues = None
    if simple.vient_d_ici():
        prevues = simple.plan(request.form)
        if prevues["manque"] or not secteur:
            return simple.montrer_saisie(request.form, probleme=prevues["manque"] or "Choisissez le secteur de l'atelier.")
    elif request.method == "GET" and simple.saisie_demandee():
        return simple.montrer_saisie()

    if request.method == "POST":
        nom = (request.form.get("nom") or "").strip()
        if not nom or not secteur:
            flash("Le nom de l'activité est obligatoire." if secteur else "Choisissez le secteur de l'activité.", "danger")
            referentiels = _load_referentiels()
            return render_template(
                "activite/atelier_form.html",
                tous_secteurs=_available_secteur_labels(),
                secteur=secteur,
                atelier=None,
                referentiels=referentiels,
                selected_competences=set(),
                peut_choisir_secteur=peut_choisir_secteur,
                secteurs_disponibles=secteurs_disponibles,
                **_types_public_context(None, request.form.getlist("types_public")),
                **_atelier_model_context(secteur),
            )

        type_atelier = request.form.get("type_atelier") or "COLLECTIF"
        description = (request.form.get("description") or "").strip() or None
        duree_defaut_minutes = request.form.get("duree_defaut_minutes") or None

        capacite_defaut = request.form.get("capacite_defaut") or None
        heures_dispo_defaut_mois = request.form.get("heures_dispo_defaut_mois") or None

        motifs = [m.strip() for m in (request.form.get("motifs") or "").split(";") if m.strip()]
        is_active = request.form.get("is_active") in {"1", "true", "on", "yes", "YES"}
        continuity_parent_id = request.form.get("continuity_parent_id", type=int)
        modele_collectif_key = (request.form.get("modele_emargement_collectif_key") or "").strip()
        modele_individuel_key = (request.form.get("modele_emargement_individuel_key") or "").strip()
        modele_collectif_key = (request.form.get("modele_emargement_collectif_key") or "").strip()
        modele_individuel_key = (request.form.get("modele_emargement_individuel_key") or "").strip()
        motifs_json = None
        if motifs:
            import json as _json
            motifs_json = _json.dumps(motifs, ensure_ascii=False)

        a = AtelierActivite(
            secteur=secteur,
            est_intersecteur=est_intersecteur,
            nom=nom,
            description=description,
            type_atelier=type_atelier,
            capacite_defaut=int(capacite_defaut) if capacite_defaut else None,
            heures_dispo_defaut_mois=float(heures_dispo_defaut_mois) if heures_dispo_defaut_mois else None,
            duree_defaut_minutes=int(duree_defaut_minutes) if duree_defaut_minutes else None,
            # Salle de référence : les séances de cet atelier s'y attacheront
            # toutes seules, sans passer par l'écran de réservation.
            espace_id=request.form.get("espace_id", type=int) or None,
            motifs_json=motifs_json,
            is_active=is_active,
            continuity_parent_id=continuity_parent_id,
            modele_docx_collectif=encode_storage_value(modele_collectif_key),
            modele_docx_individuel=encode_storage_value(modele_individuel_key),
        )
        competence_ids = [int(cid) for cid in request.form.getlist("competence_ids") if cid.isdigit()]
        if competence_ids:
            a.competences = Competence.query.filter(Competence.id.in_(competence_ids)).all()
        db.session.add(a)
        enregistrer_types(a, request.form.getlist("types_public"))
        if prevues is not None:
            # L'atelier et ses séances ensemble, ou rien : une panne au milieu
            # laisserait un atelier vide que la personne croirait complet.
            a.duree_defaut_minutes = prevues["duree"]
            simple.creer_seances(a, prevues, request.form)
            db.session.commit()
            return redirect(url_for("nouvelle.atelier_cree", atelier_id=a.id))
        db.session.commit()
        flash("L'activité a bien été créée.", "success")
        return redirect(url_for("activite.index"))

    referentiels = _load_referentiels()
    ateliers_continuite = []
    if secteur:
        ateliers_continuite = AtelierActivite.query.filter(AtelierActivite.secteur == secteur, AtelierActivite.is_deleted.is_(False)).order_by(AtelierActivite.nom.asc()).all()
    return render_template(
        "activite/atelier_form.html",
                tous_secteurs=_available_secteur_labels(),
        secteur=secteur,
        atelier=None,
        referentiels=referentiels,
        selected_competences=set(),
        ateliers_continuite=ateliers_continuite,
        peut_choisir_secteur=peut_choisir_secteur,
        secteurs_disponibles=secteurs_disponibles,
        **_types_public_context(None),
        **_atelier_model_context(secteur),
    )


@bp.route("/atelier/<int:atelier_id>/edit", methods=["GET", "POST"])
@login_required
def atelier_edit(atelier_id: int):
    require_perm("ateliers:edit")(lambda: None)()
    secteur = _user_secteur()
    atelier = db.get_or_404(AtelierActivite, atelier_id)
    if atelier.is_deleted:
        flash("Cet atelier est dans la corbeille. Restaurez-le pour le modifier.", "warning")
        return redirect(url_for("activite.index", corbeille=1))
    from app.activite.helpers import _atelier_est_accessible, _available_secteur_labels
    if not _atelier_est_accessible(atelier):
        return _deny_activity_access()

    if request.method == "POST":
        # Statut intersecteur + secteur d'imputation des statistiques.
        atelier.est_intersecteur = request.form.get("est_intersecteur") == "1"
        if atelier.est_intersecteur:
            tous_secteurs = _available_secteur_labels()
            secteur_stats = (request.form.get("secteur_stats") or "").strip()
            if secteur_stats and (not tous_secteurs or secteur_stats in tous_secteurs):
                atelier.secteur = secteur_stats

        atelier.nom = (request.form.get("nom") or atelier.nom).strip()
        atelier.description = (request.form.get("description") or "").strip() or None
        atelier.type_atelier = request.form.get("type_atelier") or atelier.type_atelier

        duree_defaut_minutes = request.form.get("duree_defaut_minutes") or None
        atelier.duree_defaut_minutes = int(duree_defaut_minutes) if duree_defaut_minutes else None

        capacite_defaut = request.form.get("capacite_defaut") or None
        atelier.capacite_defaut = int(capacite_defaut) if capacite_defaut else None

        heures_dispo_defaut_mois = request.form.get("heures_dispo_defaut_mois") or None
        atelier.heures_dispo_defaut_mois = float(heures_dispo_defaut_mois) if heures_dispo_defaut_mois else None

        # Salle de référence. Ne modifie que les séances À VENIR quand elle
        # change : réécrire le passé fausserait les plannings déjà imprimés
        # et les bilans déjà tirés.
        atelier.espace_id = request.form.get("espace_id", type=int) or None

        motifs = [m.strip() for m in (request.form.get("motifs") or "").split(";") if m.strip()]
        is_active = request.form.get("is_active") in {"1", "true", "on", "yes", "YES"}
        continuity_parent_id = request.form.get("continuity_parent_id", type=int)
        modele_collectif_key = (request.form.get("modele_emargement_collectif_key") or "").strip()
        modele_individuel_key = (request.form.get("modele_emargement_individuel_key") or "").strip()
        if continuity_parent_id == atelier.id:
            continuity_parent_id = None
        atelier.is_active = is_active
        atelier.continuity_parent_id = continuity_parent_id
        if motifs:
            import json as _json
            atelier.motifs_json = _json.dumps(motifs, ensure_ascii=False)
        else:
            atelier.motifs_json = None

        atelier.modele_docx_collectif = encode_storage_value(modele_collectif_key, atelier.modele_docx_collectif)
        atelier.modele_docx_individuel = encode_storage_value(modele_individuel_key, atelier.modele_docx_individuel)

        competence_ids = [int(cid) for cid in request.form.getlist("competence_ids") if cid.isdigit()]
        if competence_ids:
            atelier.competences = Competence.query.filter(Competence.id.in_(competence_ids)).all()
        else:
            atelier.competences = []

        # Seulement si le formulaire portait les cases : un autre écran qui
        # posterait ici sans elles ne doit pas effacer la déclaration.
        if request.form.get("types_public_formulaire") == "1":
            enregistrer_types(atelier, request.form.getlist("types_public"))

        db.session.commit()
        flash("L'activité a bien été mise à jour.", "success")
        return redirect(url_for("activite.index"))

    motifs_str = "; ".join(atelier.motifs() or [])
    referentiels = _load_referentiels()
    selected_competences = {c.id for c in atelier.competences}
    ateliers_continuite = AtelierActivite.query.filter(AtelierActivite.secteur == atelier.secteur, AtelierActivite.is_deleted.is_(False), AtelierActivite.id != atelier.id).order_by(AtelierActivite.nom.asc()).all()
    return render_template(
        "activite/atelier_form.html",
                tous_secteurs=_available_secteur_labels(),
        secteur=secteur,
        atelier=atelier,
        motifs_str=motifs_str,
        referentiels=referentiels,
        selected_competences=selected_competences,
        ateliers_continuite=ateliers_continuite,
        **_types_public_context(atelier),
        **_atelier_model_context(atelier.secteur, atelier),
    )


@bp.route("/atelier/<int:atelier_id>/sessions")
@login_required
def sessions(atelier_id: int):
    _require_any_perm("ateliers:view", "emargement:view")
    secteur = _user_secteur()
    atelier = db.get_or_404(AtelierActivite, atelier_id)
    corbeille = (request.args.get("corbeille") == "1")
    if atelier.is_deleted and not corbeille:
        flash("Cet atelier est dans la corbeille.", "warning")
        return redirect(url_for("activite.index", corbeille=1))
    from app.activite.helpers import _atelier_est_accessible
    if not _atelier_est_accessible(atelier):
        return _deny_activity_access()
    if simple.demandee() and not corbeille:
        return simple.montrer(atelier)

    q = SessionActivite.query.filter_by(atelier_id=atelier.id)
    if corbeille:
        q = q.filter(SessionActivite.is_deleted.is_(True))
    else:
        q = q.filter(SessionActivite.is_deleted.is_(False))
    q = q.order_by(SessionActivite.created_at.desc())
    sessions_list = q.limit(200).all()

    session_stats = []
    for s in sessions_list:
        nb = len(s.presences)
        cap = s.capacite or 0
        taux = None
        if s.session_type == "COLLECTIF" and cap > 0:
            taux = round((nb / cap) * 100, 1)
        session_stats.append((s, nb, cap, taux))

    from app.services.presences_comptees import seance_non_annulee
    nb_a_exporter_csat = (
        SessionActivite.query
        .filter_by(atelier_id=atelier.id, is_deleted=False)
        .filter(SessionActivite.exported_csat_at.is_(None), seance_non_annulee())
        .count()
    )

    return render_template(
        "activite/sessions.html",
        secteur=secteur,
        atelier=atelier,
        sessions=session_stats,
        corbeille=corbeille,
        current_year=date.today().year,
        current_month=date.today().month,
        nb_a_exporter_csat=nb_a_exporter_csat,
    )


def _texte_hhmm(value) -> str:
    """Heure au format texte « HH:MM » du modèle CSAT : « 9:00 », « 9h »,
    « 14h30 », « 14:00:00 » deviennent « 09:00 », « 09:00 », « 14:30 »,
    « 14:00 ». Valeur illisible : rendue telle quelle (visible à l'import)."""
    import re
    texte = str(value or "").strip()
    m = re.fullmatch(r"(\d{1,2})\s*[:hH]\s*(\d{2})?(?::\d{2})?", texte)
    if not m:
        return texte
    heures, minutes = int(m.group(1)), int(m.group(2) or 0)
    return f"{heures:02d}:{minutes:02d}" if heures < 24 and minutes < 60 else texte


def _reponse_csat_sessions(atelier, seances):
    """Classeur au format du modèle d'import « Sessions » de CSAT (v2.0.0) :
    feuille « Sessions », colonnes session_date / session_debut / session_fin,
    toutes en TEXTE (« 2026-05-01 », « 09:00 », « 12:00 »). Séances annulées ou
    sans date exclues ; les séances transmises sont marquées exportées.
    Rend None si rien n'est à exporter."""
    from openpyxl import Workbook

    rows = []
    for s in seances:
        if (s.statut or "").strip().lower() == "annulee" or s.is_deleted:
            continue
        if s.session_type == "COLLECTIF":
            eff_date, eff_debut, eff_fin = s.date_session, s.heure_debut, s.heure_fin
        else:
            eff_date, eff_debut, eff_fin = s.rdv_date, s.rdv_debut, s.rdv_fin
        if not eff_date:
            continue
        rows.append((s, eff_date, _texte_hhmm(eff_debut), _texte_hhmm(eff_fin)))
    rows.sort(key=lambda r: (r[1], r[2]))
    if not rows:
        return None

    wb = Workbook()
    ws = wb.active
    ws.title = "Sessions"
    ws.append(["session_date", "session_debut", "session_fin"])
    for _s, eff_date, eff_debut, eff_fin in rows:
        ws.append([eff_date.isoformat(), eff_debut, eff_fin])
    for ligne in ws.iter_rows(min_row=2):
        for cellule in ligne:
            cellule.number_format = "@"  # texte, comme le modèle : Excel ne convertit rien

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    now = utcnow()
    for s, _eff_date, _eff_debut, _eff_fin in rows:
        s.exported_csat_at = now
    db.session.commit()

    filename = f"sessions_csat_{atelier.id}_{date.today().isoformat()}.xlsx"
    return send_file(
        buf,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@bp.route("/atelier/<int:atelier_id>/export-csat-sessions.xlsx", methods=["POST"])
@login_required
def export_csat_sessions(atelier_id: int):
    """Export des séances d'un atelier au format d'import « Sessions » du
    portail CSAT (Centres Sociaux Acteurs des Transitions) : évite la
    ressaisie manuelle des créneaux entre les deux outils.

    Comme CSAT n'a pas d'API, on ne peut pas savoir ce qui y a déjà été saisi :
    on trace donc côté ERP (``exported_csat_at``) les séances déjà transmises,
    pour ne proposer par défaut que les NOUVELLES séances à chaque export et
    éviter de régénérer tout l'historique (et donc des doublons dans CSAT).
    Le paramètre ``tout=1`` permet de forcer un export complet si besoin ;
    les séances cochées dans la liste passent par ``sessions_actions``.
    """
    _require_any_perm("ateliers:view", "emargement:view")
    atelier = db.get_or_404(AtelierActivite, atelier_id)
    if not _can_access_activity_secteur(atelier.secteur):
        return _deny_activity_access()

    tout = request.values.get("tout") == "1"

    sessions_q = SessionActivite.query.filter_by(atelier_id=atelier.id, is_deleted=False)
    if not tout:
        sessions_q = sessions_q.filter(SessionActivite.exported_csat_at.is_(None))
    reponse = _reponse_csat_sessions(atelier, sessions_q.all())
    if reponse is None:
        flash("Aucune nouvelle séance à exporter pour CSAT : tout est déjà à jour.", "info")
        return redirect(url_for("activite.sessions", atelier_id=atelier.id))
    return reponse


# ------------------ Suppression / Restauration (soft-delete) ------------------


@bp.route("/atelier/<int:atelier_id>/dupliquer", methods=["POST"])
@login_required
def atelier_dupliquer(atelier_id: int):
    """Reconduit un atelier à l'identique — le geste de la rentrée.

    On repart sur le formulaire d'édition de la copie : il ne reste qu'à
    corriger le nom et, si c'est bien la suite du même atelier, à le déclarer
    dans « continuité statistique ». Ce lien n'est jamais posé tout seul : il
    additionne les chiffres des deux ateliers.
    """
    require_perm("ateliers:edit")(lambda: None)()
    from app.services.duplication import dupliquer_atelier

    atelier = db.get_or_404(AtelierActivite, atelier_id)
    if not _can_access_activity_secteur(atelier.secteur):
        return _deny_activity_access()
    if atelier.is_deleted:
        flash("Cet atelier est dans la corbeille : restaurez-le avant de le dupliquer.", "warning")
        return redirect(url_for("activite.index", corbeille=1))

    copie = dupliquer_atelier(atelier)
    db.session.commit()
    flash(
        "Copie créée avec le même paramétrage (sans les séances ni les présences). "
        "Renommez-la, et déclarez la continuité statistique si c'est la suite du même atelier.",
        "success",
    )
    return redirect(url_for("activite.atelier_edit", atelier_id=copie.id))


@bp.route("/atelier/<int:atelier_id>/delete", methods=["POST"])
@login_required
@require_perm("activite:delete")
def atelier_delete(atelier_id: int):
    require_perm("activite:delete")(lambda: None)()
    """Met un atelier (et ses sessions) en corbeille."""
    atelier = db.get_or_404(AtelierActivite, atelier_id)
    if not _can_access_activity_secteur(atelier.secteur):
        return _deny_activity_access()

    if atelier.is_deleted:
        flash("Atelier déjà dans la corbeille.", "info")
        return redirect(url_for("activite.index", corbeille=1))

    atelier.is_deleted = True
    atelier.deleted_at = utcnow()

    for s in SessionActivite.query.filter_by(atelier_id=atelier.id).all():
        s.is_deleted = True
        s.deleted_at = utcnow()
        s.kiosk_open = False
        s.kiosk_pin = None
        s.kiosk_token = None

    db.session.commit()
    flash("L'activité a été placée dans la corbeille. Elle peut être restaurée.", "success")
    return redirect(url_for("activite.index"))


@bp.route("/atelier/<int:atelier_id>/restore", methods=["POST"])
@login_required
def atelier_restore(atelier_id: int):
    require_perm("activite:restore")(lambda: None)()
    """Restaure un atelier (et ses sessions)."""
    atelier = db.get_or_404(AtelierActivite, atelier_id)
    if not _can_access_activity_secteur(atelier.secteur):
        return _deny_activity_access()

    if not atelier.is_deleted:
        flash("Atelier déjà actif.", "info")
        return redirect(url_for("activite.index"))

    atelier.is_deleted = False
    atelier.deleted_at = None
    for s in SessionActivite.query.filter_by(atelier_id=atelier.id).all():
        s.is_deleted = False
        s.deleted_at = None
    db.session.commit()
    flash("L'activité a bien été restaurée.", "success")
    return redirect(url_for("activite.index"))


def _qui_prevenir(atelier, seances) -> str:
    """Annuler ne prévient personne : le dire, avec le nombre d'inscrits concernés."""
    from app.models import InscriptionActivite

    aujourd_hui = date.today()
    ids = [s.id for s in seances if (s.rdv_date or s.date_session or aujourd_hui) >= aujourd_hui]
    if not ids:
        return ""
    nb = db.session.query(db.func.count(db.distinct(InscriptionActivite.participant_id))).filter(
        InscriptionActivite.atelier_id == atelier.id, InscriptionActivite.statut == "inscrit",
        db.or_(InscriptionActivite.session_id.is_(None), InscriptionActivite.session_id.in_(ids))).scalar()
    if not nb:
        return ""
    return " Pensez à prévenir la personne inscrite." if nb == 1 else f" Pensez à prévenir les {nb} inscrits."


@bp.route("/atelier/<int:atelier_id>/sessions/actions", methods=["POST"])
@login_required
def sessions_actions(atelier_id: int):
    """Agit sur les séances cochées : annuler une semaine de vacances d'un
    coup, remettre la salle à jour après un déménagement, vider un lot.

    L'annulation écrit ``statut = "annulee"``. C'est le champ que le reste de
    l'application respectait DÉJÀ — flux iCal, synchro Google Agenda, saisie
    en grille, indicateurs, consommation, transitions — mais qu'aucun écran
    ne savait poser : on ne pouvait que jeter la séance à la corbeille, ce
    qui efface sa trace au lieu de dire qu'elle n'a pas eu lieu.

    Chaque action revérifie sa permission et son secteur, séance par séance :
    une coche ne contourne pas un cloisonnement.
    """
    _require_any_perm("ateliers:view", "emargement:view")
    atelier = db.get_or_404(AtelierActivite, atelier_id)
    from app.activite.helpers import _atelier_est_accessible

    if not _atelier_est_accessible(atelier):
        return _deny_activity_access()

    action = (request.form.get("action") or "").strip()
    retour = request.form.get("retour") or url_for("activite.sessions", atelier_id=atelier.id)

    ids: list[int] = []
    for brut in request.form.getlist("sid"):
        try:
            valeur = int(brut)
        except (TypeError, ValueError):
            continue
        if valeur not in ids:
            ids.append(valeur)

    seances = [
        s for s in SessionActivite.query.filter(
            SessionActivite.id.in_(ids), SessionActivite.atelier_id == atelier.id
        ).all()
        if _can_access_activity_secteur(s.secteur)
    ] if ids else []

    if not seances:
        flash("Cochez d'abord au moins une séance dans la liste.", "warning")
        return redirect(retour)

    if action == "export_csat_sessions":
        # Séances cochées, au format « Sessions » CSAT (même déjà exportées :
        # c'est un choix explicite, utile pour renvoyer un créneau corrigé).
        reponse = _reponse_csat_sessions(atelier, seances)
        if reponse is None:
            flash("Aucune séance exportable parmi celles cochées (annulées ou sans date).", "warning")
            return redirect(retour)
        return reponse

    if action == "export_csat_participants":
        # Personnes venues aux séances cochées et jamais envoyées, au format
        # « Participants » CSAT ; elles sont marquées envoyées.
        from app.participants.routes import _csat_sans_filtre, reponse_csv_csat

        require_perm("participants:view")(lambda: None)()
        reponse = reponse_csv_csat(_csat_sans_filtre(seances=[s.id for s in seances], nouveaux=True), marquer=True)
        if reponse is None:
            flash("Personne à envoyer : les participants de ces séances sont déjà partis à CSAT, "
                  "ou personne n'y est venu.", "info")
            return redirect(retour)
        return reponse

    if action in {"annuler", "retablir"}:
        require_perm("ateliers:edit")(lambda: None)()
        vise = "annulee" if action == "annuler" else "realisee"
        touchees = [s for s in seances if (s.statut or "realisee") != vise]
        for s in touchees:
            s.statut = vise
            if vise == "annulee":
                # Le kiosque d'une séance annulée n'a plus lieu d'être ouvert.
                s.kiosk_open = False
        db.session.commit()
        if action == "annuler":
            flash(
                f"{len(touchees)} séance(s) annulée(s). Elles restent visibles avec leur "
                "trace, sortent des statistiques et de l'agenda, et libèrent leur salle."
                + _qui_prevenir(atelier, touchees)
                if touchees else "Ces séances étaient déjà annulées.",
                "success" if touchees else "info",
            )
        else:
            flash(
                f"{len(touchees)} séance(s) remise(s) au programme."
                if touchees else "Ces séances n'étaient pas annulées.",
                "success" if touchees else "info",
            )
        return redirect(retour)

    if action == "corbeille":
        require_perm("activite:delete")(lambda: None)()
        touchees = [s for s in seances if not s.is_deleted]
        for s in touchees:
            s.is_deleted = True
            s.deleted_at = utcnow()
            s.kiosk_open = False
            s.kiosk_pin = None
            s.kiosk_token = None
        db.session.commit()
        flash(
            f"{len(touchees)} séance(s) placée(s) dans la corbeille (restaurables)."
            if touchees else "Ces séances étaient déjà dans la corbeille.",
            "success" if touchees else "info",
        )
        return redirect(retour)

    if action == "restaurer":
        require_perm("activite:restore")(lambda: None)()
        if atelier.is_deleted:
            flash("Restaurez d'abord l'atelier.", "warning")
            return redirect(url_for("activite.index", corbeille=1))
        touchees = [s for s in seances if s.is_deleted]
        for s in touchees:
            s.is_deleted = False
            s.deleted_at = None
        db.session.commit()
        flash(
            f"{len(touchees)} séance(s) restaurée(s)." if touchees else "Ces séances étaient déjà actives.",
            "success" if touchees else "info",
        )
        return redirect(retour)

    if action == "salle":
        require_perm("ateliers:edit")(lambda: None)()
        from app.services.salles import avertissement_occupation

        brut = (request.form.get("espace_id") or "").strip()
        # « — Aucune salle » est une réponse valable : hors les murs, sortie,
        # visite. On la distingue d'un champ laissé vide par mégarde.
        if brut == "":
            flash("Choisissez une salle (ou « Aucune ») avant de valider.", "warning")
            return redirect(retour)
        # « 0 » est le code de « aucune salle » : il doit devenir NULL, pas
        # une clé étrangère qui vaut zéro.
        espace_id = (int(brut) or None) if brut.isdigit() else None

        for s in seances:
            s.espace_id = espace_id
        db.session.commit()

        # Les conflits n'empêchent rien — ils se voient en rouge sur le
        # planning — mais on les annonce une fois pour toutes ici plutôt que
        # de les laisser découvrir le jour même.
        if espace_id:
            conflits = []
            for s in seances:
                message = avertissement_occupation(
                    espace_id,
                    s.date_session or s.rdv_date,
                    s.heure_debut or s.rdv_debut,
                    s.heure_fin or s.rdv_fin,
                    exclure_occupation_id=(s.occupations[0].id if s.occupations else None),
                )
                if message:
                    conflits.append(message)
            for message in conflits[:5]:
                flash(message, "warning")
            if len(conflits) > 5:
                flash(f"… et {len(conflits) - 5} autre(s) chevauchement(s) sur ce lot.", "warning")
        flash(f"Salle mise à jour sur {len(seances)} séance(s).", "success")
        return redirect(retour)

    flash("Action inconnue.", "warning")
    return redirect(retour)


@bp.route("/session/<int:session_id>/delete", methods=["POST"])
@login_required
@require_perm("activite:delete")
def session_delete(session_id: int):
    require_perm("activite:delete")(lambda: None)()
    """Met une session/RDV en corbeille."""
    s = db.get_or_404(SessionActivite, session_id)
    atelier = db.get_or_404(AtelierActivite, s.atelier_id)
    if not _can_access_activity_secteur(s.secteur):
        return _deny_activity_access()

    if s.is_deleted:
        flash("Session déjà dans la corbeille.", "info")
        return redirect(url_for("activite.sessions", atelier_id=atelier.id, corbeille=1))

    s.is_deleted = True
    s.deleted_at = utcnow()
    s.kiosk_open = False
    s.kiosk_pin = None
    s.kiosk_token = None
    db.session.commit()

    flash("Session placée dans la corbeille (restaurable).", "success")
    return redirect(url_for("activite.sessions", atelier_id=atelier.id))


@bp.route("/session/<int:session_id>/restore", methods=["POST"])
@login_required
def session_restore(session_id: int):
    require_perm("activite:restore")(lambda: None)()
    """Restaure une session/RDV."""
    s = db.get_or_404(SessionActivite, session_id)
    atelier = db.get_or_404(AtelierActivite, s.atelier_id)
    if not _can_access_activity_secteur(s.secteur):
        return _deny_activity_access()
    if atelier.is_deleted:
        flash("Restaurez d'abord l'atelier.", "warning")
        return redirect(url_for("activite.index", corbeille=1))

    if not s.is_deleted:
        flash("Session déjà active.", "info")
        return redirect(url_for("activite.sessions", atelier_id=atelier.id))

    s.is_deleted = False
    s.deleted_at = None
    db.session.commit()
    flash("Session restaurée.", "success")
    return redirect(url_for("activite.sessions", atelier_id=atelier.id))


@bp.route("/session/<int:session_id>/purge", methods=["POST"])
@login_required
@require_perm("activite:purge")
def session_purge(session_id: int):
    require_perm("activite:purge")(lambda: None)()
    """Suppression définitive d'une session (nécessite qu'elle soit déjà en corbeille)."""
    s = db.get_or_404(SessionActivite, session_id)
    atelier = db.get_or_404(AtelierActivite, s.atelier_id)

    if not _can_access_activity_secteur(s.secteur):
        return _deny_activity_access()

    if not _is_admin_global() and not s.is_deleted:
        flash("Placez d'abord la séance dans la corbeille avant suppression définitive.", "warning")
        return redirect(url_for("activite.sessions", atelier_id=atelier.id))

    presences = PresenceActivite.query.filter_by(session_id=s.id).all()
    signature_paths = [pr.signature_path for pr in presences if pr.signature_path]
    for pr in presences:
        db.session.delete(pr)

    archives = ArchiveEmargement.query.filter_by(session_id=s.id).all()
    archive_paths = []
    for a in archives:
        archive_paths.extend([p for p in [a.docx_path, a.pdf_path, a.corrected_docx_path, a.corrected_pdf_path] if p])
        db.session.delete(a)

    db.session.delete(s)
    if commit_delete(
        f"la session du {s.date_session}",
        "Session supprimée définitivement.",
        blocked_message="Impossible de supprimer définitivement cette session : elle est encore référencée ailleurs dans l'application.",
    ):
        for rel in signature_paths + archive_paths:
            _safe_unlink(rel)
    return redirect(url_for("activite.sessions", atelier_id=atelier.id, corbeille=1))


