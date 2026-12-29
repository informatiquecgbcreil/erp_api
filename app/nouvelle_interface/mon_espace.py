"""Mon espace : mes heures à récupérer, mes déplacements.

Mêmes adresses que les écrans habituels, ouverts avec ``?vue=complete``. Les
règles (signature, circuit, barème, courriels) sont dans ``app/salaries`` et
``app/services/espace_salarie`` : ici, on ne fait que poser les questions
autrement.
"""
from __future__ import annotations

from collections import OrderedDict
from datetime import date, timedelta

from flask import render_template, request, url_for
from flask_login import current_user

from app.aide.contenu import AIDE_NOUVELLE
from app.models import DemandeRecuperation, FraisKilometrique, HeureSupplementaire
from app.nouvelle_interface import active
from app.nouvelle_interface.accueil import jour_en_toutes_lettres
from app.nouvelle_interface.finances import compter, liens
from app.nouvelle_interface.paiements import euros
from app.services import espace_salarie as es
from app.services import frais_km as fk

HEURES, DEPLACEMENTS = "salaries.mes_recuperations", "salaries.mes_frais_km"
MAX_DEMANDES, MAX_HEURES, MAX_TRAJETS, MAX_HABITUELS = 5, 6, 8, 4
#: Une réponse reste affichée deux mois ; ensuite, elle est dans l'écran complet.
DECISION_RECENTE = timedelta(days=60)
AILLEURS = "ailleurs"


def demandee() -> bool:
    return active() and request.args.get("vue") != "complete"


# ----------------------------------------------------------------- mots

def duree(minutes: int) -> str:
    """« 45 min », « 2 h », « 7 h 30 »."""
    m = abs(int(minutes or 0))
    if m < 60:
        return f"{m}\u00a0min"
    return f"{m // 60}\u00a0h" + (f"\u00a0{m % 60:02d}" if m % 60 else "")


def dire_jour(jour: date) -> str:
    """« Vendredi 16 octobre », avec l'année si ce n'est pas la nôtre."""
    texte = jour_en_toutes_lettres(jour)
    return texte[:1].upper() + texte[1:] + (f" {jour.year}" if jour.year != date.today().year else "")


def _dire_horaire(horaire: str) -> str:
    """« 14:00 – 16:30 » devient « de 14 h à 16 h 30 »."""
    bouts = []
    for heure in horaire.split(" – "):
        h, _, m = heure.partition(":")
        if h.isdigit():
            bouts.append(f"{int(h)}\u00a0h" + (f"\u00a0{m}" if m not in ("", "00") else ""))
    return f"de {bouts[0]} à {bouts[1]}" if len(bouts) == 2 else f"à {bouts[0]}" if bouts else ""


def durees() -> list[tuple[str, str]]:
    """Par quart d'heure jusqu'à douze heures ; les boutons avancent d'une demi-heure."""
    return [(es.format_minutes(m), duree(m)) for m in range(15, 12 * 60 + 1, 15)]


def onglets(ici: str) -> list[dict]:
    choix = [("Mes heures", HEURES), ("Mes déplacements", DEPLACEMENTS), ("Mes papiers", "salaries.documents")]
    return [{"nom": nom, "lien": url_for(page), "ici": page == ici} for nom, page in choix]


def occupations(user, jour: date | None, *, pour_soi: bool) -> str:
    """Ce qui est prévu ce jour-là : on prévient, on ne bloque jamais.

    L'agenda d'une personne est celui de son secteur. Sans secteur (direction,
    accueil), il contient tout le centre : l'annoncer à chaque fois ne dirait
    plus rien. Ses rendez-vous personnels ne sont montrés qu'à elle.
    """
    if jour is None or user is None:
        return ""
    from app.services.calendrier import _secteur_du_flux

    son_secteur = _secteur_du_flux(user)
    prevus = [e for e in es.evenements_du_jour(user, jour) if (son_secteur if e["type"] == "seance" else pour_soi)]
    if not prevus:
        return ""
    dits = [", ".join(x for x in (e["titre"], _dire_horaire(e["horaire"])) if x) for e in prevus[:2]]
    return " ; ".join(dits) + (f" ; et {len(prevus) - 2} de plus" if len(prevus) > 2 else "")


def _jour_choisi(v) -> date | None:
    choix = v.get("jour") or ""
    return es.parse_date(v.get("jour_autre") if choix == "autre" else choix)


def _jours(proposes, v) -> list[dict]:
    choisi = v.get("jour")
    return [{"cle": j.isoformat(), "nom": nom or dire_jour(j), "ici": choisi == j.isoformat()} for j, nom in proposes]


# ------------------------------------------------------------ mes heures

def _jours_passes() -> list[tuple[date, str]]:
    aujourd_hui = date.today()
    hier = aujourd_hui - timedelta(days=1)
    # Le samedi, c'est là que les heures en plus se font.
    samedi = aujourd_hui - timedelta(days=(aujourd_hui.weekday() - 5) % 7)
    return [(aujourd_hui, "Aujourd'hui"), (hier, "Hier")] + ([(samedi, "")] if samedi not in (aujourd_hui, hier) else [])


def _jours_a_venir() -> list[tuple[date, str]]:
    demain = date.today() + timedelta(days=1)
    return [(j, "") for j in (demain + timedelta(days=n) for n in range(5)) if j.weekday() != 6][:3]


def partie_plus(v) -> dict:
    """« J'ai travaillé en plus » : ce que l'agenda propose pour ce jour-là."""
    v = v or {}
    jour = _jour_choisi(v)
    prevus = es.evenements_du_jour(current_user, jour) if jour else []
    choisi = v.get("lien") or ""
    # Rien à l'agenda : la seule réponse possible est déjà cochée.
    autre = choisi == "autre" or not prevus
    return {"raisons": [{"cle": e["cle"], "nom": e["titre"], "dit": _dire_horaire(e["horaire"]), "ici": e["cle"] == choisi} for e in prevus],
            "autre": autre, "mot": v.get("motif") or ""}


def partie_recup(salarie, v) -> dict:
    """« Je veux récupérer » : ce qui est prévu ce jour-là, et ce qu'il restera."""
    v = v or {}
    try:
        minutes = es.parse_heures(v.get("duree") or "2h00")
    except ValueError:
        minutes = 0
    resume = es.resume_recup(salarie.id)
    reste = resume["solde"] - resume["en_attente"] - minutes
    return {"occupe": occupations(current_user, _jour_choisi(v), pour_soi=True),
            "apres": f"Si tout est accepté, il vous restera {duree(reste)}." if reste > 0
            else "Si tout est accepté, il ne vous restera rien à récupérer." if reste == 0
            else f"Vous récupérez {duree(reste)} par avance."}


SUITES = {
    "brouillon": ("À signer", "Il manque votre signature : la demande n'est pas partie."),
    "soumise": ("Envoyée", "Elle doit être transmise à la direction."),
    "transmise": ("Transmise", "La direction doit répondre."),
    "acceptee": ("Acceptée", "Les heures sont retirées de votre compteur."),
    "refusee": ("Refusée", ""),
}
PAS = {"brouillon": 0, "soumise": 1, "transmise": 2, "acceptee": 3, "refusee": 3}


def _demandes(salarie) -> list[dict]:
    from app.utils.dates import utcnow

    q = DemandeRecuperation.query.filter_by(salarie_id=salarie.id)
    ordre = (DemandeRecuperation.created_at.desc(), DemandeRecuperation.id.desc())
    en_cours = q.filter(DemandeRecuperation.statut.in_(es.EN_COURS)).order_by(*ordre).all()
    decidees = (q.filter(DemandeRecuperation.statut.in_(es.DECIDEES), DemandeRecuperation.decidee_le >= utcnow() - DECISION_RECENTE)
                .order_by(*ordre).limit(max(1, MAX_DEMANDES - len(en_cours))).all())
    return [{"id": d.id, "quand": f"{dire_jour(d.date_recuperation)}, {duree(d.minutes)}", "etat": SUITES[d.statut][0],
             "pas": PAS[d.statut], "refusee": d.statut == "refusee", "suite": d.commentaire_direction or SUITES[d.statut][1],
             "signer": d.statut == "brouillon", "annuler": d.statut in es.EN_COURS} for d in en_cours + decidees]


def _heures(salarie) -> list[dict]:
    lignes = (HeureSupplementaire.query.filter_by(salarie_id=salarie.id)
              .order_by(HeureSupplementaire.date_travail.desc(), HeureSupplementaire.id.desc()).limit(MAX_HEURES).all())
    return [{"quoi": h.motif or (es.libelle_lien(h) or "").split(" · ")[0] or "Heures en plus", "quand": dire_jour(h.date_travail),
             "note": h.commentaire_direction or "", "duree": f"{'−' if h.minutes < 0 else '+'}\u00a0{duree(h.minutes)}"} for h in lignes]


def page_heures(salarie, *, plus=None, recup=None, probleme: str = "") -> dict:
    """``plus`` ou ``recup`` : la saisie à garder quand l'un des deux formulaires est refusé."""
    resume = es.resume_recup(salarie.id)
    solde, attente = resume["solde"], resume["en_attente"]
    v_plus = plus or {"jour": date.today().isoformat(), "duree": "2h00"}
    v_recup = recup or {"duree": "2h00"}
    return {
        "onglets": onglets(HEURES),
        "gros": f"Vous avez {duree(solde)} à récupérer" if solde > 0 else f"Vous avez pris {duree(solde)} par avance" if solde < 0
        else "Vous n'avez pas d'heures à récupérer",
        "sous": f"Déjà demandé, en attente d'une réponse : {duree(attente)}." if attente else "",
        "probleme": probleme, "ou": "recup" if recup else "plus", "durees": durees(), "aujourd_hui": date.today().isoformat(),
        "plus": {**partie_plus(v_plus), "v": v_plus, "jours": _jours(_jours_passes(), v_plus)},
        "recup": {**partie_recup(salarie, v_recup), "v": v_recup, "jours": _jours(_jours_a_venir(), v_recup)},
        "demandes": _demandes(salarie), "heures": _heures(salarie),
        "liens": liens(("Relevé à imprimer", "salaries.releve", "", {"salarie_id": salarie.id}),
                       ("Toutes mes demandes", HEURES, "", {"vue": "complete"}),
                       ("Mon coût horaire", "salaries.mon_salaire", "", {}),
                       ("Mes courriels et mes raccourcis", "main.dashboard", "dashboard:view", {"espace": "salarie"}),
                       ("Écran complet", HEURES, "", {"vue": "complete"})),
    }


def repondre_heures(salarie, **saisie) -> str:
    return render_template("nouvelle/mes_heures.html", page=page_heures(salarie, **saisie), AIDE_PAGE=AIDE_NOUVELLE["mes_heures"])


# ------------------------------------------------------ mes déplacements

def _separer(motif: str) -> tuple[str, str]:
    """« Mairie : réunion du réseau » : le lieu, et pour quoi.

    Les deux vivent dans la même colonne, pour que l'état de frais, l'export et
    la dépense les montrent sans changer. Un ancien trajet n'a que son motif.
    """
    lieu, deux_points, quoi = (motif or "").partition(" : ")
    return lieu.strip(), quoi.strip() if deux_points else ""


def habituels(salarie) -> list[dict]:
    """Les trajets qui reviennent, avec leur dernière distance."""
    vus: OrderedDict[str, dict] = OrderedDict()
    for n in (FraisKilometrique.query.filter_by(salarie_id=salarie.id)
              .order_by(FraisKilometrique.date_trajet.desc(), FraisKilometrique.id.desc()).limit(200)):
        lieu, quoi = _separer(n.motif)
        ligne = vus.setdefault(lieu.lower(), {"id": str(n.id), "lieu": lieu, "km": n.distance_km, "motif": quoi, "fois": 0})
        ligne["fois"] += 1
    # Une phrase entière d'un ancien trajet ne tient pas sur un bouton.
    return sorted((x for x in vus.values() if len(x["lieu"]) <= 60), key=lambda x: -x["fois"])[:MAX_HABITUELS]


def _voitures() -> list[tuple[str, str]]:
    return [(f"{code}|{cv}", f"{fk.TYPES_VEHICULE[code]}, {cv} chevaux" if cv > 1 else f"{fk.TYPES_VEHICULE[code]}, 1 cheval")
            for code, puissances in fk.combinaisons_disponibles().items() if code in fk.TYPES_VEHICULE for cv in puissances]


def lire_trajet(salarie, form) -> dict:
    """Le formulaire simple, dans les mots de ``app/salaries/km``."""
    choix = next((t for t in habituels(salarie) if t["id"] == form.get("trajet")), None)
    lieu = (choix["lieu"] if choix else form.get("lieu") or "").replace(" : ", ", ").strip()
    quoi = (form.get("motif") or "").strip()
    if not choix and not lieu:
        raise ValueError("Indiquez le lieu.")
    if not choix and not quoi:
        raise ValueError("Indiquez pour quoi faire.")
    type_vehicule, _, puissance = (form.get("voiture") or "").partition("|")
    return {"date_trajet": form.get("date_trajet"), "distance_km": form.get("distance_km") or (str(choix["km"]) if choix else ""),
            "type_vehicule": type_vehicule, "puissance_fiscale": puissance, "electrique": form.get("electrique"),
            "motif": f"{lieu} : {quoi}" if quoi and quoi.lower() != lieu.lower() else lieu, "signature_data": form.get("signature_data"),
            "je_signe": form.get("je_signe")}


def partie_prix(salarie, v) -> dict:
    """Le remboursement du trajet en cours de saisie, au barème."""
    from app.utils.montants import lire_nombre_strict

    type_vehicule, _, puissance = (v.get("voiture") or "").partition("|")
    if not puissance.isdigit():
        return {"prix": "", "dit": "Indiquez votre voiture pour connaître le montant."}
    if not (v.get("distance_km") or "").strip():
        return {"prix": "", "dit": "Indiquez la distance pour connaître le montant."}
    jour = es.parse_date(v.get("date_trajet")) or date.today()
    try:
        km = int(round(lire_nombre_strict(v.get("distance_km"), nom="La distance")))
        calcul = fk.calculer(salarie.id, jour.year, type_vehicule, int(puissance), km, v.get("electrique") == "1")
    except ValueError as erreur:
        return {"prix": "", "dit": str(erreur)}
    return {"prix": euros(calcul.montant_centimes / 100),
            "dit": f"au barème de {calcul.annee_bareme}" + (", le dernier enregistré" if calcul.bareme_anterieur else "")}


def page_deplacements(salarie, v=None, probleme: str = "") -> dict:
    from app.salaries.km import _vehicule_habituel

    trajets, voitures = habituels(salarie), _voitures()
    if v is None:
        auto = _vehicule_habituel(salarie.id)
        premier = trajets[0] if trajets else None
        v = {"trajet": premier["id"] if premier else AILLEURS, "distance_km": str(premier["km"]) if premier else "",
             "motif": premier["motif"] if premier else "", "date_trajet": date.today().isoformat(),
             "voiture": f"{auto['type_vehicule']}|{auto['puissance_fiscale']}" if auto else "", "electrique": auto.get("electrique", "")}
    a_payer = FraisKilometrique.query.filter_by(salarie_id=salarie.id, depense_id=None).all()
    notes = (FraisKilometrique.query.filter_by(salarie_id=salarie.id)
             .order_by(FraisKilometrique.date_trajet.desc(), FraisKilometrique.id.desc()).limit(MAX_TRAJETS).all())
    voiture = next((nom for cle, nom in voitures if cle == v.get("voiture")), "")
    total = sum(n.montant_centimes for n in a_payer)
    return {
        "onglets": onglets(DEPLACEMENTS), "probleme": probleme, "v": v, "aujourd_hui": date.today().isoformat(),
        "gros": f"{euros(total / 100)} à vous rembourser" if a_payer else "Rien à vous rembourser",
        "sous": f"{compter(len(a_payer), 'trajet')}, {sum(n.distance_km for n in a_payer)} km" if a_payer else "Notez vos trajets au fur et à mesure.",
        "habituels": trajets, "ailleurs": not any(t["id"] == v.get("trajet") for t in trajets), "voitures": voitures,
        "voiture": voiture, "electrique": v.get("electrique") == "1", "prix": partie_prix(salarie, v),
        "trajets": [{"ou": lieu, "quand": f"{dire_jour(n.date_trajet)}, {n.distance_km} km", "quoi": quoi, "prix": euros(n.montant_centimes / 100),
                     "etat": "Transmis à la comptabilité" if n.depense_id else "À rembourser", "paye": bool(n.depense_id)}
                    for n in notes for lieu, quoi in [_separer(n.motif)]],
        "liens": liens(("État de frais à imprimer", "salaries.etat_frais_km", "", {"salarie_id": salarie.id}),
                       (f"Année {date.today().year - 1}", DEPLACEMENTS, "", {"vue": "complete", "annee": date.today().year - 1}),
                       ("Écran complet", DEPLACEMENTS, "", {"vue": "complete"})),
    }


def repondre_deplacements(salarie, v=None, probleme: str = "") -> str:
    return render_template("nouvelle/mes_deplacements.html", page=page_deplacements(salarie, v, probleme),
                           AIDE_PAGE=AIDE_NOUVELLE["mes_deplacements"])
