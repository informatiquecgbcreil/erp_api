"""Les écrans des moins de 18 ans : la fiche, le dossier, l'appel, le papier, la liste.

Les règles (qui lit quoi, ce qui s'efface) sont dans ``app/services/mineurs``.
Ici, on ne fait que les montrer et recueillir ce que disent les parents.
"""
from __future__ import annotations

import base64
import os
from datetime import date, datetime
from pathlib import Path

from flask import current_app, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import (AtelierActivite, InscriptionActivite, InscriptionAnnuelle, InscriptionAnnuelleMembre, Participant,
                        PresenceActivite, ProcheMineur, SessionActivite)
from app.nouvelle_interface.accueil import EN_LETTRES, heure, jour_en_toutes_lettres
from app.nouvelle_interface.personnes import (FICHE, _age, _date_entiere, _majuscule, _ouvrables, nom_de, peut_modifier)
from app.rbac import can
from app.services import mineurs as regles
from app.services.cotisations import annee_scolaire_courante, annee_scolaire_de, libelle_annee_scolaire
from app.services.mineurs import CHERCHE, CONSIGNE, RIEN, SANS_REPONSE, SEUL, chiffres
from app.services.recherche_texte import sans_accent
from app.services.presences_comptees import date_seance, seance_non_annulee, venue_reelle

MAX_PROCHES = 6
LIGNES_VIDES = 2
#: Les inscriptions de la rentrée commencent souvent avant l'été.
MOIS_DE_LA_RENTREE_SUIVANTE = 5
MAX_LIGNES, MAX_PAPIERS = 100, 60
DEPARTS = ((CHERCHE, "On vient {le} chercher"), (SEUL, "{Il} rentre {seul}"), ("", "Je ne sais pas encore"))
SANTES = ((RIEN, "Rien à signaler"), (CONSIGNE, "Oui, l'écrire"), (SANS_REPONSE, "Pas de réponse"))


def _mots(p) -> dict:
    m = regles.mots(p)
    prenom = (p.prenom or "").strip() or nom_de(p)
    debut = (sans_accent(prenom[:2]) or "").lower()
    # « d'Inaya », « d'Yves », mais « de Yanis ».
    voyelle = debut[:1] in tuple("aeiou") or (debut[:1] == "y" and debut[1:] not in tuple("aeiou"))
    return {**m, "Il": _majuscule(m["il"]), "sil": "s'il" if m["il"] == "il" else "si elle",
            "quil": "qu'" + m["il"], "prenom": prenom, "de": ("d'" if voyelle else "de ") + prenom}


def _dire(phrase: str, m: dict) -> str:
    for cle, mot in m.items():
        phrase = phrase.replace("{" + cle + "}", mot)
    return phrase


def _proche(c: ProcheMineur) -> dict:
    return {"nom": c.nom, "lien": c.lien or "", "qui": f"{c.nom}, {c.lien}" if c.lien else c.nom, "telephone": c.telephone,
            "appeler": chiffres(c.telephone), "precision": c.precision or "", "vient": bool(c.vient_chercher)}


def _liste(noms: list[str]) -> str:
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]


def _manque(codes: list[str], m: dict) -> str:
    return _liste([_dire(regles.MANQUES[c], m) for c in codes]) if codes else ""


def lien_dossier(p, annee: int | None = None) -> str:
    return url_for("nouvelle.mineur_dossier", participant_id=p.id, annee=annee)


def lien_papier(p, annee: int | None = None) -> str:
    return url_for("nouvelle.mineur_papier", participant_id=p.id, annee=annee)


# ------------------------------------------------------------ l'année

def annees_ouvertes(jour: date | None = None) -> list[int]:
    jour = jour or date.today()
    courante = annee_scolaire_de(jour)
    return [courante, courante + 1] if MOIS_DE_LA_RENTREE_SUIVANTE <= jour.month <= 8 else [courante]


def annee_demandee() -> int:
    ouvertes, voulue = annees_ouvertes(), request.values.get("annee", type=int)
    return voulue if voulue in ouvertes else ouvertes[0]


def _choix_annees(ici: int, lien) -> list[dict]:
    ouvertes = annees_ouvertes()
    return [{"nom": libelle_annee_scolaire(a), "lien": lien(a), "ici": a == ici} for a in ouvertes] if len(ouvertes) > 1 else []


def _fin(annee: int) -> str:
    return _date_entiere(date(annee + 1, 8, 31))


# ------------------------------------------------------------ la fiche

def _ne_repart_pas(d, contacts: list[dict], m: dict) -> tuple[str, str]:
    """La phrase en gras, et la conduite à tenir."""
    if regles.rentre_seul(d):
        return f"{m['Il']} rentre {m['seul']}.", "Ses parents l'ont décidé."
    viennent = [c for c in contacts if c["vient"]]
    gras = f"{m['Il']} ne repart pas {m['seul']}."
    if not viennent:
        return gras, f"Personne n'est encore noté pour venir {m['le']} chercher : demandez à ses parents."
    return gras, f"Si quelqu'un d'autre se présente, appelez {contacts[0]['nom']} avant de {m['le']} laisser partir."


def _ce_que_dit(c: dict, rang: int, m: dict) -> str:
    vient = f"Vient {m['le']} chercher" + (f" ({c['precision']})" if c["precision"] else "") + "." if c["vient"] else \
        _majuscule(c["precision"]) + "." if c["precision"] else ""
    return " ".join(x for x in ("À prévenir en premier." if not rang else "", vient) if x)


def _accord(d, annee: int) -> dict:
    if d is None or not d.accord_le:
        revenu = d.papier_revenu_le if d is not None else None
        return {"signe": False, "revenu": f"Le papier est revenu le {_date_entiere(revenu)}. Reportez ses réponses dans le dossier."
                if revenu else ""}
    oui = {True: "Oui", False: "Non"}
    return {"signe": True, "revenu": "",
            "phrase": f"Signé par {d.accord_par} le {_date_entiere(d.accord_le)}"
                      + (", sur papier" if d.accord_sur == "papier" else "") + f". Valable jusqu'au {_fin(annee)}.",
            "lignes": [("Participer aux activités", oui[bool(d.accord_activites)]),
                       ("Sortir à pied dans le quartier", oui[bool(d.accord_sortie)]),
                       ("Photos et vidéos", oui[bool(d.accord_photos)])]}


def _sante(p, d, annee: int) -> dict | None:
    """Rien du tout pour qui n'a pas le droit de lire : même l'existence d'une consigne en dit trop."""
    if not regles.consigne(d) or not regles.peut_lire_consigne(p):
        return None
    pai = ""
    if d.pai:
        pai = "Un protocole de soins (PAI) existe, sur papier" + (f" : {d.pai_lieu}." if d.pai_lieu else ".")
    return {"consigne": d.consigne or "", "court": regles.consigne(d), "pai": pai,
            "pied": f"Écrit avec l'accord de ses parents, le {_date_entiere(d.consigne_accord_le)}. Lu par l'accueil, la direction "
                    f"et les personnes qui animent ses ateliers. Effacé le {_fin(annee)}."}


def fiche(p) -> dict | None:
    """Ce que la fiche montre en plus pour un enfant ; ``None`` pour un adulte ou un âge inconnu."""
    if not regles.mineur(p):
        return None
    annee, m = annee_scolaire_courante(), _mots(p)
    d, contacts = regles.dossier(p, annee), [_proche(c) for c in regles.proches([p.id]).get(p.id, [])]
    codes = regles.manques(d, contacts)
    gras, suite = _ne_repart_pas(d, contacts, m)
    autres = [c["qui"] for c in contacts[1:3]]
    return {
        "m": m, "age": _age(p), "manque": codes, "manque_dit": _manque(codes, m), "annee": libelle_annee_scolaire(annee),
        "reste_dit": _manque([c for c in codes if c != "prevenir"], m),
        "contacts": [{**c, "dit": _ce_que_dit(c, n, m)} for n, c in enumerate(contacts)],
        "ensuite": f"Si personne ne répond : {', puis '.join(autres)}." if autres else "",
        "depart": gras, "depart_suite": suite, "depart_su": d is not None and bool(d.depart),
        "accord": _accord(d, annee), "sante": _sante(p, d, annee),
        "famille": [] if contacts else _numeros_connus([p])[p.id], "peut_modifier": peut_modifier(p),
        "dossier": lien_dossier(p), "papier": lien_papier(p),
        "rentree": [{"nom": libelle_annee_scolaire(a), "lien": lien_dossier(p, a),
                     "signe": bool((s := regles.dossier(p, a)) and s.accord_le)} for a in annees_ouvertes()[1:]],
    }


def _numeros_connus(enfants) -> dict[int, list[dict]]:
    """Par enfant : les adultes de sa famille dont ce compte peut ouvrir la fiche, et qui ont
    un numéro ; puis le numéro donné sur une inscription familiale. En deux lectures."""
    suite: dict[int, list[dict]] = {p.id: [] for p in enfants}

    def ajouter(i: int, nom: str, telephone: str, lien: str = "") -> None:
        fin = chiffres(telephone)[-9:]  # « 06… » et « +33 6… » sont le même numéro
        if fin and all(chiffres(c["telephone"])[-9:] != fin for c in suite[i]):
            suite[i].append({"nom": nom, "telephone": telephone.strip(), "fiche": lien})

    foyers: dict[int, list[int]] = {}
    for p in enfants:
        if p.foyer_id:
            foyers.setdefault(p.foyer_id, []).append(p.id)
    if foyers:
        for a in Participant.query.filter(Participant.foyer_id.in_(foyers), Participant.telephone.isnot(None),
                                          Participant.id.in_(_ouvrables())).order_by(Participant.id):
            if not regles.mineur(a):
                for i in foyers[a.foyer_id]:
                    ajouter(i, nom_de(a), a.telephone, url_for(FICHE, participant_id=a.id))
    if suite and can("inscriptions_annuelles:view"):
        from app.inscriptions_annuelles.routes import _accessible
        for i, bulletin in (db.session.query(InscriptionAnnuelleMembre.participant_id, InscriptionAnnuelle)
                            .join(InscriptionAnnuelle, InscriptionAnnuelle.id == InscriptionAnnuelleMembre.inscription_id)
                            .filter(InscriptionAnnuelleMembre.participant_id.in_(suite), InscriptionAnnuelle.statut != "annulee",
                                    InscriptionAnnuelle.telephone.isnot(None))
                            .order_by(InscriptionAnnuelle.annee_scolaire.desc(), InscriptionAnnuelle.id.desc())):
            if bulletin.participant_id != i and _accessible(bulletin):
                ajouter(i, bulletin.nom_complet, bulletin.telephone)
    return suite


# ---------------------------------------------------------- le dossier

def _saisie_depuis(p, d) -> dict:
    contacts = [_proche(c) for c in regles.proches([p.id]).get(p.id, [])]
    lisible = regles.peut_lire_consigne(p)
    return {
        "proches": contacts or [{"nom": c["nom"], "lien": "", "telephone": c["telephone"], "precision": "", "vient": False,
                                 "propose": True} for c in _numeros_connus([p])[p.id][:LIGNES_VIDES]],
        "depart": (d.depart or "") if d else "", "sante": (d.sante or "") if d and lisible else "",
        "consigne": (d.consigne or "") if d and lisible else "", "consigne_accord": bool(d and lisible and d.consigne_accord_le),
        "pai": bool(d and lisible and d.pai), "pai_lieu": (d.pai_lieu or "") if d and lisible else "",
        "activites": bool(d and d.accord_activites), "sortie": bool(d and d.accord_sortie), "photos": bool(d and d.accord_photos),
        "accord_par": (d.accord_par or "") if d else "",
        "signe": "garder" if d and d.accord_le else "papier" if d and d.papier_revenu_le else "",
        "accord_le": (d.papier_revenu_le or date.today()).isoformat() if d else date.today().isoformat(),
    }


def _lire(form) -> dict:
    def texte(cle, maxi=160):
        return " ".join((form.get(cle) or "").split())[:maxi]

    viennent = set(form.getlist("proche_vient"))
    colonnes = [form.getlist(c) for c in ("proche_nom", "proche_lien", "proche_telephone", "proche_precision")]
    lignes = []
    for n in range(min(max(map(len, colonnes)), MAX_PROCHES)):
        nom, lien, tel, precision = (" ".join((col[n] if n < len(col) else "").split()) for col in colonnes)
        lignes.append({"nom": nom[:160], "lien": lien[:80], "telephone": tel[:60], "precision": precision[:120].rstrip(". "),
                       "vient": str(n) in viennent})
    return {
        "proches": [x for x in lignes if x["nom"] or x["telephone"] or x["lien"] or x["precision"]],
        "depart": texte("depart"), "sante": texte("sante"), "consigne": texte("consigne"),
        "consigne_accord": form.get("consigne_accord") == "1", "pai": form.get("pai") == "1", "pai_lieu": texte("pai_lieu"),
        "activites": form.get("activites") == "1", "sortie": form.get("sortie") == "1", "photos": form.get("photos") == "1",
        "accord_par": texte("accord_par"), "signe": texte("signe"), "accord_le": texte("accord_le"),
    }


def page_dossier(p, annee: int, form=None, probleme: str = "") -> dict:
    d, m = regles.dossier(p, annee), _mots(p)
    v = _lire(form) if form is not None else _saisie_depuis(p, d)
    lignes = list(v["proches"])
    en_plus = form is not None and "ajouter" in form
    vides = max(LIGNES_VIDES - len(lignes), 1 if en_plus or not lignes else 0)
    lignes += [{"nom": "", "lien": "", "telephone": "", "precision": "", "vient": False}] * vides
    avant = regles.dossier(p, annee - 1)
    signe = d if d is not None and d.accord_le else None
    return {
        "id": p.id, "nom": nom_de(p), "m": m, "annee": annee, "libelle": libelle_annee_scolaire(annee), "v": v,
        "annees": _choix_annees(annee, lambda a: lien_dossier(p, a)), "probleme": probleme,
        "proches": lignes[:MAX_PROCHES], "maxi": MAX_PROCHES, "proposes": any(x.get("propose") for x in lignes),
        "departs": [(cle, _dire(nom, m)) for cle, nom in DEPARTS], "santes": SANTES,
        "avant": regles.phrase_depart(p, avant) if avant is not None and avant.depart and not (d and d.depart) else "",
        "peut_sante": regles.peut_lire_consigne(p),
        "signature": f"Signé par {signe.accord_par} le {_date_entiere(signe.accord_le)}" if signe else "",
        "aujourdhui": date.today().isoformat(), "retour": url_for(FICHE, participant_id=p.id), "papier": lien_papier(p, annee),
        "fin": _fin(annee),
    }


def _verifier(p, d, v: dict) -> tuple[str, date | None]:
    """Le problème à dire, et la date de l'accord."""
    if not any(c["nom"] and c["telephone"] for c in v["proches"]):
        return "Indiquez au moins une personne à prévenir, avec son téléphone.", None
    for c in v["proches"]:
        if not c["nom"]:
            return f"Il manque le nom de la personne qui répond au {c['telephone']}." if c["telephone"] else \
                "Il manque le nom et le téléphone d'une personne à prévenir.", None
        if not c["telephone"]:
            return f"Il manque le téléphone de {c['nom']}.", None
        if len(chiffres(c["telephone"]).lstrip("+")) < 8:
            return f"Le téléphone de {c['nom']} semble trop court.", None
    if regles.peut_lire_consigne(p) and v["sante"] == CONSIGNE:
        if not v["consigne"] and not v["pai"]:
            return "Écrivez la consigne, ou choisissez « Rien à signaler ».", None
        if not v["consigne_accord"]:
            return "Sans l'accord des parents, cette consigne ne peut pas être enregistrée.", None
    signe = v["signe"]
    if signe not in ("doigt", "papier", "garder"):
        return "", None
    if not v["activites"]:
        return ("Cochez ce que les parents acceptent. S'ils ne veulent plus, choisissez « Ses parents retirent leur accord »."
                if signe == "garder" else "Cochez ce que les parents acceptent : au moins « participer aux activités »."), None
    if signe == "garder":
        if d is None or not d.accord_le:
            return "Cet accord n'est plus là : faites signer à nouveau.", None
        if (v["sortie"] and not d.accord_sortie) or (v["photos"] and not d.accord_photos):
            return "Une autorisation en plus se signe : choisissez « Au doigt » ou « Sur le papier ».", None
        return "", d.accord_le
    if not v["accord_par"]:
        return "Écrivez le nom de la personne qui signe.", None
    if signe == "doigt":
        return "", date.today()
    try:
        jour = datetime.strptime(v["accord_le"], "%Y-%m-%d").date()
    except ValueError:
        return "Indiquez la date écrite sur le papier.", None
    if jour > date.today():
        return "La date du papier est dans le futur.", None
    if (date.today() - jour).days > 366:
        return "Ce papier a plus d'un an : faites-en signer un nouveau.", None
    return "", jour


def enregistrer(p, annee: int, form) -> str:
    """Renvoie le problème à dire, ou une chaîne vide. Ne valide pas la transaction en cas de problème."""
    from app.services.signatures import save_signature

    d, v = regles.dossier(p, annee), _lire(form)
    probleme, jour = _verifier(p, d, v)
    if probleme:
        return probleme
    chemin = None
    if v["signe"] == "doigt":
        try:
            chemin = save_signature(form.get("signature_data"), os.path.join(current_app.instance_path, "signatures_tmp"),
                                    f"accord_{annee}_p{p.id}")
        except ValueError as erreur:
            return str(erreur)
        if not chemin:
            return "Le parent n'a pas signé : signez dans le cadre, ou choisissez « Plus tard »."
    d = regles.ouvrir(p, annee)

    ProcheMineur.query.filter_by(participant_id=p.id).delete(synchronize_session=False)
    for rang, c in enumerate(v["proches"]):
        db.session.add(ProcheMineur(participant_id=p.id, rang=rang, nom=c["nom"], lien=c["lien"] or None,
                                    telephone=c["telephone"], precision=c["precision"] or None, vient_chercher=c["vient"]))
    d.depart = v["depart"] if v["depart"] in (CHERCHE, SEUL) else None

    # Qui ne peut pas lire la santé ne peut pas non plus l'effacer sans le savoir.
    if regles.peut_lire_consigne(p):
        if v["sante"] == CONSIGNE:
            if d.consigne != (v["consigne"] or None) or not d.consigne_accord_le:
                d.consigne_accord_le = date.today()
            d.sante, d.consigne, d.pai = CONSIGNE, v["consigne"] or None, v["pai"]
            d.pai_lieu = (v["pai_lieu"].rstrip(". ") or None) if v["pai"] else None
        else:
            regles.effacer_sante(d)
            d.sante = v["sante"] if v["sante"] in (RIEN, SANS_REPONSE) else None

    if v["signe"] in ("doigt", "papier", "garder"):
        d.accord_activites, d.accord_sortie, d.accord_photos = True, v["sortie"], v["photos"]
        if v["signe"] != "garder":
            d.accord_le, d.accord_par, d.accord_sur = jour, v["accord_par"], "tablette" if chemin else "papier"
            regles.changer_signature(d, chemin)
            if not chemin:
                d.papier_revenu_le = d.papier_revenu_le or date.today()
        _noter_photos(p, v["photos"], d.accord_le)
    elif v["signe"] == "retire" and d.accord_le:
        regles.retirer_accord(d)
        _noter_photos(p, False, date.today())
    db.session.commit()
    return ""


def _noter_photos(p, oui: bool, jour: date) -> None:
    """Le droit à l'image de la fiche suit la dernière réponse des parents : l'appel,
    les listes et les bilans le lisent là. Sans l'accord des deux, c'est non."""
    statut = "accepte" if oui else "refuse"
    if p.droit_image_statut == statut and p.droit_image_date == jour:
        return
    p.droit_image_statut, p.droit_image_date = statut, jour
    p.droit_image_recueilli_par = f"{current_user.nom} ({current_user.email})"


# ------------------------------------------------------------ l'appel

def pour_appel(s, personnes, jour: date | None) -> dict[int, dict]:
    """Par enfant : comment il repart, quoi savoir, qui appeler, ce qui manque.

    Une séance passée n'a plus besoin de rien de tout cela. Les numéros des proches
    se montrent à qui fait l'appel, même si la fiche de l'enfant est suivie par un
    autre secteur : c'est cette personne qui doit prévenir s'il se blesse.
    """
    aujourd_hui = date.today()
    enfants = [p for p in personnes if regles.mineur(p)] if jour is None or jour >= aujourd_hui else []
    if not enfants:
        return {}
    ids, annee = [p.id for p in enfants], annee_scolaire_de(jour or aujourd_hui)
    dossiers, contacts = regles.dossiers(ids, annee), regles.proches(ids)
    fait_l_appel, lit = can("emargement:edit"), can(regles.LIRE_CONSIGNE)
    suite = {}
    for p in enfants:
        d, ses_proches, m = dossiers.get(p.id), [_proche(c) for c in contacts.get(p.id, [])], _mots(p)
        codes = regles.manques(d, ses_proches)
        # Une ligne courte : ce qui manque de plus important, et le reste se lit dans le dossier.
        mot = ("On ne sait pas qui prévenir." if "prevenir" in codes else "L'accord de ses parents manque." if "accord" in codes
               else f"On ne sait pas comment {m['il']} repart." if codes else "")
        suite[p.id] = {
            "age": _age(p), "part": regles.phrase_depart(p, d), "seul": regles.rentre_seul(d),
            "consigne": regles.consigne(d) if lit else "", "manque": mot if fait_l_appel else "",
            "dossier": lien_dossier(p) if fait_l_appel and mot and peut_modifier(p) else "",
            "proches": ses_proches if fait_l_appel else [],
            "sortie": d is not None and bool(d.accord_le) and bool(d.accord_sortie),
        }
    return suite


def sortie(s, gens: list[dict]) -> dict | None:
    """« À 18 h : deux enfants attendent quelqu'un, un rentre seul. » """
    la = [g["enfant"] for g in gens if g.get("enfant") and g["la"]]
    if not la:
        return None
    from app.nouvelle_interface.accueil import _fiche_seance

    seuls = sum(e["seul"] for e in la)
    attendent = len(la) - seuls
    fin = _fiche_seance(s, set(), {})["fin"]
    morceaux = []
    if attendent:
        morceaux.append(f"{_nombre(attendent)} enfant{'s attendent' if attendent > 1 else ' attend'} quelqu'un")
    if seuls:
        enfant = "" if attendent else " enfants" if seuls > 1 else " enfant"
        morceaux.append(f"{_nombre(seuls)}{enfant} " + ("rentrent seuls" if seuls > 1 else "rentre seul"))
    return {"titre": f"À {heure(fin)}" if fin else "À la fin", "phrase": ", ".join(morceaux) + "."}


def _nombre(n: int) -> str:
    return "un" if n == 1 else EN_LETTRES[n] if 1 < n <= 10 else str(n)


# ----------------------------------------------------------- le papier

def papier(p, annee: int) -> dict:
    m, d = _mots(p), regles.dossier(p, annee)
    contacts = [_proche(c) for c in regles.proches([p.id]).get(p.id, [])]
    signe = d if d is not None and d.accord_le else None
    ne = f", {m['ne']} le {_date_entiere(p.date_naissance)}" if p.date_naissance else ""
    return {
        "id": p.id, "nom": nom_de(p), "ne": ne, "m": m, "annee": annee, "libelle": libelle_annee_scolaire(annee),
        # Un accord signé n'a plus de ligne à remplir.
        "lignes": contacts if signe else (contacts + [None] * 3)[:max(3, len(contacts))], "signe": signe,
        "signe_le": _date_entiere(signe.accord_le) if signe else "", "seul": regles.rentre_seul(d),
        "image": _image(signe.signature_path) if signe else "",
        # Le papier signé montre la consigne à qui a le droit de la lire, et à personne d'autre.
        "sante": _sante(p, d, annee) if signe else None, "fin": _fin(annee),
    }


def _image(chemin: str | None) -> str:
    """La signature dans la page même : pas d'adresse de plus à protéger."""
    if not chemin:
        return ""
    fichier = Path(chemin)
    racine = Path(current_app.instance_path).resolve()
    try:
        if not fichier.resolve().is_relative_to(racine) or not fichier.is_file():
            return ""
        return "data:image/png;base64," + base64.b64encode(fichier.read_bytes()).decode()
    except OSError:
        return ""


def page_papier(p, annee: int) -> dict:
    d = regles.dossier(p, annee)
    revenu = d.papier_revenu_le if d is not None else None
    return {"papiers": [papier(p, annee)], "annee": annee, "seul": True, "id": p.id, "retour": url_for(FICHE, participant_id=p.id),
            "retour_nom": "Retour à la fiche", "signe": bool(d and d.accord_le), "m": _mots(p),
            "revenu": f"Le papier est revenu le {_date_entiere(revenu)}." if revenu else "",
            "annees": _choix_annees(annee, lambda a: lien_papier(p, a)),
            "dossier": lien_dossier(p, annee), "peut_modifier": peut_modifier(p)}


def noter_papier(p, annee: int, revenu: bool) -> None:
    d = regles.ouvrir(p, annee)
    d.papier_revenu_le = date.today() if revenu else None
    db.session.commit()


# ------------------------------------------------------------ la liste

FILTRES = (("", "Tout"), ("prevenir", "Qui prévenir"), ("depart", "Comment il repart"), ("accord", "L'accord des parents"))


def _de_cette_annee(annee: int):
    """Inscrits à l'année, inscrits à un atelier, ou venus depuis la rentrée."""
    rentree, aujourd_hui = date(annee, 9, 1), date.today()
    bulletins = db.select(InscriptionAnnuelle.participant_id).where(
        InscriptionAnnuelle.annee_scolaire == annee, InscriptionAnnuelle.statut != "annulee",
        InscriptionAnnuelle.participant_id.isnot(None))
    membres = db.select(InscriptionAnnuelleMembre.participant_id).join(
        InscriptionAnnuelle, InscriptionAnnuelle.id == InscriptionAnnuelleMembre.inscription_id).where(
        InscriptionAnnuelle.annee_scolaire == annee, InscriptionAnnuelle.statut != "annulee",
        InscriptionAnnuelleMembre.participant_id.isnot(None))
    if annee > annee_scolaire_de(aujourd_hui):  # la rentrée prochaine : seulement ceux qui s'y sont déjà inscrits
        return bulletins.union(membres).subquery()
    ateliers = db.select(InscriptionActivite.participant_id).join(
        AtelierActivite, AtelierActivite.id == InscriptionActivite.atelier_id).outerjoin(
        SessionActivite, SessionActivite.id == InscriptionActivite.session_id).where(
        InscriptionActivite.statut.in_(("inscrit", "attente")), AtelierActivite.is_deleted.is_(False),
        db.or_(InscriptionActivite.session_id.is_(None),
               db.and_(SessionActivite.is_deleted.is_(False), date_seance() >= rentree)))
    venus = db.select(PresenceActivite.participant_id).join(
        SessionActivite, SessionActivite.id == PresenceActivite.session_id).where(
        venue_reelle(), SessionActivite.is_deleted.is_(False), date_seance() >= rentree)
    return bulletins.union(membres, ateliers, venus).subquery()


def _prochaines(ids: set[int]) -> dict[int, tuple[date, str]]:
    """La prochaine séance de chacun : celle où il est inscrit, ou la prochaine de son atelier."""
    if not ids:
        return {}
    a_venir = (SessionActivite.is_deleted.is_(False), AtelierActivite.is_deleted.is_(False), seance_non_annulee(),
               date_seance() >= date.today())
    lignes = (db.session.query(InscriptionActivite.participant_id, db.func.min(date_seance()), AtelierActivite.nom)
              .join(AtelierActivite, AtelierActivite.id == InscriptionActivite.atelier_id)
              .join(SessionActivite, db.or_(SessionActivite.id == InscriptionActivite.session_id, db.and_(
                  InscriptionActivite.session_id.is_(None), SessionActivite.atelier_id == InscriptionActivite.atelier_id)))
              .filter(InscriptionActivite.participant_id.in_(ids), InscriptionActivite.statut == "inscrit", *a_venir)
              .group_by(InscriptionActivite.participant_id, AtelierActivite.nom))
    suite: dict[int, tuple[date, str]] = {}
    for i, jour, nom in lignes:
        if i not in suite or (jour, nom) < suite[i]:
            suite[i] = (jour, nom)
    return suite


def enfants_de_l_annee(annee: int) -> tuple[list[Participant], int]:
    """Les fiches que ce compte peut ouvrir, et combien d'autres n'ont pas d'âge."""
    de_l_annee = Participant.query.filter(
        Participant.id.in_(db.select(_de_cette_annee(annee).c[0])), Participant.id.in_(_ouvrables()),
        ~Participant.nom.like("ANONYME%"))
    jour = max(date.today(), date(annee, 9, 1))
    sans_age = de_l_annee.filter(Participant.date_naissance.is_(None), Participant.annee_naissance.is_(None)).count()
    return de_l_annee.filter(regles.filtre_mineurs(jour)).all(), sans_age


def page_liste(annee: int) -> dict:
    enfants, sans_age = enfants_de_l_annee(annee)
    ids = {p.id for p in enfants}
    dossiers, contacts = regles.dossiers(ids, annee), regles.proches(ids)
    a_finir = [(p, codes) for p in enfants if (codes := regles.manques(dossiers.get(p.id), contacts.get(p.id)))]
    filtre = request.args.get("manque") if request.args.get("manque") in regles.MANQUES else ""
    prochaines = _prochaines({p.id for p, _ in a_finir})
    a_finir.sort(key=lambda x: (prochaines.get(x[0].id, (date.max, ""))[0], nom_de(x[0]).lower()))
    gardes = [(p, codes) for p, codes in a_finir if not filtre or filtre in codes]
    limite = len(gardes) if request.args.get("tout") == "1" else MAX_LIGNES
    connus, gens = _numeros_connus([p for p, _ in gardes[:limite] if not contacts.get(p.id)]), []
    for p, codes in gardes[:limite]:
        m, d, quand = _mots(p), dossiers.get(p.id), prochaines.get(p.id)
        proche = next(iter(contacts.get(p.id) or []), None)
        famille = next(iter(connus.get(p.id) or []), None)
        numero = proche.telephone if proche else famille["telephone"] if famille else (p.telephone or "").strip()
        qui = proche.nom if proche else famille["nom"] if famille else ""
        gens.append({"id": p.id, "nom": nom_de(p), "age": _age(p), "manque": _manque(codes, m),
                     "quand": f"Prochaine séance : {quand[1]}, {jour_en_toutes_lettres(quand[0])}." if quand
                     else "Pas de séance prévue.",
                     "revenu": bool(d and d.papier_revenu_le and not d.accord_le), "telephone": numero, "appeler": chiffres(numero),
                     "qui": qui,
                     "fiche": url_for(FICHE, participant_id=p.id),
                     "dossier": lien_dossier(p, annee) if peut_modifier(p) else ""})
    papiers = sum("accord" in codes and not (dossiers.get(p.id) and dossiers[p.id].papier_revenu_le) for p, codes in a_finir)
    total, finis = len(enfants), len(enfants) - len(a_finir)
    return {
        "annee": annee, "libelle": libelle_annee_scolaire(annee), "onglets": onglets("nouvelle.mineurs"),
        "annees": _choix_annees(annee, lambda a: url_for("nouvelle.mineurs", annee=a)),
        "total": total, "finis": finis, "part": round(finis / total, 3) if total else 0, "gens": gens,
        "encore": len(gardes) - len(gens), "filtre": filtre, "papiers": papiers, "maxi": MAX_PAPIERS,
        "filtres": [{"nom": nom, "nb": sum(not cle or cle in codes for _, codes in a_finir), "ici": cle == filtre,
                     "lien": url_for("nouvelle.mineurs", annee=annee, manque=cle or None)} for cle, nom in FILTRES],
        "sans_age": sans_age, "peut_imprimer": papiers > 0,
    }


def page_papiers(annee: int) -> dict:
    """Tous les papiers qui manquent, un par feuille ; pas ceux déjà revenus."""
    enfants, _ = enfants_de_l_annee(annee)
    dossiers = regles.dossiers({p.id for p in enfants}, annee)
    a_signer = sorted((p for p in enfants if not (d := dossiers.get(p.id)) or not (d.accord_le or d.papier_revenu_le)),
                      key=lambda p: ((p.nom or "").lower(), (p.prenom or "").lower()))
    return {"papiers": [papier(p, annee) for p in a_signer[:MAX_PAPIERS]], "annee": annee, "seul": False,
            "encore": max(0, len(a_signer) - MAX_PAPIERS), "retour": url_for("nouvelle.mineurs", annee=annee),
            "retour_nom": "Retour aux moins de 18 ans"}


def onglets(ici: str) -> list[dict]:
    """Inscriptions : l'année, et les moins de 18 ans. Chacun ne voit que ce qu'il peut ouvrir."""
    return [{"nom": nom, "lien": url_for(page), "ici": page == ici} for nom, page, droit in (
        ("Cette année", "inscriptions_annuelles.index", "inscriptions_annuelles:view"),
        ("Les moins de 18 ans", "nouvelle.mineurs", "participants:view")) if can(droit)]


def enfants_du_bulletin(i) -> list[dict]:
    """Juste après l'inscription, le parent est encore là : c'est le moment."""
    fiches = [f for f in [i.participant, *(db.session.get(Participant, m.participant_id) for m in i.membres if m.participant_id)]
              if f is not None and regles.mineur(f) and peut_modifier(f)]
    annee = i.annee_scolaire if i.annee_scolaire in annees_ouvertes() else annees_ouvertes()[0]
    ids = [f.id for f in fiches]
    dossiers, contacts = regles.dossiers(ids, annee), regles.proches(ids)
    return [{"de": _mots(f)["de"], "lien": lien_dossier(f, annee)} for f in fiches
            if regles.manques(dossiers.get(f.id), contacts.get(f.id))]
