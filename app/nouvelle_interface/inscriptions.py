"""Les inscriptions de l'année : la liste, une inscription à côté, et le guichet.

Mêmes adresses que les écrans habituels, ouverts avec ``?vue=complete`` ; mêmes
portes et même moteur (``app/inscriptions_annuelles``). Une seule différence de
circuit, au guichet : quand aucune fiche ne ressemble à la personne, la sienne
est créée tout de suite. Le bulletin n'attend une fiche que s'il faut choisir.
"""
from __future__ import annotations

import re
from datetime import date

from flask import request, url_for

from app.extensions import db
from app.models import InscriptionAnnuelle
from app.nouvelle_interface import active
from app.nouvelle_interface.paiements import compte, euros, modes
from app.rbac import can
from app.services import inscriptions_annuelles as moteur
from app.services.cotisations import libelle_annee_scolaire
from app.services.inscriptions_a_verifier import a_verifier

LISTE, SAISIE = "inscriptions_annuelles.index", "inscriptions_annuelles.nouvelle"
MAX_LIGNES = 100
MAX_RESSEMBLANCES = 3
#: Peu d'ateliers : tous sous les yeux. Au-delà, chaque secteur se déplie.
MAX_ATELIERS_OUVERTS = 14

FILTRES = {
    "": ("Toutes", lambda i: True),
    "a_regler": ("À régler", lambda i: i.reglement_statut != "complet"),
    "pas_venues": ("Pas encore venues", lambda i: i.statut != "active"),
    "a_relier": ("À relier à une fiche", lambda i: not i.participant_id),
}


def liste_demandee() -> bool:
    """La liste simple, sauf si le lien porte un filtre qu'elle ne connaît pas (bénévoles, secteur…)."""
    return active() and not any(v.strip() for cle, v in request.args.items()
                                if cle not in ("annee", "q", "i", "filtre", "tout", "embed"))


def saisie_demandee() -> bool:
    return active() and request.args.get("vue") != "complete"


def vient_d_ici() -> bool:
    """Le formulaire envoyé est celui de la nouvelle interface."""
    return request.values.get("ecran") == "simple"


def retour(inscription) -> str | None:
    """Où revenir après un geste fait depuis un écran simple."""
    ecran = request.values.get("ecran")
    if ecran == "paiements":
        return url_for("main.impayes", annee=inscription.annee_scolaire, i=f"b{inscription.id}")
    if ecran == "faite":
        return url_for("nouvelle.inscription_faite", inscription_id=inscription.id)
    return url_for(LISTE, annee=inscription.annee_scolaire, i=inscription.id) if vient_d_ici() else None


# ------------------------------------------------------------- la liste

def _visibles(annee: int):
    from app.inscriptions_annuelles.routes import _restreindre_a_mon_secteur

    return _restreindre_a_mon_secteur(InscriptionAnnuelle.query.filter(
        InscriptionAnnuelle.annee_scolaire == annee, InscriptionAnnuelle.statut != "annulee"))


def _taille(i) -> str:
    return f"Famille, {i.nb_personnes} personnes" if i.est_familiale and i.nb_personnes > 1 else "Une personne"


def _etat(i) -> str:
    if i.reglement_statut == "complet":
        return "Réglé"
    if not (i.reglement_du or 0) > 0:
        return "Montant à préciser"
    return f"Reste {euros(i.reglement_reste)}"


def chercher(texte: str, filtre: str, annee: int) -> dict:
    from app.services.recherche_texte import filtre_personnes

    texte, filtre = " ".join((texte or "").split())[:80], filtre if filtre in FILTRES else ""
    q = _visibles(annee).options(db.selectinload(InscriptionAnnuelle.membres))
    if any(c.isalnum() for c in texte):
        q = filtre_personnes(q, texte, modele=InscriptionAnnuelle)
    trouvees = q.order_by(db.func.lower(InscriptionAnnuelle.prenom), db.func.lower(InscriptionAnnuelle.nom),
                          InscriptionAnnuelle.id).all()
    # Les compteurs suivent la recherche : ils disent ce que chaque bouton montrera.
    filtres = [{"cle": cle, "nom": nom, "nb": sum(1 for i in trouvees if garde(i)), "ici": cle == filtre}
               for cle, (nom, garde) in FILTRES.items()]
    gardees = [i for i in trouvees if FILTRES[filtre][1](i)]
    limite = len(gardees) if request.args.get("tout") == "1" else MAX_LIGNES
    return {"q": texte, "filtre": filtre, "filtres": filtres, "annee": annee, "nb": len(gardees),
            "encore": max(0, len(gardees) - limite),
            "gens": [{"id": i.id, "nom": i.nom_complet, "detail": _taille(i), "etat": _etat(i),
                      "doit": i.reglement_statut != "complet"} for i in gardees[:limite]]}


def page() -> dict:
    from app.inscriptions_annuelles.routes import _annee_demandee, _portee_globale, _secteur_utilisateur

    annee, numero = _annee_demandee(), request.args.get("i") or ""
    synchronisee = _resynchroniser(annee)
    choisie = _visible(int(numero)) if numero.isascii() and numero.isdigit() and len(numero) < 10 else None
    sans = moteur.participants_sans_bulletin(annee, secteur=None if _portee_globale() else (_secteur_utilisateur() or None))
    liens = []
    if sans:
        liens.append((f"Venus sans s'inscrire : {len(sans)}", url_for("inscriptions_annuelles.a_regulariser", annee=annee)))
    nb = a_verifier(annee, _visibles(annee).all())["nb"]
    if nb:
        liens.append((f"À vérifier : {nb}", url_for("inscriptions_annuelles.a_verifier_liste", annee=annee)))
    liens.append(("Ateliers demandés et bénévoles", url_for(LISTE, annee=annee, vue="complete")))
    if can("inscriptions_annuelles:export"):
        liens.append(("Exporter en Excel", url_for("inscriptions_annuelles.export", annee=annee)))
    from app.nouvelle_interface.mineurs import onglets
    return {
        "onglets": onglets(LISTE), "modes": modes(), "annee": annee, "libelle": libelle_annee_scolaire(annee), "annees": [(a, libelle_annee_scolaire(a)) for a in
                                                                             sorted({*moteur.annees_disponibles(), annee}, reverse=True)],
        "recherche": chercher(request.args.get("q") or "", request.args.get("filtre") or "", annee),
        "choisie": panneau(choisie) if choisie else None, "numero": numero, "synchronisee": synchronisee, "liens": liens,
        "peut_inscrire": can("inscriptions_annuelles:edit"),
    }


def _resynchroniser(annee: int) -> bool:
    """Comme l'écran habituel : venues et règlements notés ailleurs entre-temps."""
    from flask import current_app

    try:
        moteur.rafraichir_statuts(annee)
        moteur.rafraichir_reglements(annee)
        return True
    except Exception:  # noqa: BLE001 — la liste s'affiche quand même, et le dit
        db.session.rollback()
        current_app.logger.exception("Échec de la resynchronisation des inscriptions annuelles %s-%s", annee, annee + 1)
        return False


# --------------------------------------------------------- une inscription

def _visible(numero: int):
    from app.inscriptions_annuelles.routes import _accessible

    i = db.session.get(InscriptionAnnuelle, numero)
    return i if i is not None and _accessible(i) else None


def ressemblances(nom: str, prenom: str) -> list[dict]:
    """De quoi reconnaître la personne, sans ses coordonnées. Hors de son secteur,
    la fiche se signale mais ne se choisit pas : la porte du rattachement est la même."""
    from app.inscriptions_annuelles.routes import _participant_accessible
    from app.nouvelle_interface.personnes import _reconnaitre
    from app.services.doublons import candidats_doublons

    fiches = candidats_doublons(nom, prenom)[:MAX_RESSEMBLANCES]
    return [{**ligne, "accessible": _participant_accessible(p)} for ligne, p in zip(_reconnaitre(fiches), fiches)]


def _doublons(i) -> list[dict]:
    if i.participant_id or i.statut == "annulee" or not can("inscriptions_annuelles:edit"):
        return []
    return ressemblances(i.nom, i.prenom)


def panneau(i) -> dict:
    from app.nouvelle_interface.personnes import _date_entiere, peut_ouvrir

    etat = moteur.etat_reglement(i)
    if i.statut == "annulee":
        venue = "Inscription annulée."
    elif i.statut == "active":
        venue = f"Première venue : {_date_entiere(i.premiere_participation_le)}." if i.premiere_participation_le else "Déjà venue."
    else:
        venue = "Première venue attendue."
    return {
        "id": i.id, "annee": i.annee_scolaire, "nom": i.nom_complet, "detail": _taille(i), "telephone": i.telephone or "",
        "appeler": re.sub(r"[^\d+]", "", i.telephone or ""), **compte(etat["du"], etat["regle"], etat["reste"]),
        "trop_percu": euros(etat["trop_percu"]) if etat["trop_percu"] > 0.009 else "",
        "membres": [m.nom_complet for m in i.membres] if i.est_familiale else [],
        "ateliers": [a.nom for a in i.ateliers], "souhait": i.ateliers_libre or "", "venue": venue,
        "sans_fiche": not i.participant_id and i.statut != "annulee", "doublons": _doublons(i),
        "peut_editer": can("inscriptions_annuelles:edit"),
        "peut_encaisser": can("inscriptions_annuelles:reglement") and etat["reste"] > 0.009 and i.statut != "annulee",
        "action": url_for("inscriptions_annuelles.reglement", inscription_id=i.id),
        "fiche": url_for("participants.synthese_participant", participant_id=i.participant_id)
        if i.participant and peut_ouvrir(i.participant) else "",
    }


# ------------------------------------------------------------- le guichet

def page_saisie(annee: int, *, participant=None, saisie=None, probleme: str = "", deja=None) -> dict:
    """``saisie`` : ce qui vient d'être envoyé et n'a pas pu être enregistré."""
    from app.inscriptions_annuelles.routes import _portee_globale, _secteur_utilisateur, _tarifs_annee
    from app.secteurs import get_secteur_labels

    if saisie is None:
        saisie = moteur.prefill_depuis_participant(participant) if participant is not None else request.args
    lire = saisie.getlist if hasattr(saisie, "getlist") else lambda _cle: []
    secteur = None if _portee_globale() else (_secteur_utilisateur() or None)
    ateliers = {}
    for a in moteur.ateliers_proposables(secteur):
        ateliers.setdefault(a.secteur or "Autres", []).append({"id": a.id, "nom": a.nom})
    cochees, nb = set(lire("ateliers")), sum(len(v) for v in ateliers.values())
    tarifs = _tarifs_annee(annee)
    return {
        "annee": annee, "libelle": libelle_annee_scolaire(annee), "saisie": saisie, "probleme": probleme, "deja": deja,
        "deja_en_famille": deja is not None and moteur.cle_nom(deja.nom, deja.prenom) != moteur.cle_nom(
            saisie.get("nom"), saisie.get("prenom")),
        "participant": participant,
        "famille": saisie.get("type_inscription") == "familiale",
        "membres": [{"prenom": p, "nom": n, "ne": d} for p, n, d in zip(
            lire("membre_prenom"), lire("membre_nom"), lire("membre_date_naissance")) if p.strip()],
        "ateliers": [{"nom": nom, "liste": liste, "ouvert": nb <= MAX_ATELIERS_OUVERTS or any(str(a["id"]) in cochees for a in liste)}
                     for nom, liste in ateliers.items()],
        "plusieurs_secteurs": len(ateliers) > 1, "cochees": cochees,
        "secteurs": get_secteur_labels(active_only=True),
        "secteur": saisie.get("secteur_orienteur") or _secteur_utilisateur(),
        "tarifs": tarifs, "manque": [t for t, montant in tarifs.items() if montant is None],
        "dits": {t: euros(m) for t, m in tarifs.items() if m is not None},
        "modes": modes(), "peut_encaisser": can("inscriptions_annuelles:reglement"),
        "plus": any(saisie.get(c) for c in ("adresse", "code_postal", "ville", "email", "genre", "benevolat_souhaite", "commentaire"))
        and participant is None,
    }


def bulletin_du_meme_nom(nom: str, prenom: str, annee: int, naissance: date | None = None):
    """Déjà inscrite cette année, seule ou avec sa famille ? La même question que
    pour une personne qui a une fiche, posée ici par le nom : deux postes
    saisissent parfois la même famille."""
    cle = moteur.cle_nom(nom, prenom)
    if cle is None:
        return None
    visibles = _visibles(annee).options(db.selectinload(InscriptionAnnuelle.membres)).order_by(
        InscriptionAnnuelle.id.desc()).all()
    for i in visibles:
        if moteur.cle_nom(i.nom, i.prenom) == cle:
            return i
    for i in visibles:
        for m in i.membres:
            if moteur.cle_nom(m.nom_effectif(), m.prenom) == cle and not (
                    naissance and m.date_naissance and naissance != m.date_naissance):
                return i
    return None


def somme_recue(inscription, saisie) -> float:
    """Ce qui est encaissé maintenant : 0 si la personne paie plus tard. ``ValueError`` : message à afficher."""
    from app.nouvelle_interface.paiements import lire_somme

    if (not can("inscriptions_annuelles:reglement") or saisie.get("mode") in (None, "", "plus_tard")
            or not (saisie.get("montant") or "").strip(" 0,.€")):
        return 0.0
    return lire_somme(saisie, moteur.calculer_cout(inscription)["total"])


def page_faite(i) -> dict:
    from app.nouvelle_interface.accueil import _sans_casser
    from app.nouvelle_interface.mineurs import enfants_du_bulletin

    p = panneau(i)
    return {**p, "enfants": _sans_casser(lambda: enfants_du_bulletin(i), []) if can("participants:edit") else [], "phrase": f"{i.nom_complet}{' et sa famille' if p['membres'] else ''} : inscription enregistrée",
            "compte": ("Montant à préciser : le tarif de l'année n'est pas complet." if p["du"] <= 0 else
                       "Tout est réglé." if p["reste"] <= 0.009 else
                       f"{p['regle_dit']} payés, il reste {p['reste_dit']} à payer." if p["regle"] > 0 else f"Il reste {p['reste_dit']} à payer.")}
