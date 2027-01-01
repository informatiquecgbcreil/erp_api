"""Qui doit payer : une ligne par personne ou par famille, et l'encaissement à côté.

Même adresse que les impayés habituels (``main.impayes``), qui restent ouverts
avec ``?vue=complete``. Eux donnent une ligne par cotisation ; à l'accueil, on
encaisse une famille d'un coup. La somme reçue est UN encaissement, réparti sur
les cotisations dues, l'adhésion d'abord : la règle des bulletins d'inscription.

Les inscriptions qui n'ont pas encore de fiche n'ont pas de cotisation : elles
manquaient à la liste. Elles y sont ici, et s'encaissent sur leur bulletin.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta

from flask import abort, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import MODES_PAIEMENT, MODES_PAIEMENT_LABELS, Cotisation, InscriptionAnnuelle, Participant, SuiviRappel
from app.nouvelle_interface import active
from app.nouvelle_interface.appel import nom_de
from app.rbac import can
from app.services.access_scope import own_sector
from app.services.cotisations import annee_scolaire_courante, annees_scolaires_disponibles, libelle_annee_scolaire, marques_relance
from app.services.modules import module_enabled

PAGE = "main.impayes"
CLE = re.compile(r"[pfb]\d{1,9}")
#: Au-delà, on ne lit plus une liste : on cherche.
MAX_LIGNES = 100


def demandee() -> bool:
    """L'écran simple, sauf si le lien porte un filtre qu'il ne connaît pas (le secteur)."""
    return active() and not any(v.strip() for cle, v in request.args.items() if cle not in ("annee", "q", "i", "tout", "embed"))


# ----------------------------------------------------------------- mots

def euros(montant) -> str:
    """« 23 € », « 137,50 € », « 1 250 € »."""
    montant = round(float(montant or 0), 2)
    texte = f"{montant:,.2f}".replace(",", "\u202f").replace(".", ",")
    return (texte[:-3] if texte.endswith(",00") else texte) + "\u00a0€"


def pour_un_champ(montant) -> str:
    texte = f"{float(montant or 0):.2f}".replace(".", ",")
    return texte[:-3] if texte.endswith(",00") else texte


def modes() -> list[tuple[str, str]]:
    return [(m, MODES_PAIEMENT_LABELS[m]) for m in MODES_PAIEMENT]


def onglets(ici: str) -> list[dict]:
    choix = [("Qui doit payer", PAGE, "cotisations:view"), ("Caisse", "main.caisse", "caisse:view")]
    return [{"nom": nom, "lien": url_for(page), "ici": page == ici} for nom, page, droit in choix if can(droit)]


def annee_demandee() -> int:
    try:
        return max(2000, min(2100, int(request.values.get("annee") or "")))
    except ValueError:
        return annee_scolaire_courante()


# -------------------------------------------------------------- qui doit

def _dossiers(annee: int, *, dues: bool = True, cle: str = "") -> dict[str, dict]:
    """Les cotisations de l'année, regroupées par famille ou par personne.

    La portée est celle des impayés habituels, cotisation par cotisation : sans
    vue sur tous les secteurs, une adhésion familiale se voit dès qu'un membre
    est du secteur, une cotisation personnelle seulement si la personne l'est.
    """
    from app.main.impayes import cotisations_et_reglements

    secteur = None if can("scope:all_secteurs") else own_sector()
    if secteur == "":
        return {}
    q, regle_col = cotisations_et_reglements(annee)
    if dues:
        q = q.filter(Cotisation.montant_du - regle_col > 0.009)
    numero = int(cle[1:]) if cle else 0
    if cle.startswith("p"):
        q = q.filter(Cotisation.participant_id == numero)
    elif cle.startswith("f"):
        q = q.filter(db.or_(Cotisation.foyer_id == numero, Cotisation.participant_id.in_(
            db.select(Participant.id).where(Participant.foyer_id == numero))))
    lignes = q.options(db.joinedload(Cotisation.participant)).all()
    foyers = {c.foyer_id or (c.participant.foyer_id if c.participant else None) for c, _ in lignes} - {None}
    membres = defaultdict(list)
    if foyers:
        for p in Participant.query.filter(Participant.foyer_id.in_(foyers)):
            membres[p.foyer_id].append(p)

    dossiers: dict[str, dict] = {}
    for c, regle in lignes:
        p = c.participant
        if p is None and not membres[c.foyer_id]:
            continue
        if secteur and secteur not in {(m.created_secteur or "").strip() for m in ([p] if p else membres[c.foyer_id])}:
            continue
        foyer = c.foyer_id if p is None else p.foyer_id
        d = dossiers.setdefault(f"f{foyer}" if foyer else f"p{p.id}",
                                {"cotisations": [], "du": 0.0, "regle": 0.0, "reste": 0.0, "membres": membres[foyer] if foyer else [p]})
        d["cotisations"].append((c, round(float(regle or 0), 2)))
        d["du"] += float(c.montant_du or 0)
        d["regle"] += float(regle or 0)
        d["reste"] += max(0.0, float(c.montant_du or 0) - float(regle or 0))
    _nommer(dossiers, annee)
    return dossiers


def _nommer(dossiers: dict[str, dict], annee: int) -> None:
    """Le nom à appeler : la personne concernée, ou celle qui a inscrit la famille."""
    foyers = [int(cle[1:]) for cle in dossiers if cle.startswith("f")]
    inscrits = dict(db.session.query(InscriptionAnnuelle.foyer_id, InscriptionAnnuelle.participant_id).filter(
        InscriptionAnnuelle.annee_scolaire == annee, InscriptionAnnuelle.foyer_id.in_(foyers),
        InscriptionAnnuelle.statut != "annulee").order_by(InscriptionAnnuelle.id.desc())) if foyers else {}
    for cle, d in dossiers.items():
        d["cle"] = cle
        for champ in ("du", "regle", "reste"):
            d[champ] = round(d[champ], 2)
        concernes = {c.participant_id for c, _ in d["cotisations"]}
        gens = d["membres"]
        if len(gens) == 1 or (len(concernes) == 1 and None not in concernes):
            d["personne"] = next((p for p in gens if p.id in concernes), gens[0])
            d["detail"] = ""
        else:
            inscrit = inscrits.get(int(cle[1:]))
            # Sans bulletin, l'aîné des membres : jamais un enfant de trois ans en tête de ligne.
            d["personne"] = min(gens, key=lambda p: (p.id != inscrit, p.date_naissance or date.max, p.id))
            d["detail"] = f"Famille, {len(gens)} personnes"
        d["nom"], d["telephone"] = nom_de(d["personne"]), d["personne"].telephone or ""


def _bulletins(annee: int, numero: int = 0) -> dict[str, dict]:
    """Les inscriptions sans fiche : elles doivent aussi, mais n'ont pas de cotisation."""
    from app.inscriptions_annuelles.routes import _portee_globale, _restreindre_a_mon_secteur
    from app.services.inscriptions_annuelles import ReglementsDeLAnnee, etat_reglement

    if not can("inscriptions_annuelles:view") or not module_enabled("presences") or not (_portee_globale() or own_sector()):
        return {}
    q = _restreindre_a_mon_secteur(InscriptionAnnuelle.query.filter(
        InscriptionAnnuelle.annee_scolaire == annee, InscriptionAnnuelle.participant_id.is_(None),
        InscriptionAnnuelle.statut != "annulee"))
    if numero:
        q = q.filter(InscriptionAnnuelle.id == numero)
    bulletins = q.options(db.selectinload(InscriptionAnnuelle.membres)).all()
    # La recherche repart à chaque pause de frappe : tarifs et versements de
    # l'année se lisent en une fois, pas à chaque inscription. Pour une seule
    # (un dossier qu'on ouvre), lire toute l'année coûterait plus cher.
    lectures = ReglementsDeLAnnee(annee) if len(bulletins) > 1 else None
    dossiers = {}
    for b in bulletins:
        etat = etat_reglement(b, lectures)
        if etat["reste"] > 0.009 or numero:
            dossiers[f"b{b.id}"] = {
                "cle": f"b{b.id}", "nom": b.nom_complet, "telephone": b.telephone or "", "bulletin": b, "cotisations": [],
                "detail": f"Famille, {b.nb_personnes} personnes" if b.est_familiale and b.nb_personnes > 1 else "",
                "membres": [], "personne": None, "du": etat["du"], "regle": etat["regle"], "reste": etat["reste"]}
    return dossiers


def _dossier(annee: int, cle: str) -> dict | None:
    """Un seul dossier, réglé ou non : ce qui est payé s'affiche aussi."""
    if not CLE.fullmatch(cle or ""):
        return None
    return (_bulletins(annee, int(cle[1:])) if cle.startswith("b") else _dossiers(annee, dues=False, cle=cle)).get(cle)


# ------------------------------------------------------------- relances

def _marques(d: dict) -> list[str]:
    """Ce qui relie une relance à ce qu'elle réclame. Pour une cotisation, « #12 » :
    la marque que pose et que cherche déjà la fiche habituelle."""
    return [f"b{d['bulletin'].id}"] if d.get("bulletin") else [str(c.id) for c, _ in d["cotisations"]]


def _relances() -> dict[str, date]:
    """La dernière relance notée, par cotisation ou par bulletin, faite ou encore ouverte."""
    dates = {}
    for titre, quand in (db.session.query(SuiviRappel.titre, SuiviRappel.created_at)
                         .filter(SuiviRappel.categorie == "cotisation", SuiviRappel.statut != "annule")
                         .order_by(SuiviRappel.created_at, SuiviRappel.id)):
        for marque in marques_relance(titre):
            dates[marque] = quand.date()
    return dates


def _dire_relance(d: dict, relances: dict[str, date]) -> str:
    from app.nouvelle_interface.personnes import dire_jour

    dates = [relances[m] for m in _marques(d) if m in relances]
    return f"Dernière relance : {dire_jour(max(dates))}" if dates else ""


def relancer(d: dict, annee: int) -> str:
    """Note qu'on a relancé aujourd'hui, et le rappelle dans deux semaines dans « À traiter ».

    Une relance encore ouverte est remplacée : sinon la même dette occuperait
    plusieurs lignes de « À traiter »."""
    from app.utils.dates import utcnow

    if d["reste"] <= 0.009:
        return "Tout est déjà réglé : rien à relancer."
    marques = set(_marques(d))
    for r in SuiviRappel.query.filter(SuiviRappel.categorie == "cotisation", SuiviRappel.statut == "ouvert"):
        if marques & marques_relance(r.titre):
            if r.created_at.date() == utcnow().date():
                return f"Une relance de {d['nom']} est déjà notée aujourd'hui."
            r.statut, r.done_at = "fait", utcnow()
    b = d.get("bulletin")
    suite = " (" + " ".join("#" + m for m in _marques(d)) + ")"
    db.session.add(SuiviRappel(
        titre=f"Reste à payer {libelle_annee_scolaire(annee)} : {d['nom']}"[:max(20, 200 - len(suite))] + suite,
        description=f"Reste dû : {euros(d['reste'])} sur {euros(d['du'])}.", categorie="cotisation", priorite="warn",
        secteur=(b.secteur_orienteur or b.created_secteur) if b else d["personne"].created_secteur,
        echeance=date.today() + timedelta(days=14), created_by_user_id=current_user.id,
        # L'adresse exacte de la fiche : c'est par elle que la fiche habituelle reconnaît ses relances.
        lien_url=url_for("inscriptions_annuelles.detail", inscription_id=b.id) if b
        else url_for("participants.synthese_participant", participant_id=d["personne"].id)))
    db.session.commit()
    return f"Relance notée pour {d['nom']}. Elle reviendra dans « À traiter » dans deux semaines."


# ------------------------------------------------------------ l'écran

def _correspond(d: dict, mots: list[str]) -> bool:
    """Le nom de n'importe quel membre suffit : on cherche souvent une famille par un enfant."""
    from app.services.recherche_texte import normaliser_saisie

    b = d.get("bulletin")
    noms = [d["nom"]] + [nom_de(p) for p in d["membres"]] + ([m.nom_complet for m in b.membres] if b else [])
    foin = normaliser_saisie(" ".join(noms))
    numeros = re.sub(r"\D", "", " ".join([d["telephone"]] + [p.telephone or "" for p in d["membres"]]))
    return all(m in foin or (m.isdigit() and m in numeros) for m in mots)


def chercher(texte: str, annee: int) -> dict:
    from app.services.recherche_texte import normaliser_saisie

    texte = " ".join((texte or "").split())[:80]
    dossiers = sorted({**_dossiers(annee), **_bulletins(annee)}.values(), key=lambda d: (-d["reste"], d["nom"].lower()))
    # Un numéro se dicte par paires : « 06 55 50 » est un seul mot.
    mots = [re.sub(r"\D", "", texte)] if re.fullmatch(r"[\d\s.+-]+", texte) else [normaliser_saisie(m) for m in texte.split()]
    trouves = [d for d in dossiers if _correspond(d, [m for m in mots if m])]
    limite = len(trouves) if request.args.get("tout") == "1" else MAX_LIGNES
    relances = _relances()
    return {
        "q": texte, "annee": annee, "nb": len(dossiers), "total": euros(sum(d["reste"] for d in dossiers)),
        "encore": max(0, len(trouves) - limite), "trouves": len(trouves),
        "gens": [{"cle": d["cle"], "nom": d["nom"], "sous": ", ".join(m for m in (d["detail"], _dire_relance(d, relances)) if m),
                  "reste": euros(d["reste"])} for d in trouves[:limite]]}


def _agir(d: dict) -> tuple[bool, bool]:
    """(encaisser, noter une relance) : les droits de la fiche habituelle, et ceux du bulletin."""
    from app.nouvelle_interface.personnes import peut_modifier, peut_ouvrir

    if d.get("bulletin"):
        return can("inscriptions_annuelles:reglement"), can("cotisations:edit")
    gens = {d["personne"]} | {c.participant for c, _ in d["cotisations"] if c.participant}
    ok = can("cotisations:edit") and all(peut_ouvrir(p) and peut_modifier(p) for p in gens)
    return ok, ok


def panneau(annee: int, cle: str) -> dict | None:
    from app.nouvelle_interface.personnes import peut_ouvrir

    d = _dossier(annee, cle)
    if d is None:
        return None
    b, p = d.get("bulletin"), d["personne"]
    encaisser, relance = _agir(d)
    ouvrable = p is not None and peut_ouvrir(p)
    plusieurs = len(d["membres"]) > 1
    return {
        "cle": cle, "annee": annee, "nom": d["nom"], "telephone": d["telephone"],
        "appeler": re.sub(r"[^\d+]", "", d["telephone"]),
        "detail": d["detail"], "sans_fiche": b is not None, **compte(d["du"], d["regle"], d["reste"]),
        "relance": _dire_relance(d, _relances()), "peut_encaisser": encaisser and d["reste"] > 0.009,
        "peut_relancer": relance and d["reste"] > 0.009,
        "lignes": [{"nom": c.type_label + (f", {nom_de(c.participant)}" if c.participant and plusieurs else ""),
                    "etat": f"reste {euros(c.montant_du - regle)}" if c.montant_du - regle > 0.009 else "réglé",
                    "recu": url_for("participants.cotisation_recu", participant_id=p.id, cotisation_id=c.id)
                    if ouvrable and regle > 0.009 and (c.participant_id == p.id or c.foyer_id and c.foyer_id == p.foyer_id) else ""}
                   for c, regle in _dans_l_ordre(d)],
        "action": url_for("inscriptions_annuelles.reglement", inscription_id=b.id) if b
        else url_for("nouvelle.paiement_encaisser", cle=cle),
        "fiche": url_for("participants.synthese_participant", participant_id=p.id) if ouvrable
        else url_for("inscriptions_annuelles.index", annee=annee, i=b.id) if b else "",
    }


def compte(du: float, regle: float, reste: float) -> dict:
    """Le reste en grand, et la jauge « x payés sur y »."""
    return {"du": du, "regle": regle, "reste": reste, "du_dit": euros(du), "regle_dit": euros(regle), "reste_dit": euros(reste),
            "reste_champ": pour_un_champ(reste), "part": round(min(1.0, regle / du), 3) if du > 0 else 0}


def _dans_l_ordre(d: dict) -> list[tuple[Cotisation, float]]:
    """L'adhésion d'abord, puis la personne en tête de dossier, puis les autres."""
    return sorted(d["cotisations"], key=lambda x: (x[0].type_cotisation == "participation",
                                                   x[0].participant_id != d["personne"].id, x[0].id))


def page() -> dict:
    annee, cle = annee_demandee(), request.args.get("i") or ""
    return {
        "onglets": onglets(PAGE), "modes": modes(), "annee": annee, "libelle": libelle_annee_scolaire(annee),
        "annees": [(a, libelle_annee_scolaire(a)) for a in sorted(set(annees_scolaires_disponibles()) | {annee}, reverse=True)],
        "recherche": chercher(request.args.get("q") or "", annee), "choisi": panneau(annee, cle) if cle else None, "cle": cle,
        "sans_secteur": not can("scope:all_secteurs") and not own_sector(),
        "liens": [("Écran complet, par secteur", url_for(PAGE, vue="complete", annee=annee))]
        + ([("Tarifs", url_for("main.tarifs_cotisations"))] if can("cotisations:tarifs") else []),
    }


# -------------------------------------------------------------- encaisser

def encaisser(cle: str, annee: int, saisie) -> str:
    """Une somme reçue pour une personne ou une famille. Renvoie le message ;
    lève ``ValueError`` (rien n'est alors enregistré) ou répond 403/404."""
    from app.services.encaissements import enregistrer, ventiler, verrouiller

    d = _dossier(annee, cle)
    if d is None or d.get("bulletin"):
        abort(404)
    if not _agir(d)[0]:
        abort(403)
    # Verrous dans un ordre fixe, puis relecture : deux postes qui encaissent la
    # même famille ne lisent pas le même reste.
    cotisations = [c for c, _ in _dans_l_ordre(d)]
    for c in sorted(cotisations, key=lambda c: c.id):
        verrouiller("cotisation", c.id)
        db.session.expire(c)
    reste = round(sum(c.reste_du for c in cotisations), 2)
    montant = lire_somme(saisie, reste)
    p = d["personne"]
    encaissement = enregistrer(
        montant, saisie.get("mode") or "", participant_id=p.id, foyer_id=int(cle[1:]) if cle.startswith("f") else None,
        libelle=f"Adhésion et participation {libelle_annee_scolaire(annee)}", numero_cheque=saisie.get("numero_cheque"),
        user_id=current_user.id, jeton=saisie.get("jeton"))
    ventiler(encaissement, cotisations, user_id=current_user.id)
    db.session.commit()
    return dire_paiement(montant, d["nom"], round(reste - montant, 2))


def lire_somme(saisie, reste: float) -> float:
    """Jamais plus que le reste dû : le surplus est de la monnaie à rendre, pas une recette."""
    from app.utils.montants import MontantIllisible, lire_montant_strict

    montant = lire_montant_strict(saisie.get("montant"), nom="La somme reçue")
    if montant <= 0:
        raise MontantIllisible("La somme reçue doit être supérieure à 0 €. Rien n'est enregistré.")
    if montant > reste + 0.009:
        raise MontantIllisible(f"{euros(montant)}, c'est plus que ce qui reste à payer ({euros(reste)}). Rien n'est enregistré : "
                               "notez la somme due et rendez la différence." if reste > 0.009
                               else "Tout est déjà réglé : rien n'est enregistré.")
    return montant


def dire_paiement(montant: float, nom: str, reste: float) -> str:
    return f"{euros(montant)} notés pour {nom}. " + (f"Il reste {euros(reste)} à payer." if reste > 0.009 else "Tout est réglé.")
