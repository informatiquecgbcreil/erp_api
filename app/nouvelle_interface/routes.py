"""Pages propres à la nouvelle interface, et le bouton pour l'essayer."""
from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.nouvelle_interface import accueil as page_accueil
from app.nouvelle_interface import active, choisir, menu
from app.rbac import require_perm

bp = Blueprint("nouvelle", __name__)


@bp.post("/nouvelle-interface")
@login_required
def choisir_interface():
    """Essayer la nouvelle interface, ou revenir à l'habituelle. Pour soi seul."""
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
    return render_template("nouvelle/accueil.html", jour=page_accueil.construire())


@bp.get("/toutes-les-pages")
@login_required
def toutes_les_pages():
    if not active():
        return redirect(url_for("main.dashboard"))
    themes = menu.contexte(current_user)["themes"]
    return render_template("nouvelle/toutes_les_pages.html", themes_pages=themes,
                           total_pages=sum(len(t["pages"]) for t in themes))
