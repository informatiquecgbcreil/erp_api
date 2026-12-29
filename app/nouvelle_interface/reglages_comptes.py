"""Qui a un accès : une personne arrive, a perdu son mot de passe, s'en va.

Un départ ferme l'accès et ne supprime rien. Un mot de passe donné ici est
provisoire : il s'affiche une seule fois, et l'application en demande un autre
à la première connexion (``User.mdp_provisoire``). Il n'est écrit nulle part :
ni journal, ni message, ni session.
"""
from __future__ import annotations

import re

from flask import make_response, render_template, request, url_for
from flask_login import current_user

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import Role, User
from app.nouvelle_interface import active
from app.nouvelle_interface.finances import compter, liens
from app.nouvelle_interface.reglages import onglets
from app.nouvelle_interface.reglages_droits import codes_de, metiers, nom_du_metier, portee, resume
from app.rbac import can

PAGE = "admin.users"
COURRIEL = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")


def demandee() -> bool:
    return active() and request.method == "GET" and request.args.get("vue") != "complete"


def role_de(u) -> Role | None:
    return u.roles[0] if u is not None and u.roles else None


def _detail(u) -> str:
    roles = [nom_du_metier(r) for r in u.roles]
    if not roles:
        return "Sans métier : ne voit rien"
    secteur = u.secteur_assigne if portee(set().union(*(codes_de(r) for r in u.roles))) != "tout le centre" else ""
    return ", ".join(roles + ([secteur] if secteur else []))


def _lignes(fermes: bool, choisi: int | None) -> list[dict]:
    comptes = User.query.options(db.selectinload(User.roles).selectinload(Role.permissions)).order_by(User.nom).all()
    return [{"id": u.id, "nom": u.nom, "detail": _detail(u), "ici": u.id == choisi, "moi": u.id == current_user.id,
             "provisoire": u.mdp_provisoire, "lien": url_for(PAGE, i=u.id, etat="fermes" if fermes else None)}
            for u in comptes if bool(u.actif) != fermes]


def _demande_en_attente(u) -> bool:
    """Une demande de récupération sans réponse : à traiter avant le départ."""
    from app.models import DemandeRecuperation, Salarie
    from app.services.modules import module_enabled

    if not module_enabled("rh") or not any(can(d) for d in ("recup:transmettre", "recup:decider")):
        return False
    return (DemandeRecuperation.query.join(Salarie, DemandeRecuperation.salarie_id == Salarie.id)
            .filter(Salarie.user_id == u.id, DemandeRecuperation.statut.in_(("soumise", "transmise"))).first() is not None)


def _recoit_des_messages(u) -> bool:
    from app.services.notifications import recoit

    return recoit(u.email)


def partie(role: Role | None, secteur: str | None) -> dict:
    """Ce qui dépend du métier choisi : le secteur à indiquer, et les trois phrases."""
    from app.secteurs import get_secteur_labels

    codes = codes_de(role) if role else set()
    secteurs = get_secteur_labels(active_only=True)
    if secteur and secteur not in secteurs:
        secteurs = [secteur] + secteurs  # désactivé depuis : il reste celui du compte
    return {"secteurs": secteurs if portee(codes) != "tout le centre" and role else [], "secteur": secteur,
            "phrases": resume(codes) if role else [], "role": role.code if role else "",
            "tout_le_centre": bool(role) and portee(codes) == "tout le centre"}


def _metiers_possibles(u=None) -> list[dict]:
    from app.admin.routes import _role_attribuable

    ici = role_de(u)
    return [{"code": r.code, "nom": nom_du_metier(r), "ici": ici is not None and r.id == ici.id}
            for r in metiers() if _role_attribuable(r) or (ici is not None and r.id == ici.id)]


def _choisi(u, saisie=None, probleme: str = "") -> dict:
    from app.admin.routes import _compte_hors_de_portee

    role, saisie = role_de(u), saisie or {}
    if saisie.get("metier"):
        role = Role.query.filter_by(code=saisie["metier"]).first() or role
    moi = u.id == current_user.id
    return {
        "id": u.id, "nom": saisie.get("nom") or u.nom, "email": u.email, "actif": bool(u.actif), "moi": moi,
        "detail": _detail(u), "hors": _compte_hors_de_portee(u), "provisoire": u.mdp_provisoire, "plusieurs": len(u.roles) > 1,
        "metiers": _metiers_possibles(u) if can("admin:rbac") else [], "partie": partie(role, saisie.get("secteur", u.secteur_assigne or "")),
        "fermer": request.args.get("depart") == "1" and not moi, "attente": _demande_en_attente(u), "messages": _recoit_des_messages(u),
        "probleme": probleme,
    }


def contexte(choisi: int | None = None, *, papier=None, neuf=None, saisie=None, probleme: str = "", fermes: bool | None = None) -> dict:
    fermes = request.args.get("etat") == "fermes" if fermes is None else fermes
    ouverts = User.query.filter(User.actif.is_(True)).count()
    u = db.session.get(User, choisi) if choisi else None
    if u is not None:
        fermes = not u.actif
    ajout = None
    if u is None and (neuf is not None or request.args.get("nouveau")):
        neuf = neuf or {}
        role = Role.query.filter_by(code=neuf.get("metier") or "animateur").first()
        possibles = _metiers_possibles()
        if role is None or role.code not in {m["code"] for m in possibles}:
            role = Role.query.filter_by(code=possibles[0]["code"]).first() if possibles else None
        ajout = {"nom": neuf.get("nom", ""), "email": neuf.get("email", ""), "metiers": possibles, "partie": partie(role, neuf.get("secteur")),
                 "probleme": probleme}
    return {
        "onglets": onglets(PAGE), "titre": "Accès fermés" if fermes else compter(ouverts, "accès ouvert", "accès ouverts"),
        "etats": [{"nom": "Ouverts", "lien": url_for(PAGE), "ici": not fermes},
                  {"nom": "Fermés", "lien": url_for(PAGE, etat="fermes"), "ici": fermes}],
        "gens": _lignes(fermes, u.id if u else None), "fermes": fermes, "ajout": ajout,
        "choisi": _choisi(u, saisie, probleme) if u is not None else None, "papier": papier,
        "voir_droits": can("admin:rbac"),
        "liens": liens(("Relier un compte à une fiche salarié", "main.rh", "rh:edit", {}),
                       ("Supprimer un compte vide", PAGE, "admin:users", {"vue": "complete"}),
                       ("Écran complet", PAGE, "admin:users", {"vue": "complete"})),
    }


def afficher(code: int = 200, **quoi):
    page = contexte(**quoi)
    reponse = make_response(render_template("nouvelle/reglages_comptes.html", page=page, AIDE_PAGE=AIDE_NOUVELLE["reglages_comptes"]), code)
    if page["papier"]:
        # Le mot de passe est à l'écran : ni le navigateur ni un relais ne doit garder la page.
        reponse.headers["Cache-Control"] = "private, no-store"
    return reponse


def repondre():
    return afficher(choisi=request.args.get("i", type=int))


def papier(u, mot_de_passe: str) -> dict:
    from flask import current_app

    from app.services.instance_settings import resolve_public_base_url

    return {"nom": u.nom, "email": u.email, "mdp": mot_de_passe,
            "adresse": resolve_public_base_url(current_app.config) or request.host_url.rstrip("/")}


def lire(form) -> dict:
    return {"nom": " ".join((form.get("nom") or "").split())[:120], "email": (form.get("email") or "").strip().lower()[:180],
            "metier": (form.get("metier") or "").strip(), "secteur": form["secteur"].strip() if "secteur" in form else None}


def verifier_secteur(role: Role | None, secteur: str | None, ancien: str | None = None) -> str:
    """Le problème à afficher, ou rien. Un secteur inventé fermerait tous les écrans de la personne."""
    from app.secteurs import get_secteur_labels

    if secteur and secteur != (ancien or "") and secteur not in get_secteur_labels(active_only=True):
        return f"Le secteur « {secteur} » n'est plus proposé."
    if secteur is None and role is not None and portee(codes_de(role)) != "tout le centre" and get_secteur_labels(active_only=True):
        return "Choisissez son secteur, ou « Aucun » si cette personne n'en a pas."
    return ""
