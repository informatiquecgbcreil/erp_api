"""Chaque page appelée existe, et chaque page du dépôt sert à quelque chose.

Douze gabarits et une image de 3 Mo n'étaient plus appelés par rien : corrigés
et relus à chaque campagne, pour personne. Le premier test garantit que le
ménage n'a rien emporté d'utile ; le second, que le grenier reste vide.
"""
import re
from pathlib import Path

APP = Path(__file__).parents[1] / "app"
GABARITS = APP / "templates"


def test_chaque_gabarit_appele_existe():
    manquants = set()
    for fichier in [*APP.rglob("*.py"), *GABARITS.rglob("*.html")]:
        texte = fichier.read_text("utf-8")
        # En Python, un nom avec dossier, ou donné à render_template : « programme.html »
        # seul est aussi le nom d'un fichier publié.
        motif = (r"(?:render_template\(\s*[\"']|[\"'](?=[\w-]+/))([\w./-]+\.html)[\"']" if fichier.suffix == ".py"
                 else r"\{%-?\s*(?:extends|include|import|from)\s+[\"']([\w./-]+\.html)[\"']")
        manquants |= {(fichier.name, nom) for nom in re.findall(motif, texte) if not (GABARITS / nom).exists()}
    assert manquants == set()


def test_aucun_gabarit_ni_image_oublie():
    fichiers = [f for f in APP.rglob("*") if f.suffix in {".py", ".html", ".js", ".css"} and "vendor" not in f.parts]
    textes = {f: f.read_text("utf-8") for f in fichiers}
    oublies = [str(g.relative_to(APP)) for g in GABARITS.rglob("*.html")
               if not any(g.relative_to(GABARITS).as_posix() in t for f, t in textes.items() if f != g)]
    oublies += [str(i.relative_to(APP)) for i in (APP / "static").rglob("*")
                if i.suffix in {".png", ".jpg", ".svg", ".webp"} and "vendor" not in i.parts
                and not any(i.name in t for t in textes.values())]
    assert oublies == []
