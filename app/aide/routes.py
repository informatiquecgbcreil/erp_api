import re

from flask import render_template
from flask_login import login_required
from markupsafe import Markup, escape

from app.aide import bp
from app.aide.contenu import FICHE_REFLEXE, NOTICE


@bp.route("/")
@login_required
def notice():
    """Centre d'aide : la notice complète de l'application, imprimable."""
    chapitres = [
        {**ch, "sections": [(titre, [_paragraphe(p) for p in textes]) for titre, textes in ch["sections"]]}
        for ch in NOTICE
    ]
    return render_template("aide/notice.html", chapitres=chapitres)


@bp.route("/fiche-reflexe")
@login_required
def fiche_reflexe():
    """Une page A4 à imprimer et coller près du poste : « il se passe ceci → je fais cela »."""
    from app.pwa.routes import adresse_installation

    situations = [{**cas, "geste_html": _boutons(cas["geste"])} for cas in FICHE_REFLEXE]
    return render_template("aide/fiche_reflexe.html", situations=situations, adresse=adresse_installation())


def _paragraphe(texte: str) -> Markup:
    """Un paragraphe de la notice, plus facile à parcourir des yeux.

    « Étape 3, l'option. » passe en gras : on suit une démarche le doigt sur
    l'écran, il faut retrouver sa ligne. Et les guillemets restent collés à ce
    qu'ils entourent, au lieu de finir seuls au début de la ligne suivante.
    """
    texte = re.sub(r"«\s+", "«\u00a0", texte)
    texte = re.sub(r"\s+»", "\u00a0»", texte)
    etape = re.match(r"Étape \d+, [^.]+\.", texte)
    if etape is None:
        return escape(texte)
    return Markup("<strong>{}</strong>{}").format(etape.group(), texte[etape.end():])


def _boutons(texte: str) -> Markup:
    """Les libellés « … » en gras : sur papier, l'œil cherche le nom du bouton."""
    return Markup(re.sub(r"«\s*([^»]+?)\s*»", r'<span class="bouton">\1</span>', str(escape(texte))))
