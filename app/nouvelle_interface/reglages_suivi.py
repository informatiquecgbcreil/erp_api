"""Sauvegardes, messages automatiques, historique : ce qui veille sur le centre.

Les gestes envoient aux routes de l'administration, sauf « Revenir en
arrière » : avant de remplacer toutes les données, il faut avoir lu ce qui
sera perdu et écrit REVENIR.
"""
from __future__ import annotations

import datetime as dt

from flask import current_app, flash, render_template, request, url_for

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import AuditLog, Depense, Paiement, Participant, PresenceActivite, Role, User
from app.nouvelle_interface import active
from app.nouvelle_interface.finances import compter, liens
from app.nouvelle_interface.mon_espace import dire_jour
from app.nouvelle_interface.reglages import dire_age, messages_prets, onglets
from app.services import journal_phrases as histoire
from app.services import sauvegarde

SAUVEGARDES, MESSAGES, HISTORIQUE = "admin.sauvegardes", "admin.notifications", "admin.journal_audit"
MOT = "REVENIR"
MAX_JOURS, PAR_PAGE, RELUES = 12, 40, 3000


def demandee() -> bool:
    if not active() or request.method != "GET" or request.args.get("vue") == "complete":
        return False
    # Une restauration interrompue se répare dans l'écran complet, le seul ouvert pendant la maintenance.
    if request.endpoint == SAUVEGARDES and sauvegarde.restauration_inachevee():
        return False
    return not any(request.args.get(c) for c in ("action", "cible"))


# ------------------------------------------------------------ sauvegardes

def _heure(moment: dt.datetime) -> str:
    return f"{moment.hour} h {moment.minute:02d}" if moment.minute else f"{moment.hour} h"


def _lots() -> list[dict]:
    """Une copie s'ouvre si la base et les documents sont là ; la vérification des empreintes attend le choix."""
    return [lot for lot in sauvegarde._lots_du_dossier(sauvegarde.dossier_sauvegardes(), controler=False) if lot["complet"] and lot["modifie"]]


def _endroits(etat: dict, lots: list[dict]) -> list[dict]:
    proches = [d for d in etat["destinations"] if not d["chiffre"]]
    loin = [d for d in etat["destinations"] if d["chiffre"]]
    seuil = sauvegarde.seuil_alerte_jours()
    age = sauvegarde.jours_depuis_derniere()

    def ailleurs(copies, nom, dit):
        bonnes = [d for d in copies if not d["alerte"]]
        meme = bool(bonnes) and all(d["meme_disque"] for d in bonnes) and nom != "Hors du centre"
        jours = min((d["jours_depuis"] for d in copies if d["jours_depuis"] is not None), default=None)
        etat_dit = ("À installer" if not copies else "Sur le même disque que l'application" if meme else dire_age(jours).capitalize() if bonnes
                    else copies[0]["detail"][:1].upper() + copies[0]["detail"][1:])
        return {"nom": nom, "dit": dit, "etat": etat_dit, "ok": bool(bonnes) and not meme}

    return [{"nom": "L'ordinateur du centre", "dit": f"{compter(len(lots), 'copie gardée', 'copies gardées')}",
             "etat": dire_age(age).capitalize(), "ok": age is not None and age <= seuil},
            ailleurs(proches, "Un autre disque", "Clé, disque ou autre ordinateur du centre, en cas de panne"),
            ailleurs(loin, "Hors du centre", "Copie chiffrée, en cas de vol ou d'incendie")]


def _perdu_depuis(moment: dt.datetime) -> list[str]:
    """Ce qui a été noté après la copie, donc ce qu'un retour effacerait."""
    # L'heure du fichier est celle de l'ordinateur ; la base note l'heure universelle.
    depuis = moment.astimezone(dt.timezone.utc).replace(tzinfo=None)
    comptes = ((PresenceActivite, "présence", "présences"), (Paiement, "paiement", "paiements"), (Depense, "dépense", "dépenses"),
               (Participant, "nouvelle fiche", "nouvelles fiches"))
    nombres = [(modele.query.filter(modele.created_at > depuis).count(), un, plusieurs) for modele, un, plusieurs in comptes]
    return [compter(n, un, plusieurs) for n, un, plusieurs in nombres if n]


def page_sauvegardes(probleme: str = "") -> dict:
    etat, lots = sauvegarde.etat_hors_serveur(controler=False), _lots()
    endroits = _endroits(etat, lots)
    manque = next((e for e in endroits if not e["ok"]), None)
    voulu = request.values.get("base") or request.args.get("revenir")
    lot = next((x for x in lots if x["base"] == voulu), None)
    retour = None
    if lot:
        integre = sauvegarde.verifier_integrite(lot["base"])
        retour = {"base": lot["base"], "quand": f"{dire_jour(lot['modifie'].date()).lower()}, {_heure(lot['modifie'])}",
                  "perdu": _perdu_depuis(lot["modifie"]), "abime": integre is False}
    titres = {0: "Il n'y a pas de sauvegarde récente", 1: "Il manque la copie sur un autre disque", 2: "Il manque la copie hors du centre"}
    return {
        "onglets": onglets(SAUVEGARDES), "endroits": endroits, "retour": retour, "probleme": probleme, "mot": MOT,
        "titre": "Vos données sont en trois endroits" if manque is None else titres[endroits.index(manque)],
        "sous": "Une panne, un vol ou un incendie ne ferait rien perdre." if manque is None
        else "Un incendie ou un vol emporterait tout." if manque is endroits[2] else "Une panne de l'ordinateur emporterait tout.",
        "installer": url_for(SAUVEGARDES, vue="complete") if manque is not None and manque is not endroits[0] else "",
        "lots": [{"base": x["base"], "nom": dire_jour(x["modifie"].date()), "heure": _heure(x["modifie"]),
                  "ici": lot is not None and x["base"] == lot["base"], "lien": url_for(SAUVEGARDES, revenir=x["base"], _anchor="revenir")}
                 for x in lots[:MAX_JOURS]],
        "autres": max(0, len(lots) - MAX_JOURS), "phrase": sauvegarde.trousseau() is not None,
        "liens": liens(("Combien de copies garder", SAUVEGARDES, "admin:rbac", {"vue": "complete"}),
                       ("Changer la phrase secrète", SAUVEGARDES, "admin:rbac", {"vue": "complete"}),
                       ("Écran complet", SAUVEGARDES, "admin:rbac", {"vue": "complete"})),
    }


def afficher_sauvegardes(probleme: str = "", code: int = 200):
    return render_template("nouvelle/reglages_sauvegardes.html", page=page_sauvegardes(probleme), AIDE_PAGE=AIDE_NOUVELLE["reglages_sauvegardes"]), code


# --------------------------------------------------------------- messages

#: Les mêmes types que l'écran complet, dits simplement.
DITS = {
    "echeances_financeurs": ("Un bilan ou un versement approche", "les bilans à rendre et les versements"),
    "sauvegarde": ("Une sauvegarde manque", "les sauvegardes manquantes"),
    "rh_a_traiter": ("Une demande de récupération attend", "les récupérations en attente"),
    "impayes": ("Des adhésions restent à régler", "les adhésions à régler"),
    "rappels": ("Un rappel est en retard", "les rappels en retard"),
    "frais_km": ("Des trajets sont à rembourser", "les trajets à rembourser"),
}
QUAND = (("quotidien", "Chaque matin"), ("hebdomadaire", "Le lundi"))


def _equipe() -> list[User]:
    return [u for u in User.query.filter(User.actif.is_(True)).order_by(User.nom) if "@" in (u.email or "")]


def page_messages() -> dict:
    from app.services.courriels_rh import etat_file
    from app.services.instance_settings import resolve_mail_settings
    from app.services.notifications import _emails, reglages_effectifs

    equipe, boite = _equipe(), resolve_mail_settings(current_app.config)
    connus = {u.email.strip().lower() for u in equipe}
    alertes, recoit = [], {}
    for r in sorted(reglages_effectifs(), key=lambda r: list(DITS).index(r["code"]) if r["code"] in DITS else 99):
        adresses = _emails(r["destinataires"]) if r["actif"] else []
        nom, court = DITS.get(r["code"], (r["label"], r["label"].lower()))
        quand = dict(QUAND).get(r["frequence"], "Chaque matin")
        choisis = [u.nom for u in equipe if u.email.strip().lower() in adresses]
        ailleurs = [a for a in adresses if a not in connus]
        for qui in choisis + ailleurs:
            recoit.setdefault(qui, []).append(f"{court} ({quand.lower()})")
        qui = choisis + ailleurs
        alertes.append({
            "code": r["code"], "nom": nom, "dit": (", ".join(qui) + f". {quand}.") if qui else "Personne",
            "personne": not qui, "autres": ", ".join(ailleurs), "frequence": r["frequence"],
            "gens": [{"email": u.email.strip().lower(), "nom": u.nom, "ici": u.email.strip().lower() in adresses} for u in equipe]})
    attente = etat_file()
    return {
        "onglets": onglets(MESSAGES), "alertes": alertes, "quand": QUAND, "pret": messages_prets(),
        "boite": boite["sender"] or "", "recoit": [{"nom": n, "dit": " ; ".join(x)} for n, x in recoit.items()],
        "attente": attente, "changer": url_for("admin.instance_settings", vue="complete", _anchor="inst_smtp_host"),
        "liens": liens(("Délais avant alerte", MESSAGES, "admin:rbac", {"vue": "complete"}),
                       ("Messages restés en attente", MESSAGES, "admin:rbac", {"vue": "complete"}),
                       ("Écran complet", MESSAGES, "admin:rbac", {"vue": "complete"})),
    }


def afficher_messages():
    return render_template("nouvelle/reglages_messages.html", page=page_messages(), AIDE_PAGE=AIDE_NOUVELLE["reglages_messages"])


def enregistrer_messages(form) -> None:
    """Une alerte que plus personne ne reçoit s'éteint, sans oublier ses anciens destinataires ni son délai."""
    from app.services.notifications import _emails, enregistrer_reglage, reglages_effectifs

    for r in reglages_effectifs():
        code = r["code"]
        if f"la_{code}" not in form:
            continue  # absente du formulaire : une version plus ancienne de la page ne l'éteint pas
        adresses = _emails(",".join(form.getlist(f"qui_{code}") + [form.get(f"autres_{code}") or ""]))
        enregistrer_reglage(code, actif=bool(adresses), destinataires=", ".join(adresses) or r["destinataires"],
                            frequence=form.get(f"quand_{code}") or r["frequence"], seuil_jours=r["seuil_jours"])


# -------------------------------------------------------------- historique

def _sans_accent(texte: str) -> str:
    from app.services.recherche_texte import sans_accent

    return sans_accent(texte or "").lower()


def _comptes() -> tuple[dict[int, str], dict[str, str]]:
    gens = User.query.with_entities(User.id, User.nom, User.email).all()
    return {i: nom for i, nom, _ in gens}, {(email or "").lower(): nom for _, nom, email in gens}


def lignes_d_histoire(theme: str, q: str, combien: int) -> tuple[list[dict], bool]:
    """Les gestes, du plus récent au plus ancien, rangés par jour ; et s'il en reste."""
    from app.nouvelle_interface.reglages_droits import nom_du_metier

    par_id, par_email = _comptes()
    noms_metiers = {r.code: nom_du_metier(r) for r in Role.query.all()}
    requete = AuditLog.query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    if theme:
        requete = requete.filter(AuditLog.action.in_(histoire.codes_du_theme(theme)))
    mots = _sans_accent(q).split()
    trouvees = []
    for ligne in requete.limit(RELUES if mots else combien + 1):
        qui = par_id.get(ligne.user_id) or par_email.get((ligne.user_email or "").lower()) or ligne.user_email or "L'application"
        quoi = histoire.phrase(ligne, par_email, noms_metiers)
        if mots and not all(m in _sans_accent(f"{qui} {quoi}") for m in mots):
            continue
        trouvees.append((ligne.created_at.replace(tzinfo=dt.timezone.utc).astimezone(), qui, quoi))
        if len(trouvees) > combien:
            break
    jours: list[dict] = []
    for quand, qui, quoi in trouvees[:combien]:
        if not jours or jours[-1]["jour"] != quand.date():
            jours.append({"jour": quand.date(), "nom": _dire_quand(quand.date()), "gestes": []})
        jours[-1]["gestes"].append({"heure": _heure(quand), "qui": qui, "quoi": quoi})
    return jours, len(trouvees) > combien


def _dire_quand(jour: dt.date) -> str:
    ecart = (dt.date.today() - jour).days
    return "Aujourd'hui" if ecart == 0 else "Hier" if ecart == 1 else dire_jour(jour)


def sante() -> dict:
    """Les cinq points de « État de l'application », sans les mots techniques."""
    import shutil

    from sqlalchemy import text

    from app.admin.routes import _nb_admins_actifs

    try:
        db.session.execute(text("SELECT 1"))
        base = True
    except Exception:  # noqa: BLE001
        base = False
    try:
        place = shutil.disk_usage(str(sauvegarde.dossier_sauvegardes()))
        libre = round(place.free / place.total * 100) if place.total else 0
    except Exception:  # noqa: BLE001
        libre = None
    jours, seuil, admins = sauvegarde.jours_depuis_derniere(), sauvegarde.seuil_alerte_jours(), _nb_admins_actifs()
    points = [
        ("Les données", "Elles répondent" if base else "Elles ne répondent pas", base),
        ("La place sur le disque", "Inconnue" if libre is None else f"{libre} % de libre", libre is None or libre >= 10),
        ("Les messages", "La boîte est reliée" if messages_prets() else "Aucune boîte reliée", messages_prets()),
        ("La dernière sauvegarde", dire_age(jours).capitalize(), jours is not None and jours <= seuil),
        ("Qui gère les accès", compter(admins, "personne") + (" : prévoyez-en une deuxième" if admins < 2 else ""), admins >= 2)]
    return {"bien": all(ok for *_, ok in points), "points": [{"nom": n, "dit": d, "ok": ok} for n, d, ok in points]}


def page_historique() -> dict:
    theme = request.args.get("theme") if request.args.get("theme") in dict(histoire.THEMES) else ""
    q = (request.args.get("q") or "").strip()[:80]
    combien = min(400, max(PAR_PAGE, request.args.get("n", default=PAR_PAGE, type=int)))
    jours, suite = lignes_d_histoire(theme, q, combien)
    return {
        "onglets": onglets(HISTORIQUE), "jours": jours, "q": q, "theme": theme, "sante": sante(),
        "themes": [{"nom": nom, "ici": cle == theme, "lien": url_for(HISTORIQUE, theme=cle or None, q=q or None)}
                   for cle, nom in (("", "Tout"),) + histoire.THEMES],
        "suite": url_for(HISTORIQUE, theme=theme or None, q=q or None, n=combien + PAR_PAGE * 2) if suite and combien < 400 else "",
        "sos": url_for("admin.rapport_sos"),
        "liens": liens(("État de l'application", "admin.sante_systeme", "admin:rbac", {}),
                       ("Contrôle des données", "main.controle", "controle:view", {}),
                       ("Historique complet", HISTORIQUE, "admin:rbac", {"vue": "complete"})),
    }


def afficher_historique():
    return render_template("nouvelle/reglages_historique.html", page=page_historique(), AIDE_PAGE=AIDE_NOUVELLE["reglages_historique"])


def prevenir_sans_boite() -> None:
    if not messages_prets():
        flash("Aucun message ne partira tant que la boîte qui envoie n'est pas reliée.", "warning")
