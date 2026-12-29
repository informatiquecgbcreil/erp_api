"""Les questionnaires : faire répondre, lire les réponses, préparer les questions.

Le dépouillement vient de ``app/questionnaires/stats`` et la règle des réponses
de ``app/questionnaires/saisie`` : ici, on les présente. La portée (quel secteur
ouvre quel questionnaire) est la même que sur les écrans habituels.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, timedelta

from flask import abort, render_template, request, url_for
from sqlalchemy import func

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import (
    AtelierActivite, Question, Questionnaire, QuestionnaireAtelier, QuestionnaireResponseGroup, QuestionnaireSecteur,
    SessionActivite,
)
from app.nouvelle_interface.accueil import _seances, jour_en_toutes_lettres
from app.nouvelle_interface.apprentissages import onglets
from app.questionnaires.saisie import avis_rempli, est_rempli, options_de
from app.questionnaires.stats import bilan_avant_apres, compute_projet_comparison, compute_questionnaire_stats
from app.rbac import can
from app.services.access_scope import effective_sector, sector_allowed, sector_filter
from app.services.presences_comptees import date_seance

PAGE, RESULTATS = "questionnaires.index", "questionnaires.statistiques"
#: On fait répondre à la fin d'une séance, ou un peu après ; on prépare la veille.
JOURS_AUTOUR = 7
MAX_SEANCES = 6
MAX_MOTS = 8
MAX_QUESTIONS = 40

NOTES = ("Pas du tout", "Peu", "Moyen", "Bien", "Tout à fait")
GENRES = (("scale", "Note de 1 à 5"), ("yesno", "Oui ou non"), ("multi", "Choix dans une liste"), ("text", "Réponse libre"))


def compter(n: int, mot: str) -> str:
    """« 14 réponses » : en chiffres, pour se comparer d'une ligne à l'autre."""
    return f"{n} {mot}{'s' if n > 1 else ''}"


def insecable(texte: str) -> str:
    """« groupe ? » : le point d'interrogation ne part jamais seul à la ligne."""
    return re.sub(r" (?=[?!:;»])", "\u00a0", texte or "")


def _note(texte, oblige=True):
    return (texte, "scale", oblige, "")


#: Un point de départ, à corriger avec ses mots. Rien n'est enregistré avant « Enregistrer ».
MODELES = {
    "satisfaction": {"nom": "Satisfaction", "aide": "Quatre questions, moins de deux minutes.", "type": "satisfaction",
                     "titre": "Votre avis sur l'atelier", "questions": [
                         _note("L'atelier m'aide au quotidien"),
                         _note("Vous sentez-vous bien accueilli dans le groupe ?"),
                         ("Reviendrez-vous ?", "yesno", True, ""), ("Que faudrait-il changer ?", "text", False, "")]},
    "avant_apres": {"nom": "Avant et après", "type": "avant_apres", "titre": "Où en êtes-vous ?",
                    "aide": "Les mêmes questions au début et à la fin. Le logiciel compare tout seul.",
                    "questions": [_note("J'ose toucher sans peur de casser"), _note("Je sais demander de l'aide"),
                                  _note("Je repère un message louche")]},
    "envies": {"nom": "Vos envies", "aide": "Pour préparer la suite avec les habitants.", "type": "autre",
               "titre": "Vos envies pour la suite", "questions": [
                   ("Qu'aimeriez-vous faire ?", "multi", False, "Sorties, Cuisine, Numérique, Couture"),
                   ("Une autre idée ?", "text", False, "")]},
    "vide": {"nom": "Page blanche", "aide": "Vous écrivez tout.", "type": "autre", "titre": "", "questions": [_note("", False)]},
}


# -------------------------------------------------------------- la portée

def _ouvre(q, ateliers: dict[int, str | None], modifier: bool = False) -> bool:
    """Même règle que ``questionnaires._questionnaire_scope``."""
    if can("scope:all_secteurs"):
        return True
    mien, secteurs = effective_sector(), {s.secteur for s in q.secteurs}
    if (secteurs and mien not in secteurs) or (modifier and secteurs != {mien}):
        return False
    return all(sector_allowed(ateliers.get(a.atelier_id)) for a in q.ateliers)


def _secteurs_des_ateliers() -> dict[int, str | None]:
    return dict(db.session.query(AtelierActivite.id, AtelierActivite.secteur))


def ou_refus(questionnaire_id: int, *, modifier: bool = False) -> Questionnaire:
    q = db.get_or_404(Questionnaire, questionnaire_id)
    if not _ouvre(q, _secteurs_des_ateliers(), modifier):
        abort(403)
    return q


def convient(q, s) -> bool:
    """Ce questionnaire est-il proposé à cette séance ? Même règle que la tablette."""
    secteurs, ateliers = {x.secteur for x in q.secteurs}, {x.atelier_id for x in q.ateliers}
    return bool(q.is_active) and (s.statut or "").lower() != "annulee" and (not secteurs or s.secteur in secteurs) and (not ateliers or s.atelier_id in ateliers)


# ---------------------------------------------------------------- la liste

def _comptes() -> dict[int, tuple]:
    """Nombre d'avis et date du dernier, par questionnaire, dans mon périmètre."""
    return {i: (n, d) for i, n, d in db.session.query(
        QuestionnaireResponseGroup.questionnaire_id, func.count(QuestionnaireResponseGroup.id),
        func.max(QuestionnaireResponseGroup.created_at))
        .filter(avis_rempli(), sector_filter(QuestionnaireResponseGroup.secteur))
        .group_by(QuestionnaireResponseGroup.questionnaire_id)}


GENRE_DIT = {"satisfaction": "Satisfaction", "avant": "Avant", "apres": "Après", "avant_apres": "Avant et après"}


def _pour(q, noms) -> str:
    ateliers = [noms[a.atelier_id] for a in q.ateliers if a.atelier_id in noms]
    qui = " et ".join(ateliers[:2]) + (f" et {len(ateliers) - 2} autres" if len(ateliers) > 2 else "") if ateliers else ""
    qui = qui or (", ".join(sorted(s.secteur for s in q.secteurs)) if q.secteurs and can("scope:all_secteurs") else "Tous les ateliers")
    genre = GENRE_DIT.get(q.type_questionnaire or "")
    return f"{genre}, {qui[:1].lower() + qui[1:] if not ateliers and not q.secteurs else qui}" if genre else qui


def _seance_dite(s) -> str:
    jour = s.rdv_date or s.date_session
    return f"{s.atelier.nom}, {"aujourd'hui" if jour == date.today() else jour_en_toutes_lettres(jour)}"


def _les_seances(q, voulue) -> list[dict]:
    aujourd_hui = date.today()
    autour = _seances(date_seance() >= aujourd_hui - timedelta(days=JOURS_AUTOUR),
                      date_seance() <= aujourd_hui + timedelta(days=JOURS_AUTOUR)).all()
    if voulue and voulue not in autour:
        autour.append(voulue)
    bonnes = [s for s in autour if convient(q, s)]
    bonnes.sort(key=lambda s: (s is not voulue, abs(((s.rdv_date or s.date_session) - aujourd_hui).days),
                               s.rdv_date or s.date_session, s.id))
    return [{"id": s.id, "nom": _seance_dite(s), "ici": not i} for i, s in enumerate(bonnes[:MAX_SEANCES])]


def _virgule(x) -> str:
    return f"{x:.1f}".replace(".", ",").removesuffix(",0")


def _resultats(q) -> dict:
    st = compute_questionnaire_stats(q)
    duo = None
    if q.type_questionnaire == "avant_apres":
        duo = bilan_avant_apres(Questionnaire.id == q.id)
    elif q.type_questionnaire in ("avant", "apres") and q.projet_id:
        duo = compute_projet_comparison(q.projet)
    n, notes = st["nb_reponses"], [x for x in st["questions"] if x["moyenne"] is not None]
    titre = compter(n, "réponse") if n else "Pas encore de réponse"
    anonymes = f"dont {st['nb_anonymes']} sans nom" if 0 < st["nb_anonymes"] < n else "sans nom" if n and st["nb_anonymes"] else ""
    sous = " ".join(x for x in (compter(n, "réponse") + ",", anonymes) if x).rstrip(",") if n else ""
    if duo and duo["nb_personnes"]:
        titre = f"{_virgule(duo['moy_avant'])} avant, {_virgule(duo['moy_apres'])} après"
        m = duo["nb_personnes"]
        sous = f"Moyennes {'de la personne qui a répondu' if m == 1 else f'des {m} personnes qui ont répondu'} les deux fois. {compter(n, 'réponse')} en tout{', ' + anonymes if anonymes else ''}."
    elif len(notes) == 1:
        titre = f"{_virgule(notes[0]['moyenne'])} sur 5"
    elif not notes and n:
        choix = next((x for x in st["questions"] if x["kind"] == "multi" and x["nb"]), None)
        tete = choix and choix["distribution"]
        if tete and (len(tete) == 1 or tete[0]["count"] > tete[1]["count"]):
            titre = f"« {tete[0]['label']} » en tête"
    if sous.startswith(titre):  # « 5 réponses » est déjà écrit en grand juste au-dessus
        sous = f"{anonymes[:1].upper()}{anonymes[1:]}"
    blocs = []
    for x in st["questions"]:
        k = {"nom": insecable(x["question"].label), "refus": x["refus"], "barres": [], "mots": x["textes"][-MAX_MOTS:][::-1],
             "autres": x["textes"][:-MAX_MOTS][::-1], "nb": x["nb"],
             "note": f"{_virgule(x['moyenne'])} sur 5 en moyenne" if x["moyenne"] is not None else ""}
        if x["nb"] and x["kind"] != "text":
            barres = x["distribution"][::-1] if x["kind"] == "scale" else x["distribution"]
            haut = max([b["count"] for b in barres] + [1])
            noms = {"5": "5, tout à fait", "1": "1, pas du tout"} if x["kind"] == "scale" else {"oui": "Oui", "non": "Non"}
            k["barres"] = [{"nom": noms.get(b["label"], b["label"]), "nb": b["count"], "part": round(b["count"] / haut, 3)} for b in barres]
            k["plusieurs"] = x["kind"] == "multi"
        if x["nb"] or x["refus"]:
            blocs.append(k)
    return {"nb": n, "titre": titre, "sous": sous, "blocs": blocs, "attend_deux": bool(duo is not None and not duo["nb_personnes"] and n),
            "duo": [{"nom": r["label"], "nb": r["nb"], "dit": f"{_virgule(r['avant'])} puis {_virgule(r['apres'])}",
                     "a": _place(r["avant"]), "b": _place(r["apres"]), "de": min(_place(r["avant"]), _place(r["apres"])),
                     "large": abs(_place(r["apres"]) - _place(r["avant"]))} for r in (duo["questions"] if duo else [])]}


def _place(note) -> float:
    """Où poser une note de 1 à 5 sur la ligne, en %. Les bords gardent la place du rond."""
    return round((min(max(note, 1), 5) - 1) / 4 * 92 + 4, 2)


def page_liste(choisi: Questionnaire | None = None) -> dict:
    ateliers, comptes = _secteurs_des_ateliers(), _comptes()
    tous = [q for q in Questionnaire.query.all() if _ouvre(q, ateliers)]
    voulue = db.session.get(SessionActivite, request.args.get("seance", type=int) or 0)
    if voulue and (voulue.is_deleted or not sector_allowed(voulue.secteur) or not (voulue.rdv_date or voulue.date_session)):
        voulue = None
    arretes = not choisi.is_active if choisi else request.args.get("arretes") == "1"

    def fraicheur(q):
        return max(x for x in (comptes.get(q.id, (0, None))[1], q.created_at) if x) if q.created_at or q.id in comptes else None
    liste = [q for q in tous if bool(q.is_active) != arretes]
    liste.sort(key=lambda q: (fraicheur(q) is not None, fraicheur(q) or 0, q.id), reverse=True)
    if voulue:
        liste.sort(key=lambda q: not convient(q, voulue))
    q = choisi or (liste[0] if liste else None)
    noms = dict(db.session.query(AtelierActivite.id, AtelierActivite.nom))
    seance = {"seance": voulue.id} if voulue else {}
    page = {
        "onglets": onglets("questionnaires"), "arretes": arretes, "nb_arretes": sum(not x.is_active for x in tous),
        "peut_editer": can("questionnaires:edit"), "q": None,
        "liste": [{"nom": x.nom, "pour": _pour(x, noms), "ici": x is q,
                   "etat": compter(comptes[x.id][0], "réponse") if x.id in comptes else "Pas encore de réponse",
                   "lien": url_for(RESULTATS, questionnaire_id=x.id, **seance)} for x in liste],
    }
    if q is None:
        return page
    mien, n = _ouvre(q, ateliers, True), comptes.get(q.id, (0, None))[0]
    partout = QuestionnaireResponseGroup.query.filter_by(questionnaire_id=q.id).filter(avis_rempli()).count()
    page["q"] = {
        "id": q.id, "nom": q.nom, "actif": bool(q.is_active), "rempli": partout > 0, **_resultats(q),
        "seances": _les_seances(q, voulue) if q.is_active else [],
        "tablette": can("ateliers:edit") and _kiosque(), "avec": can("questionnaires:respond"),
        "peut_modifier": can("questionnaires:edit") and mien, "peut_copier": can("questionnaires:edit"),
        "peut_supprimer": can("questionnaires:delete") and mien, "excel": n and can("questionnaires:export"),
        # Un compte de secteur ne voit que ses réponses : la suppression, elle, emporte tout.
        "partout": partout, "perte": f"{compter(partout, 'réponse')} {'partiront' if partout > 1 else 'partira'} avec lui, sans retour possible."
                 if partout else "Personne n'y a répondu.",
    }
    return page


def _kiosque() -> bool:
    from app.services.modules import module_enabled
    return module_enabled("presences")


def repondre_liste(choisi=None):
    return render_template("nouvelle/questionnaires.html", page=page_liste(choisi), AIDE_PAGE=AIDE_NOUVELLE["questionnaires"])


# ------------------------------------------------------------ préparer

def _vierge(cle: str) -> dict:
    m = MODELES[cle]
    return {"id": 0, "modele": cle, "nom": m["titre"], "type": m["type"], "ateliers": [], "actif": True, "voir": 1,
            "questions": [{"k": i, "id": 0, "texte": t, "genre": g, "oblige": o, "options": c}
                          for i, (t, g, o, c) in enumerate(m["questions"], 1)]}


def _depuis(q) -> dict:
    questions = Question.query.filter_by(questionnaire_id=q.id).order_by(Question.position, Question.id).all()
    return {"id": q.id, "modele": "", "nom": q.nom, "type": q.type_questionnaire or "autre", "ateliers": [a.atelier_id for a in q.ateliers],
            "actif": bool(q.is_active), "voir": 1,
            "questions": [{"k": i, "id": x.id, "texte": x.label, "genre": x.kind, "oblige": bool(x.is_required),
                           "options": ", ".join(options_de(x))} for i, x in enumerate(questions, 1)]}


def lire(form, q: Questionnaire | None) -> dict:
    """Le formulaire tel qu'il est à l'écran, enregistré ou non."""
    def nombre(texte):
        try:
            return int(texte)
        except (TypeError, ValueError):
            return 0
    cles = list(dict.fromkeys(k for k in map(nombre, form.getlist("k")) if k))[:MAX_QUESTIONS]
    v = {"id": q.id if q else 0, "modele": form.get("modele") if form.get("modele") in MODELES else "",
         "nom": (form.get("nom") or "").strip(), "actif": form.get("actif") == "1",
         "type": form.get("type_questionnaire") or "autre",
         "ateliers": list(dict.fromkeys(i for i in map(nombre, form.getlist("atelier_id")) if i)),
         "voir": nombre(form.get("voir")) or 1,
         "questions": [{"k": k, "id": nombre(form.get(f"id_{k}")), "texte": " ".join((form.get(f"texte_{k}") or "").split()),
                        "genre": form.get(f"genre_{k}") if form.get(f"genre_{k}") in dict(GENRES) else "scale",
                        "oblige": form.get(f"oblige_{k}") == "1", "options": (form.get(f"options_{k}") or "").strip()} for k in cles]}
    if form.get("deux_fois") == "1":
        v["type"] = "avant_apres"
    elif v["type"] == "avant_apres":
        v["type"] = "autre"
    return v


def appliquer(v: dict, geste: str) -> None:
    """Ajouter, monter, descendre, enlever : l'écran change, rien n'est enregistré."""
    quoi, _, cle = geste.partition(":")
    qs = v["questions"]
    if quoi == "ajouter" and len(qs) < MAX_QUESTIONS:
        k = max((x["k"] for x in qs), default=0) + 1
        qs.append({"k": k, "id": 0, "texte": "", "genre": "scale", "oblige": False, "options": ""})
        v["voir"] = k
        return
    i = next((i for i, x in enumerate(qs) if str(x["k"]) == cle), None)
    if i is None:
        return
    if quoi == "enlever" and len(qs) > 1:
        qs.pop(i)
        v["voir"] = qs[max(0, i - 1)]["k"]
    elif quoi in ("monter", "descendre"):
        j = i + (1 if quoi == "descendre" else -1)
        if 0 <= j < len(qs):
            qs[i], qs[j] = qs[j], qs[i]
        v["voir"] = int(cle)


def choix_de(texte: str) -> list[str]:
    """« Sorties, Cuisine » : la virgule ou le retour à la ligne séparent les choix."""
    return list(dict.fromkeys(c for c in (" ".join(x.split()) for x in texte.replace("\n", ",").split(",")) if c))


def probleme(v: dict, verrouille: bool) -> str:
    if not v["nom"]:
        return "Donnez un nom à ce questionnaire."
    if len(v["nom"]) > 180:
        return "Ce nom est trop long : 180 caractères au plus."
    if verrouille:
        return ""
    ecrites = [x for x in v["questions"] if x["texte"]]
    if not ecrites:
        return "Écrivez au moins une question."
    for x in ecrites:
        if len(x["texte"]) > 255:
            return f"Cette question est trop longue : « {x['texte'][:60]}… ». 255 caractères au plus."
        if x["genre"] == "multi" and len(choix_de(x["options"])) < 2:
            return f"Écrivez au moins deux choix pour « {x['texte']} », séparés par une virgule."
    return ""


def _ateliers_au_choix() -> list[AtelierActivite]:
    q = AtelierActivite.query.filter(AtelierActivite.is_deleted.is_(False))
    if not can("scope:all_secteurs"):
        q = q.filter(AtelierActivite.secteur == effective_sector())
    return q.order_by(func.lower(AtelierActivite.nom), AtelierActivite.id).all()


def enregistrer(v: dict, q: Questionnaire | None, verrouille: bool) -> Questionnaire:
    from app.models import QUESTIONNAIRE_TYPES_DICT

    if q is None:
        q = Questionnaire(nom=v["nom"])
        db.session.add(q)
    q.nom, q.is_active = v["nom"], v["actif"]
    q.type_questionnaire = v["type"] if v["type"] in QUESTIONNAIRE_TYPES_DICT else "autre"
    db.session.flush()
    permis = {a.id: a.secteur for a in _ateliers_au_choix()}
    # Un atelier supprimé depuis reste lié : ses réponses, elles, existent toujours.
    anciens = {a.atelier_id for a in q.ateliers} - set(permis)
    voulus = [i for i in v["ateliers"] if i in permis] + sorted(anciens)
    secteurs = {s.secteur for s in q.secteurs}
    if not can("scope:all_secteurs"):
        secteurs = {effective_sector()}
    elif secteurs:
        # Réservé à des secteurs : y ajouter celui de l'atelier choisi, sinon il n'y serait jamais proposé.
        secteurs |= {permis[i] for i in voulus if permis.get(i)}
    _relier(q.secteurs, "secteur", secteurs, lambda x: QuestionnaireSecteur(questionnaire_id=q.id, secteur=x))
    _relier(q.ateliers, "atelier_id", set(voulus), lambda x: QuestionnaireAtelier(questionnaire_id=q.id, atelier_id=x))
    if not verrouille:
        existantes = {x.id: x for x in Question.query.filter_by(questionnaire_id=q.id)}
        for position, x in enumerate((x for x in v["questions"] if x["texte"]), 1):
            question = existantes.pop(x["id"], None)
            if question is None:
                question = Question(questionnaire_id=q.id)
                db.session.add(question)
            choix = choix_de(x["options"]) if x["genre"] == "multi" else []
            question.label, question.kind, question.is_required, question.position = x["texte"], x["genre"], x["oblige"], position
            question.options_json = json.dumps(choix, ensure_ascii=False) if choix else None
        for reste in existantes.values():
            db.session.delete(reste)
    db.session.commit()
    return q


def _relier(liens, champ, voulus, creer) -> None:
    for lien in list(liens):
        if getattr(lien, champ) in voulus:
            voulus = voulus - {getattr(lien, champ)}
        else:
            liens.remove(lien)
    liens.extend(creer(x) for x in sorted(voulus))


def page_preparer(v: dict, *, souci: str = "", verrouille: bool = False) -> dict:
    ateliers = _ateliers_au_choix()
    noms = Counter(a.nom for a in ateliers)
    questions = v["questions"]
    rang = next((i for i, x in enumerate(questions) if x["k"] == v["voir"]), 0)
    q = db.session.get(Questionnaire, v["id"]) if v["id"] else None
    return {
        "v": v, "probleme": souci, "verrouille": verrouille, "titre": "Modifier le questionnaire" if v["id"] else "Nouveau questionnaire",
        "genres": GENRES, "combien": compter(len(questions), "question"), "peut_ajouter": len(questions) < MAX_QUESTIONS,
        "modeles": [] if v["id"] else [{"nom": m["nom"], "aide": m["aide"], "ici": cle == v["modele"],
                                        "lien": url_for("questionnaires.create", modele=cle)} for cle, m in MODELES.items()],
        "ateliers": [{"id": a.id, "nom": f"{a.nom} ({a.secteur})" if noms[a.nom] > 1 else a.nom, "ici": a.id in v["ateliers"]} for a in ateliers],
        "secteurs": sorted(s.secteur for s in q.secteurs) if q and can("scope:all_secteurs") else [],
        "deux_fois": v["type"] == "avant_apres", "notes": NOTES,
        "vue": {**questions[rang], "texte": insecable(questions[rang]["texte"]), "rang": rang + 1, "sur": len(questions), "choix": choix_de(questions[rang]["options"])} if questions else None,
        "envoi": url_for("nouvelle.questionnaire_enregistrer", questionnaire_id=v["id"] or None),
        "retour": url_for(RESULTATS, questionnaire_id=v["id"]) if v["id"] else url_for(PAGE),
        "complet": url_for("questionnaires.edit", questionnaire_id=v["id"], vue="complete") if v["id"] else url_for("questionnaires.create", vue="complete"),
        "peut_copier": bool(v["id"]),
    }


def repondre_preparer(q: Questionnaire | None = None, v: dict | None = None, souci: str = ""):
    if v is None:
        modele = request.args.get("modele")
        v = _depuis(q) if q else _vierge(modele if modele in MODELES else "satisfaction")
        if q and not v["questions"]:
            v["questions"] = _vierge("vide")["questions"]
    page = page_preparer(v, souci=souci, verrouille=bool(q and est_rempli(q.id)))
    return render_template("nouvelle/questionnaire_preparer.html", page=page, AIDE_PAGE=AIDE_NOUVELLE["questionnaire_preparer"])
