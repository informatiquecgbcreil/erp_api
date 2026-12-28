"""Ce que les personnes savent faire : une échelle, une saisie, un bilan.

Avant ce module, le même chiffre changeait de sens d'un écran à l'autre : la
grille de séance affichait « 2 = réalisé avec aide » quand les bilans
comptaient 2 comme « acquis ». Un acquis mal défini ne prouve rien : tous les
écrans lisent désormais l'échelle ici.

Règles du bilan, fixées avec l'animation :
- une personne ne compte que si une même compétence a été évaluée à deux dates
  différentes au moins (sinon, aucun point de départ à comparer) ;
- un acquis = pas acquis à la première évaluation, acquis à la dernière ;
- les preuves ligne à ligne restent dans l'équipe : dans un petit groupe, une
  date suffit à reconnaître quelqu'un, même sans son nom.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import or_, true

from app.extensions import db
from app.models import (
    Competence,
    Evaluation,
    HartEvaluation,
    ObjectifSuivi,
    PresenceActivite,
    Question,
    Questionnaire,
    QuestionnaireResponseGroup,
    QuestionResponse,
    SessionActivite,
)
from app.questionnaires.saisie import avis_rempli
from app.rbac import can
from app.services.access_scope import seances_du_secteur, sector_filter

#: À partir de ce niveau, la personne sait faire.
ACQUIS = 2

#: ``equipe`` : le mot des écrans et des bilans. ``personne`` : celui de la
#: feuille remise, sans vocabulaire scolaire.
NIVEAUX = [
    {"valeur": 0, "equipe": "Non acquis", "personne": "Je découvre", "aide": "Découvre"},
    {"valeur": 1, "equipe": "En cours", "personne": "J’y arrive avec de l’aide", "aide": "Y arrive avec de l’aide"},
    {"valeur": 2, "equipe": "Acquis", "personne": "Je sais le faire", "aide": "Sait le faire seul"},
    {"valeur": 3, "equipe": "Expert", "personne": "Je peux l’expliquer", "aide": "Peut l’expliquer aux autres"},
]
VALEURS = tuple(n["valeur"] for n in NIVEAUX)

#: À partir de ce barreau de l'échelle de Hart, la participation est effective.
HART_PARTICIPE = 4

#: Sous ce nombre de personnes, même un total peut désigner quelqu'un.
PETIT_GROUPE = 5

INCHANGE = object()


def niveau(valeur) -> dict:
    return NIVEAUX[min(max(int(valeur or 0), 0), 3)]


# ---------------------------------------------------------------------
# Saisie
# ---------------------------------------------------------------------

def poser_evaluation(participant_id, competence_id, etat, *, user_id, session=None,
                     jour=None, commentaire=INCHANGE) -> bool:
    """Enregistre un niveau. Renvoie True s'il s'est passé quelque chose.

    Une évaluation inchangée n'est pas touchée : enregistrer toute la grille
    remplaçait le nom de l'évaluateur de chaque ligne par celui de la dernière
    personne passée, et la preuve « évalué par » devenait fausse.

    Hors séance, une ligne par jour : réécrire la précédente effaçait le point
    de départ, donc la progression.
    """
    if jour is None:
        jour = ((session.rdv_date or session.date_session) if session else None) or date.today()
    q = Evaluation.query.filter_by(participant_id=participant_id, competence_id=competence_id,
                                   session_id=session.id if session else None)
    if session is None:
        q = q.filter(Evaluation.date_evaluation == jour, Evaluation.user_id == user_id)
    ligne = q.order_by(Evaluation.id.desc()).first()
    if ligne is None:
        db.session.add(Evaluation(
            participant_id=participant_id, competence_id=competence_id,
            session_id=session.id if session else None, user_id=user_id, etat=etat,
            date_evaluation=jour, commentaire=None if commentaire is INCHANGE else commentaire))
        return True
    if ligne.etat == etat and (commentaire is INCHANGE or (ligne.commentaire or None) == commentaire):
        return False
    ligne.etat = etat
    if commentaire is not INCHANGE:
        ligne.commentaire = commentaire
    ligne.user_id = user_id
    ligne.date_evaluation = jour
    return True


# ---------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------

def evaluations_visibles():
    """Filtre SQL : évaluations de mes séances, et celles que j'ai posées hors séance."""
    if can("scope:all_secteurs"):
        return true()
    from flask_login import current_user
    return or_(Evaluation.session.has(seances_du_secteur()),
               db.and_(Evaluation.session_id.is_(None), Evaluation.user_id == current_user.id))


def niveaux_avant(session, participant_ids, competence_ids) -> dict:
    """Dernier niveau connu avant cette séance, par (participant, compétence)."""
    if not participant_ids or not competence_ids:
        return {}
    jour = session.rdv_date or session.date_session or date.today()
    lignes = (Evaluation.query
              .filter(Evaluation.participant_id.in_(participant_ids),
                      Evaluation.competence_id.in_(competence_ids),
                      or_(Evaluation.session_id.is_(None), Evaluation.session_id != session.id),
                      Evaluation.date_evaluation <= jour, evaluations_visibles())
              .order_by(Evaluation.date_evaluation.asc(), Evaluation.id.asc()))
    return {(e.participant_id, e.competence_id): e.etat for e in lignes}


def progression_personne(events, niveaux_actuels=None) -> list[dict]:
    """Une ligne par compétence : départ, aujourd'hui, dernière preuve.

    ``niveaux_actuels`` : niveaux relevés par le portail d'exercices, quand il
    va plus loin que l'équipe. Il compte dans « aujourd'hui », signalé.
    """
    par_comp = defaultdict(list)
    for e in events:
        par_comp[e.competence_id].append(e)
    actuels = niveaux_actuels or {}
    comps = {e.competence_id: e.competence for e in events}
    manquantes = set(actuels) - set(comps)
    if manquantes:
        comps.update({c.id: c for c in Competence.query.filter(Competence.id.in_(manquantes))})
    lignes = []
    for cid, comp in comps.items():
        evs = par_comp.get(cid, [])
        observe = evs[-1].etat if evs else None
        actuel = max(observe or 0, actuels.get(cid, 0))
        # Évaluation depuis laquelle la compétence est acquise SANS rechute.
        depuis = None
        for e in evs:
            depuis = (depuis or e) if e.etat >= ACQUIS else None
        lignes.append({
            "competence": comp, "nb": len(evs),
            "depart": evs[0].etat if evs else None, "date_depart": evs[0].date_evaluation if evs else None,
            "actuel": actuel, "par_portail": actuel > (observe if observe is not None else -1),
            "preuve": evs[-1] if evs else None,
            "acquis_le": depuis.date_evaluation if depuis else None, "acquis_par": depuis,
            "nouvel_acquis": bool(evs) and evs[0].etat < ACQUIS <= evs[-1].etat,
        })
    lignes.sort(key=lambda r: (-r["actuel"], (r["competence"].code or "").lower(), r["competence"].id))
    return lignes


def frise(participant, events, notes, hart, *, avec_questionnaires) -> list[dict]:
    """Tout le parcours d'une personne, du plus récent au plus ancien.

    ``interne`` marque ce qui ne sort jamais de l'équipe.
    """
    faits = []

    def ajouter(jour, genre, texte, preuve="", interne=False, detail=""):
        if texte:
            faits.append({"date": jour, "type": genre, "texte": texte, "preuve": preuve,
                          "interne": interne, "detail": detail})

    def nom(user):
        return getattr(user, "nom", None) or ""

    groupes = defaultdict(list)
    for e in events:
        groupes[(e.date_evaluation, e.session_id, e.user_id)].append(e)
    for (jour, _sid, _uid), evs in groupes.items():
        lieu = evs[0].session.atelier.nom if evs[0].session and evs[0].session.atelier else "Hors séance"
        ajouter(jour, "Évaluation",
                " ; ".join(f"{e.competence.nom} : {niveau(e.etat)['equipe'].lower()}" for e in evs),
                ", ".join(x for x in (lieu, nom(evs[0].user)) if x))
        for e in evs:
            if e.commentaire:
                ajouter(jour, "Note d’équipe", e.commentaire, f"Commentaire sur « {e.competence.nom} »", True)

    from app.services.hart import HART_NIVEAUX_DICT
    for h in hart:
        info = HART_NIVEAUX_DICT.get(h.niveau, {})
        ajouter(h.date_evaluation, "Sa place", f"Niveau {h.niveau} : {info.get('habitant', '')}", nom(h.user))
        ajouter(h.date_evaluation, "Sa parole", h.temoignage and f"« {h.temoignage} »", nom(h.user), True)
        ajouter(h.date_evaluation, "Note d’équipe", h.remarque_pro, nom(h.user), True)

    for n in notes:
        parole = n.categorie == "temoignage"
        genre = "La suite" if n.categorie == "suite" else "Sa parole" if parole else (
            "Observation" if n.partage_personne else "Note d’équipe")
        # Un témoignage non partagé reste sa parole, mais pas sur sa feuille.
        ajouter(n.created_at.date() if n.created_at else None, genre,
                f"« {n.contenu.strip('«» ')} »" if parole else n.contenu, nom(n.user), not n.partage_personne)

    for o in (ObjectifSuivi.query.join(SessionActivite, ObjectifSuivi.session_id == SessionActivite.id)
              .filter(ObjectifSuivi.participant_id == participant.id, seances_du_secteur())):
        etat = ("non atteint", "en progression", "atteint", "dépassé")[min(max(o.etat or 0, 0), 3)]
        ajouter(o.date_saisie, "Observation", f"{o.objectif.titre if o.objectif else 'Objectif'} : {etat}", nom(o.user))
        ajouter(o.date_saisie, "Note d’équipe", o.commentaire, nom(o.user), True)

    if avec_questionnaires:
        groupes_q = (QuestionnaireResponseGroup.query
                     .filter(QuestionnaireResponseGroup.participant_id == participant.id,
                             avis_rempli(), sector_filter(QuestionnaireResponseGroup.secteur)).all())
        notes_q = defaultdict(list)
        if groupes_q:
            for r, q in (db.session.query(QuestionResponse, Question)
                         .join(Question, QuestionResponse.question_id == Question.id)
                         .filter(QuestionResponse.response_group_id.in_([g.id for g in groupes_q]),
                                 Question.kind == "scale", QuestionResponse.value_number.isnot(None))
                         .order_by(Question.position, Question.id)):
                notes_q[r.response_group_id].append(f"{q.label} : {r.value_number:g} sur 5")
        for g in groupes_q:
            ajouter(g.created_at.date() if g.created_at else None, "Questionnaire",
                    g.questionnaire.nom, g.questionnaire.type_label, detail=" ; ".join(notes_q[g.id]))

    faits.sort(key=lambda f: f["date"] or date.min, reverse=True)
    return faits


# ---------------------------------------------------------------------
# Bilan
# ---------------------------------------------------------------------

def _premier_et_dernier(lignes, jour):
    """Première et dernière lignes si elles ont deux dates différentes, sinon None."""
    if len(lignes) > 1 and jour(lignes[0]) != jour(lignes[-1]):
        return lignes[0], lignes[-1]
    return None


def _ressentis(pids, du, au) -> list[dict]:
    """Réponses « avant » puis « après » à la même question, par les mêmes personnes."""
    if not pids:
        return []
    paires = defaultdict(lambda: {"avant": {}, "apres": {}})
    libelles = {}
    lignes = (db.session.query(QuestionnaireResponseGroup.participant_id, Questionnaire.type_questionnaire,
                               Question.label, QuestionResponse.value_number)
              .join(Questionnaire, QuestionnaireResponseGroup.questionnaire_id == Questionnaire.id)
              .join(QuestionResponse, QuestionResponse.response_group_id == QuestionnaireResponseGroup.id)
              .join(Question, QuestionResponse.question_id == Question.id)
              .filter(QuestionnaireResponseGroup.participant_id.in_(pids),
                      Questionnaire.type_questionnaire.in_(("avant", "apres")),
                      Question.kind == "scale", QuestionResponse.value_number.isnot(None),
                      QuestionnaireResponseGroup.created_at >= datetime.combine(du, time.min),
                      QuestionnaireResponseGroup.created_at < datetime.combine(au + timedelta(days=1), time.min),
                      sector_filter(QuestionnaireResponseGroup.secteur))
              .order_by(QuestionnaireResponseGroup.created_at, QuestionnaireResponseGroup.id))
    for pid, genre, label, valeur in lignes:
        cle = " ".join((label or "").split()).casefold()
        libelles.setdefault(cle, label)
        if genre == "avant":
            paires[cle]["avant"].setdefault(pid, valeur)   # la première réponse « avant »
        else:
            paires[cle]["apres"][pid] = valeur             # la dernière réponse « après »
    resultat = []
    for cle, p in paires.items():
        communs = p["avant"].keys() & p["apres"].keys()
        if communs:
            resultat.append({"label": libelles[cle], "nb": len(communs),
                             "avant": round(sum(p["avant"][i] for i in communs) / len(communs), 1),
                             "apres": round(sum(p["apres"][i] for i in communs) / len(communs), 1)})
    return sorted(resultat, key=lambda r: (-r["nb"], r["label"]))


def _seances_du_bilan(secteur, atelier_id):
    filtres = [SessionActivite.is_deleted.is_(False), seances_du_secteur()]
    if secteur:
        filtres.append(SessionActivite.secteur == secteur)
    if atelier_id:
        filtres.append(SessionActivite.atelier_id == atelier_id)
    return db.and_(*filtres)


def bilan(du: date, au: date, *, secteur=None, atelier_id=None, avec_questionnaires=False) -> dict:
    """Progression entre la première et la dernière évaluation de la période."""
    from app.services.presences_comptees import date_seance, seance_tenue, venue_reelle

    seances = _seances_du_bilan(secteur, atelier_id)
    portee = Evaluation.session.has(seances)
    if not (secteur or atelier_id):
        # Une évaluation hors séance n'a ni secteur ni atelier : elle ne peut
        # entrer que dans un bilan qui n'en choisit aucun.
        portee = or_(portee, db.and_(Evaluation.session_id.is_(None), evaluations_visibles()))
    lignes = (Evaluation.query.filter(Evaluation.date_evaluation >= du, Evaluation.date_evaluation <= au, portee)
              .order_by(Evaluation.date_evaluation, Evaluation.id).all())

    par_paire = defaultdict(list)
    for e in lignes:
        par_paire[(e.participant_id, e.competence_id)].append(e)
    comparees = {cle: bornes for cle, evs in par_paire.items()
                 if (bornes := _premier_et_dernier(evs, lambda e: e.date_evaluation))}
    evalues = {pid for pid, _ in par_paire}
    comptes = {pid for pid, _ in comparees}
    numero = {pid: i for i, pid in enumerate(sorted(comptes), 1)}

    par_comp, preuves, progresses = {}, [], set()
    for (pid, cid), (debut, fin) in comparees.items():
        c = par_comp.setdefault(cid, {"competence": debut.competence, "nb": 0, "depart": 0, "fin": 0,
                                      "gardes": 0, "acquis": 0, "perdus": 0})
        avant, apres = debut.etat >= ACQUIS, fin.etat >= ACQUIS
        c["nb"] += 1
        c["depart"] += avant
        c["fin"] += apres
        c["gardes"] += avant and apres
        c["acquis"] += apres and not avant
        c["perdus"] += avant and not apres
        if apres and not avant:
            progresses.add(pid)
            preuves.append({"numero": numero[pid], "debut": debut, "fin": fin})
    competences = sorted(par_comp.values(), key=lambda c: (-c["acquis"], -c["fin"], c["competence"].nom or ""))
    preuves.sort(key=lambda p: (p["numero"], p["fin"].date_evaluation, p["fin"].id))

    par_hart = defaultdict(list)
    if comptes:
        for h in (HartEvaluation.query.filter(HartEvaluation.participant_id.in_(comptes),
                                              HartEvaluation.date_evaluation >= du,
                                              HartEvaluation.date_evaluation <= au)
                  .order_by(HartEvaluation.date_evaluation, HartEvaluation.id)):
            par_hart[h.participant_id].append(h)
    places = [b for hs in par_hart.values() if (b := _premier_et_dernier(hs, lambda h: h.date_evaluation))]

    presents = (db.session.query(db.func.count(db.distinct(PresenceActivite.participant_id)))
                .join(SessionActivite, PresenceActivite.session_id == SessionActivite.id)
                .filter(seances, venue_reelle(), seance_tenue(),
                        date_seance() >= du, date_seance() <= au).scalar() or 0)
    ressentis = _ressentis(comptes, du, au) if avec_questionnaires else []
    effectifs = [len(comptes), len(places), *(c["nb"] for c in competences), *(r["nb"] for r in ressentis)]
    return {
        "du": du, "au": au, "presents": presents, "evalues": len(evalues), "comptes": len(comptes),
        "une_seule_fois": len(evalues - comptes), "progresses": len(progresses),
        "nb_acquis": len(preuves), "competences": competences, "preuves": preuves,
        "place": {"nb": len(places), "depart": sum(d.niveau >= HART_PARTICIPE for d, _ in places),
                  "fin": sum(f.niveau >= HART_PARTICIPE for _, f in places)} if places else None,
        "ressentis": ressentis,
        # Un groupe de douze peut cacher une ligne « 0 → 1 sur 1 » : chaque
        # chiffre montré est vérifié, pas seulement le total.
        "petit_groupe": any(0 < n < PETIT_GROUPE for n in effectifs),
    }


def paragraphe(b: dict) -> str:
    """Le texte à coller dans un rapport : des totaux, jamais une personne."""
    def s(n):
        return "s" if n > 1 else ""

    def ont(n):
        return "ont" if n > 1 else "a"

    n = b["comptes"]
    if not n:
        return ""
    texte = (f"Du {b['du']:%d/%m/%Y} au {b['au']:%d/%m/%Y}, {n} personne{s(n)} {ont(n)} été évaluée{s(n)} "
             "à deux dates différentes au moins sur une même compétence.")
    p = b["progresses"]
    if not p:
        return texte + " Aucun nouvel acquis n’a été constaté sur cette période."
    texte += f" {p} {ont(p)} acquis au moins une nouvelle compétence."
    phare = b["competences"][0]
    texte += (f" Sur la compétence « {phare['competence'].nom} », {phare['fin']} personne{s(phare['fin'])} "
              f"sur {phare['nb']} {'savent' if phare['fin'] > 1 else 'sait'} désormais faire, "
              f"contre {phare['depart'] or 'aucune'} au départ.")
    return texte
