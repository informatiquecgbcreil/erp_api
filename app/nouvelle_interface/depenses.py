"""Les dépenses : en ajouter une, retrouver les autres, voir ce qui cloche.

La dépense naît avec ses parts écrites : qui la paie, et combien. Un poste ne
donne jamais plus que ce qui lui reste (``app/services/financements``) ; ce qui
manque est payé par un autre poste ou par les fonds propres, et c'est la
personne qui choisit.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from flask import abort, render_template, request, url_for
from sqlalchemy import and_, func, or_

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import Depense, DepenseAffectation, FactureAchat, FactureLigne, LigneBudget, Subvention
from app.nouvelle_interface import active
from app.nouvelle_interface.finances import annee_par_defaut, compter, dire_date, liens, nom_poste, onglets, visibles
from app.nouvelle_interface.paiements import euros
from app.rbac import can
from app.services import depenses_suspectes as suspectes
from app.services import financements as argent
from app.utils.dates import utcnow
from app.utils.montants import MontantIllisible, lire_montant_strict

LISTE, SAISIE = "budget.depenses_list", "budget.depense_new"
MODES = (("CB", "Carte"), ("Virement", "Virement"), ("Chèque", "Chèque"), ("Espèces", "Espèces"))
MAX_LIGNES = 60
#: Au-delà, la liste des autres payeurs se déplie.
MAX_RELAIS = 5
#: Un deuxième appui sur « Enregistrer » n'est pas un deuxième achat.
DOUBLE_APPUI = timedelta(minutes=2)
FONDS_PROPRES = "fp"


def demandee() -> bool:
    return active() and request.args.get("vue") != "complete"


class Refus(ValueError):
    """Une phrase à montrer telle quelle ; rien n'a été enregistré."""


# --------------------------------------------------------------- la liste

def _criteres() -> list:
    from app.budget.routes import _criteres_visibles

    return _criteres_visibles()


def _vivante():
    return func.coalesce(Depense.est_supprimee, False).is_(False)


def _facture_jointe():
    """Un document sur la dépense, ou celui de la facture à plusieurs lignes."""
    return or_(Depense.documents.any(), Depense.facture_ligne.has(FactureLigne.facture.has(
        func.coalesce(FactureAchat.filename, "") != "")))


def a_facture(d: Depense) -> bool:
    return bool(d.documents or (d.facture_ligne and d.facture_ligne.facture and d.facture_ligne.facture.filename))


def _payee_par(subvention_id: int):
    """La règle du justificatif : une part écrite, ou toute la dépense si aucune part ne l'est."""
    return or_(Depense.affectations.any(DepenseAffectation.subvention_id == subvention_id),
               and_(~Depense.affectations.any(), Depense.budget_source.has(
                   and_(LigneBudget.subvention_id == subvention_id, LigneBudget.nature == "charge"))))


def _montant_cherche(texte: str) -> float | None:
    if not re.fullmatch(r"[\d\s\u00a0\u202f.,€]+", texte):
        return None
    try:
        return lire_montant_strict(texte)
    except MontantIllisible:
        return None


def requete(annee: int | None, q: str = "", filtre: str = "", subvention_id: int | None = None, ligne_id: int | None = None):
    criteres = _criteres()
    r = (Depense.query.outerjoin(LigneBudget, Depense.ligne_budget_id == LigneBudget.id)
         .outerjoin(Subvention, LigneBudget.subvention_id == Subvention.id)
         .filter(_vivante(), suspectes.visibles(*criteres)))
    if annee and 1900 < annee < 2200:
        # Une dépense sans poste n'a pas d'exercice : sa date de paiement la range, sinon personne ne la verrait.
        r = r.filter(or_(Subvention.annee_exercice == annee, and_(
            Depense.ligne_budget_id.is_(None), Depense.date_paiement >= date(annee, 1, 1), Depense.date_paiement <= date(annee, 12, 31))))
    if subvention_id:
        r = r.filter(_payee_par(subvention_id))
    if ligne_id:
        r = r.filter(or_(Depense.ligne_budget_id == ligne_id, Depense.affectations.any(DepenseAffectation.ligne_budget_id == ligne_id)))
    if q:
        from app.services.recherche_texte import filtre_mots

        colonnes = [Depense.libelle, Depense.fournisseur, Depense.reference_piece, Subvention.nom, LigneBudget.libelle]
        montant = _montant_cherche(q)
        if montant is None:
            r = filtre_mots(r, q, colonnes)
        else:
            r = r.filter(or_(func.abs(Depense.montant - montant) < 0.005,
                             *[func.coalesce(c, "").contains(q.strip(), autoescape=True) for c in colonnes]))
    if filtre == "sans_facture":
        r = r.filter(~_facture_jointe())
    elif filtre == "a_verifier":
        r = suspectes.garder_les_suspectes(r, *criteres)
    return r


FILTRES = (("", "Toutes"), ("sans_facture", "Sans facture"), ("a_verifier", "À vérifier"))
SOUCIS = {suspectes.ZERO: "Montant à vérifier", suspectes.TROP: "Partage à revoir", suspectes.INCOMPLETE: "Partage incomplet"}


def _portee() -> dict:
    """Ce que l'adresse demande de garder d'une recherche à l'autre."""
    sub, ligne = request.args.get("subvention_id", type=int), request.args.get("ligne_budget_id", type=int)
    return {**({"subvention_id": sub} if sub else {}), **({"ligne_budget_id": ligne} if ligne else {})}


def _nom_portee(portee: dict) -> str:
    from app.nouvelle_interface.finances import ou_refus

    if "ligne_budget_id" in portee:
        l = db.get_or_404(LigneBudget, portee["ligne_budget_id"])
        return f"{ou_refus(l.subvention_id).nom}, {nom_poste(l)}"
    return ou_refus(portee["subvention_id"]).nom if portee else ""


def chercher(annee: int | None = None) -> dict:
    q, portee = " ".join((request.args.get("q") or "").split())[:80], _portee()
    filtre = request.args.get("filtre") if request.args.get("filtre") in ("sans_facture", "a_verifier") else ""
    annee = None if portee else annee or request.args.get("annee", type=int)

    def r(f):
        return requete(annee, q, f, portee.get("subvention_id"), portee.get("ligne_budget_id"))

    garde = {**portee, **({"annee": annee} if annee else {}), "q": q or None}
    nb, total = r(filtre).with_entities(func.count(Depense.id), func.coalesce(func.sum(Depense.montant), 0.0)).one()
    limite = nb if request.args.get("tout") == "1" else MAX_LIGNES
    lignes = (r(filtre).options(db.selectinload(Depense.documents), db.joinedload(Depense.facture_ligne).joinedload(FactureLigne.facture))
              .order_by(Depense.date_paiement.desc().nullslast(), Depense.id.desc()).limit(limite).all())
    natures = suspectes.natures(d.id for d in lignes)
    if nb:
        titre = f"{compter(nb, 'dépense')}, {euros(total)}"
    else:
        titre = "Rien à régler ici" if filtre and not q else "Aucune dépense ne correspond" if q else "Aucune dépense"
    return {
        "q": q, "filtre": filtre, "titre": titre, "encore": max(0, nb - limite), "tout": url_for(LISTE, **garde, filtre=filtre or None, tout=1),
        "filtres": [{"cle": cle, "nom": f"{nom} : {nb if cle == filtre else r(cle).count()}", "ici": cle == filtre,
                     "lien": url_for(LISTE, **garde, filtre=cle or None)} for cle, nom in FILTRES],
        "lignes": [{"id": d.id, "nom": d.libelle, "dit": ", ".join(x for x in (d.fournisseur, dire_date(d.date_paiement)) if x),
                    "combien": euros(d.montant), "souci": SOUCIS.get(natures.get(d.id)) or ("" if a_facture(d) else "Sans facture"),
                    "lien": url_for(LISTE, **garde, filtre=filtre or None, i=d.id), "resume": url_for("nouvelle.depense_resume", depense_id=d.id)}
                   for d in lignes]}


def ou_refus(depense_id: int) -> Depense:
    from app.budget.routes import depense_visible

    d = db.get_or_404(Depense, depense_id)
    if d.est_supprimee:
        abort(404)
    if not depense_visible(d):
        abort(403)
    return d


def panneau(d: Depense) -> dict:
    nature, peut, ecart = suspectes.natures([d.id]).get(d.id), can("depenses:create"), round(float(d.total_affecte or 0) - float(d.montant or 0), 2)
    corriger = url_for("budget.depense_edit", depense_id=d.id)
    souci = {
        suspectes.ZERO: ("Le montant est à 0 €", "Il a sans doute été mal lu à la saisie. Reprenez-le sur la facture.", "Corriger le montant"),
        suspectes.INCOMPLETE: (f"{euros(-ecart)} ne sont payés par personne",
                               f"La dépense fait {euros(d.montant)}, mais {euros(d.total_affecte)} seulement sont répartis.", "Compléter le partage"),
        suspectes.TROP: ("Le partage ne fait pas le compte", f"La dépense fait {euros(d.montant)}, mais {euros(d.total_affecte)} sont répartis.",
                         "Revoir le partage"),
    }.get(nature)
    parts = [{"nom": ", ".join(x for x in (a.subvention.nom, nom_poste(a.ligne_budget) if a.ligne_budget else "") if x)
              if a.subvention else a.source_label, "combien": euros(a.montant)} for a in d.affectations]
    if not parts and d.budget_source:
        parts = [{"nom": f"{d.budget_source.source_sub.nom}, {nom_poste(d.budget_source)}", "combien": euros(d.montant)}]
    documents = [{"nom": x.original_name, "lien": url_for("budget.depense_doc_download", doc_id=x.id)} for x in d.documents]
    facture = d.facture_ligne.facture if d.facture_ligne else None
    if facture and facture.filename:
        documents.append({"nom": facture.original_name or "Facture à plusieurs lignes",
                          "lien": url_for("inventaire.facture_download", facture_id=facture.id) if can("inventaire:view") else ""})
    mode = dict(MODES).get(d.mode_paiement or "", d.mode_paiement or "")
    detail = ", ".join(x for x in (f"Chez {d.fournisseur}" if d.fournisseur else "", f"le {dire_date(d.date_paiement)}" if d.date_paiement else "",
                                   f"par {mode.lower()}" if mode else "") if x)
    return {"id": d.id, "nom": d.libelle, "detail": detail[:1].upper() + detail[1:], "combien": euros(d.montant),
            "souci": {"titre": souci[0], "dit": souci[1], "geste": souci[2] if peut else "", "lien": corriger} if souci else None,
            "parts": parts, "documents": documents, "peut": peut, "modifier": corriger}


def page_liste() -> dict:
    portee = _portee()
    nom = _nom_portee(portee)
    annees = sorted({a for (a,) in db.session.query(Subvention.annee_exercice).filter(
        Subvention.est_archive.is_(False), *_criteres()).distinct() if a}, reverse=True)
    annee = request.args.get("annee", type=int) or annee_par_defaut(annees)
    i = request.args.get("i", type=int)
    return {
        "onglets": onglets(LISTE), "annee": annee, "annees": [(a, str(a)) for a in sorted(set(annees) | {annee}, reverse=True)],
        "portee": nom, "champs": portee, "recherche": chercher(annee), "choisie": panneau(ou_refus(i)) if i else None,
        "ajouter": can("depenses:create"),
        "liens": liens(("Saisir une facture à plusieurs lignes", "inventaire.facture_new", "inventaire:edit", {}),
                       ("Exporter dans un tableur", "main.export_depenses_csv", "depenses:view", {}),
                       ("Écran complet", LISTE, "", {"vue": "complete", **portee})),
    }


def repondre_liste() -> str:
    return render_template("nouvelle/depenses.html", page=page_liste(), AIDE_PAGE=AIDE_NOUVELLE["depenses"])


# ---------------------------------------------------------- la saisie

def _entier(texte) -> int:
    return int(texte) if str(texte or "").isdigit() and len(str(texte)) < 10 else 0


def _montant(texte) -> tuple[float, str]:
    """(montant, ce qui ne va pas)."""
    if not (texte or "").strip():
        return 0.0, "Indiquez le montant payé."
    try:
        montant = lire_montant_strict(texte, nom="Le montant payé")
    except MontantIllisible as erreur:
        return 0.0, str(erreur)
    if montant < 0:
        return 0.0, "Un avoir ou un remboursement se saisit dans l'écran complet."
    return montant, "" if montant else "Le montant payé doit être supérieur à 0 €."


def _date(texte) -> date | None:
    try:
        jour = date.fromisoformat((texte or "").strip())
    except ValueError:
        return None
    return jour if 2000 <= jour.year <= date.today().year + 1 else None


def _doublon(v, montant: float) -> str:
    """Même somme, même fournisseur, à quelques semaines près : sans doute la même facture."""
    from app.services.recherche_texte import normaliser_saisie

    qui, quoi, jour = normaliser_saisie(v.get("fournisseur") or "").strip(), normaliser_saisie(v.get("libelle") or "").strip(), _date(v.get("date_paiement"))
    if not montant or not (qui or quoi):
        return ""
    proches = Depense.query.filter(_vivante(), suspectes.visibles(*_criteres()), func.abs(Depense.montant - montant) < 0.005)
    if jour:
        proches = proches.filter(Depense.date_paiement >= jour - timedelta(days=45), Depense.date_paiement <= jour + timedelta(days=45))
    for d in proches.order_by(Depense.id.desc()).limit(50):
        if (normaliser_saisie(d.fournisseur or "").strip() == qui) if qui and d.fournisseur else normaliser_saisie(d.libelle).strip() == quoi:
            return (f"Une dépense de {euros(montant)}{f' chez {d.fournisseur}' if d.fournisseur else ''} existe déjà"
                    f"{f', le {dire_date(d.date_paiement)}' if d.date_paiement else ''} : {d.libelle}.")
    return ""


def calcul(v) -> dict:
    """Relit la saisie : qui peut payer, combien, et ce qu'il manque pour enregistrer."""
    montant, faute = _montant(v.get("montant"))
    subs = [s for s in visibles().order_by(Subvention.nom, Subvention.id) if argent.etat(s) == "en_cours" and argent.postes(s)]
    voulue = next((s for s in subs if s.id == _entier(v.get("subvention_id"))), None)
    annees = sorted({s.annee_exercice for s in subs}, reverse=True)
    # L'année choisie l'emporte ; un financement d'une autre année n'est alors plus proposé.
    annee = _entier(v.get("annee")) or (voulue.annee_exercice if voulue else annee_par_defaut(annees))
    if annee not in annees and annees:
        annee = annee_par_defaut(annees)
    subs = [s for s in subs if s.annee_exercice == annee]
    sub = next((s for s in subs if voulue and s.id == voulue.id), subs[0] if len(subs) == 1 else None)
    restes = argent.restes(sub) if sub else {}
    lignes = argent.postes(sub) if sub else []
    ligne = next((l for l in lignes if l.id == _entier(v.get("ligne_budget_id"))), lignes[0] if len(lignes) == 1 else None)
    dispo = restes.get(ligne.id, 0.0) if ligne else 0.0
    pris = min(montant, dispo)
    trou = round(montant - pris, 2) if ligne else 0.0
    relais, choisi = [], None
    if trou > 0.009:
        relais.append({"cle": FONDS_PROPRES, "nom": "Fonds propres du centre", "dit": "", "ligne": None})
        # Le même dossier d'abord, puis le même secteur : les partages les plus naturels.
        for s in sorted(subs, key=lambda s: (s.id != sub.id, s.secteur != sub.secteur, s.nom.lower())):
            encore = argent.restes(s)
            plafond = max(0.0, argent.reste(s) - (pris if s.id == sub.id else 0))
            for l in argent.postes(s):
                libre = round(min(encore[l.id], plafond), 2)
                if l.id != ligne.id and argent.centimes(libre) >= argent.centimes(trou):
                    relais.append({"cle": str(l.id), "nom": f"{s.nom}, {nom_poste(l)}", "dit": f"reste {euros(libre)}", "ligne": l})
        choisi = next((x for x in relais if x["cle"] == (v.get("relais") or "")), None)
    manque = (faute or ("Choisissez le financement qui paie." if not sub else "" if ligne else "Choisissez le poste.")
              or ("Choisissez qui paie la différence." if trou > 0.009 and not choisi else ""))
    if not subs:
        manque = "Aucun financement n'a de budget à dépenser."
    return {
        "montant": montant, "annee": annee, "annees": annees, "subs": subs, "sub": sub, "ligne": ligne, "pris": pris, "trou": trou,
        "relais": relais, "choisi": choisi, "manque": manque, "faute": faute if (v.get("montant") or "").strip() else "",
        "financements": [{"id": s.id, "nom": s.nom, "ici": s is sub} for s in subs],
        "postes": [{"id": l.id, "nom": nom_poste(l), "dit": f"reste {euros(restes[l.id])}" if restes[l.id] > 0.009 else "tout est dépensé",
                    "ici": l is ligne} for l in lignes],
        "autres": [{"cle": x["cle"], "nom": x["nom"], "dit": x["dit"], "ici": x is choisi} for x in relais],
        "apres": f"Après cet achat, il restera {euros(dispo - montant)} pour « {nom_poste(ligne)} »." if ligne and montant and trou <= 0.009 else "",
        "trou_dit": f"Il manque {euros(trou)} sur ce poste." if trou > 0.009 and pris else "Ce poste n'a plus d'argent." if trou > 0.009 else "",
        "partage": (f"{euros(pris)} pour {sub.nom}, {euros(trou)} pour {choisi['nom']}." if pris else f"{euros(trou)} pour {choisi['nom']}.")
        if choisi else "",
        "doublon": _doublon(v, montant),
    }


def page_saisie(v=None, probleme: str = "") -> dict:
    v = dict(v or {})
    if not v:
        v = {cle: request.args[cle] for cle in ("subvention_id", "ligne_budget_id", "annee") if request.args.get(cle)}
        if "subvention_id" not in v and "ligne_budget_id" in v:
            l = db.session.get(LigneBudget, _entier(v["ligne_budget_id"]))
            v["subvention_id"] = str(l.subvention_id) if l else ""
        v["date_paiement"] = date.today().isoformat()
    return {"v": v, "c": calcul(v), "probleme": probleme, "modes": MODES,
            "retour": url_for("main.subventions_list") if can("subventions:view") else url_for(LISTE) if can("depenses:view") else "",
            "liens": liens(("Entrer aussi le matériel dans l'inventaire", SAISIE, "inventaire:edit", {"vue": "complete"}),
                           ("Saisir une facture à plusieurs lignes", "inventaire.facture_new", "inventaire:edit", {}),
                           ("Écran complet", SAISIE, "", {"vue": "complete"}))}


def repondre_saisie(v=None, probleme: str = "") -> str:
    faite = request.args.get("faite", type=int)
    if faite and v is None:
        return render_template("nouvelle/depense_notee.html", page=notee(ou_refus(faite)), AIDE_PAGE=AIDE_NOUVELLE["depense_ajouter"])
    return render_template("nouvelle/depense_ajouter.html", page=page_saisie(v, probleme), AIDE_PAGE=AIDE_NOUVELLE["depense_ajouter"])


def notee(d: Depense) -> dict:
    parts = [a for a in d.affectations if a.montant]
    sub = parts[0].subvention if parts else None
    if len(parts) == 1 and parts[0].ligne_budget:
        l = parts[0].ligne_budget
        reste = f"Il reste {euros(argent.restes(l.source_sub).get(l.id, 0))} pour « {nom_poste(l)} », sur {l.source_sub.nom}."
    else:
        reste = "Payée par " + " et ".join(f"{a.source_label} ({euros(a.montant)})" for a in parts) + "."
    return {"titre": f"{d.libelle}, {euros(d.montant)} : c'est noté", "reste": reste, "facture": a_facture(d), "id": d.id,
            "encore": url_for(SAISIE, **({"subvention_id": sub.id} if sub else {})),
            "voir": url_for(LISTE, i=d.id) if can("depenses:view") else "", "retour": url_for("main.subventions_list") if can("subventions:view") else ""}


def enregistrer(v, fichier=None) -> Depense:
    """La dépense et ses parts, ou ``Refus``."""
    from app.budget.routes import allowed_file, enregistrer_document
    from app.services.encaissements import verrouiller

    libelle, jour = " ".join((v.get("libelle") or "").split())[:255], _date(v.get("date_paiement"))
    if fichier is not None and fichier.filename and not allowed_file(fichier.filename):
        raise Refus("Ce fichier n'est pas accepté : prenez une photo, ou choisissez un PDF.")
    c = calcul(v)
    if not libelle:
        raise Refus("Indiquez ce que vous avez acheté.")
    if jour is None:
        raise Refus("Indiquez le jour du paiement.")
    fournisseur = " ".join((v.get("fournisseur") or "").split())[:180] or None
    if not c["manque"]:
        # Quelqu'un d'autre dépense peut-être sur le même poste : on relit une fois seul.
        for ident in sorted({c["sub"].id} | ({c["choisi"]["ligne"].subvention_id} if c["choisi"] and c["choisi"]["ligne"] else set())):
            verrouiller("subvention", ident)
        db.session.expire_all()
        c = calcul(v)
    # Avant de dire « ce poste n'a plus d'argent » : c'est peut-être cet achat qui vient de le vider.
    deja = Depense.query.filter(
        _vivante(), suspectes.visibles(*_criteres()), Depense.libelle == libelle, Depense.date_paiement == jour,
        func.abs(Depense.montant - c["montant"]) < 0.005, func.coalesce(Depense.fournisseur, "") == (fournisseur or ""),
        Depense.created_at >= utcnow() - DOUBLE_APPUI).first() if c["montant"] else None
    if deja is not None:
        return deja
    if c["manque"]:
        raise Refus(c["manque"])
    ligne, relais = c["ligne"], c["choisi"]
    # Un poste qui ne paie rien n'est pas celui de la dépense.
    titulaire = ligne if c["pris"] > 0 or relais["ligne"] is None else relais["ligne"]
    d = Depense(ligne_budget_id=titulaire.id, libelle=libelle, montant=c["montant"], date_paiement=jour, fournisseur=fournisseur,
                mode_paiement=v.get("mode_paiement") if v.get("mode_paiement") in dict(MODES) else None)
    if c["pris"] > 0:
        d.affectations.append(DepenseAffectation(source_type="subvention", subvention_id=c["sub"].id, ligne_budget_id=ligne.id, montant=c["pris"]))
    if relais and relais["ligne"] is None:
        d.affectations.append(DepenseAffectation(source_type="fonds_propres", libelle_source="Fonds propres", montant=c["trou"]))
    elif relais:
        d.affectations.append(DepenseAffectation(source_type="subvention", subvention_id=relais["ligne"].subvention_id,
                                                 ligne_budget_id=relais["ligne"].id, montant=c["trou"]))
    db.session.add(d)
    db.session.flush()
    if fichier is not None and fichier.filename:
        enregistrer_document(d, fichier)
    db.session.commit()
    return d
