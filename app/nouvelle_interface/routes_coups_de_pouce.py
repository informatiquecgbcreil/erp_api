"""Les adresses des petits services. Ce qu'ils montrent se décide dans ``coups_de_pouce``."""
from __future__ import annotations

from datetime import date

from flask import flash, make_response, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.nouvelle_interface import active, coups_de_pouce
from app.nouvelle_interface.routes import _atelier_ou_refus, _seance_ou_refus, bp
from app.rbac import require_perm
from app.services.audit import journaliser


def _ailleurs():
    """Ces écrans n'existent que dans la nouvelle interface."""
    return None if active() else redirect(url_for("main.dashboard"))


@bp.get("/appel/<int:session_id>/papier")
@login_required
@require_perm("emargement:view")
def appel_papier(session_id: int):
    s = _seance_ou_refus(session_id)
    return _ailleurs() or render_template(
        "nouvelle/appel_papier.html", page=coups_de_pouce.papier(s, request.args.get("telephones") == "1"))


@bp.get("/ateliers/<int:atelier_id>/courriels")
@login_required
@require_perm("participants:view")
def atelier_courriels(atelier_id: int):
    a = _atelier_ou_refus(atelier_id)
    return _ailleurs() or render_template(
        "nouvelle/atelier_courriels.html", page=coups_de_pouce.courriels(a, request.args.get("qui")))


@bp.get("/on-ne-les-voit-plus")
@login_required
@require_perm("emargement:view")
def on_ne_les_voit_plus():
    return _ailleurs() or render_template("nouvelle/disparus.html", page=coups_de_pouce.disparus())


@bp.get("/qui-est-la")
@login_required
@require_perm("emargement:view")
def presents_maintenant():
    return _ailleurs() or render_template("nouvelle/presents.html", page=coups_de_pouce.dans_les_murs())


@bp.get("/affiche-de-la-semaine")
@login_required
@require_perm("emargement:view")
def programme_semaine():
    try:
        jour = date.fromisoformat(request.args.get("semaine") or "")
        jour = jour if 2000 <= jour.year <= 2100 else None
    except ValueError:
        jour = None
    # Une case décochée ne s'envoie pas : « vu » dit lesquelles étaient à l'écran.
    exclus = set(request.args.getlist("sans", type=int)) | (
        set(request.args.getlist("vu", type=int)) - set(request.args.getlist("a", type=int)))
    return _ailleurs() or render_template("nouvelle/programme_semaine.html",
                                          page=coups_de_pouce.programme(jour, exclus))


@bp.route("/affiche-wifi", methods=["GET", "POST"])
@login_required
@require_perm("dashboard:view")
def affiche_wifi():
    if not active():
        return _ailleurs()
    page = None
    if request.method == "POST":
        page = coups_de_pouce.wifi(request.form.get("reseau") or "", request.form.get("cle") or "",
                                   request.form.get("cache") == "1")
    reponse = make_response(render_template("nouvelle/affiche_wifi.html", page=page),
                            400 if page and page["probleme"] else 200)
    # Le mot de passe ne doit rester nulle part, pas même dans le cache du navigateur.
    reponse.headers["Cache-Control"] = "no-store"
    return reponse


@bp.post("/mot-du-jour")
@login_required
@require_perm("dashboard:view")
def mot_du_jour_noter():
    """Ouvert à toute l'équipe, dans les deux interfaces : chacun peut écrire, remplacer, effacer."""
    texte = "" if request.form.get("geste") == "effacer" else request.form.get("mot") or ""
    if request.form.get("geste") != "effacer" and not texte.strip():
        flash("Écrivez une phrase. Rien n'a été enregistré.", "danger")
    elif probleme := coups_de_pouce.noter_mot(texte, request.form.get("duree") or "0", current_user.nom):
        flash(f"{probleme} Rien n'a été enregistré.", "danger")
    else:
        # Le texte n'entre pas dans l'historique : seulement qui, et quand.
        journaliser("mot_du_jour.ecrit" if texte.strip() else "mot_du_jour.efface", cible="structure")
        flash("Toute l'équipe voit votre mot sur son accueil." if texte.strip() else "Le mot du jour est effacé.", "success")
    return redirect(url_for("main.dashboard"))
