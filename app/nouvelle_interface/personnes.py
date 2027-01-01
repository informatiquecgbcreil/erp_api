"""Les personnes : chercher, reconnaître, compléter.

Mêmes adresses que l'annuaire, la synthèse et la création habituels. Ceux-ci
restent ouverts avec ``?vue=complete`` : filtres, exports, règlements, famille,
questionnaires, notes. Les portes sont les leurs (``app/participants/routes``) :
une fiche fermée là-bas l'est aussi ici.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date
from urllib.parse import urlsplit

from flask import request, url_for
from sqlalchemy import func, true

from app.extensions import db
from app.services.recherche_texte import objets_du_meme_nom
from app.models import AtelierActivite, InscriptionActivite, Participant, PresenceActivite, Quartier, SessionActivite
from app.nouvelle_interface import active
from app.nouvelle_interface.accueil import _fiche_seance, _salles, _sans_casser, _seances, jour_en_toutes_lettres, jour_mois
from app.nouvelle_interface.appel import MOTS_ETAT, nom_de
from app.rbac import can
from app.services.access_scope import own_sector, participant_allowed, participant_filter, seances_du_secteur
from app.services.mineurs import mineur
from app.services.poste_travail import MOIS_FR
from app.services.presences_comptees import VENUES_REELLES, date_seance, seance_tenue, venue_reelle

LISTE, FICHE, AJOUT = "participants.list_participants", "participants.synthese_participant", "participants.new_participant"
MAX_RECENTES, MAX_TROUVEES, MAX_AILLEURS = 20, 30, 10
MAX_DERNIERES = 5
#: Au-delà, la liste des séances à venir ne se lit plus dans un menu déroulant.
MAX_SEANCES_A_CHOISIR = 40
JOURS_POUR_S_INSCRIRE = 60


# ------------------------------------------------------- quelle version ?

def liste_demandee() -> bool:
    """La recherche simple, sauf si le lien porte un filtre qu'elle ne connaît pas
    (un quartier, une tranche d'âge du tableau de bord…)."""
    return active() and not any(v.strip() for cle, v in request.args.items() if cle not in ("q", "embed"))


def fiche_demandee() -> bool:
    # « q_famille » : la recherche d'un parent, propre à la fiche complète.
    return active() and request.args.get("vue") != "complete" and "q_famille" not in request.args


def ajout_demande() -> bool:
    return active() and request.args.get("vue") != "complete"


def garder_la_fiche_complete(reponse):
    """Après un règlement ou un ajout à la famille, on revient sur la fiche complète.

    Posé sur la réponse, pas sur ``url_for`` : l'adresse de la fiche est aussi
    enregistrée dans les relances, qui se cherchent par adresse exacte.
    """
    if request.method != "POST" or reponse.status_code not in (302, 303) or not request.referrer:
        return reponse
    avant, vers = urlsplit(request.referrer), urlsplit(reponse.location or "")
    if (avant.path == vers.path and re.fullmatch(r".*/participants/\d+/synthese", vers.path)
            and ("vue=complete" in avant.query or "q_famille=" in avant.query) and "vue=" not in vers.query and active()):
        suite = f"{vers.query}&vue=complete" if vers.query else "vue=complete"
        reponse.location = vers._replace(query=suite).geturl()
    return reponse


# --------------------------------------------------------------- portée

def _tout_voir() -> bool:
    from app.participants.routes import _is_global_role
    return bool(_is_global_role())


def peut_ouvrir(p) -> bool:
    from app.participants.routes import _can_read_participant, _can_see_participant
    return bool(_can_read_participant(p) and _can_see_participant(p))


def peut_modifier(p) -> bool:
    from app.participants.routes import _can_edit_participant
    return bool(_can_edit_participant(p))


def _ouvrables():
    """Les numéros des fiches que ``peut_ouvrir`` accepterait.

    Une sous-requête à part : posé tel quel sur une requête qui lit déjà les
    présences, ``participant_filter`` se confondrait avec elle.
    """
    return db.select(Participant.id).where(true() if _tout_voir() else participant_filter()).correlate(None)


def _mes_seances():
    """Atelier intersecteur compris : l'animateur y fait l'appel, il doit y retrouver les venues."""
    return true() if _tout_voir() else seances_du_secteur()


def _venues(*colonnes):
    """Venues réelles à des séances tenues : la même définition que les statistiques."""
    return (db.session.query(*colonnes).select_from(PresenceActivite)
            .join(SessionActivite, SessionActivite.id == PresenceActivite.session_id)
            .join(AtelierActivite, AtelierActivite.id == SessionActivite.atelier_id)
            .filter(venue_reelle(), seance_tenue(), date_seance().isnot(None), SessionActivite.is_deleted.is_(False),
                    AtelierActivite.is_deleted.is_(False), _mes_seances()))


# ----------------------------------------------------------------- mots

def dire_jour(jour: date, aujourd_hui: date | None = None) -> str:
    aujourd_hui = aujourd_hui or date.today()
    ecart = (aujourd_hui - jour).days
    if ecart == 0:
        return "aujourd'hui"
    if ecart == 1:
        return "hier"
    return jour_mois(jour) + (f" {jour.year}" if jour.year != aujourd_hui.year else "")


def _age(p) -> str:
    if p.date_naissance:
        ans = p.age_au()
        if ans is not None and ans > 0:
            return f"{ans} an{'s' if ans > 1 else ''}"
        return "moins d'un an" if ans == 0 else ""
    return f"année de naissance : {p.annee_naissance}" if p.annee_naissance else ""


def _lieu(p) -> str:
    if p.quartier:
        return f"{p.quartier.nom} ({p.quartier.ville})" if p.quartier.ville else p.quartier.nom
    return p.ville or ""


def _majuscule(texte: str) -> str:
    return texte[:1].upper() + texte[1:]


# ---------------------------------------------------------- la recherche

def _lignes(personnes) -> list[dict]:
    ids = [p.id for p in personnes]
    dernieres = dict(_venues(PresenceActivite.participant_id, func.max(date_seance()))
                     .filter(PresenceActivite.participant_id.in_(ids)).group_by(PresenceActivite.participant_id)) if ids else {}
    return [{"id": p.id, "nom": nom_de(p), "detail": _majuscule(", ".join(m for m in (_age(p), _lieu(p)) if m)),
             "venue": f"Dernière venue : {dire_jour(dernieres[p.id])}" if p.id in dernieres else "Aucune venue notée",
             "lien": url_for(FICHE, participant_id=p.id)} for p in personnes]


def _reconnaitre(personnes) -> list[dict]:
    """Une fiche qu'on ne peut pas ouvrir : de quoi reconnaître la personne, sans ses coordonnées."""
    return [{"id": p.id, "nom": nom_de(p), "secteur": p.created_secteur or "",
             "detail": ", ".join(m for m in (
                 f"Année de naissance : {p.date_naissance.year if p.date_naissance else p.annee_naissance}"
                 if p.date_naissance or p.annee_naissance else "", p.ville or "") if m),
             "lien": url_for(FICHE, participant_id=p.id) if peut_ouvrir(p) else ""} for p in personnes]


def _recentes() -> list[Participant]:
    derniere = func.max(date_seance())
    ids = [i for (i, _jour) in _venues(PresenceActivite.participant_id, derniere)
           .join(Participant, Participant.id == PresenceActivite.participant_id)
           .filter(Participant.id.in_(_ouvrables()), ~Participant.nom.like("ANONYME%"))
           .group_by(PresenceActivite.participant_id).order_by(derniere.desc(), PresenceActivite.participant_id.desc())
           .limit(MAX_RECENTES)]
    fiches = {p.id: p for p in Participant.query.filter(Participant.id.in_(ids))} if ids else {}
    return [fiches[i] for i in ids]


def chercher(texte: str) -> dict:
    from app.services.recherche_texte import filtre_personnes

    texte = " ".join((texte or "").split())[:80]
    suite = {"q": texte, "peut_ajouter": can("participants:edit"), "ailleurs": [], "encore": False, "ajout": {}}
    # Une seule lettre, ou des signes sans lettre ni chiffre (« % ») : rien à chercher.
    if len(texte) < 2 or not any(c.isalnum() for c in texte):
        return {**suite, "gens": _lignes(_recentes()), "recentes": True}
    base = (filtre_personnes(Participant.query, texte, email=True).filter(~Participant.nom.like("ANONYME%"))
            .order_by(func.lower(Participant.prenom), func.lower(Participant.nom), Participant.id))
    trouvees = base.filter(Participant.id.in_(_ouvrables())).limit(MAX_TROUVEES + 1).all()
    if not _tout_voir():
        # La personne existe peut-être dans un autre secteur : le dire évite une fiche en double.
        # « Pas dans la liste », et non « NON filtre » : une fiche sans secteur y échapperait.
        suite["ailleurs"] = _reconnaitre(base.filter(Participant.id.notin_(_ouvrables())).limit(MAX_AILLEURS).all())
    if not any(c.isdigit() or c == "@" for c in texte):
        prenom, _, nom = texte.partition(" ")
        suite["ajout"] = {"prenom": _majuscule(prenom), "nom": _majuscule(nom)}
    return {**suite, "gens": _lignes(trouvees[:MAX_TROUVEES]), "encore": len(trouvees) > MAX_TROUVEES, "recentes": False}


def retrouver(texte: str) -> list[Participant]:
    """Les fiches qui portent exactement ce prénom et ce nom, parmi celles qu'on peut
    utiliser (``require_participant``). Sans accents, sans majuscules, dans les deux sens."""
    from app.services.recherche_texte import filtre_personnes, normaliser_saisie

    texte = " ".join((texte or "").split())[:180]
    if len(texte) < 3:
        return []
    cherche = " ".join(normaliser_saisie(texte).split())
    trouvees = filtre_personnes(Participant.query, texte).filter(participant_filter(valide=True), ~Participant.nom.like("ANONYME%")).limit(200)
    return [p for p in trouvees if cherche in {" ".join(normaliser_saisie(f"{a or ''} {b or ''}").split())
                                               for a, b in ((p.prenom, p.nom), (p.nom, p.prenom))}]


def page_liste() -> dict:
    return {
        "recherche": chercher(request.args.get("q") or ""),
        "sans_secteur": not _tout_voir() and not own_sector(),
        "peut_ajouter": can("participants:edit"),
    }


# -------------------------------------------------------------- la fiche

def _parcours(p) -> dict:
    """Combien, depuis quand, où, à quel rythme : tout vient d'une seule lecture."""
    aujourd_hui = date.today()
    lignes = (db.session.query(date_seance(), PresenceActivite.presence_type, AtelierActivite.nom)
              .select_from(PresenceActivite)
              .join(SessionActivite, SessionActivite.id == PresenceActivite.session_id)
              .join(AtelierActivite, AtelierActivite.id == SessionActivite.atelier_id)
              .filter(PresenceActivite.participant_id == p.id, seance_tenue(), date_seance().isnot(None),
                      SessionActivite.is_deleted.is_(False), AtelierActivite.is_deleted.is_(False), _mes_seances())
              .order_by(date_seance().desc(), SessionActivite.id.desc()).all())
    venues = [(jour, nom) for jour, etat, nom in lignes if (etat or "present") in VENUES_REELLES]
    ateliers = {}
    for jour, nom in venues:  # du plus récent au plus ancien : la première date vue est la dernière venue
        a = ateliers.setdefault(nom, {"nom": nom, "nb": 0, "derniere": dire_jour(jour, aujourd_hui)})
        a["nb"] += 1
    phrase = "Aucune venue notée." if _tout_voir() else "Aucune venue notée dans vos séances."
    if venues:
        n, (dernier, ou) = len(venues), venues[0]
        phrase = f"{n} venues depuis le {_date_entiere(venues[-1][0])}." if n > 1 else "Une seule venue."
        phrase += f" La dernière : {dire_jour(dernier, aujourd_hui)}, {ou}."
    return {
        "nb": len(venues), "phrase": phrase, "mois": _par_mois([j for j, _ in venues], aujourd_hui),
        "ateliers": sorted(ateliers.values(), key=lambda a: -a["nb"]),
        "dernieres": [{"jour": _majuscule(jour_en_toutes_lettres(jour)) + (f" {jour.year}" if jour.year != aujourd_hui.year else ""),
                       "nom": nom, "etat": "" if (etat or "present") == "present" else MOTS_ETAT.get(etat, "")}
                      for jour, etat, nom in lignes[:MAX_DERNIERES]],
        "plus": max(0, len(lignes) - MAX_DERNIERES),
    }


def _date_entiere(jour: date) -> str:
    return f"{jour_mois(jour)} {jour.year}"


def _par_mois(jours: list[date], aujourd_hui: date) -> dict | None:
    """Douze mois de venues. Sans aucune venue sur la période, pas de graphique vide."""
    par_mois = Counter((j.year, j.month) for j in jours)
    rang = aujourd_hui.year * 12 + aujourd_hui.month - 1
    mois = [divmod(r, 12) for r in range(rang - 11, rang + 1)]
    barres = [{"court": MOIS_FR[m][:1].upper(), "nom": f"{MOIS_FR[m]} {a}", "nb": par_mois[(a, m + 1)]} for a, m in mois]
    haut = max(b["nb"] for b in barres)
    if not haut:
        return None
    for b in barres:
        b["part"] = round(b["nb"] / haut, 3)
    actifs = sum(1 for b in barres if b["nb"])
    return {"barres": barres, "total": sum(b["nb"] for b in barres), "actifs": actifs,
            "phrase": f"Sur douze mois : {sum(b['nb'] for b in barres)} venue{'s' if sum(b['nb'] for b in barres) > 1 else ''}, "
                      f"réparties sur {actifs} mois."}


def _acquis(p) -> dict | None:
    """Les acquis du passeport, si cette personne peut l'ouvrir."""
    from app.pedagogie.services import participant_timeline
    from app.services.acquis import ACQUIS, progression_personne

    if not can("pedagogie:view") or not participant_allowed(p, valide=True):
        return None
    _p, evaluations, niveaux = participant_timeline(p.id)
    lignes = progression_personne(evaluations, niveaux)
    return {"sait": [ligne["competence"].nom for ligne in lignes if ligne["actuel"] >= ACQUIS],
            "en_cours": [ligne["competence"].nom for ligne in lignes if ligne["actuel"] == 1],
            "lien": url_for("pedagogie.participant_passeport", participant_id=p.id)}


def _inscriptions(p) -> list[dict]:
    q = (InscriptionActivite.query.join(AtelierActivite, AtelierActivite.id == InscriptionActivite.atelier_id)
         .outerjoin(SessionActivite, SessionActivite.id == InscriptionActivite.session_id)
         .filter(InscriptionActivite.participant_id == p.id, InscriptionActivite.statut.in_(("inscrit", "attente")),
                 AtelierActivite.is_deleted.is_(False),
                 db.or_(InscriptionActivite.session_id.is_(None),
                        db.and_(SessionActivite.is_deleted.is_(False), date_seance() >= date.today()))))
    if not _tout_voir():
        q = q.filter(db.or_(AtelierActivite.secteur == own_sector(), AtelierActivite.est_intersecteur.is_(True)))
    lignes = []
    for i in q.order_by(func.lower(AtelierActivite.nom), InscriptionActivite.id):
        jour = i.session and (i.session.rdv_date or i.session.date_session)
        lignes.append({"nom": i.atelier.nom, "quoi": _majuscule(jour_en_toutes_lettres(jour)) if jour else "Toutes les séances",
                       "attente": i.statut == "attente"})
    return lignes


def _choix_inscription(p) -> dict | None:
    """Où inscrire cette personne : un atelier entier, ou une seule séance."""
    from datetime import timedelta

    from app.activite.helpers import _atelier_est_accessible
    from app.activite.saisie_grille import _ateliers_visibles

    if not can("inscriptions:edit"):
        return None
    actives = InscriptionActivite.query.filter(InscriptionActivite.participant_id == p.id, InscriptionActivite.statut != "annule")
    deja = {(i.atelier_id, i.session_id) for i in actives}
    plusieurs = can("scope:all_secteurs")
    ateliers = [{"valeur": f"atelier-{a.id}", "nom": a.nom + (f" ({a.secteur})" if plusieurs and a.secteur else "")}
                for a in _ateliers_visibles() if (a.id, None) not in deja and _atelier_est_accessible(a)]
    seances = (_seances(date_seance() >= date.today(), date_seance() <= date.today() + timedelta(days=JOURS_POUR_S_INSCRIRE))
               .order_by(date_seance(), SessionActivite.heure_debut, SessionActivite.id).limit(MAX_SEANCES_A_CHOISIR).all())
    salles = _salles(seances)
    choix = []
    for s in seances:
        # Attendue à toutes les séances : l'inscrire à une seule n'ajouterait rien.
        if (s.atelier_id, s.id) in deja or (s.atelier_id, None) in deja:
            continue
        f = _fiche_seance(s, set(), salles)
        jour = _majuscule(jour_en_toutes_lettres(s.rdv_date or s.date_session))
        choix.append({"valeur": f"seance-{s.id}", "nom": ", ".join(m for m in (jour, f["horaire"], f["nom"]) if m)})
    return {"ateliers": ateliers, "seances": choix} if ateliers or choix else None


def _reglement(p) -> dict | None:
    from app.services.cotisations import etat_reglement_participant

    if not can("cotisations:view"):
        return None
    etat = etat_reglement_participant(p)
    reste = f"{etat['reste']:.2f}".replace(".", ",")
    return {"libelle": etat["libelle"], "annee": etat["libelle_annee"], "a_payer": etat["reste"] > 0, "reste": reste,
            "lien": url_for(FICHE, participant_id=p.id, vue="complete", _anchor="adhesion-participation")}


def _famille(p) -> list[dict]:
    from app.services.cotisations import foyer_membres_autres

    if not can("cotisations:view"):  # comme sur la fiche complète : la famille y suit les adhésions
        return []
    return [{"nom": nom_de(m), "lien": url_for(FICHE, participant_id=m.id) if peut_ouvrir(m) else ""}
            for m in foyer_membres_autres(p)]


def _quartiers(ville: str | None) -> list[Quartier]:
    q = Quartier.query.order_by(Quartier.ville, Quartier.nom)
    return objets_du_meme_nom(q, (Quartier.ville, ville)) if ville else q.all()


def a_completer(p) -> dict:
    """Ce qui manque et qui sert vraiment : aux bilans, ou pour joindre la personne."""
    manque = []
    if not p.date_naissance:
        manque.append("date de naissance")
    if not p.genre:
        manque.append("genre")
    if not p.ville and not p.quartier_id:
        manque.append("ville")
    # Une ville sans quartier enregistré n'a rien à proposer : ne pas le réclamer à chaque visite.
    quartiers = _quartiers(p.ville) if not p.quartier_id else []
    if quartiers:
        manque.append("quartier")
    # Pour un enfant, ces deux réponses viennent de ses parents, dans son dossier (``mineurs``).
    enfant = mineur(p)
    if not p.telephone and not p.email and not enfant:
        manque.append("téléphone")
    if (p.droit_image_statut or "non_renseigne") == "non_renseigne" and not enfant:
        manque.append("droit à l'image")
    return {"manque": manque, "quartiers": quartiers}


def _suites(p) -> list[tuple[str, str]]:
    from app.participants.routes import _can_view_sensitive_insertion, _is_global_role
    from app.services.cotisations import annee_scolaire_courante, libelle_annee_scolaire
    from app.models import OrientationAccesDroit

    suites = []
    if can("inscriptions_annuelles:edit"):
        annee = annee_scolaire_courante()
        suites.append((f"Bulletin d'inscription {libelle_annee_scolaire(annee)}",
                       url_for("inscriptions_annuelles.nouvelle", participant_id=p.id, annee=annee)))
    if _can_view_sensitive_insertion() and participant_allowed(p, valide=True):
        suites.append(("Parcours d'insertion", url_for("insertion.participant_detail", participant_id=p.id)))
    if can("partenaires:view"):
        q = OrientationAccesDroit.query.filter(OrientationAccesDroit.participant_id == p.id,
                                               OrientationAccesDroit.statut.notin_(("resolu", "non_abouti")))
        if not _is_global_role():
            q = q.filter(OrientationAccesDroit.secteur == own_sector())
        n = q.count()
        if n:
            suites.append((f"{n} orientation{'s' if n > 1 else ''} en cours", url_for("partenaires.orientations", q=p.nom)))
    if can("scope:all_secteurs") or own_sector():
        suites.append(("Attestation de présence", url_for("activite.participant_attestation", participant_id=p.id)))
    suites.append(("Fiche complète : notes, questionnaires, règlements",
                   url_for(FICHE, participant_id=p.id, vue="complete")))
    return suites


def _retour() -> str:
    """La liste, avec la recherche d'où l'on vient."""
    liste, avant = url_for(LISTE), urlsplit(request.referrer or "")
    return f"{liste}?{avant.query}" if avant.path == liste and avant.query and avant.netloc == request.host else liste


def resume(p) -> dict:
    """L'essentiel : ce qui s'affiche à côté de la liste, et en tête de la fiche."""
    modifiable = peut_modifier(p)
    adresse = ", ".join(m for m in (p.adresse, _lieu(p)) if m)
    return {
        "id": p.id, "nom": nom_de(p), "lien": url_for(FICHE, participant_id=p.id),
        "phrase": _majuscule(", ".join(m for m in (_age(p), _lieu(p)) if m)), "adresse": adresse if p.adresse else "",
        "telephone": p.telephone or "", "email": p.email or "",
        "appeler": re.sub(r"[^\d+]", "", p.telephone or ""), "secteur": p.created_secteur or "",
        "jamais_venue": bool(p.attend_premiere_participation),
        "modifiable": modifiable, "modifier": url_for("participants.edit_participant", participant_id=p.id),
        "parcours": _parcours(p), "acquis": _sans_casser(lambda: _acquis(p), None),
        "completer": a_completer(p) if modifiable else {"manque": [], "quartiers": []},
    }


def fiche(p) -> dict:
    from app.nouvelle_interface.mineurs import fiche as fiche_mineur

    enfant = fiche_mineur(p)
    # L'accord signé des parents dit déjà oui ou non pour les photos.
    image_dite = enfant is not None and enfant["accord"]["signe"]
    return {**resume(p), "retour": _retour(), "ville": p.ville or "", "enfant": enfant,
            "image": "" if image_dite else {"accepte": "Photos et vidéos : la personne accepte", "refuse": "Photos et vidéos : la personne refuse"}.get(
                p.droit_image_statut or "", ""),
            "image_refusee": p.droit_image_statut == "refuse" and not image_dite,
            "inscriptions": _inscriptions(p) if can("inscriptions:view") or can("emargement:view") else None,
            "choix": _sans_casser(lambda: _choix_inscription(p), None),
            "reglement": _sans_casser(lambda: _reglement(p), None), "famille": _famille(p), "suites": _suites(p)}


# --------------------------------------------------------------- écrire

def completer(p, saisie) -> str:
    """Remplit les cases vides, et elles seules : ce qui est déjà noté se change
    par « Modifier ». Renvoie le problème à dire, ou une chaîne vide."""
    from datetime import datetime

    from app.participants.routes import _appliquer_droit_image
    from app.services.audit import journaliser
    from app.services.genre import normaliser as normaliser_genre
    from app.services.quartiers import normalize_quartier_for_ville
    from app.services.villes import normaliser as normaliser_ville

    def texte(champ):
        return (saisie.get(champ) or "").strip()

    champs = ("date_naissance", "genre", "ville", "quartier_id", "telephone", "droit_image_statut")
    avant = [getattr(p, c) or None for c in champs]
    if texte("date_naissance") and not p.date_naissance:
        try:
            jour = datetime.strptime(texte("date_naissance"), "%Y-%m-%d").date()
        except ValueError:
            return "La date de naissance n'est pas lisible."
        if not date(1900, 1, 1) <= jour <= date.today():
            return "Vérifiez la date de naissance : l'année ne semble pas juste."
        p.date_naissance = jour
    if not p.genre:
        p.genre = normaliser_genre(texte("genre"))
    if not p.ville and not p.quartier_id:
        p.ville = normaliser_ville(texte("ville"))
    if not p.quartier_id:
        p.quartier_id = normalize_quartier_for_ville(p.ville, texte("quartier_id") or None)
    if not p.telephone:
        p.telephone = texte("telephone")[:60] or None
    if (p.droit_image_statut or "non_renseigne") == "non_renseigne":
        _appliquer_droit_image(p)
    if [getattr(p, c) or None for c in champs] == avant:
        return "Rien n'était rempli : la fiche n'a pas changé."
    db.session.commit()
    journaliser("participant.edit", cible=f"participant #{p.id} (fiche complétée)")
    return ""


def inscrire(p, choix: str) -> tuple[str, str]:
    """Inscrit à un atelier ou à une séance ; renvoie le message et sa couleur."""
    from flask import abort
    from flask_login import current_user

    from app.activite.helpers import _atelier_est_accessible, _session_est_accessible
    from app.services import inscriptions

    genre, _, numero = (choix or "").partition("-")
    if genre not in ("atelier", "seance") or not numero.isdigit():
        return "Choisissez un atelier ou une séance.", "danger"
    if genre == "atelier":
        atelier, seance = db.session.get(AtelierActivite, int(numero)), None
        ouvert = atelier is not None and _atelier_est_accessible(atelier)
    else:
        seance = db.session.get(SessionActivite, int(numero))
        atelier = seance.atelier if seance is not None and not seance.is_deleted else None
        ouvert = atelier is not None and _session_est_accessible(seance)
    if atelier is None or atelier.is_deleted:
        return "Cet atelier ou cette séance n'existe plus.", "danger"
    if not ouvert:
        abort(403)
    try:
        inscription = inscriptions.inscrire(p, atelier, seance, user_id=current_user.id)
    except inscriptions.InscriptionErreur:
        return f"{nom_de(p)} figure déjà sur la liste de {atelier.nom}.", "warning"
    if inscription.statut == "attente":
        return (f"{atelier.nom} est complet : {nom_de(p)} passe en liste d'attente, et prendra la première place libérée.",
                "warning")
    return f"Inscription faite : {nom_de(p)}, {atelier.nom}.", "success"


# -------------------------------------------------------------- ajouter

def page_ajout(saisie=None, *, probleme: str = "", proches=()) -> dict:
    from app.secteurs import get_secteur_labels

    saisie = {cle: valeur for cle, valeur in (saisie or request.args).items() if cle not in ("csrf_token", "force_creation")}
    saisie.setdefault("created_secteur", own_sector())
    return {"saisie": saisie, "probleme": probleme, "proches": _reconnaitre(proches), "quartiers": _quartiers(None),
            "secteurs": get_secteur_labels(active_only=True) if can("participants:view_all") else [],
            "complete": url_for(AJOUT, vue="complete")}
