"""Les partenaires : trouver qui peut aider, orienter, reprendre des nouvelles.

Mêmes adresses que l'annuaire et que « Accès aux droits », ouverts avec
``?vue=complete``. Une orientation est la même ligne qu'avant, avec une date
pour reprendre des nouvelles : elle nourrit les mêmes bilans et les mêmes
rappels.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from flask import render_template, request, url_for

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import OrientationAccesDroit, Partenaire
from app.nouvelle_interface import active
from app.nouvelle_interface.appel import nom_de
from app.nouvelle_interface.finances import compter, dire_date, liens, part
from app.partenaires.routes import ORIENTATION_DOMAINES, ORIENTATION_STATUTS
from app.rbac import can

PAGE, SUITES = "partenaires.index", "partenaires.orientations"
#: Reprendre des nouvelles au bout de… : deux semaines si on ne dit rien.
DELAIS = ((7, "une semaine"), (14, "deux semaines"), (30, "un mois"))
DELAI = 14
#: Une orientation d'avant, sans date de suite, ressort au bout de deux semaines
#: mais pas au-delà de trois mois : sinon tout l'historique reviendrait d'un coup.
ANCIENNE = 90
FINIES = ("resolu", "non_abouti")
MAX_BARRES, MAX_VENUES = 6, 4


def demandee() -> bool:
    """Un lien qui porte un filtre de l'écran complet y mène."""
    return (active() and request.method == "GET" and request.args.get("vue") != "complete"
            and not any(request.args.get(c) for c in ("secteurs", "secteur_filter", "ville", "quartier_id", "statut", "partenaire_id")))


def onglets(ici: str) -> list[dict]:
    choix = [("Qui peut aider ?", PAGE), ("Suites à donner", SUITES), ("Carte", "partenaires.carte")]
    return [{"nom": nom, "lien": url_for(page), "ici": page == ici} for nom, page in choix]


# -------------------------------------------------------- qui peut aider ?

def _filtre() -> str:
    choisi = request.args.get("filtre") or request.args.get("competence") or ""
    return choisi if choisi in ORIENTATION_DOMAINES else ""


def _besoins(filtre: str) -> list[dict]:
    """Seulement les domaines où quelqu'un peut aider : un bouton qui ne mène à rien fait perdre du temps."""
    connus = {c for p in Partenaire.query for c in p.competences_orientation()}
    choix = [(cle, nom) for cle, nom in ORIENTATION_DOMAINES.items() if cle in connus] + [("", "Tous")]
    return [{"nom": nom, "cle": cle, "ici": cle == filtre, "lien": url_for(PAGE, filtre=cle or None)} for cle, nom in choix]


def chercher(q: str, filtre: str) -> dict:
    from app.services.recherche_texte import filtre_mots

    q = " ".join((q or "").split())[:80]
    r = Partenaire.query
    if q:
        # Un nom cherché l'est dans tout l'annuaire, quel que soit le besoin coché.
        r = filtre_mots(r, q, [Partenaire.nom, Partenaire.description, Partenaire.contact_nom, Partenaire.contact_prenom,
                               Partenaire.territoire_couvert])
    gens = r.order_by(db.func.lower(Partenaire.nom), Partenaire.id).all()
    if filtre and not q:
        gens = [p for p in gens if filtre in p.competences_orientation()]
    n = len(gens)
    return {"q": q, "filtre": filtre,
            "titre": f"{compter(n, 'partenaire')} {'peuvent' if n > 1 else 'peut'} aider" if n else "Aucun partenaire trouvé",
            "gens": [{"id": p.id, "nom": p.nom, "dit": (p.modalites_orientation or p.description or "").strip().split("\n")[0][:120],
                      "lien": url_for(PAGE, filtre=filtre or None, q=q or None, i=p.id)} for p in gens]}


def fiche(p: Partenaire, filtre: str = "", v=None, probleme: str = "") -> dict:
    v = v or {}
    sait = [c for c in p.competences_orientation() if c in ORIENTATION_DOMAINES] or list(ORIENTATION_DOMAINES)
    tel = (p.tel_contact or p.tel_general or "").strip()
    return {
        "id": p.id, "nom": p.nom, "aide": (p.description or "").strip(), "tel": tel,
        "appeler": "".join(c for c in tel if c.isdigit() or c == "+"),
        "contact": " ".join(x for x in (p.contact_prenom, p.contact_nom) if x), "adresse": p.adresse or "",
        "courriel": p.email_contact or p.email_general or "", "acces": (p.modalites_orientation or "").strip(),
        "domaines": ", ".join(ORIENTATION_DOMAINES[c] for c in p.competences_orientation() if c in ORIENTATION_DOMAINES),
        "peut": can("partenaires:edit"), "filtre": filtre, "v": v, "probleme": probleme,
        "sujets": [(c, ORIENTATION_DOMAINES[c]) for c in sait], "sujet": v.get("domaine") or (filtre if filtre in sait else sait[0]),
        "delais": [{"jours": n, "nom": nom, "ici": str(n) == (v.get("delai") or str(DELAI))} for n, nom in DELAIS],
        "venues": [f"{(i.description or '').strip() or 'Venue au centre'}, {dire_date(i.date_intervention)}" for i in p.interventions[:MAX_VENUES]],
        "modifier": url_for("partenaires.edit", partenaire_id=p.id) if can("partenaires:edit") else "",
    }


def page_annuaire(partenaire: Partenaire | None = None, v=None, probleme: str = "") -> dict:
    filtre = (v.get("filtre") if v else "") or _filtre()
    recherche = chercher(request.args.get("q") or "", filtre)
    choisi = partenaire or db.session.get(Partenaire, request.args.get("i", type=int) or 0)
    return {"onglets": onglets(PAGE), "besoins": _besoins(filtre), "recherche": recherche,
            "choisi": fiche(choisi, filtre, v, probleme) if choisi else None, "ajouter": can("partenaires:edit"),
            "liens": liens(("Importer une liste", "partenaires.import_partenaires", "partenaires:edit", {}),
                           ("Écran complet", PAGE, "", {"vue": "complete"}))}


def repondre_annuaire(**saisie) -> str:
    return render_template("nouvelle/partenaires.html", page=page_annuaire(**saisie), AIDE_PAGE=AIDE_NOUVELLE["partenaires"])


# --------------------------------------------------------- suites à donner

REPONSES = (("resolu", "Réglé"), ("rdv_pris", "Rendez-vous"), ("a_rappeler", "Plus tard"), ("non_abouti", "Pas abouti"))
DITS = {"resolu": "c'est réglé.", "a_rappeler": "à rappeler dans une semaine.", "non_abouti": "noté comme non abouti."}


def _portee():
    """Comme l'écran complet : tout le centre, ou son secteur."""
    from app.partenaires.routes import _can_scope_all, _current_scope_secteur

    q = OrientationAccesDroit.query
    if _can_scope_all():
        return q
    secteur = _current_scope_secteur()
    return q.filter(OrientationAccesDroit.secteur == secteur) if secteur else q.filter(db.false())


def a_recontacter():
    """La date de suite est passée, et ce n'est pas fini. Un rendez-vous ressort le lendemain."""
    o, aujourd_hui = OrientationAccesDroit, date.today()
    return (_portee().filter(o.statut.notin_(FINIES), db.or_(
        db.and_(o.suite_prevue < aujourd_hui, o.statut == "rdv_pris"),
        db.and_(o.suite_prevue <= aujourd_hui, o.statut != "rdv_pris"),
        db.and_(o.suite_prevue.is_(None), o.date_orientation <= aujourd_hui - timedelta(days=DELAI),
                o.date_orientation >= aujourd_hui - timedelta(days=ANCIENNE)))))


def qui_est(o: OrientationAccesDroit) -> str:
    return nom_de(o.participant) if o.participant else (o.demandeur_libre or "Personne non précisée")


def _il_y_a(jour: date) -> str:
    n = (date.today() - jour).days
    return "aujourd'hui" if n < 1 else "hier" if n == 1 else f"il y a {n} jours" if n < 14 else f"il y a {n // 7} semaines" if n < 60 \
        else f"il y a {n // 30} mois"


def _ligne(o) -> dict:
    return {"id": o.id, "qui": qui_est(o), "quoi": ", ".join(x for x in (o.demande, o.partenaire.nom if o.partenaire else "") if x),
            "quand": f"Rendez-vous prévu {_il_y_a(o.suite_prevue)}" if o.statut == "rdv_pris" and o.suite_prevue
            else f"Orientation faite {_il_y_a(o.date_orientation)}", "urgent": o.urgence != "normale"}


def _faite() -> dict | None:
    """Ce qu'on vient de répondre, et de quoi revenir en arrière."""
    o = db.session.get(OrientationAccesDroit, request.args.get("fait", type=int) or 0)
    avant = request.args.get("avant") or ""
    if o is None or avant not in ORIENTATION_STATUTS or _portee().filter(OrientationAccesDroit.id == o.id).first() is None:
        return None
    dit = f"rendez-vous noté le {dire_date(o.suite_prevue)}." if o.statut == "rdv_pris" else DITS.get(o.statut)
    return {"id": o.id, "dit": f"{qui_est(o)} : {dit}", "avant": avant, "suite": request.args.get("suite") or ""} if dit else None


def page_suites() -> dict:
    annee = date.today().year
    lignes = [_ligne(o) for o in a_recontacter().options(db.joinedload(OrientationAccesDroit.participant), db.joinedload(OrientationAccesDroit.partenaire))
              .order_by(OrientationAccesDroit.suite_prevue.asc(), OrientationAccesDroit.date_orientation.asc(), OrientationAccesDroit.id.asc())]
    annuelles = _portee().filter(OrientationAccesDroit.date_orientation >= date(annee, 1, 1), OrientationAccesDroit.date_orientation <= date(annee, 12, 31)
                                 ).with_entities(OrientationAccesDroit.domaine, OrientationAccesDroit.statut).all()
    domaines, n = Counter(d for d, _ in annuelles).most_common(MAX_BARRES), len(lignes)
    regle = sum(1 for _, s in annuelles if s == "resolu")
    return {
        "onglets": onglets(SUITES), "peut": can("partenaires:edit"), "lignes": lignes, "reponses": REPONSES, "faite": _faite(),
        "titre": f"{n} personnes à recontacter" if n > 1 else "Une personne à recontacter" if n else "Personne à recontacter aujourd'hui",
        "sous": "Vous les avez orientées vers un partenaire. Où en sont-elles ?" if n > 1 else "Où en est-elle ?" if n else "Vous êtes à jour.",
        "demain": (date.today() + timedelta(days=1)).isoformat(),
        "chiffres": [(len(annuelles), "orientations" if len(annuelles) != 1 else "orientation"),
                     (regle, "situations réglées" if regle != 1 else "situation réglée")],
        "demandes": [{"nom": ORIENTATION_DOMAINES.get(d, d), "dit": k, "part": part(k, domaines[0][1])} for d, k in domaines],
        "liens": liens(("Toutes les orientations", SUITES, "", {"vue": "complete"}),
                       ("Exporter en Excel, sans aucun nom", "partenaires.export_orientations_xlsx", "", {"year": annee, "sans_noms": 1}),
                       ("Écran complet", SUITES, "", {"vue": "complete"})),
    }


def repondre_suites() -> str:
    return render_template("nouvelle/suites.html", page=page_suites(), AIDE_PAGE=AIDE_NOUVELLE["suites"])
