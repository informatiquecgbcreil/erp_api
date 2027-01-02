"""Les financements : ce qui reste, un dossier, le justificatif.

Mêmes adresses que les écrans habituels, qui restent ouverts avec
``?vue=complete``. Les règles d'argent sont dans ``app/services/financements`` :
ici, on les dit en français.
"""
from __future__ import annotations

from datetime import date, timedelta

from flask import abort, render_template, request, url_for

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import Subvention
from app.nouvelle_interface import active
from app.nouvelle_interface.accueil import jour_mois
from app.nouvelle_interface.paiements import euros, pour_un_champ
from app.rbac import can, can_access_secteur
from app.services import financements as argent
from app.services.engagements import parts_payees, subventions_avec_engage
from app.services.modules import module_enabled

PAGE = "main.subventions_list"
#: On annonce une date deux mois avant : un bilan ne s'écrit pas la veille.
JOURS_AVANT = 60
#: Même délai que l'écran habituel pour s'inquiéter d'une demande sans réponse.
JOURS_SANS_REPONSE = 120
MAX_DATES = 6
#: En dessous, une tranche d'âge désigne presque quelqu'un.
PETIT_GROUPE = 5

ETATS = (("en_cours", "En cours"), ("sans_reponse", "Sans réponse"), ("termine", "Terminés"))
BLOCS = (("argent", "L'argent, poste par poste"), ("fait", "Ce qui a été fait"),
         ("publics", "Qui est venu, sans aucun nom"), ("depenses", "La liste des dépenses"))
BLOCS_D_OFFICE = {"argent", "fait", "publics"}


def demandee() -> bool:
    """Les archives ne se lisent que dans l'écran complet."""
    return active() and request.args.get("vue") != "complete" and request.args.get("archives") != "1"


# ----------------------------------------------------------------- mots

def compter(n: int, mot: str, pluriel: str | None = None) -> str:
    return f"{n} {mot if n < 2 else pluriel or mot + 's'}"


def dire_date(jour: date | None) -> str:
    if not jour:
        return ""
    return jour_mois(jour) + (f" {jour.year}" if jour.year != date.today().year else "")


def dire_delai(jour: date) -> tuple[str, bool]:
    """« dans 3 jours », « en retard de 12 jours » ; et faut-il s'en inquiéter ?"""
    ecart = (jour - date.today()).days
    if ecart < 0:
        n = -ecart
        return "En retard " + (f"de {compter(n, 'jour')}" if n < 60 else f"de {n // 30} mois"), True
    if ecart <= 1:
        return ("Aujourd'hui", "Demain")[ecart], True
    return dire_date(jour) + (f", dans {ecart} jours" if ecart <= 15 else ""), ecart <= 7


def part(fait: float, sur: float) -> float:
    return round(max(0.0, min(1.0, fait / sur)), 4) if sur > 0 else 1.0 if fait > 0 else 0.0


def nom_poste(ligne) -> str:
    return (ligne.libelle or "").strip() or f"Compte {ligne.compte}"


def onglets(ici: str) -> list[dict]:
    choix = [("Financements", PAGE, "subventions:view"), ("Dépenses", "budget.depenses_list", "depenses:view"),
             ("Projets", "projets.projets_list", "projets:view")]
    return [{"nom": nom, "lien": url_for(page), "ici": page == ici} for nom, page, droit in choix if can(droit)]


def liens(*choix) -> list[tuple[str, str]]:
    """``(nom, page, droit, paramètres)`` : seulement ce qui s'ouvre vraiment."""
    from app.services.modules import endpoint_module

    return [(nom, url_for(page, **args)) for nom, page, droit, args in choix
            if (not droit or can(droit)) and (not endpoint_module(page) or module_enabled(endpoint_module(page)))]


# --------------------------------------------------------------- portée

def visibles():
    """Les financements de la personne, dépenses comprises, sans les archives."""
    from app.budget.routes import _criteres_visibles

    return (Subvention.query.filter(Subvention.est_archive.is_(False), *_criteres_visibles())
            .options(*subventions_avec_engage(), db.selectinload(Subvention.versements)))


def ou_refus(subvention_id: int) -> Subvention:
    sub = db.get_or_404(Subvention, subvention_id, options=subventions_avec_engage())
    if not can_access_secteur(sub.secteur):
        abort(403)
    return sub


def annee_par_defaut(annees: list[int]) -> int:
    """L'année en cours, même si la suivante est déjà préparée."""
    cette_annee = date.today().year
    return cette_annee if cette_annee in annees or not annees else max(annees)


# ------------------------------------------------------------ la liste

def ligne(sub: Subvention) -> dict:
    etat, accorde, depense, reste = argent.etat(sub), argent.accorde(sub), argent.depense(sub), argent.reste(sub)
    if accorde > 0:
        dit = f"{euros(depense)} dépensés sur {euros(accorde)}"
        gros = f"Reste {euros(reste)}" if reste > 0 else "Tout est dépensé" if reste > -0.01 else f"Dépassé de {euros(-reste)}"
    elif sub.statut_cycle == "refusee":
        dit, gros = "Demande refusée", ""
    else:
        gros = f"Demandé : {euros(sub.montant_demande)}" if sub.montant_demande else ""
        dit = f"Déposée le {dire_date(sub.date_depot)}, toujours sans réponse" if sub.date_depot else "Sans réponse"
        if sub.statut_cycle != "sollicitee":
            dit = "La somme accordée n'est pas notée"
    return {"id": sub.id, "nom": sub.nom, "qui": sub.financeur or "", "etat": etat, "gros": gros, "dit": dit,
            "accorde": accorde > 0, "part": part(depense, accorde), "depasse": reste < -0.009,
            "lien": url_for("main.subvention_pilotage", subvention_id=sub.id)}


def _dates(subs) -> list[dict]:
    """Bilans, versements et réponses attendus, toutes années : une échéance ne suit pas l'exercice."""
    aujourd_hui, bientot = date.today(), date.today() + timedelta(days=JOURS_AVANT)
    lignes = []
    for s in subs:
        if s.statut_cycle in ("soldee", "refusee"):
            continue
        ou = ", ".join(x for x in (s.nom, s.financeur) if x)
        if s.date_bilan_prevu and s.date_bilan_prevu <= bientot:
            quand, vif = dire_delai(s.date_bilan_prevu)
            lignes.append((s.date_bilan_prevu, {"quoi": "Bilan à rendre", "quand": quand, "vif": vif, "ou": ou,
                                                "geste": "Préparer le justificatif",
                                                "lien": url_for("main.subvention_justificatif", subvention_id=s.id)}))
        attendu = argent.a_recevoir(s)
        fiche = url_for("main.subvention_pilotage", subvention_id=s.id)
        if attendu and s.date_versement_prevu and s.date_versement_prevu <= bientot:
            quand, vif = dire_delai(s.date_versement_prevu)
            lignes.append((s.date_versement_prevu, {"quoi": "Versement attendu", "quand": quand, "vif": vif,
                                                    "ou": f"{s.nom}, {euros(attendu)}", "geste": "Noter le versement",
                                                    "lien": fiche + "#versement"}))
        depuis = (aujourd_hui - s.date_depot).days if s.date_depot else 0
        if s.statut_cycle == "sollicitee" and not s.date_decision and depuis >= JOURS_SANS_REPONSE:
            lignes.append((s.date_depot, {"quoi": "Réponse attendue", "quand": f"Depuis {depuis // 30} mois", "vif": False,
                                          "ou": ou, "geste": "Noter la réponse", "lien": fiche + "#reponse"}))
    return [x for _, x in sorted(lignes, key=lambda x: (not x[1]["vif"], x[0]))]


def _avance(subs) -> dict | None:
    """L'argent que le centre a sorti en attendant le financeur."""
    avances = [(s, argent.avance(s)) for s in subs if s.statut_cycle not in ("soldee", "refusee")]
    avances = [(s, a) for s, a in avances if a >= 1]
    if not avances:
        return None
    titre = f"Le centre avance {euros(sum(a for _, a in avances))}"
    if len(avances) == 1:
        s = avances[0][0]
        recu = float(s.montant_recu or 0)
        return {"titre": titre, "lignes": [], "phrase": (
            f"{s.nom} : " + (f"{euros(recu)} sont arrivés" if recu else "rien n'est encore arrivé")
            + f", et vous avez déjà dépensé {euros(argent.depense(s))}. Le reste est promis, mais pas encore versé.")}
    return {"titre": titre, "phrase": "Cet argent est promis, mais pas encore versé.",
            "lignes": [{"nom": s.nom, "dit": euros(a), "lien": url_for("main.subvention_pilotage", subvention_id=s.id)}
                       for s, a in sorted(avances, key=lambda x: -x[1])]}


def page_liste() -> dict:
    toutes = visibles().order_by(Subvention.nom, Subvention.id).all()
    annees = sorted({s.annee_exercice for s in toutes if s.annee_exercice}, reverse=True)
    annee = request.args.get("annee", type=int) or annee_par_defaut(annees)
    subs = [s for s in toutes if s.annee_exercice == annee]
    lignes = [ligne(s) for s in subs]
    nb = {cle: sum(1 for x in lignes if x["etat"] == cle) for cle, _ in ETATS}
    voulu = request.args.get("t")
    tri = voulu if voulu in nb else next((cle for cle, _ in ETATS if nb[cle]), "en_cours")
    # Ce qu'on peut encore dépenser : un dossier terminé ou refusé n'a plus rien à donner.
    comptes = [s for s in subs if argent.etat(s) == "en_cours"] or [s for s in subs if argent.accorde(s) > 0]
    accorde, depense = sum(argent.accorde(s) for s in comptes), sum(argent.depense(s) for s in comptes)
    reste = round(accorde - depense, 2)
    if not comptes:
        gros, sous = "Aucune somme accordée", f"pour {annee}, pour le moment"
    else:
        gros = (f"L'année {annee} est terminée" if not nb["en_cours"] else f"Il reste {euros(reste)} à dépenser" if reste >= 0
                else f"{euros(-reste)} dépensés en trop")
        sous = f"{euros(depense)} dépensés sur {euros(accorde)} accordés"
    dates = _dates(toutes)
    return {
        "onglets": onglets(PAGE), "annee": annee, "annees": [(a, str(a)) for a in sorted(set(annees) | {annee}, reverse=True)],
        "gros": gros, "sous": sous, "vide": not toutes, "lignes": [x for x in lignes if x["etat"] == tri],
        "tris": [{"nom": f"{nom} : {nb[cle]}", "ici": cle == tri, "lien": url_for(PAGE, annee=annee, t=cle)} for cle, nom in ETATS],
        "dates": dates[:MAX_DATES], "dates_en_plus": max(0, len(dates) - MAX_DATES), "avance": _avance(toutes),
        "depense": can("depenses:create"), "creer": can("subventions:edit"),
        "liens": liens(("Demandes en préparation", "previsionnel.index", "subventions:view", {}),
                       ("Générateur de budget", "previsionnel.generateur", "subventions:view", {}),
                       ("Appels à projets", "veille.index", "veille:view", {}),
                       ("Dons et reçus fiscaux", "main.dons_registre", "dons:view", {}),
                       ("Pilotage annuel", "projets.finance_secteur", "projets:view", {}),
                       ("Écran complet", PAGE, "", {"vue": "complete", "annee": annee})),
    }


def repondre_liste() -> str:
    return render_template("nouvelle/financements.html", page=page_liste(), AIDE_PAGE=AIDE_NOUVELLE["financements"])


# ---------------------------------------------------------- un dossier

def _bandeau(sub: Subvention) -> tuple[str, str]:
    etat, accorde, reste, annee = argent.etat(sub), argent.accorde(sub), argent.reste(sub), sub.annee_exercice
    if sub.statut_cycle == "refusee":
        return "Demande refusée", f"Réponse du {dire_date(sub.date_decision)}." if sub.date_decision else ""
    if etat == "sans_reponse":
        return "En attente de réponse", (f"Demande déposée le {dire_date(sub.date_depot)}." if sub.date_depot else "")
    if not accorde:
        return "La somme accordée n'est pas notée", "Notez-la pour savoir combien il reste à dépenser."
    if etat == "termine":
        return "Dossier terminé", f"{euros(argent.depense(sub))} dépensés sur {euros(accorde)}."
    if reste < -0.009:
        return f"{euros(-reste)} dépensés en trop", "Cette somme n'est payée par aucun financeur : changez la répartition d'une dépense."
    if reste < 0.01:
        return "Tout est dépensé", "Il ne reste plus rien sur ce financement."
    fin = date(annee or date.today().year, 12, 31)
    if fin < date.today():
        return f"{euros(reste)} n'ont pas été dépensés", f"L'année {annee} est passée. Voyez avec le financeur s'il faut les rendre."
    return f"Il reste {euros(reste)} à dépenser avant le {dire_date(fin)}", ""


def _etapes(sub: Subvention) -> list[dict]:
    decide = sub.statut_cycle != "sollicitee" or bool(sub.date_decision)
    etapes = [{"nom": "Demande déposée", "fait": bool(sub.date_depot) or decide, "dit": dire_date(sub.date_depot)},
              {"nom": "Refus reçu" if sub.statut_cycle == "refusee" else "Accord reçu" if decide else "Réponse du financeur",
               "fait": decide, "dit": dire_date(sub.date_decision)}]
    if sub.statut_cycle != "refusee":
        etapes += [{"nom": f"Versement, {euros(v.montant)}", "fait": True, "dit": dire_date(v.recu_le)} for v in sub.versements]
        sans_date, attendu = argent.recu_sans_date(sub), argent.a_recevoir(sub)
        if sans_date > 0.009:
            etapes.append({"nom": f"Déjà reçu, {euros(sans_date)}", "fait": True, "dit": "sans date"})
        if attendu > 0.009 or not (sub.versements or sans_date):
            prevu = f"prévu le {dire_date(sub.date_versement_prevu)}" if sub.date_versement_prevu else ""
            premier = not (sub.versements or sans_date)
            etapes.append({"nom": ("Versement" if premier else "Solde") + (f", {euros(attendu)}" if attendu else ""),
                           "fait": False, "dit": prevu})
        etapes.append({"nom": "Bilan rendu" if sub.statut_cycle == "soldee" else "Bilan à rendre", "fait": sub.statut_cycle == "soldee",
                       "dit": (("prévu le " if sub.statut_cycle == "soldee" else "avant le ") + dire_date(sub.date_bilan_prevu))
                       if sub.date_bilan_prevu else ""})
    suite = next((e for e in etapes if not e["fait"]), None)
    return [{**e, "ici": e is suite} for e in etapes]


def _nb_depenses(sub: Subvention) -> int:
    from app.nouvelle_interface import depenses

    return depenses.requete(None, subvention_id=sub.id).count() if can("depenses:view") else 0


def page_financement(sub: Subvention, v=None) -> dict:
    accorde, depense, recu, demande = argent.accorde(sub), argent.depense(sub), float(sub.montant_recu or 0), float(sub.montant_demande or 0)
    attendu, sans_date, annee, etat = argent.a_recevoir(sub), argent.recu_sans_date(sub), sub.annee_exercice, argent.etat(sub)
    parts, peut = argent.budgets(sub), can("subventions:edit")
    maxi = max(demande, accorde, recu, depense, 1)
    postes = []
    for l in argent.postes(sub):
        prevu, fait = parts[l.id], float(l.engage or 0)
        if etat == "sans_reponse":
            postes.append({"nom": nom_poste(l), "barre": False, "gros": f"Demandé : {euros(l.montant_base)}", "dit": ""})
            continue
        reste = round(prevu - fait, 2)
        postes.append({"nom": nom_poste(l), "compte": l.compte, "part": part(fait, prevu), "depasse": reste < -0.009,
                       "gros": f"Reste {euros(reste)}" if reste > 0.009 else f"Dépassé de {euros(-reste)}" if reste < -0.009
                       else "Tout est dépensé" if fait else "Rien de prévu",
                       "dit": f"{euros(fait)} dépensés sur {euros(prevu)}"})
    a_repartir = round(accorde - sum(parts.values()), 2)
    dernieres = list(reversed(parts_payees(sub.id)))[:4]
    if attendu > 0.009:
        manque = f"Il manque encore {euros(attendu)} à recevoir."
    elif float(sub.montant_attribue or 0) and recu:
        manque = "Tout est arrivé."
    else:
        manque = ""
    avance = argent.avance(sub) if etat == "en_cours" else 0
    a_repondre = peut and sub.statut_cycle != "refusee" and (sub.statut_cycle == "sollicitee" or not float(sub.montant_attribue or 0)) and etat != "termine"
    ateliers = sorted((x for x in sub.ateliers_finances if x.atelier), key=lambda x: -(x.poids_pct or 0))
    return {
        "id": sub.id, "nom": sub.nom, "etat": etat, "peut": peut, "annee": annee, "bandeau": _bandeau(sub),
        "sous": ", ".join(x for x in (sub.financeur, f"année {annee}", f"dossier n° {sub.reference}" if sub.reference else "") if x),
        "ajouter": url_for("budget.depense_new", subvention_id=sub.id) if can("depenses:create") and etat == "en_cours" and postes else "",
        "sommes": [{"nom": nom, "dit": euros(m), "part": part(m, maxi), "vif": nom == "Dépensé"}
                   for nom, m in (("Demandé", demande), ("Accordé", accorde), ("Reçu", recu), ("Dépensé", depense))
                   if m or (nom not in ("Demandé", "Accordé") and etat != "sans_reponse")],
        "manque": manque,
        "avance": f"Le centre avance {euros(avance)} en attendant." if avance >= 1 else "",
        "verser": peut and etat == "en_cours" and float(sub.montant_attribue or 0) > 0 and (attendu > 0.009 or sans_date > 0.009),
        "attendu": pour_un_champ(attendu) if attendu > 0.009 else "", "sans_date": euros(sans_date) if sans_date > 0.009 else "",
        "que_dater": attendu <= 0.009, "aujourd_hui": date.today().isoformat(),
        "versements": [{"id": x.id, "dit": f"{euros(x.montant)}, le {dire_date(x.recu_le)}"} for x in sub.versements] if peut else [],
        "a_repondre": a_repondre, "accord_note": sub.statut_cycle != "sollicitee",
        "demande": pour_un_champ(sub.montant_attribue or sub.montant_demande) if sub.montant_attribue or sub.montant_demande else "",
        "etapes": _etapes(sub), "postes": postes,
        "a_repartir": euros(a_repartir) if a_repartir > 0.009 and etat == "en_cours" else "",
        "terminer": peut and etat == "en_cours",
        "depenses": [{"nom": d.libelle, "dit": ", ".join(x for x in (dire_date(d.date_paiement), d.fournisseur) if x), "combien": euros(p),
                      "lien": url_for("budget.depenses_list", subvention_id=sub.id, i=d.id) if can("depenses:view") else ""} for d, p in dernieres],
        "nb_depenses": _nb_depenses(sub),
        "ateliers": [{"nom": x.atelier.nom, "part": f"{pour_un_champ(x.poids_pct)} %"} for x in ateliers],
        "projets": [{"nom": x.projet.nom, "lien": url_for("projets.projets_edit", projet_id=x.projet_id) if can("projets:view") else ""}
                    for x in sub.projets if x.projet and not x.projet.is_archive],
        "liens": liens(*([("Modifier le dossier", "main.subvention_pilotage", "", {"subvention_id": sub.id, "vue": "complete"}),
                          ("Changer le budget des postes", "main.subvention_pilotage", "",
                           {"subvention_id": sub.id, "vue": "complete", "_anchor": "postes"})] if peut else []),
                       ("Feuille de temps", "main.subvention_feuille_temps", "subventions:view", {"subvention_id": sub.id}),
                       ("Historique", "main.subvention_historique", "subventions:view", {"subvention_id": sub.id}),
                       ("Écran complet", "main.subvention_pilotage", "", {"subvention_id": sub.id, "vue": "complete"})),
        "reconduire": annee + 1 if peut and annee and etat != "sans_reponse" else 0,
        "v": v or {},
    }


def repondre_financement(subvention_id: int, v=None, probleme: str = "") -> str:
    sub = ou_refus(subvention_id)
    return render_template("nouvelle/financement.html", page={**page_financement(sub, v), "probleme": probleme},
                           AIDE_PAGE=AIDE_NOUVELLE["financement"])


# ------------------------------------------------------- le justificatif

def seances_sans_appel(sub: Subvention, atelier_ids: list[int]):
    """Séances financées, passées, où personne n'est noté : le financeur ne les verra pas."""
    from app.models import PresenceActivite, SessionActivite
    from app.services.presences_comptees import date_seance, seance_non_annulee

    annee, jour = sub.annee_exercice or date.today().year, date_seance()
    return (SessionActivite.query.outerjoin(PresenceActivite, PresenceActivite.session_id == SessionActivite.id)
            .filter(SessionActivite.atelier_id.in_(atelier_ids), SessionActivite.is_deleted.is_(False), seance_non_annulee(),
                    PresenceActivite.id.is_(None), jour >= date(annee, 1, 1), jour <= date(annee, 12, 31), jour < date.today())
            .order_by(jour.desc(), SessionActivite.id.desc()).all())


def _publics(ids, du, au) -> dict | None:
    from app.services.publics_ateliers import demographie

    d = demographie(ids, du, au)
    if d is None:
        return None
    n = dict(d["tranches"])
    ages = [("60 ans et plus", n.get("60 ans et +", 0)), ("De 26 à 59 ans", n.get("26-59 ans", 0)),
            ("25 ans et moins", n.get("0-11 ans", 0) + n.get("12-17 ans", 0) + n.get("18-25 ans", 0)), ("Âge inconnu", n.get("Âge inconnu", 0))]
    autres = d["total"] - d["feminin"] - d["masculin"]
    return {"total": d["total"], "petit": d["total"] < PETIT_GROUPE, "qpv": d["qpv"], "qpv_dit": d["qpv_dit"],
            "ages": [{"nom": nom, "nb": nb, "part": part(nb, d["total"])} for nom, nb in ages if nb],
            "genres": [compter(n, un, des) for n, un, des in (
                (d["feminin"], "femme ou fille", "femmes ou filles"), (d["masculin"], "homme ou garçon", "hommes ou garçons"),
                (autres, "autre ou non précisé", "autres ou non précisés")) if n]}


def page_justificatif(sub: Subvention) -> dict:
    from app.main.couts import mesures_activite
    from app.nouvelle_interface import depenses

    annee = sub.annee_exercice or date.today().year
    du, au = date(annee, 1, 1), date(annee, 12, 31)
    accorde, depense, reste = argent.accorde(sub), argent.depense(sub), argent.reste(sub)
    ateliers = sorted((x.atelier for x in sub.ateliers_finances if x.atelier), key=lambda a: a.nom.lower())
    ids = [a.id for a in ateliers]
    mesures = {a.id: mesures_activite([a.id], du, au) for a in ateliers}
    ensemble = mesures_activite(ids, du, au) if ids else {"sessions": 0, "uniques": 0}
    payees = parts_payees(sub.id)
    sans_facture = [d for d, _ in payees if not depenses.a_facture(d)]
    sans_appel = seances_sans_appel(sub, ids) if ids else []
    demandes = set(request.args.getlist("b")) if "b" in request.args or "choisi" in request.args else BLOCS_D_OFFICE
    parts = argent.budgets(sub)

    points = [{"nom": "Les dépenses sont notées", "ok": bool(payees), "geste": "Ajouter une dépense" if can("depenses:create") else "",
               "dit": f"{compter(len(payees), 'dépense')}, {euros(sum(p for _, p in payees))}" if payees else "Aucune pour l'instant",
               "lien": url_for("budget.depense_new", subvention_id=sub.id)}]
    if payees:
        n = len(sans_facture)
        points.append({"nom": "Les factures", "ok": not n, "geste": "Les voir" if can("depenses:view") else "",
                       "dit": f"Il en manque {n} sur {len(payees)}" if n else "Toutes jointes",
                       "lien": url_for("budget.depenses_list", subvention_id=sub.id, filtre="sans_facture")})
    points.append({"nom": "Les ateliers financés sont choisis", "ok": bool(ateliers), "geste": "Les choisir" if can("subventions:edit") else "",
                   "dit": ", ".join(a.nom for a in ateliers) or "Sans eux, la feuille ne peut pas dire ce qui a été fait",
                   "lien": url_for("main.subvention_pilotage", subvention_id=sub.id, vue="complete", _anchor="ateliers")})
    if ids:
        n = len(sans_appel)
        seule = sans_appel[0] if n == 1 else None
        points.append({"nom": "Les appels sont faits", "ok": not n, "geste": "Faire l'appel" if n and can("emargement:edit") else "",
                       "dit": (f"{compter(n, 'séance')} sans appel" + (f", le {dire_date(seule.rdv_date or seule.date_session)}" if seule else ""))
                       if n else f"{compter(ensemble['sessions'], 'séance')} en {annee}",
                       "lien": url_for("activite.emargement", session_id=sans_appel[0].id) if n else ""})
    if accorde:
        fini = reste < 0.01
        points.append({"nom": "L'argent est dépensé", "ok": fini, "geste": "", "lien": "",
                       "dit": f"{euros(-reste)} de trop" if reste < -0.009 else "Tout est dépensé" if fini else f"Il reste {euros(reste)}."
                       + (f" Vous avez jusqu'au {dire_date(au)}." if au >= date.today() else "")})
    a_regler = sum(1 for p in points if not p["ok"])
    seances, venus = ensemble["sessions"], ensemble["uniques"]
    phrase = f"Avec {euros(accorde)}, " if accorde else ""
    if seances:
        phrase += f"le centre a tenu {compter(seances, 'séance')}" + (f" pour {compter(venus, 'habitant')}." if venus else ".")
        phrase = phrase[:1].upper() + phrase[1:]
    elif accorde:
        phrase = f"Somme accordée : {euros(accorde)}. Somme dépensée : {euros(depense)}."
    deux = sum(m["uniques"] for m in mesures.values()) - venus
    return {
        "id": sub.id, "nom": sub.nom, "annee": annee, "mot": sub.mot_financeur or "", "peut": can("subventions:edit"),
        "sous": ", ".join(x for x in (sub.nom, sub.financeur, f"à rendre avant le {dire_date(sub.date_bilan_prevu)}"
                                      if sub.date_bilan_prevu and sub.statut_cycle != "soldee" else "") if x),
        "entete": ", ".join(x for x in (f"Compte rendu remis à : {sub.financeur}" if sub.financeur else "Compte rendu", f"année {annee}",
                                        f"dossier n° {sub.reference}" if sub.reference else "") if x),
        "pret": f"{compter(a_regler, 'chose')} à régler avant l'envoi" if a_regler else "Tout est prêt", "points": points,
        "blocs": [{"cle": cle, "nom": nom, "coche": cle in demandes} for cle, nom in BLOCS], "montre": demandes, "phrase": phrase,
        "postes": [{"nom": nom_poste(l), "prevu": euros(parts[l.id]), "fait": euros(l.engage)} for l in argent.postes(sub)
                   if parts[l.id] or l.engage],
        "accorde": euros(accorde), "depense": euros(depense),
        "ateliers": [f"{a.nom} : {compter(mesures[a.id]['sessions'], 'séance')}, {compter(mesures[a.id]['uniques'], 'personne')}." for a in ateliers],
        "deux": (f"{compter(deux, 'personne est venue', 'personnes sont venues')} aux deux." if len(ateliers) == 2 else
                 f"Une même personne n'est comptée qu'une fois : {venus} en tout.") if deux > 0 else "",
        "publics": _publics(ids, du, au),
        "depenses": [{"quand": dire_date(d.date_paiement) or "Sans date", "quoi": d.libelle, "qui": d.fournisseur or "", "combien": euros(p)} for d, p in payees],
        "liens": liens(("Exporter en Excel", "main.subvention_justificatif_xlsx", "subventions:view", {"subvention_id": sub.id}),
                       ("Feuille de temps", "main.subvention_feuille_temps", "subventions:view", {"subvention_id": sub.id}),
                       ("Bilan des acquis", "pedagogie.bilan_acquis", "pedagogie:view", {}),
                       ("Écran complet", "main.subvention_justificatif", "", {"subvention_id": sub.id, "vue": "complete"})),
    }


def repondre_justificatif(subvention_id: int) -> str:
    return render_template("nouvelle/justificatif.html", page=page_justificatif(ou_refus(subvention_id)),
                           AIDE_PAGE=AIDE_NOUVELLE["justificatif"])
