"""Préparer un bilan : pour qui, ce qui manque, les chiffres, les documents.

Même adresse que « Pour qui est ce bilan ? », ouvert avec ``?vue=complete``.
Qui voit quel document reste décidé par ``app/services/bilans_destinataires`` ;
chaque chiffre vient du service qui remplit le document : l'enquête SENACS, le
justificatif, les statistiques. Aucun montant de salaire n'est lu ici.
"""
from __future__ import annotations

from datetime import date

from flask import abort, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from app.aide.contenu import AIDE_NOUVELLE
from app.models import AtelierActivite, BilanLourdNarratif, Evaluation, PresenceActivite, SessionActivite
from app.nouvelle_interface import active
from app.nouvelle_interface.finances import compter, liens, part
from app.nouvelle_interface.mon_espace import duree
from app.nouvelle_interface.paiements import euros
from app.rbac import can
from app.services.access_scope import own_sector
from app.services.modules import module_enabled

PAGE = "main.hub_bilans"
NOMS = {"caf": ("La CAF", "Enquête SENACS"), "financeur": ("Un financeur", "Justifier une subvention"),
        "ca": ("Le CA", "Présenter l'année"), "equipe": ("L'équipe", "Voir ce qui marche")}
LIRE = {"caf": "Ce que la CAF va lire", "financeur": "Ce que le financeur va lire", "ca": "Ce que le CA va voir",
        "equipe": "Ce que l'équipe va voir"}
MAX_BARRES = 6


def demandee() -> bool:
    return active() and request.args.get("vue") != "complete"


def _point(ok: bool, nom: str, dit: str, geste: str = "", lien: str = "") -> dict:
    return {"ok": ok, "nom": nom, "dit": dit, "geste": geste if lien and not ok else "", "lien": lien}


def _rien(nom: str, dit: str) -> dict:
    """Rien à contrôler : ni fait, ni à faire. « Tous les âges sont connus »
    sur une année sans personne rassurait à tort."""
    return {"ok": None, "nom": nom, "dit": dit, "geste": "", "lien": ""}


SANS_PRESENCE = "Rien à vérifier : aucune présence notée cette année."


def _barres(paires) -> list[dict]:
    paires = list(paires)
    haut = max([n for _, n in paires] or [1]) or 1
    return [{"nom": nom, "dit": str(n).replace(".", ","), "part": part(n, haut)} for nom, n in paires]


def _filtre(annee: int):
    """Le filtre des statistiques sur l'année : même périmètre, mêmes venues."""
    from app.statsimpact.engine import normalize_filters

    flt = normalize_filters({}, user=current_user)
    flt.date_from, flt.date_to = date(annee, 1, 1), date(annee, 12, 31)
    return flt


# ---------------------------------------------------------------- la CAF

def _caf(annee: int) -> dict:
    from app.services import senacs

    qui, actions = senacs.publics_annee(annee), senacs.tableau_actions(annee)
    sans_age = qui["ages"].get(senacs.NON_RENSEIGNE, 0)
    sans_heure = sum(a["heures_inconnues"] for a in actions)
    fiches = url_for("main.qualite_bilans") if can("dashboard:view") else ""
    points = [
        _rien("Les dates de naissance", SANS_PRESENCE) if not qui["participants_uniques"] else
        _point(not sans_age, compter(sans_age, "personne sans date de naissance", "personnes sans date de naissance") if sans_age
               else "Les dates de naissance", "La CAF demande les âges." if sans_age else "Tous les âges sont connus.", "Compléter", fiches),
        _rien("Les horaires des séances", SANS_PRESENCE) if not actions else
        _point(not sans_heure, compter(sans_heure, "séance sans horaire", "séances sans horaire") if sans_heure else "Les horaires des séances",
               "Leurs heures ne sont pas comptées." if sans_heure else "Toutes les heures sont comptées.", "Compléter",
               url_for("activite.index") if can("emargement:view") else "")]
    if senacs.section_allowed("rh", "rh:view"):
        e = senacs.emplois_annee(annee)
        n = e["nb_rh"] + e["nb_postes"]
        points.append(_point(n > 0, "Les emplois", f"{compter(n, 'poste relevé', 'postes relevés')} dans l'équipe." if n
                             else "Aucun poste relevé pour cette année.", "Compléter", url_for("bilans.bilan_senacs", annee=annee)))
    if can("participants:view"):
        b = senacs.benevolat_annee(annee)
        points.append(_point(b["total_heures"] > 0, "Les heures de bénévolat",
                             f"{duree(round(b['total_heures'] * 60))}, {compter(b['nb_actifs'], 'bénévole')}." if b["total_heures"]
                             else "Aucune heure notée cette année.", "Noter des heures" if can("participants:edit") else "", url_for("main.benevolat")))
    heures = sum(a["heures_face_public"] for a in actions)
    if qui["qpv_a_declarer"]:
        points.insert(1, _point(False, "Les quartiers prioritaires", "Aucun n'est déclaré : vos habitants sont comptés « Hors QPV ».",
                                "Répondre", url_for("quartiers.index") if can("quartiers:view") else ""))
    return {"points": points, "barres_titre": "Leur âge", "barres": _barres((nom, n) for nom, n in qui["ages"].items() if n),
            "chiffres": [(qui["participants_uniques"], "personnes différentes"), (duree(round(heures * 60)), "d'activité")], "vide": not qui["participants_uniques"]}


# ----------------------------------------------------------- un financeur

def _financeur(annee: int) -> dict:
    from app.main.couts import mesures_activite
    from app.models import Subvention
    from app.nouvelle_interface import depenses, finances
    from app.services import acquis
    from app.services import financements as argent

    # Cette porte s'ouvre aussi à qui n'a que les statistiques : l'argent, les
    # noms des financements et leurs manques restent à qui a le droit de les voir.
    argent_ouvert = can("subventions:view")
    subs = [] if not argent_ouvert else [s for s in finances.visibles().filter(Subvention.annee_exercice == annee) if argent.etat(s) != "sans_reponse" and argent.accorde(s) > 0]
    accorde, depense = sum(argent.accorde(s) for s in subs), sum(argent.depense(s) for s in subs)
    muets = [s for s in subs if not (s.mot_financeur or "").strip()]
    sans_facture = depenses.requete(annee, filtre="sans_facture").count() if can("depenses:view") else 0
    ids = sorted({x.atelier_id for s in subs for x in s.ateliers_finances if x.atelier_id})
    sans_atelier = [s for s in subs if not s.ateliers_finances]
    if not argent_ouvert:
        points = []
    elif not subs:
        points = [_point(False, "Aucune somme accordée", f"Aucun financement noté pour {annee}.", "Voir les financements",
                         url_for("main.subventions_list", annee=annee))]
    else:
        points = [
            _point(not muets, "Le mot au financeur", "Écrit pour tous les financements." if not muets
                   else f"Il manque pour {', '.join(s.nom for s in muets[:2])}" + (f" et {len(muets) - 2} de plus." if len(muets) > 2 else "."),
                   "Écrire", url_for("main.subvention_justificatif", subvention_id=muets[0].id) if muets else ""),
            _point(not sans_atelier, "Les ateliers financés", "Choisis pour tous les financements." if not sans_atelier
                   else f"À choisir pour {compter(len(sans_atelier), 'financement')} : sans eux, on ne peut pas dire ce qui a été fait.",
                   "Choisir", url_for("main.subvention_pilotage", subvention_id=sans_atelier[0].id, vue="complete", _anchor="ateliers")
                   if sans_atelier and can("subventions:edit") else ""),
            _rien("Les factures", "Rien à vérifier : aucune dépense notée cette année.")
            if can("depenses:view") and not depenses.requete(annee).count() else
            _point(not sans_facture, compter(sans_facture, "facture manquante", "factures manquantes") if sans_facture else "Les factures",
                   "Le financeur peut les demander." if sans_facture else "Toutes les dépenses ont la leur.", "Voir",
                   url_for("budget.depenses_list", annee=annee, filtre="sans_facture")),
            _point(depense > 0, "Les dépenses", f"{euros(depense)} rattachés aux financements." if depense else "Aucune dépense notée.", "Noter une dépense",
                   url_for("budget.depense_new") if can("depenses:create") else "")]
    appris = []
    if module_enabled("pedagogie") and can("pedagogie:view"):
        b = acquis.bilan(date(annee, 1, 1), date(annee, 12, 31))
        appris = [(c["competence"].nom, c["acquis"]) for c in b["competences"] if c["acquis"]][:MAX_BARRES]
    personnes = mesures_activite(ids, date(annee, 1, 1), date(annee, 12, 31))["uniques"] if ids else 0
    return {"points": points, "barres_titre": "Ce qu'elles ont appris", "barres": _barres(appris),
            "chiffres": ([(personnes, "personnes" if personnes != 1 else "personne")] if argent_ouvert else [])
            + ([(f"{round(depense / accorde * 100)} %", "de l'aide dépensée")] if accorde else [])}


# ----------------------------------------------------------------- le CA

def _ca(annee: int) -> dict:
    from app.bilans.routes import _notes_secteur_key, _safe_json_list
    from app.bilans.services import compute_kpis, scope_for_user
    from app.nouvelle_interface.accueil import mesurer, venues_comptees
    from app.nouvelle_interface.statistiques import un_an_plus_tot

    points, scope = [], scope_for_user(current_user)
    if can("bilans:view"):
        notes = {n.secteur: n for n in BilanLourdNarratif.query.filter_by(annee=annee)}
        cle = _notes_secteur_key(scope)
        mien, recit = notes.get(cle), url_for("bilans.bilans_lourds", year=annee)
        ecrit = bool(mien and any((x or "").strip() for x in (mien.faits_marquants, mien.difficultes, mien.perspectives)))
        ailleurs = sum(1 for s, n in notes.items() if s != cle and (n.faits_marquants or "").strip()) if scope.secteurs is None else 0
        photos = len(_safe_json_list(mien.photos_json)) if mien else 0
        points += [_point(ecrit, "Le récit de l'année", "Il est écrit." if ecrit else "À écrire : temps forts, difficultés, suites."
                          + (f" {compter(ailleurs, 'secteur a', 'secteurs ont')} déjà écrit le leur." if ailleurs else ""), "Écrire", recit),
                   _point(photos > 0, "Les photos", compter(photos, "photo choisie", "photos choisies") + "." if photos else "Aucune photo choisie.",
                          "Choisir", recit)]
    if can("subventions:view"):
        argent = compute_kpis(annee, scope)
        reste = argent["a_ventiler"]
        points.append(_rien("Le bilan financier", "Rien à vérifier : aucune dépense notée cette année.")
                      if not argent["depenses"] and not argent["nb_factures"] else _point(reste < 1, "Le bilan financier", "Toutes les dépenses sont rattachées à un financement." if reste < 1
                             else f"{euros(reste)} de factures ne sont rattachés à aucun financement.", "Voir", url_for("bilans.qualite", year=annee)))
    flt, aujourd_hui = _filtre(annee), date.today()
    ici, avant = mesurer(flt)["personnes"], un_an_plus_tot(flt, aujourd_hui)
    jadis = mesurer(avant)["personnes"] if avant else 0
    chiffres = [(ici, "personnes" if ici != 1 else "personne")]
    if jadis:
        ecart = round((ici - jadis) / jadis * 100)
        chiffres.append((f"{'+' if ecart > 0 else '−' if ecart < 0 else ''}{abs(ecart)} %",
                         "en un an" if annee < aujourd_hui.year else "par rapport à l'an dernier, à la même date"))
    par_secteur = [(s or "Sans secteur", n) for s, n in venues_comptees(
        flt, SessionActivite.secteur, func.count(func.distinct(PresenceActivite.participant_id))).group_by(SessionActivite.secteur)]
    return {"points": points, "vide": not ici, "chiffres": chiffres, "barres_titre": "Personnes par secteur",
            "barres": _barres(sorted(par_secteur, key=lambda x: (-x[1], x[0]))[:MAX_BARRES + 2])}


# --------------------------------------------------------------- l'équipe

def _equipe(annee: int) -> dict:
    from app.activite.saisie_grille import seances_sans_presence_query
    from app.nouvelle_interface.accueil import venues_comptees
    from app.nouvelle_interface.statistiques import ateliers
    from app.services.presences_comptees import date_seance

    flt, points = _filtre(annee), []
    venus = [(pid, n) for pid, n in venues_comptees(flt, PresenceActivite.participant_id, func.count(PresenceActivite.id))
             .group_by(PresenceActivite.participant_id)]
    if module_enabled("pedagogie") and can("pedagogie:view"):
        noms = {i: nom for i, nom in venues_comptees(flt, AtelierActivite.id, AtelierActivite.nom).distinct()}
        evalues = {i for (i,) in Evaluation.query.join(SessionActivite, SessionActivite.id == Evaluation.session_id)
                   .filter(SessionActivite.atelier_id.in_(noms or {0}), Evaluation.date_evaluation >= flt.date_from,
                           Evaluation.date_evaluation <= flt.date_to).with_entities(SessionActivite.atelier_id).distinct()}
        sans = sorted((nom for i, nom in noms.items() if i not in evalues), key=str.lower)
        points.append(_rien("Les évaluations", SANS_PRESENCE) if not noms else
                      _point(not sans, compter(len(sans), "atelier sans évaluation", "ateliers sans évaluation") if sans else "Les évaluations",
                             (", ".join(sans[:2]) + (f" et {len(sans) - 2} de plus" if len(sans) > 2 else "") + " : on ne sait pas ce qui a été appris.")
                             if sans else "Chaque atelier a la sienne.", "Voir", url_for("pedagogie.index")))
    if can("emargement:view"):
        partout, secteur = can("scope:all_secteurs"), own_sector()
        # Depuis le 1er janvier de l'année du bilan : la liste habituelle s'arrête
        # à douze mois, et disait « toutes remplies » d'un début d'année oublié.
        n = (seances_sans_presence_query(None if partout else secteur, depuis=flt.date_from)
             .join(AtelierActivite, AtelierActivite.id == SessionActivite.atelier_id)
             .filter(AtelierActivite.is_deleted.is_(False), date_seance() <= flt.date_to)
             .count()) if partout or secteur else 0
        points.append(_rien("Les présences", "Rien à vérifier : aucune séance passée cette année.") if not n and not venus else _point(not n, "Les présences", f"{compter(n, 'séance')} sans appel." if n else "Toutes les séances sont remplies.",
                             "Faire l'appel", url_for("nouvelle.seances")))
    lignes = ateliers(flt, None)
    fideles = sum(1 for _, n in venus if n > 1)
    moyennes = sorted(((x["nom"], round(x["nb"] / x["seances"], 1)) for x in lignes if x["seances"] and x["nb"]), key=lambda x: (-x[1], x[0]))
    return {"points": points, "vide": not venus, "barres_titre": "Présents en moyenne à chaque séance",
            "barres": _barres((nom, int(n) if n == int(n) else n) for nom, n in moyennes[:MAX_BARRES]),
            "chiffres": ([(f"{round(fideles / len(venus) * 100)} %", "sont revenus au moins une fois")] if venus else [])
            + [(len(lignes), "ateliers" if len(lignes) != 1 else "atelier")]}


CALCULS = {"caf": _caf, "financeur": _financeur, "ca": _ca, "equipe": _equipe}


def _documents(porte: dict) -> list[dict]:
    """Le document, et un lien direct vers le fichier quand il y en a un."""
    return [{"nom": d["titre"], "dit": d["contenu"], "lien": d["url"],
             "fichiers": [{"nom": f"Télécharger, {x['label']}", "lien": x["url"]} for x in d["fichiers"]]}
            for d in porte["documents"] + porte["complements"]]


def page_bilans(annee: int) -> dict:
    from app.services.bilans_destinataires import portes

    contenu = portes(annee)
    if not any(contenu.values()):
        abort(403)
    groupes = {g["code"]: g for g in contenu["destinataires"]}
    pour = request.args.get("pour") if request.args.get("pour") in groupes else next(iter(groupes), "")
    courante = date.today().year
    page = {
        "annee": annee, "pour": pour,
        "annees": [{"nom": a, "ici": a == annee, "lien": url_for(PAGE, year=a, pour=pour or None)}
                   for a in sorted({annee, courante - 2, courante - 1, courante})],
        "portes": [{"nom": NOMS[c][0], "dit": NOMS[c][1], "ici": c == pour, "lien": url_for(PAGE, year=annee, pour=c)} for c in groupes],
        "autres": [{"nom": d["titre"], "lien": d["url"]} for d in contenu["verifier"] + contenu["autres"]],
        "liens": liens(("Écrire le récit de l'année", "bilans.bilans_lourds", "bilans:view", {"year": annee}),
                       ("Comparer deux années", "main.comparaison", "stats:view", {"annee": annee}),
                       ("Coût d'une action", "main.cout_unitaire", "stats:view", {}),
                       ("Écran complet", PAGE, "", {"vue": "complete", "year": annee})),
    }
    if not pour:
        return page
    c, documents = CALCULS[pour](annee), _documents(groupes[pour])
    reste, premier = sum(1 for p in c["points"] if p["ok"] is False), documents[0]
    fichier = next((x["lien"] for x in premier["fichiers"]), "")
    page.update(c, documents=documents, lire=LIRE[pour],
                titre="Les documents sont en bas" if not c["points"] else f"Il manque {reste} choses" if reste > 1 else "Il manque une chose" if reste else "Tout est prêt",
                sous="Choisissez celui qu'il vous faut." if not c["points"] else "Vous pouvez déjà regarder le bilan, mais complétez-le avant de l'envoyer." if reste else "Vous pouvez l'envoyer.",
                geste="Télécharger le bilan" if fichier and not reste else "Voir le bilan",
                ou=fichier if fichier and not reste else premier["lien"])
    if c.get("vide"):
        from app.services.senacs import annee_avec_presences

        page.update(titre=f"Aucune présence notée en {annee}", sous="Pour l'instant, ce bilan serait presque vide.")
        if annee_avec_presences(annee - 1):
            page.update(sous=f"{page['sous']} Vous prépariez peut-être celui de {annee - 1} ?",
                        geste=f"Préparer {annee - 1}", ou=url_for(PAGE, year=annee - 1, pour=pour))
    return page


def repondre(annee: int) -> str:
    return render_template("nouvelle/bilans.html", page=page_bilans(annee), AIDE_PAGE=AIDE_NOUVELLE["bilans"])
