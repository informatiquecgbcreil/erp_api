"""Pages propres à la nouvelle interface, et le bouton pour en changer."""
from __future__ import annotations

import os

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import ORIGINES_A_VALIDER, AtelierActivite, Participant, PresenceActivite, Reservation, SessionActivite
from app.nouvelle_interface import accueil as page_accueil
from app.nouvelle_interface import active, appel, ateliers, choisir, guide, inscriptions, locations, menu, paiements, personnes, salles
from app.nouvelle_interface import seances as page_seances
from app.rbac import require_perm
from app.services import pointage
from app.services.audit import journaliser

bp = Blueprint("nouvelle", __name__)
bp.app_url_defaults(appel.garder_la_feuille_complete)
bp.after_app_request(personnes.garder_la_fiche_complete)


@bp.post("/nouvelle-interface")
@login_required
def choisir_interface():
    """Passer à la nouvelle interface, ou revenir à l'habituelle. Pour soi seul."""
    nouvelle = request.form.get("choix") == "nouvelle"
    choisir(current_user, nouvelle)
    flash("Bienvenue dans la nouvelle interface. Pour revenir à l'ancienne, le bouton est en bas du menu."
          if nouvelle else "Vous avez retrouvé l'interface habituelle.", "success")
    return redirect(url_for("main.dashboard"))


@bp.get("/aujourdhui")
@login_required
@require_perm("dashboard:view")
def accueil():
    if not active():
        return redirect(url_for("main.dashboard"))
    page = guide.a_montrer()
    if page:
        return guide.afficher(page)
    return render_template("nouvelle/accueil.html", jour=page_accueil.construire())


@bp.get("/toutes-les-pages")
@login_required
def toutes_les_pages():
    if not active():
        return redirect(url_for("main.dashboard"))
    themes = menu.contexte(current_user)["themes"]
    return render_template("nouvelle/toutes_les_pages.html", themes_pages=themes,
                           total_pages=sum(len(t["pages"]) for t in themes))


# ----------------------------------------------------------- séances et appel

@bp.get("/seances")
@login_required
@require_perm("emargement:view")
def seances():
    if not active():
        return redirect(url_for("activite.index"))
    return render_template("nouvelle/seances.html", page=page_seances.construire())


def _seance_ou_refus(session_id: int) -> SessionActivite:
    """Mêmes portes que la feuille d'émargement."""
    from app.activite.helpers import _session_est_accessible

    s = db.get_or_404(SessionActivite, session_id)
    if s.is_deleted or s.atelier is None or s.atelier.is_deleted:
        abort(404)
    if not _session_est_accessible(s):
        abort(403)
    return s


def _repondre(s, message: str, *, erreur: bool = False, ancre: str = "", **suite):
    """La liste à jour pour qui est resté sur la page ; sinon, retour à l'appel."""
    if request.headers.get("X-Appel"):
        liste = render_template("nouvelle/_appel_liste.html", seance={"id": s.id, "peut_noter": True},
                                feuille=appel.feuille(s))
        return jsonify(liste=liste, message=message, erreur=erreur, **suite)
    flash(message, "danger" if erreur else "success")
    return redirect(url_for(appel.FEUILLE, session_id=s.id, vue="appel") + ancre)


@bp.post("/appel/<int:session_id>/noter")
@login_required
@require_perm("emargement:edit")
def appel_noter(session_id: int):
    """Note une personne : l'état voulu est envoyé, jamais « l'inverse ».

    Deux appuis trop rapides, ou deux tablettes, donnent ainsi le même résultat.
    """
    s = _seance_ou_refus(session_id)
    p = db.get_or_404(Participant, request.form.get("participant_id", type=int) or 0)
    etat, nom, ancre = request.form.get("etat") or "", appel.nom_de(p), f"#p-{p.id}"
    pr = PresenceActivite.query.filter_by(session_id=s.id, participant_id=p.id).first()

    if etat == "retirer":
        if pr is None:
            return _repondre(s, f"{nom} : à noter.", ancre=ancre)
        if request.form.get("confirme") != "1" and not pointage.presence_simple(pr):
            return _repondre(s, f"{nom} : rien n'est effacé, car cette présence porte une signature ou une précision. "
                                "Pour la retirer quand même, ouvrez « Autre cas ».", erreur=True, ancre=ancre)
        pointage.retirer_presence(pr)
        return _repondre(s, f"{nom} : à noter.", ancre=ancre)

    if etat not in pointage.STATUTS:
        abort(400)
    if pr is not None and pr.origine not in ORIGINES_A_VALIDER:
        # Déjà notée par l'équipe : seul le statut change, le motif, la
        # signature et le matériel saisis restent.
        pr.presence_type = etat
        db.session.commit()
    else:
        try:
            pointage.enregistrer_presence(s, p, presence_type=etat)
        except SQLAlchemyError:
            return _repondre(s, f"{nom} : rien n'est enregistré. Réessayez.", erreur=True, ancre=ancre)
    guide.noter("appel")
    return _repondre(s, f"{nom} : {appel.MOTS_ETAT[etat].lower()}.", ancre=ancre)


@bp.post("/appel/<int:session_id>/tous")
@login_required
@require_perm("emargement:edit")
def appel_tous(session_id: int):
    """« Tout le monde est là » : les inscrits pas encore notés, et eux seuls."""
    from app.services.inscriptions import a_pointer_session

    s = _seance_ou_refus(session_id)
    if request.form.get("quoi") == "confirmer":
        n = pointage.valider_presences(s, PresenceActivite.query.filter_by(session_id=s.id).filter(
            PresenceActivite.origine.in_(ORIGINES_A_VALIDER)).all())
        return _repondre(s, f"{n} arrivée{'s' if n > 1 else ''} confirmée{'s' if n > 1 else ''}.")
    n = 0
    for inscription in a_pointer_session(s):
        try:
            pointage.enregistrer_presence(s, inscription.participant)
        except SQLAlchemyError:
            return _repondre(s, f"{n} présence(s) notée(s), puis une erreur. Vérifiez la liste.", erreur=True)
        n += 1
    if n:
        guide.noter("appel")
    return _repondre(s, f"{n} présence{'s' if n > 1 else ''} notée{'s' if n > 1 else ''}." if n
                     else "Tout le monde était déjà noté.")


@bp.post("/appel/<int:session_id>/signer")
@login_required
@require_perm("emargement:edit")
def appel_signer(session_id: int):
    from app.services.signatures import save_signature

    s = _seance_ou_refus(session_id)
    p = db.get_or_404(Participant, request.form.get("participant_id", type=int) or 0)
    ancre, pr = f"#p-{p.id}", PresenceActivite.query.filter_by(session_id=s.id, participant_id=p.id).first()
    try:
        chemin = save_signature(request.form.get("signature_data"),
                                os.path.join(current_app.instance_path, "signatures_tmp"), f"sig_s{s.id}_p{p.id}")
        if not chemin:
            raise ValueError("La signature est vide : signez dans le cadre avant de valider.")
    except ValueError as erreur:
        return _repondre(s, str(erreur), erreur=True, ancre=ancre)
    # Qui signe est là : une absence excusée devient une présence.
    etat = pr.presence_type if pr is not None and pr.presence_type == "retard" else "present"
    if pr is not None and pr.origine not in ORIGINES_A_VALIDER:
        pr.presence_type, pr.signature_path = etat, chemin
        db.session.commit()
    else:
        try:
            pointage.enregistrer_presence(s, p, presence_type=etat, signature_path=chemin)
        except SQLAlchemyError:
            return _repondre(s, "La signature n'est pas enregistrée. Réessayez.", erreur=True, ancre=ancre)
    guide.noter("appel")
    return _repondre(s, f"{appel.nom_de(p)} : signature enregistrée.", ancre=ancre)


@bp.get("/appel/<int:session_id>/chercher")
@login_required
@require_perm("emargement:edit")
def appel_chercher(session_id: int):
    s = _seance_ou_refus(session_id)
    ajout = appel.chercher(s, request.args.get("q") or "")
    if request.headers.get("X-Appel"):
        return render_template("nouvelle/_appel_ajout.html", seance={"id": s.id}, ajout=ajout)
    return render_template("nouvelle/appel_ajout.html", seance=appel.page(s), ajout=ajout)


@bp.post("/appel/<int:session_id>/ajouter")
@login_required
@require_perm("emargement:edit")
def appel_ajouter(session_id: int):
    """Crée la fiche ET note la présence. Les fiches proches sont d'abord montrées."""
    from app.services.doublons import candidats_doublons

    s = _seance_ou_refus(session_id)
    saisie = {c: (request.form.get(c) or "").strip() for c in
              ("prenom", "nom", "date_naissance", "genre", "ville", "telephone")}
    probleme, proches = "", []
    if not saisie["prenom"] or not saisie["nom"]:
        probleme = "Il faut un prénom et un nom."
    elif request.form.get("force_creation") != "1":
        proches = candidats_doublons(saisie["nom"], saisie["prenom"])
    if probleme or proches:
        ajout = {"q": "", "trouves": [], "encore": False, "saisie": saisie, "probleme": probleme,
                 "proches": appel.resumer(s, proches)}
        if request.headers.get("X-Appel"):
            return jsonify(ajout=render_template("nouvelle/_appel_ajout.html", seance={"id": s.id}, ajout=ajout))
        return render_template("nouvelle/appel_ajout.html", seance=appel.page(s), ajout=ajout)
    fiche = pointage.creer_fiche(s, saisie)
    nom = appel.nom_de(fiche)
    try:
        pointage.enregistrer_presence(s, fiche)
    except SQLAlchemyError:
        return _repondre(s, f"La fiche de {nom} est créée, mais sa présence n'est pas notée. Réessayez.", erreur=True)
    return _repondre(s, f"{nom} : fiche créée, présence notée.", ancre=f"#p-{fiche.id}")


# -------------------------------------------------- ateliers et leurs séances

def _atelier_ou_refus(atelier_id: int) -> AtelierActivite:
    from app.activite.helpers import _atelier_est_accessible

    a = db.get_or_404(AtelierActivite, atelier_id)
    if a.is_deleted:
        abort(404)
    if not _atelier_est_accessible(a):
        abort(403)
    return a


@bp.post("/ateliers/dates")
@login_required
@require_perm("ateliers:edit")
def atelier_dates():
    """Les dates et les salles, relues à chaque changement du formulaire. N'écrit rien."""
    numero = request.args.get("atelier_id", type=int)
    atelier = _atelier_ou_refus(numero) if numero else None
    if request.headers.get("X-Appel"):
        return render_template("nouvelle/_atelier_dates.html", page=ateliers.page_saisie(request.form, atelier))
    return ateliers.montrer_saisie(request.form, atelier)


@bp.get("/ateliers/<int:atelier_id>/cree")
@login_required
@require_perm("ateliers:edit")
def atelier_cree(atelier_id: int):
    """Ce qui vient d'être créé, et la suite : inscrire, ouvrir, ou recommencer."""
    a = _atelier_ou_refus(atelier_id)
    if not active():
        return redirect(url_for("activite.sessions", atelier_id=a.id))
    return render_template("nouvelle/atelier_cree.html", f=ateliers.page_creee(a))


@bp.post("/salles/libres")
@login_required
@require_perm("salles:view")
def salles_libres():
    """« Il vous faut une salle ? », relu à chaque changement. N'écrit rien."""
    from app.salles.routes import _site_courant

    site = _site_courant(request.form.get("site_id", type=int))
    if site is None:
        abort(404)
    if request.headers.get("X-Appel"):
        return render_template("nouvelle/_salles_libres.html", page={"trouver": salles.recherche(request.form, site)})
    return salles.montrer(site, v=request.form)


# ------------------------------------------------------------ les locations

@bp.post("/locations/prix")
@login_required
@require_perm("locations:edit")
def location_prix():
    """Le prix, les salles libres et les points à vérifier, relus à chaque changement. N'écrit rien."""
    if request.headers.get("X-Appel"):
        return render_template("nouvelle/_louer_prix.html", page=locations.page_saisie(request.form))
    return locations.montrer_saisie(request.form)


@bp.post("/locations/<int:reservation_id>/etape")
@login_required
@require_perm("locations:edit")
def location_etape(reservation_id: int):
    """Note UNE étape comme faite, sans toucher au reste du dossier."""
    r = db.get_or_404(Reservation, reservation_id)
    cle = (request.form.get("etape") or "").strip()
    try:
        message = locations.avancer(r, cle, request.form)
        locations.clore_si_fini(r)
    except locations.Refus as refus:
        db.session.rollback()
        flash(str(refus), "danger")
    else:
        db.session.commit()
        journaliser("salles.reservation_etape", cible=r.reference, details={"etape": cle})
        flash(message, "success")
    return redirect(url_for(locations.LISTE, i=reservation_id))


@bp.post("/locations/<int:reservation_id>/deplacer")
@login_required
@require_perm("locations:edit")
def location_deplacer(reservation_id: int):
    r = db.get_or_404(Reservation, reservation_id)
    try:
        messages = locations.deplacer(r, request.form)
    except locations.Refus as refus:
        db.session.rollback()
        flash(str(refus), "danger")
    else:
        db.session.commit()
        journaliser("salles.reservation_deplacee", cible=r.reference)
        flash(" ".join(messages), "success")
    return redirect(url_for(locations.LISTE, i=reservation_id))


# ------------------------------------------------------------- les personnes

def _personne_ou_refus(participant_id: int) -> Participant:
    """Mêmes portes que la fiche habituelle."""
    p = db.get_or_404(Participant, participant_id)
    if not personnes.peut_ouvrir(p):
        abort(403)
    return p


@bp.get("/personnes/chercher")
@login_required
@require_perm("participants:view")
def personnes_chercher():
    """La liste seule, à chaque lettre tapée ; ouverte directement, la page entière."""
    if not request.headers.get("X-Appel"):
        return redirect(url_for(personnes.LISTE, q=request.args.get("q") or None))
    return render_template("nouvelle/_personnes_liste.html", r=personnes.chercher(request.args.get("q") or ""))


@bp.get("/personnes/<int:participant_id>/resume")
@login_required
@require_perm("participants:view")
def personne_resume(participant_id: int):
    p = _personne_ou_refus(participant_id)
    if not request.headers.get("X-Appel"):
        return redirect(url_for(personnes.FICHE, participant_id=p.id))
    return render_template("nouvelle/_personne_resume.html", f=personnes.resume(p))


@bp.post("/personnes/<int:participant_id>/completer")
@login_required
@require_perm("participants:edit")
def personne_completer(participant_id: int):
    p = _personne_ou_refus(participant_id)
    if not personnes.peut_modifier(p):
        abort(403)
    probleme = personnes.completer(p, request.form)
    if probleme:
        db.session.rollback()
    flash(probleme or "La fiche est complétée.", "danger" if probleme else "success")
    return redirect(url_for(personnes.FICHE, participant_id=participant_id))


@bp.post("/personnes/<int:participant_id>/inscrire")
@login_required
@require_perm("inscriptions:edit")
def personne_inscrire(participant_id: int):
    p = _personne_ou_refus(participant_id)
    message, couleur = personnes.inscrire(p, request.form.get("choix") or "")
    flash(message, couleur)
    return redirect(url_for(personnes.FICHE, participant_id=p.id))


# --------------------------------------------------- inscriptions de l'année

def _inscription_ou_refus(inscription_id: int):
    from app.inscriptions_annuelles.routes import _charger
    return _charger(inscription_id)


@bp.get("/inscriptions/chercher")
@login_required
@require_perm("inscriptions_annuelles:view")
def inscriptions_chercher():
    if not request.headers.get("X-Appel"):
        return redirect(url_for(inscriptions.LISTE, **{c: request.args.get(c) or None for c in ("annee", "q", "filtre")}))
    r = inscriptions.chercher(request.args.get("q") or "", request.args.get("filtre") or "", paiements.annee_demandee())
    return render_template("nouvelle/_inscriptions_liste.html", r=r)


@bp.get("/inscriptions/<int:inscription_id>/resume")
@login_required
@require_perm("inscriptions_annuelles:view")
def inscription_resume(inscription_id: int):
    i = _inscription_ou_refus(inscription_id)
    if not request.headers.get("X-Appel"):
        return redirect(url_for(inscriptions.LISTE, annee=i.annee_scolaire, i=i.id))
    return render_template("nouvelle/_inscription_resume.html", f=inscriptions.panneau(i), modes=paiements.modes())


@bp.get("/inscriptions/<int:inscription_id>/faite")
@login_required
@require_perm("inscriptions_annuelles:view")
def inscription_faite(inscription_id: int):
    """Ce qui vient d'être enregistré, et la suite : imprimer, ou la personne suivante."""
    i = _inscription_ou_refus(inscription_id)
    if not active():
        return redirect(url_for("inscriptions_annuelles.detail", inscription_id=i.id))
    return render_template("nouvelle/inscription_faite.html", f=inscriptions.page_faite(i))


@bp.get("/inscriptions/ressemblances")
@login_required
@require_perm("inscriptions_annuelles:edit")
def inscription_ressemblances():
    """« Déjà connue ? », pendant qu'on tape le nom."""
    if not request.headers.get("X-Appel"):
        return redirect(url_for(inscriptions.SAISIE))
    gens = inscriptions.ressemblances(request.args.get("nom") or "", request.args.get("prenom") or "")
    return render_template("nouvelle/_ressemblances.html", gens=gens, annee=paiements.annee_demandee())


# ----------------------------------------------------------- qui doit payer

@bp.get("/paiements/chercher")
@login_required
@require_perm("cotisations:view")
def paiements_chercher():
    if not request.headers.get("X-Appel"):
        return redirect(url_for(paiements.PAGE, **{c: request.args.get(c) or None for c in ("annee", "q")}))
    return render_template("nouvelle/_paiements_liste.html",
                           r=paiements.chercher(request.args.get("q") or "", paiements.annee_demandee()))


@bp.get("/paiements/<cle>")
@login_required
@require_perm("cotisations:view")
def paiement_resume(cle: str):
    annee = paiements.annee_demandee()
    if not request.headers.get("X-Appel"):
        return redirect(url_for(paiements.PAGE, annee=annee, i=cle))
    f = paiements.panneau(annee, cle)
    if f is None:
        abort(404)
    return render_template("nouvelle/_paiement_resume.html", f=f, modes=paiements.modes())


@bp.post("/paiements/<cle>/encaisser")
@login_required
@require_perm("cotisations:edit")
def paiement_encaisser(cle: str):
    from app.services.encaissements import DejaEnregistre

    annee = paiements.annee_demandee()
    try:
        flash(paiements.encaisser(cle, annee, request.form), "success")
    except DejaEnregistre as erreur:
        db.session.rollback()
        flash(str(erreur), "warning")
    except ValueError as erreur:  # somme illisible, trop forte, mode inconnu
        db.session.rollback()
        flash(str(erreur), "danger")
    return redirect(url_for(paiements.PAGE, annee=annee, i=cle))


@bp.post("/paiements/<cle>/relancer")
@login_required
@require_perm("cotisations:edit")
def paiement_relancer(cle: str):
    annee = paiements.annee_demandee()
    d = paiements._dossier(annee, cle)
    if d is None:
        abort(404)
    if not paiements._agir(d)[1]:
        abort(403)
    flash(paiements.relancer(d, annee), "success")
    return redirect(url_for(paiements.PAGE, annee=annee, i=cle))


# En dernier : ces routes ont besoin de « bp » et des portes ci-dessus.
from app.nouvelle_interface import routes_apprentissages, routes_coups_de_pouce, routes_dehors, routes_equipe, routes_finances, routes_guide, routes_mineurs, routes_questionnaires, routes_reglages  # noqa: E402, F401
