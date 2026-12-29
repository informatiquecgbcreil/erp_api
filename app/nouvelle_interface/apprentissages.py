"""Apprentissages : évaluer un groupe, ouvrir un passeport, prouver les acquis.

Mêmes adresses que les écrans habituels, qui restent ouverts avec
``?vue=complete``. Les niveaux, la progression et le bilan viennent tous de
``app/services/acquis`` : aucun chiffre n'est recalculé ici.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, timedelta

from flask import render_template, request, url_for
from sqlalchemy import func, or_

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import (
    Competence, Evaluation, Objectif, Participant, PasseportNote, PresenceActivite, Referentiel,
    SessionActivite, atelier_competence, atelier_module, session_competence, session_module,
)
from app.nouvelle_interface import active
from app.nouvelle_interface.accueil import _majuscule, _seances, jour_en_toutes_lettres
from app.nouvelle_interface.appel import nom_de
from app.nouvelle_interface.seances import _presents
from app.rbac import can
from app.services import acquis
from app.services.access_scope import participant_filter
from app.services.poste_travail import MOIS_FR
from app.services.presences_comptees import date_seance, est_venue_reelle, seance_tenue

PAGE, EVALUER = "pedagogie.index", "activite.evaluation_batch"
PASSEPORT, BILAN = "pedagogie.participant_passeport", "pedagogie.bilan_acquis"

#: Au-delà, on ne se souvient plus de ce que chacun savait faire ce jour-là.
JOURS_POUR_EVALUER = 60
#: Une séance commencée mais pas finie reste proposée ce temps-là. Ensuite, les
#: personnes laissées de côté l'ont été exprès.
JOURS_POUR_FINIR = 14
MAX_SEANCES, MAX_GENS, MAX_FAITS, MAX_COMPETENCES = 8, 30, 15, 24
#: Au-delà, une rangée de bonshommes ne se compte plus d'un coup d'œil.
MAX_SILHOUETTES = 30
MAX_ATELIERS = 8

#: Où sont rangées les compétences ajoutées pendant une séance.
LISTE_MAISON = "Ajoutées pendant une séance"

#: Qui lira la phrase : catégorie de la note, et figure-t-elle sur la feuille ?
LECTEURS = {"equipe": ("journal", False), "observation": ("progression", True), "parole": ("temoignage", True)}


# ------------------------------------------------------- quelle version ?

def demandee() -> bool:
    return active() and request.args.get("vue") != "complete"


def passeport_demande() -> bool:
    """Un lien vers un onglet du passeport complet doit ouvrir cet onglet."""
    return demandee() and not any(request.args.get(c) for c in ("tab", "categorie", "notes_page", "files_page"))


def repondre_page(**plus):
    return render_template("nouvelle/apprentissages.html", page=page(), AIDE_PAGE=AIDE_NOUVELLE["apprentissages"], **plus)


def onglets(ici: str) -> list[dict]:
    liste = []
    if can("pedagogie:view"):
        liste.append({"nom": "Séances et passeports", "lien": url_for(PAGE), "ici": ici == "seances"})
    from app.services.modules import module_enabled
    if can("questionnaires:view") and module_enabled("questionnaires"):
        liste.append({"nom": "Questionnaires", "lien": url_for("questionnaires.index"), "ici": ici == "questionnaires"})
    if can("pedagogie:view"):
        liste.append({"nom": "Bilan des acquis", "lien": url_for(BILAN), "ici": ici == "bilan"})
    return liste


def _jour(s) -> date | None:
    return s.rdv_date or s.date_session


def dire(jour: date | None) -> str:
    """« Jeudi 7 janvier », avec l'année si ce n'est pas la nôtre."""
    if not jour:
        return "Sans date"
    return _majuscule(jour_en_toutes_lettres(jour)) + (f" {jour.year}" if jour.year != date.today().year else "")


def jour_court(jour: date | None) -> str:
    if not jour:
        return ""
    quand = f"{'1er' if jour.day == 1 else jour.day} {MOIS_FR[jour.month - 1]}"
    return quand + (f" {jour.year}" if jour.year != date.today().year else "")


# ---------------------------------------------------------- les séances

def ateliers_qui_apprennent() -> set[int]:
    """Les ateliers où l'équipe a choisi au moins une compétence.

    Une sortie au bord de la mer n'a rien à évaluer : elle ne doit pas
    s'afficher comme un travail en retard.
    """
    requetes = [
        db.select(atelier_competence.c.atelier_id), db.select(atelier_module.c.atelier_id),
        *(db.select(SessionActivite.atelier_id).join(t, t.c.session_id == SessionActivite.id)
          for t in (session_competence, session_module)),
        db.select(SessionActivite.atelier_id).join(Evaluation, Evaluation.session_id == SessionActivite.id),
        db.select(SessionActivite.atelier_id).join(Objectif, Objectif.session_id == SessionActivite.id)
          .where(Objectif.type == "operationnel"),
    ]
    return {i for (i,) in db.session.execute(db.union(*requetes)) if i}


def _evalues(seances) -> dict[int, int]:
    if not seances:
        return {}
    return dict(db.session.query(Evaluation.session_id, func.count(db.distinct(Evaluation.participant_id)))
                .filter(Evaluation.session_id.in_([s.id for s in seances])).group_by(Evaluation.session_id).all())


def _ligne(s, venues: int, notes: int) -> dict:
    reste = max(0, venues - notes)
    return {"id": s.id, "nom": s.atelier.nom, "jour": dire(_jour(s)), "venues": venues, "reste": reste,
            "etat": f"{notes} sur {venues}" if notes and reste else f"{venues} venue{'s' if venues > 1 else ''}",
            "detail": (f"{venues} personne{'s' if venues > 1 else ''} venue{'s' if venues > 1 else ''}, aucune évaluée" if not notes
                       else f"Il reste {reste} personne{'s' if reste > 1 else ''} à évaluer sur {venues}" if reste
                       else "La personne venue est évaluée" if venues == 1 else f"Les {venues} personnes venues sont évaluées"),
            "geste": "Évaluer le groupe" if not notes else "Terminer" if reste else "Revoir la séance",
            "lien": url_for(EVALUER, session_id=s.id)}


def _les_seances() -> dict:
    aujourd_hui, qui = date.today(), ateliers_qui_apprennent()
    recentes = (_seances(seance_tenue(), date_seance() >= aujourd_hui - timedelta(days=365), date_seance() <= aujourd_hui)
                .order_by(date_seance().desc(), SessionActivite.id.desc()).all())
    presents, notes = _presents(recentes), _evalues(recentes)
    a_faire, faites, autres = [], [], []
    for s in recentes:
        venues, n, age = presents.get(s.id, 0), notes.get(s.id, 0), (aujourd_hui - _jour(s)).days
        if not venues:
            continue
        if s.atelier_id not in qui:
            if age <= JOURS_POUR_FINIR:
                autres.append(_ligne(s, venues, n))
        elif n >= venues or (n and age > JOURS_POUR_FINIR):
            faites.append(_ligne(s, venues, n))
        elif age <= JOURS_POUR_EVALUER:
            a_faire.append(_ligne(s, venues, n))
    return {"a_faire": a_faire, "faites": faites, "autres": autres[:MAX_ATELIERS * 2]}


def page() -> dict:
    s = _les_seances()
    voulue = request.args.get("seance", type=int)
    faites_ici = request.args.get("quoi") == "faites" or (
        not s["a_faire"] and bool(s["faites"]) and request.args.get("quoi") != "a_faire")
    liste = s["faites"] if faites_ici else s["a_faire"]
    choisie = next((x for x in liste if x["id"] == voulue), liste[0] if liste else None)
    quoi = "faites" if faites_ici else "a_faire"
    tout = request.args.get("tout") == "1"
    visibles = liste if tout else liste[:MAX_SEANCES]
    if choisie and choisie not in visibles:
        visibles = visibles + [choisie]
    aujourd_hui = date.today()
    b = acquis.bilan(aujourd_hui - timedelta(days=365), aujourd_hui)
    une_fois = request.args.get("une_fois") == "1"
    return {
        "onglets": onglets("seances"), "choisie": choisie, "peut_evaluer": can("pedagogie:edit"),
        "periodes": [{"nom": f"À évaluer : {len(s['a_faire'])}", "ici": not faites_ici, "lien": url_for(PAGE, quoi="a_faire")},
                     {"nom": f"Évaluées : {len(s['faites'])}", "ici": faites_ici, "lien": url_for(PAGE, quoi="faites")}],
        "seances": [{**x, "choisir": url_for(PAGE, quoi=quoi, seance=x["id"], tout=1 if tout else None)} for x in visibles],
        "faites_ici": faites_ici, "encore": len(liste) - len(visibles), "tout": url_for(PAGE, quoi=quoi, tout=1),
        "autres": s["autres"], "bilan": b, "silhouettes": 0 < b["comptes"] <= MAX_SILHOUETTES,
        "voir_une_fois": url_for(PAGE, une_fois=1, _anchor="ni-passeports"),
        "recherche": chercher(request.args.get("q") or "", ids=b["a_revoir"] if une_fois else None),
    }


# ------------------------------------------------------- les passeports

def chercher(texte: str, ids=None) -> dict:
    """Un passeport par son nom ; sans nom, les derniers évalués.

    ``ids`` : seulement ces personnes (celles qui n'ont été évaluées qu'une fois).
    """
    from app.services.recherche_texte import filtre_personnes

    texte = " ".join((texte or "").split())[:80]
    # Numéros à part : le filtre de portée lit déjà les présences.
    ouvrables = db.select(Participant.id).where(participant_filter()).correlate(None)
    comptes = (db.session.query(Evaluation.participant_id, func.count(Evaluation.id).label("nb"),
                                func.max(Evaluation.date_evaluation).label("derniere"), func.max(Evaluation.id).label("rang"))
               .filter(acquis.evaluations_visibles()).group_by(Evaluation.participant_id).subquery())
    q = (db.session.query(Participant, comptes.c.nb).filter(Participant.id.in_(ouvrables), ~Participant.nom.like("ANONYME%")))
    cherche = len(texte) >= 2 and any(c.isalnum() for c in texte)
    if ids is not None:
        q = q.join(comptes, comptes.c.participant_id == Participant.id).filter(Participant.id.in_(ids))
    elif cherche:
        q = filtre_personnes(q, texte).outerjoin(comptes, comptes.c.participant_id == Participant.id)
    else:
        q = q.join(comptes, comptes.c.participant_id == Participant.id)
    if cherche or ids is not None:
        q = q.order_by(func.lower(Participant.prenom), func.lower(Participant.nom), Participant.id).limit(MAX_GENS + 1)
    else:
        q = q.order_by(comptes.c.derniere.desc(), comptes.c.rang.desc()).limit(MAX_SEANCES)
    lignes = q.all()
    return {
        "q": texte, "encore": len(lignes) > MAX_GENS, "une_fois": ids is not None,
        "gens": [{"nom": nom_de(p), "lien": url_for(PASSEPORT, participant_id=p.id),
                  "dit": "Pas encore évaluée" if not nb else "Une évaluation" if nb == 1 else f"{nb} évaluations"}
                 for p, nb in lignes[:MAX_GENS]],
        "dit": "Évaluées une seule fois jusqu'ici" if ids is not None else "" if cherche and lignes
               else "Personne à ce nom, parmi les fiches que vous pouvez ouvrir." if cherche
               else "Les derniers passeports remplis" if lignes else "Les passeports se remplissent dès la première évaluation.",
    }


# ------------------------------------------------------ évaluer un groupe

def venus(s) -> list[Participant]:
    """Une personne excusée n'était pas là : on ne peut rien observer d'elle."""
    lignes = PresenceActivite.query.filter_by(session_id=s.id).all()
    return sorted({p.participant for p in lignes if p.participant and est_venue_reelle(p)},
                  key=lambda p: (nom_de(p).casefold(), p.id))


def travaillees(s) -> list[Competence]:
    """Les compétences de la séance, et celles qui y ont déjà reçu un niveau."""
    from app.activite.helpers import _collect_session_competences

    liste = {c.id: c for c in _collect_session_competences(s)}
    for c in Competence.query.filter(Competence.id.in_(
            db.select(Evaluation.competence_id).where(Evaluation.session_id == s.id))):
        liste.setdefault(c.id, c)
    return sorted(liste.values(), key=lambda c: ((c.nom or "").casefold(), c.id))


def _proposees(s, prises: set[int]) -> list[Competence]:
    """Celles de l'atelier, et celles de ses dernières séances."""
    atelier = s.atelier
    liste = {c.id: c for c in atelier.competences}
    for module in atelier.modules:
        liste.update({c.id: c for c in module.competences})
    dernieres = [i for (i,) in db.session.query(SessionActivite.id).filter(
        SessionActivite.atelier_id == atelier.id, SessionActivite.is_deleted.is_(False), SessionActivite.id != s.id,
        date_seance().isnot(None)).order_by(date_seance().desc()).limit(10)]
    if dernieres:
        for c in Competence.query.filter(or_(
                Competence.id.in_(db.select(session_competence.c.competence_id).where(session_competence.c.session_id.in_(dernieres))),
                Competence.id.in_(db.select(Evaluation.competence_id).where(Evaluation.session_id.in_(dernieres))))):
            liste.setdefault(c.id, c)
    libres = [c for i, c in liste.items() if i not in prises]
    return sorted(libres, key=lambda c: ((c.nom or "").casefold(), c.id))[:MAX_COMPETENCES]


def pourquoi_garder(s, competence_id: int) -> str:
    """Ce qui empêche de retirer une compétence de la séance ; vide si rien."""
    if Evaluation.query.filter_by(session_id=s.id, competence_id=competence_id).first():
        return "des niveaux sont déjà notés. Effacez-les d'abord."
    if competence_id not in {c.id for c in s.competences}:
        return "elle vient d'un module ou d'un objectif de la séance. Changez-le dans « Toutes les compétences »."
    return ""


def competence_nommee(nom: str) -> Competence:
    """La compétence qui porte déjà ce nom, sinon une nouvelle, rangée à part.

    Sans cette recherche, « Prendre une photo » existerait bientôt cinq fois,
    et le bilan compterait cinq débuts sans une seule suite.
    """
    nom = " ".join(nom.split())[:200]
    cle = nom.casefold()
    existante = next((c for c in Competence.query.order_by(Competence.id) if " ".join((c.nom or "").split()).casefold() == cle), None)
    if existante:
        return existante
    liste = Referentiel.query.filter_by(nom=LISTE_MAISON).order_by(Referentiel.id).first()
    if liste is None:
        liste = Referentiel(nom=LISTE_MAISON, description="Écrites par l'équipe en évaluant un groupe.")
        db.session.add(liste)
        db.session.flush()
    numeros = [int(m[1]) for (code,) in db.session.query(Competence.code).filter_by(referentiel_id=liste.id)
               if (m := re.fullmatch(r"S(\d+)", code or ""))]
    nouvelle = Competence(referentiel_id=liste.id, code=f"S{max(numeros, default=0) + 1:03d}", nom=nom)
    db.session.add(nouvelle)
    db.session.flush()
    return nouvelle


def suivi(s, competence: Competence, gens, competences) -> dict:
    """Où en est la séance : relu après chaque appui."""
    ids = {p.id for p in gens}
    faits = Counter(cid for pid, cid in db.session.query(Evaluation.participant_id, Evaluation.competence_id)
                    .filter(Evaluation.session_id == s.id).distinct() if pid in ids)
    n, total = faits[competence.id], len(gens)
    return {"comptes": {str(c.id): f"{faits[c.id]} sur {total}" for c in competences},
            "bilan": f"{n} sur {total} pour « {competence.nom} »",
            "reste": "Tout est déjà enregistré. Les autres gardent leur niveau d'avant." if n < total
                     else "Tout est enregistré dans les passeports."}


def phrases_de(s, pids) -> dict[int, list[dict]]:
    notes = {}
    if pids and can("pedagogie:view"):
        for n in PasseportNote.query.filter(PasseportNote.session_id == s.id, PasseportNote.participant_id.in_(pids)).order_by(PasseportNote.id):
            notes.setdefault(n.participant_id, []).append(
                {"texte": f"« {n.contenu.strip('«» ')} »" if n.categorie == "temoignage" else n.contenu,
                 "qui": "Sur sa feuille" if n.partage_personne else "L'équipe seulement"})
    return notes


def page_evaluer(s) -> dict:
    gens, competences = venus(s), travaillees(s)
    pids = [p.id for p in gens]
    voulue = request.args.get("competence", type=int)
    choisie = next((c for c in competences if c.id == voulue), competences[0] if competences else None)
    prises = {c.id for c in competences}
    chips = [{"id": c.id, "nom": c.nom, "prise": c.id in prises}
             for c in sorted([*competences, *_proposees(s, prises)], key=lambda c: ((c.nom or "").casefold(), c.id))]
    lignes, ou = [], {}
    if choisie:
        etats = {e.participant_id: e.etat for e in Evaluation.query.filter_by(session_id=s.id, competence_id=choisie.id)}
        avant, notes = acquis.niveaux_avant(s, pids, [choisie.id]), phrases_de(s, pids)
        for p in gens:
            a = avant.get((p.id, choisie.id))
            lignes.append({"id": p.id, "nom": nom_de(p), "prenom": p.prenom or nom_de(p), "etat": etats.get(p.id),
                           "avant": "Première fois" if a is None else f"Avant : {acquis.niveau(a)['equipe'].lower()}",
                           "phrases": notes.get(p.id, [])})
        ou = suivi(s, choisie, gens, competences)
    jour, liens = _jour(s), []
    if can("emargement:view"):
        liens.append(("Ouvrir la feuille de présence", url_for("activite.emargement", session_id=s.id)))
    from app.services.modules import module_enabled
    if can("questionnaires:respond") and module_enabled("questionnaires"):
        liens.append(("Faire répondre à un questionnaire", url_for("questionnaires.index", seance=s.id) if can("questionnaires:view")
                      else url_for("questionnaires.respond", session_id=s.id)))
    if can("emargement:view"):
        liens.append(("Toutes les compétences", url_for("activite.session_skills", session_id=s.id)))
    liens.append(("Écran complet", url_for(EVALUER, session_id=s.id, vue="complete")))
    n = len(gens)
    return {
        "id": s.id, "atelier": s.atelier.nom, "peut_noter": can("pedagogie:edit"), "liens": liens,
        "phrase": f"{s.atelier.nom}, {dire(jour)[:1].lower()}{dire(jour)[1:]}, {n or 'aucune'} personne{'s' if n > 1 else ''} venue{'s' if n > 1 else ''}",
        "competences": chips, "choisie": {"id": choisie.id, "nom": choisie.nom} if choisie else None,
        "regards": [{"id": c.id, "nom": c.nom, "compte": ou["comptes"][str(c.id)], "ici": c.id == choisie.id,
                     "lien": url_for(EVALUER, session_id=s.id, competence=c.id, _anchor="ni-groupe")} for c in competences] if choisie else [],
        "lignes": lignes, "suivi": ou, "niveaux": acquis.NIVEAUX, "a_venir": bool(jour and jour > date.today()),
        "retour": url_for(PAGE) if can("pedagogie:view") else url_for("activite.emargement", session_id=s.id),
        "feuille": url_for("activite.emargement", session_id=s.id),
        "connues": [nom for (nom,) in db.session.query(Competence.nom).distinct().order_by(Competence.nom).limit(400)] if can("pedagogie:edit") else [],
    }


def repondre_evaluer(s):
    return render_template("nouvelle/evaluer.html", page=page_evaluer(s), AIDE_PAGE=AIDE_NOUVELLE["evaluer"])


# ----------------------------------------------------------- le passeport

FILTRES = (("", "Tout"), ("competences", "Compétences"), ("paroles", "Paroles et remarques"),
           ("questionnaires", "Questionnaires"), ("equipe", "Équipe seulement"))
_GENRES = {"competences": {"Évaluation"}, "paroles": {"Sa parole", "Observation", "La suite", "Sa place"},
           "questionnaires": {"Questionnaire"}}


def _garder(fait: dict, filtre: str) -> bool:
    if filtre == "equipe":
        return fait["interne"]
    return not filtre or (fait["type"] in _GENRES[filtre] and (filtre != "paroles" or not fait["interne"]))


def _depuis(jours: list[date]) -> str:
    n, premier = len(jours), jours[0]
    return f"{n} séance{'s' if n > 1 else ''} depuis {MOIS_FR[premier.month - 1]} {premier.year}"


def _place(p, evaluations) -> dict:
    from app.services.hart import HART_NIVEAUX

    derniere = evaluations[-1] if evaluations else None
    dit = ""
    if derniere:
        dit = f"Marche {derniere.niveau} sur 8, depuis le {jour_court(derniere.date_evaluation)}."
        if len(evaluations) > 1 and evaluations[0].niveau != derniere.niveau:
            dit += f" Le {jour_court(evaluations[0].date_evaluation)}, c'était la marche {evaluations[0].niveau}."
    return {"niveau": derniere.niveau if derniere else 0, "dit": dit, "peut": can("participants:edit"),
            "marches": [{"n": x["niveau"], "nom": x["habitant"], "aide": x["description"]} for x in HART_NIVEAUX],
            "secteur": derniere.secteur if derniere else ""}


def page_passeport(p, ap: dict, hart) -> dict:
    """``ap`` : l'aperçu calculé par le passeport habituel (mêmes chiffres)."""
    qui = "personne" if request.args.get("pour") == "personne" else "equipe"
    filtre = request.args.get("montrer") or ""
    filtre = filtre if filtre in dict(FILTRES) else ""
    faits = [f for f in ap["faits"] if _garder(f, filtre)]
    tout = request.args.get("tout") == "1"
    ici = {"participant_id": p.id}
    parole = next((f for f in ap["faits"] if f["type"] == "Sa parole" and not f["interne"]), None)
    ateliers = Counter(s.atelier.nom for s in ap["seances"] if s.atelier)
    prenom = p.prenom or nom_de(p)
    a, d = ap["nb_acquis"], ap["nb_acquis_depart"]
    suite = ap["suite"]
    liens = []
    if can("participants:view"):
        liens.append((f"Fiche de {prenom}", url_for("participants.synthese_participant", **ici)))
    liens += [("Exercices en ligne", url_for(PASSEPORT, tab="portail", vue="complete", **ici)),
              ("Documents", url_for(PASSEPORT, tab="files", vue="complete", **ici)),
              ("Corriger une phrase", url_for(PASSEPORT, tab="notes", vue="complete", **ici)),
              ("Exporter en PDF", url_for("statsimpact.stats_pedagogie_bilan", **ici) if can("statsimpact:view") or can("statsimpact:view_all") else ""),
              ("Écran complet", url_for(PASSEPORT, vue="complete", **ici))]
    return {
        "id": p.id, "nom": nom_de(p), "prenom": prenom, "pour_equipe": qui == "equipe", "peut": can("pedagogie:edit"),
        "phrase": ", ".join(x for x in (
            _depuis(ap["venues"]) if ap["venues"] else "Aucune venue comptée", " et ".join(n for n, _c in ateliers.most_common(2))) if x),
        "vues": [{"nom": "Pour l'équipe", "ici": qui == "equipe", "lien": url_for(PASSEPORT, **ici)},
                 {"nom": f"Ce que {prenom} recevra", "ici": qui == "personne", "lien": url_for(PASSEPORT, pour="personne", **ici)}],
        "titre": ("Pas encore de compétence évaluée" if not ap["progression"]
                  else ("Aucune compétence acquise" if not a else f"{a} compétence{'s' if a > 1 else ''} acquise{'s' if a > 1 else ''}")
                  + (f", {d if d else 'aucune'} au départ" if a else " pour le moment")),
        "savoirs": [{"nom": x["competence"].nom, "dit": acquis.niveau(x["actuel"])["equipe"], "actuel": x["actuel"],
                     "depart": x["depart"] if x["depart"] is not None else -1,
                     "lu": (f"Au départ : {acquis.niveau(x['depart'])['equipe'].lower()}. " if x["depart"] is not None else "")
                           + f"Aujourd'hui : {acquis.niveau(x['actuel'])['equipe'].lower()}.",
                     "preuve": _preuve(x)} for x in ap["progression"]],
        "parole": parole and {"texte": parole["texte"], "quand": f"Le {jour_court(parole['date'])}" if parole["date"] else ""},
        "place": _place(p, hart), "suite": suite and {"texte": suite.contenu, "partage": suite.partage_personne},
        "filtres": [{"nom": nom, "ici": cle == filtre, "lien": url_for(PASSEPORT, montrer=cle or None, _anchor="ni-parcours", **ici)}
                    for cle, nom in FILTRES],
        "faits": [{**f, "jour": jour_court(f["date"]) or "Sans date"} for f in (faits if tout else faits[:MAX_FAITS])],
        "encore": 0 if tout else max(0, len(faits) - MAX_FAITS),
        "tout": url_for(PASSEPORT, montrer=filtre or None, tout=1, _anchor="ni-parcours", **ici),
        "liens": [(n, u) for n, u in liens if u], "niveaux": acquis.NIVEAUX, "competences": _au_choix(ap["progression"]),
        "vue_partielle": not can("scope:all_secteurs"),
    }


def _preuve(x) -> str:
    e = x["preuve"]
    if e is None:
        return "Relevé par les exercices en ligne"
    lieu = e.session.atelier.nom if e.session and e.session.atelier else "Hors séance"
    texte = ", ".join(m for m in (jour_court(e.date_evaluation), lieu, getattr(e.user, "nom", "") or "") if m)
    return texte + (", confirmé par les exercices en ligne" if x["par_portail"] else ", une seule évaluation" if x["nb"] == 1 else "")


def _au_choix(progression) -> list[tuple[str, list]]:
    """D'abord ses compétences, puis toutes les autres, liste par liste."""
    siennes = [x["competence"] for x in progression]
    groupes = {}
    if can("pedagogie:edit"):
        deja = {c.id for c in siennes}
        for c, liste in (db.session.query(Competence, Referentiel.nom).join(Referentiel, Referentiel.id == Competence.referentiel_id)
                         .order_by(func.lower(Referentiel.nom), Competence.code, Competence.id)):
            if c.id not in deja:
                groupes.setdefault(liste, []).append(c)
    return ([("Déjà dans son passeport", siennes)] if siennes else []) + list(groupes.items())


def repondre_passeport(p, ap: dict, hart, feuille=None):
    return render_template("nouvelle/passeport.html", page=page_passeport(p, ap, hart), feuille=feuille,
                           AIDE_PAGE=AIDE_NOUVELLE["passeport"])


# -------------------------------------------------------------- le bilan

def _ateliers_evalues(du: date, au: date, ateliers) -> list:
    """Ceux où quelqu'un a été évalué sur la période : les autres n'ont rien à montrer."""
    utiles = {i for (i,) in db.session.query(SessionActivite.atelier_id).join(Evaluation, Evaluation.session_id == SessionActivite.id)
              .filter(Evaluation.date_evaluation >= du, Evaluation.date_evaluation <= au).distinct()}
    return [a for a in ateliers if a.id in utiles]


def page_bilan(b, *, secteur, ateliers, atelier) -> dict:
    vus = _ateliers_evalues(b["du"], b["au"], ateliers)
    if atelier and atelier not in vus:
        vus.append(atelier)
    base = {"du": b["du"].isoformat(), "au": b["au"].isoformat(), "secteur": secteur or None}
    p, n = b["progresses"], b["comptes"]
    etapes = [(b["presents"], "personne est venue", "personnes sont venues"),
              (b["evalues"], "a été évaluée", "ont été évaluées"),
              (n, "l'a été deux fois : c'est elle qui compte", "l'ont été deux fois : ce sont elles qui comptent"),
              (p, "a acquis une compétence", "ont acquis une compétence")]
    # Une évaluation hors séance n'a pas de venue : le haut de l'échelle est le plus grand des nombres.
    haut = max(b["presents"], b["evalues"], 1)
    return {
        "onglets": onglets("bilan"), "du": base["du"], "au": base["au"], "secteur": secteur or "",
        "ateliers": [{"nom": "Tous les ateliers", "ici": atelier is None, "lien": url_for(BILAN, **base)}] + [
            {"nom": a.nom, "ici": atelier is not None and a.id == atelier.id, "lien": url_for(BILAN, atelier_id=a.id, **base)} for a in vus],
        "liste_longue": len(vus) > MAX_ATELIERS, "atelier_id": atelier.id if atelier else 0, "choix": vus,
        "titre": (f"{p} personne{'s' if p > 1 else ''} sur {n} {'ont' if p > 1 else 'a'} acquis au moins une nouvelle compétence" if p
                  else "Aucun nouvel acquis constaté sur cette période" if n else "Pas encore de quoi comparer"),
        "plus": f"{b['nb_acquis']} acquis de plus, toutes compétences confondues" if b["nb_acquis"] else "",
        "etapes": [{"nb": nb, "nom": un if nb == 1 else des, "part": round(nb / haut, 3)} for nb, un, des in etapes],
        "ou": atelier.nom if atelier else (secteur or "toutes les activités visibles"),
        "liens": [("Suivi par projet", url_for("pedagogie.pilotage_objectifs")), ("Exporter en CSV", url_for("pedagogie.export_ra_csv")),
                  ("Écran complet", url_for(BILAN, vue="complete", atelier_id=atelier.id if atelier else None, **base))],
    }

