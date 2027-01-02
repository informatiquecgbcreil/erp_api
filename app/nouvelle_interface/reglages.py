"""Les réglages du centre : la vue d'ensemble, et ce que ses écrans partagent.

Mêmes adresses que l'administration, qui s'ouvre toujours avec
``?vue=complete``. Les gestes passent par les fonctions de
``app/admin/routes.py`` : mêmes garde-fous, même trace.

- ``reglages_comptes`` : qui a un accès ;
- ``reglages_droits`` : ce que chaque métier peut faire ;
- ``reglages_centre`` : nom, logo, vacances, secteurs, outils ;
- ``reglages_suivi`` : sauvegardes, messages, historique.
"""
from __future__ import annotations

from flask import current_app, render_template, url_for

from app.aide.contenu import AIDE_NOUVELLE
from app.models import InstanceSettings, Secteur, User
from app.nouvelle_interface.finances import compter, liens
from app.rbac import can

PAGE = "nouvelle.reglages_vue"
ONGLETS = (("Vue d'ensemble", PAGE, ""), ("Comptes", "admin.users", "admin:users"), ("Droits", "admin.droits", "admin:rbac"),
           ("Le centre", "admin.instance_settings", "admin:rbac"), ("Sauvegardes", "admin.sauvegardes", "admin:rbac"),
           ("Messages", "admin.notifications", "admin:rbac"), ("Historique", "admin.journal_audit", "admin:rbac"))


def onglets(ici: str) -> list[dict]:
    return [{"nom": nom, "lien": url_for(page), "ici": page == ici} for nom, page, droit in ONGLETS if not droit or can(droit)]


def la_ligne() -> InstanceSettings | None:
    return InstanceSettings.query.first()


def _gestes() -> list[dict]:
    """Ce qu'on vient faire ici, avec les mots qu'on emploie. Les neuf premiers se montrent d'abord."""
    from flask_login import current_user

    from app.services.modules import can_manage_modules

    choix = [
        ("Ouvrir un accès", "Quelqu'un arrive dans l'équipe", "admin.users", "admin:users", {"nouveau": 1}, "", "compte utilisateur nouveau embauche créer collègue"),
        ("Redonner un mot de passe", "Quelqu'un a oublié le sien", "admin.users", "admin:users", {}, "", "mdp connexion perdu oublié"),
        ("Fermer un accès", "Quelqu'un quitte l'équipe", "admin.users", "admin:users", {}, "", "départ supprimer compte désactiver"),
        ("Changer ce qu'un métier peut faire", "Voir, modifier, ou rien", "admin.droits", "admin:rbac", {}, "", "droits rôle permission accès"),
        ("Brancher une tablette ou un téléphone", "Avec un code à scanner", "admin.connecter_appareil", "admin:rbac", {}, "", "appareil qr code ordinateur poste"),
        ("Changer le nom ou le logo", "Sur les écrans et les papiers", "admin.instance_settings", "admin:rbac", {}, "", "identité image"),
        ("Noter les vacances scolaires", "Les séances sautent ces jours", "admin.instance_settings", "admin:rbac", {}, "vacances", "congés dates zone"),
        ("Faire une sauvegarde", "Une copie de tout, maintenant", "admin.sauvegardes", "admin:rbac", {}, "", "copie sécurité restaurer"),
        ("Choisir qui est prévenu", "Par courriel, sans déluge", "admin.notifications", "admin:rbac", {}, "", "notification alerte mail smtp message"),
        ("Travailler hors du centre", "Depuis un portable, sans rien ouvrir sur Internet", "nouvelle.reglages_dehors", "admin:rbac", {}, "", "vpn tailscale wireguard télétravail distance maison annexe extérieur"),
        ("Portable perdu ou volé", "Quatre gestes, dans l'ordre", "nouvelle.reglages_dehors_perdu", "admin:rbac", {}, "", "vol ordinateur téléphone perte cnil violation"),
        ("Renommer un secteur", "Les fiches suivent toutes seules", "admin.instance_settings", "admin:rbac", {}, "secteurs", "service"),
        ("Savoir qui a fait quoi", "Comptes, argent, fiches", "admin.journal_audit", "admin:rbac", {}, "", "journal audit historique"),
        ("Demander de l'aide", "Une feuille technique, sans aucun nom", "admin.rapport_sos", "admin:rbac", {}, "", "panne problème sos bug"),
    ]
    if can_manage_modules(current_user):
        choix.insert(12, ("Choisir les outils affichés", "Cacher ce qui ne sert pas", "admin.instance_settings", "admin:rbac", {}, "outils", "module activer désactiver"))
    return [{"nom": nom, "dit": dit, "lien": url_for(page, _anchor=ancre or None, **args), "mots": mots}
            for nom, dit, page, droit, args, ancre, mots in choix if can(droit)]


def dire_age(jours: int | None) -> str:
    return "aucune" if jours is None else "aujourd'hui" if jours == 0 else "hier" if jours == 1 else f"il y a {jours} jours"


def messages_prets() -> bool:
    from app.services.instance_settings import resolve_mail_settings

    boite = resolve_mail_settings(current_app.config)
    return bool(boite["host"] and boite["sender"])


def vacances_notees() -> bool:
    """Les vacances de l'année scolaire en cours sont-elles connues ?"""
    from app.services.vacances import lire
    from app.services.vacances_officielles import annee_scolaire

    ligne = la_ligne()
    return any(annee_scolaire(p.du) == annee_scolaire() for p in lire(ligne.vacances_scolaires_json if ligne else None))


def _a_regler_et_etat() -> tuple[list[dict], list[dict]]:
    from app.services import sauvegarde
    from app.services.vacances_officielles import annee_scolaire

    jours, seuil = sauvegarde.jours_depuis_derniere(), sauvegarde.seuil_alerte_jours()
    dehors = sauvegarde.etat_hors_serveur(controler=False)
    loin = [d for d in dehors["destinations"] if d["chiffre"]]
    loin_ok, notees, messages = any(not d["alerte"] for d in loin), vacances_notees(), messages_prets()
    annee = annee_scolaire()
    retard = jours is None or jours > seuil
    a_regler = []
    if retard:
        a_regler.append({"dit": "Aucune sauvegarde n'existe encore." if jours is None else f"La dernière sauvegarde a {jours} jours.",
                         "geste": "Sauvegarder", "lien": url_for("admin.sauvegardes")})
    if not loin_ok:
        a_regler.append({"dit": "La copie hors du centre a du retard." if loin else "Il n'y a pas de copie hors du centre.",
                         "geste": "Voir les copies", "lien": url_for("admin.sauvegardes")})
    if not notees:
        a_regler.append({"dit": f"Les vacances {annee}-{annee + 1} ne sont pas notées.", "geste": "Noter les vacances",
                         "lien": url_for("admin.instance_settings", _anchor="vacances")})
    ouverts, secteurs = User.query.filter(User.actif.is_(True)).count(), Secteur.query.filter(Secteur.is_active.is_(True)).count()
    etat = [
        ("Accès ouverts", compter(ouverts, "personne"), False),
        ("Dernière sauvegarde", dire_age(jours).capitalize(), retard),
        ("Copie hors du centre", dire_age(min((d["jours_depuis"] for d in loin if d["jours_depuis"] is not None), default=None)).capitalize(), not loin_ok),
        ("Secteurs", compter(secteurs, "actif"), secteurs == 0),
        ("Messages", "Prêts à partir" if messages else "Boîte à relier", not messages),
        (f"Vacances {annee}-{annee + 1}", "Notées" if notees else "À noter", not notees)]
    return a_regler, [{"nom": n, "dit": d, "alerte": a} for n, d, a in etat]


def page_ensemble() -> dict:
    from app.nouvelle_interface import guide

    a_regler, etat = _a_regler_et_etat() if can("admin:rbac") else ([], [])
    n = len(a_regler)
    return {
        "onglets": onglets(PAGE), "gestes": _gestes(), "a_regler": a_regler, "etat": etat,
        "titre": "Une chose à régler" if n == 1 else f"{'Deux' if n == 2 else 'Trois'} choses à régler" if n else "Tout est en ordre",
        "liens": liens(("Importer depuis Excel", "admin.import_excel", "ateliers:sync", {}),
                       ("Listes de compétences", "admin.referentiels", "admin:rbac", {}),
                       ("Mode entraînement", "admin.mode_entrainement", "admin:rbac", {}),
                       *([("Guide de démarrage", "nouvelle.depart", "admin:rbac", {})] if guide.concerne() else []),
                       ("Contrôle des données", "main.controle", "controle:view", {})),
        "toutes": url_for("nouvelle.toutes_les_pages", _anchor="reglages"),
    }


def repondre() -> str:
    return render_template("nouvelle/reglages.html", page=page_ensemble(), AIDE_PAGE=AIDE_NOUVELLE["reglages"])
