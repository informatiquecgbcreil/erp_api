"""Nouvelle interface : celle des nouveaux comptes, au choix pour les autres.

Un compte ouvert aujourd'hui y arrive directement (``pour_un_nouveau_compte``).
Ceux qui existaient avant ne changent pas d'écran sans l'avoir demandé.

Tout ce qui la concerne vit ici, dans ``app/templates/nouvelle`` et dans
``app/static/nouvelle``. L'interface habituelle n'est pas modifiée : dans
``layout.html``, chaque ajout est derrière ``{% if NI %}``.

- ``menu`` : les entrées selon le métier, et toutes les pages par thème ;
- ``accueil`` : ce que montre « Aujourd'hui » ;
- ``guide`` : « commencez par ici », pour un centre neuf ou une personne qui arrive ;
- ``seances`` : aujourd'hui, à venir, appels oubliés ;
- ``appel`` : la feuille d'appel d'une séance ;
- ``personnes`` : la recherche, la fiche et l'ajout d'une personne ;
- ``inscriptions`` : les inscriptions de l'année et le guichet ;
- ``paiements`` : qui doit payer, et l'encaissement ;
- ``caisse`` : compter la caisse et aller à la banque ;
- ``ateliers`` : un atelier et ses séances, et toutes ses dates d'un coup ;
- ``salles`` : trouver une salle libre, voir la semaine ;
- ``locations`` : louer une salle, et suivre la location jusqu'au bout ;
- ``apprentissages`` : évaluer un groupe, ouvrir un passeport, prouver les acquis ;
- ``questionnaires`` : préparer, faire répondre, lire les réponses ;
- ``finances`` : ce qui reste, un financement, le justificatif ;
- ``depenses`` : noter une dépense et qui la paie, retrouver les autres ;
- ``projets`` : un projet sur une page ;
- ``mon_espace`` : mes heures, mes déplacements ;
- ``equipe`` : répondre aux demandes de l'équipe, en signant une fois ;
- ``partenaires`` : qui peut aider, et les suites à donner ;
- ``benevoles`` : les heures de tout un groupe ;
- ``csat`` : les personnes et les séances à déposer sur le portail CSAT ;
- ``bilans`` : pour qui, ce qui manque, les documents ;
- ``reglages`` : l'administration en sept écrans (comptes, droits, le centre,
  sauvegardes, messages, historique) ;
- ``coups_de_pouce`` : écrire au groupe, appel au stylo, qui ne vient plus, qui est
  là maintenant, affiches de la semaine et du Wi-Fi, mot du jour, anniversaires ;
- ``routes`` : les pages et le bouton pour changer d'interface.
"""
from __future__ import annotations

from flask import g, has_request_context
from flask_login import current_user

NOUVELLE = "nouvelle"


def active() -> bool:
    """La personne connectée a-t-elle choisi la nouvelle interface ?"""
    if not has_request_context():
        return False
    # Une page d'erreur se rend parfois avec une base indisponible : dans le
    # doute, l'interface habituelle.
    try:
        if not current_user.is_authenticated:
            return False
        pref = current_user.dashboard_pref
        return bool(pref is not None and pref.interface == NOUVELLE)
    except Exception:  # noqa: BLE001
        return False


def pour_un_nouveau_compte(user, reglages=None) -> None:
    """À appeler quand on crée un compte, et seulement là. Ne valide rien.

    ``reglages`` : la ligne de réglages, pour le tout premier compte d'un centre
    neuf. Le centre reçoit le guide de démarrage ; les comptes suivants, eux,
    ont leurs premiers gestes (``guide``).

    La préférence est écrite sur le compte, au lieu de changer le sens d'une
    préférence vide : vide reste « l'habituelle ». Sinon, la mise à jour
    changerait d'un coup l'écran de tous les comptes existants.
    """
    from app.models import UserDashboardPreference
    from app.services.dashboard_customization import DEFAULT_UI_MODE

    from app.nouvelle_interface.guide import OUVERT

    user.dashboard_pref = UserDashboardPreference(interface=NOUVELLE, ui_mode=DEFAULT_UI_MODE,
                                                  guide=None if reglages is not None else OUVERT)
    if reglages is not None:
        reglages.guide_depart = OUVERT


def choisir(user, nouvelle: bool) -> None:
    from app.extensions import db
    from app.services.dashboard_customization import get_or_create_dashboard_pref

    get_or_create_dashboard_pref(user).interface = NOUVELLE if nouvelle else None
    db.session.commit()
    if has_request_context():
        g.pop("ni_menu", None)
