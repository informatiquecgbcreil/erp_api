"""L'appel : une ligne par personne, un appui pour « présent ».

Même adresse que la feuille d'émargement habituelle. Celle-ci reste ouverte
avec ``?vue=complete`` : matériel, modules, signatures à distance, documents,
bilan de séance. Tout ce qui s'enregistre passe par ``app/services/pointage``,
comme sur la feuille habituelle.
"""
from __future__ import annotations

import re
from datetime import date

from flask import request, url_for
from sqlalchemy import func

from app.extensions import db
from app.models import ORIGINES_A_VALIDER, Participant, PresenceActivite, SessionActivite
from app.nouvelle_interface import active
from app.nouvelle_interface.accueil import _fiche_seance, _salles, _sans_casser, jour_en_toutes_lettres
from app.rbac import can
from app.services.presences_comptees import VENUES_REELLES, date_seance, seance_tenue, venue_reelle

FEUILLE = "activite.emargement"
#: Les habitués proposés : venus à l'une des dernières séances de l'atelier.
SEANCES_RECENTES = 5
MAX_HABITUES = 40
MAX_TROUVES = 12
MOTS_ETAT = {"present": "Présent", "retard": "En retard", "absent_excuse": "Excusé"}


def demande() -> bool:
    """La feuille doit-elle s'afficher en version « appel » ?"""
    return active() and request.args.get("vue") != "complete"


#: Les écrans complets qui se rechargent après chaque geste, et la fin de leur adresse.
ECRANS_COMPLETS = {FEUILLE: r"/emargement\?", "activite.sessions": r"/sessions\?",
                   "salles.planning": r"/planning\?", "salles.reservations": r"/reservations\?",
                   "activite.evaluation_batch": r"/evaluation_batch\?", "pedagogie.participant_passeport": r"/passeport\?",
                   "questionnaires.edit": r"/edit\?",
                   "main.subventions_list": r"/subventions\?", "main.subvention_pilotage": r"/pilotage\?",
                   "budget.depenses_list": r"/depenses\?", "budget.depense_new": r"/depense/nouvelle\?",
                   "projets.projets_list": r"/projets\?", "projets.projets_edit": r"/projets/\d+\?",
                   "salaries.mes_recuperations": r"/recuperations\?", "salaries.mes_frais_km": r"/frais-km\?",
                   "salaries.equipe_recuperations": r"/equipe/recuperations\?", "main.rh": r"/rh\?",
                   "partenaires.index": r"/partenaires/\?", "partenaires.orientations": r"/orientations\?",
                   "main.benevolat": r"/benevolat\?", "main.hub_bilans": r"/bilans-hub\?",
                   "admin.users": r"/admin/users\?", "admin.droits": r"/admin/droits\?", "admin.instance_settings": r"/admin/instance\?",
                   "admin.sauvegardes": r"/admin/sauvegardes\?", "admin.notifications": r"/admin/notifications\?",
                   "admin.journal_audit": r"/admin/journal\?"}


def garder_la_feuille_complete(endpoint, values) -> None:
    """Qui travaille sur la feuille complète y revient après chaque enregistrement.

    Une trentaine de liens et de redirections y mènent : la règle est posée ici
    une fois, plutôt que recopiée dans chacun.
    """
    bout = ECRANS_COMPLETS.get(endpoint)
    if not bout or "vue" in values or not request:
        return
    ici = request.endpoint == endpoint and request.args.get("vue") == "complete"
    # Un formulaire de la feuille (kiosque, documents, signature à distance…)
    # envoyé à une autre adresse. Les liens simples, eux, ouvrent l'appel.
    apres = request.method == "POST" and re.search(bout, request.referrer or "") \
        and "vue=complete" in request.referrer
    if ici or apres:
        values["vue"] = "complete"


def nom_de(p) -> str:
    return " ".join(m for m in ((p.prenom or "").strip(), (p.nom or "").strip()) if m) or "Sans nom"


def _jour(s) -> date | None:
    return s.rdv_date or s.date_session


def _venues(s, ids) -> dict[int, int]:
    """Combien de fois chaque personne est déjà venue à cet atelier, avant cette séance."""
    if not ids:
        return {}
    q = (db.session.query(PresenceActivite.participant_id, func.count(PresenceActivite.id))
         .join(SessionActivite, SessionActivite.id == PresenceActivite.session_id)
         .filter(PresenceActivite.participant_id.in_(ids), venue_reelle(), seance_tenue(),
                 SessionActivite.atelier_id == s.atelier_id, SessionActivite.id != s.id,
                 SessionActivite.is_deleted.is_(False)))
    if _jour(s):
        q = q.filter(date_seance() <= _jour(s))
    return dict(q.group_by(PresenceActivite.participant_id).all())


def _habitues(s, deja: set[int]) -> list[Participant]:
    """Venus récemment, sans être inscrits. Sans eux, un atelier en accueil libre
    ouvrirait une feuille vide à chaque séance."""
    if s.session_type != "COLLECTIF":
        return []
    q = (db.session.query(SessionActivite.id)
         .filter(SessionActivite.atelier_id == s.atelier_id, SessionActivite.id != s.id,
                 SessionActivite.is_deleted.is_(False), seance_tenue(),
                 SessionActivite.presences.any(PresenceActivite.presence_type.in_(VENUES_REELLES))))
    if _jour(s):
        q = q.filter(date_seance() <= _jour(s))
    recentes = [i for (i,) in q.order_by(date_seance().desc(), SessionActivite.id.desc()).limit(SEANCES_RECENTES)]
    if not recentes:
        return []
    ids = {i for (i,) in db.session.query(PresenceActivite.participant_id)
           .filter(PresenceActivite.session_id.in_(recentes), venue_reelle())} - deja
    if not ids:
        return []
    return (Participant.query.filter(Participant.id.in_(ids), ~Participant.nom.like("ANONYME%"))
            .order_by(func.lower(Participant.prenom), func.lower(Participant.nom)).limit(MAX_HABITUES).all())


def _ligne(p, presence, venues: int, situation: dict | None, attendu: bool = True, contact: dict | None = None,
           enfant: dict | None = None) -> dict:
    etat = (presence.presence_type or "present") if presence else ""
    a_confirmer = bool(presence and presence.origine in ORIGINES_A_VALIDER)
    reglement = (situation or {}).get("reglement") or {}
    return {
        "id": p.id, "nom": nom_de(p), "etat": etat, "a_confirmer": a_confirmer,
        "mot": "À confirmer" if a_confirmer else MOTS_ETAT.get(etat, "À noter" if attendu else ""),
        "la": etat in VENUES_REELLES,
        "info": f"{venues} séance{'s' if venues > 1 else ''}" if venues else "Première fois",
        "signee": bool(presence and presence.signature_path),
        "motif": ((presence.motif_autre or presence.motif) if presence else None) or "",
        "inscription": {"inscrit": "Inscription à l'atelier faite", "attente": "Sur la liste d'attente"}.get(
            (situation or {}).get("atelier"), "Pas d'inscription à l'atelier"),
        "bulletin": bool((situation or {}).get("bulletin")),
        "telephone": (contact or {}).get("telephone", ""), "appeler": (contact or {}).get("appeler", ""),
        "image": p.droit_image_statut or "non_renseigne", "sans_photo": p.droit_image_statut == "refuse",
        "reglement": reglement.get("libelle") or "", "annee": (situation or {}).get("libelle_annee") or "",
        "enfant": enfant,
    }


def _photos(gens: list[dict]) -> str:
    """Se taire n'est pas accepter : les sans-réponse se comptent à part des refus."""
    refus, muets = (sum(g["image"] == etat for g in gens) for etat in ("refuse", "non_renseigne"))
    if not gens:
        return ""
    if not refus and not muets:
        return "Photos : tout le monde a donné son accord."
    morceaux = [f"{refus} refus"] if refus else []
    if muets:
        morceaux.append(f"{muets} sans réponse")
    return f"Photos : {', '.join(morceaux)}." + (" Sans réponse, demandez avant de photographier." if muets else "")


def feuille(s) -> dict:
    """La liste et le compteur : ce qui change à chaque appui."""
    from app.nouvelle_interface import mineurs
    from app.nouvelle_interface.coups_de_pouce import contacts
    from app.services.emargement import situations
    from app.services.inscriptions import attendus_session

    presences = {pr.participant_id: pr for pr in PresenceActivite.query.filter_by(session_id=s.id)}
    attendus = {i.participant_id for i in attendus_session(s)}
    # En une fois : une fiche par requête, à chaque appui, se sentirait sur la tablette.
    personnes = {p.id: p for p in Participant.query.filter(Participant.id.in_(attendus | set(presences)))}
    habitues = _habitues(s, set(personnes)) if can("emargement:edit") else []
    ids = set(personnes) | {p.id for p in habitues}
    venues, etats, joindre = _venues(s, ids), situations(s, ids), _sans_casser(lambda: contacts(ids), {})

    enfants = _sans_casser(lambda: mineurs.pour_appel(s, [*personnes.values(), *habitues], _jour(s)), {})

    def lignes(liste, attendu=True):
        return [_ligne(p, presences.get(p.id), venues.get(p.id, 0), etats.get(p.id), attendu,
                       joindre.get(p.id), enfants.get(p.id)) for p in liste]

    gens = lignes(sorted(personnes.values(), key=lambda p: nom_de(p).lower()))
    la = sum(g["la"] for g in gens)
    excuses = sum(g["etat"] == "absent_excuse" for g in gens)
    reste = sum(not g["etat"] for g in gens)
    a_confirmer = sum(g["a_confirmer"] for g in gens)
    if not gens:
        reste_texte = "Personne n'est encore noté"
    elif a_confirmer:
        reste_texte = f"{a_confirmer} arrivée{'s' if a_confirmer > 1 else ''} à confirmer"
    elif reste:
        reste_texte = f"Encore {reste} à noter"
    else:
        reste_texte = "Tout est noté"
    return {
        "gens": gens, "habitues": lignes(habitues, attendu=False), "la": la, "excuses": excuses, "reste": reste,
        "total": len(gens) if attendus else 0, "a_confirmer": a_confirmer, "reste_texte": reste_texte,
        "photos": _photos(gens), "sortie": mineurs.sortie(s, gens) if enfants else None,
        "part_la": round(la / len(gens) * 100, 1) if gens else 0,
        "part_excuses": round(excuses / len(gens) * 100, 1) if gens else 0,
    }


def _evaluations_dues(s) -> int:
    from app.services.hart import evaluations_dues_pour_session
    return len(evaluations_dues_pour_session(s))


def page(s) -> dict:
    """Le cadre autour de la liste : titre, retour, ce qui se fait après l'appel."""
    fiche = _fiche_seance(s, set(), _salles([s]))
    jour = _jour(s)
    morceaux = [jour_en_toutes_lettres(jour).capitalize() if jour else "", fiche["horaire"], fiche["salle"]]
    complete = url_for(FEUILLE, session_id=s.id, vue="complete")
    suites = []
    if can("emargement:edit"):
        suites.append(("Écrire le bilan de la séance", complete + "#bilan-seance"))
        dues = _sans_casser(lambda: _evaluations_dues(s), 0)
        if dues:
            suites.append((f"Situer {dues} personne{'s' if dues > 1 else ''} sur l'échelle de participation",
                           complete + "#hart-dues"))
    if can("pedagogie:edit"):
        suites.append(("Évaluer le groupe", url_for("activite.evaluation_batch", session_id=s.id)))
    if s.session_type == "COLLECTIF":
        suites.append(("Imprimer la feuille", complete + "#documents-seance"))
    suites.append(("Feuille à remplir au stylo", url_for("nouvelle.appel_papier", session_id=s.id)))
    if can("participants:view"):
        suites.append(("Écrire un courriel au groupe", url_for("nouvelle.atelier_courriels", atelier_id=s.atelier_id)))
    if can("ateliers:edit"):
        suites.append(("Changer la date, l'heure ou la salle", url_for("activite.session_edit_schedule", session_id=s.id)))
    suites.append(("Feuille complète : matériel, modules, signature à distance", complete))
    aujourd_hui = jour == date.today()
    return {
        "id": s.id, "nom": s.atelier.nom, "phrase": ", ".join(m for m in morceaux if m), "complete": complete,
        "annulee": (s.statut or "").strip().lower() == "annulee", "a_venir": bool(jour and jour > date.today()),
        "peut_noter": can("emargement:edit"), "suites": suites,
        "retour": url_for("nouvelle.accueil") if aujourd_hui and can("dashboard:view") else url_for("nouvelle.seances"),
        "retour_nom": "Retour à ma journée" if aujourd_hui and can("dashboard:view") else "Retour aux séances",
    }


# ------------------------------------------------------- quelqu'un en plus

def chercher(s, texte: str) -> dict:
    """Les personnes trouvées, et de quoi créer une fiche au même endroit."""
    from app.services.recherche_texte import filtre_personnes

    texte = " ".join((texte or "").split())[:80]
    if len(texte) < 2:
        return {"q": texte, "trouves": [], "encore": False, "saisie": {}}
    trouves = (filtre_personnes(Participant.query, texte)
               .filter(~Participant.nom.like("ANONYME%"))
               .order_by(func.lower(Participant.prenom), func.lower(Participant.nom)).limit(MAX_TROUVES + 1).all())
    prenom, _, nom = texte.partition(" ")
    lettres = not any(c.isdigit() for c in texte)
    return {"q": texte, "trouves": resumer(s, trouves[:MAX_TROUVES]), "encore": len(trouves) > MAX_TROUVES,
            "saisie": {"prenom": prenom[:1].upper() + prenom[1:], "nom": nom[:1].upper() + nom[1:]} if lettres else {}}


def resumer(s, personnes) -> list[dict]:
    """De quoi reconnaître quelqu'un sans ouvrir sa fiche : année et ville, rien de plus."""
    etats = dict(db.session.query(PresenceActivite.participant_id, PresenceActivite.presence_type)
                 .filter(PresenceActivite.session_id == s.id,
                         PresenceActivite.participant_id.in_([p.id for p in personnes]))) if personnes else {}
    return [{"id": p.id, "nom": nom_de(p), "note": MOTS_ETAT.get(etats.get(p.id), ""),
             "detail": ", ".join(m for m in (
                 f"Année de naissance : {p.date_naissance.year if p.date_naissance else p.annee_naissance}"
                 if p.date_naissance or p.annee_naissance else "", p.ville or "") if m)} for p in personnes]
