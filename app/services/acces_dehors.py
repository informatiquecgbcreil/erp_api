"""Travailler hors du centre : reconnaître le VPN, et les portables qui y entrent.

L'application ne s'ouvre jamais sur Internet. Un portable qui travaille dehors
passe par un VPN (Tailscale, WireGuard, celui de la mairie), et l'application
n'a besoin que d'une chose : l'adresse du serveur dans ce VPN.

Ce module ne change aucun réglage réseau. L'adresse s'autorise sur le serveur
(« Adresses d'accès au serveur » : certificat, hôtes acceptés, pare-feu), avec
la confirmation de Windows ; une page web qui saurait le faire toute seule
saurait aussi ouvrir la porte pour quelqu'un d'autre.
"""
from __future__ import annotations

import ipaddress
import socket
import threading
import time
from datetime import timedelta
from urllib.parse import urlsplit

from flask import current_app, request

from app.extensions import db
from app.services.public_ingress import hostname, is_public_ingress
from app.utils.dates import utcnow

TAILNET = ipaddress.ip_network("100.64.0.0/10")
#: Les mêmes plages que desktop/runtime.py (PLAGES_AUTORISEES) : le certificat
#: du centre ne signe pour rien d'autre.
PRIVEES = tuple(ipaddress.ip_network(r) for r in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")) + (TAILNET,)
#: Une entrée n'est écrite qu'une fois par minute et par personne.
PAUSE_SECONDES = 60

_vues: dict[tuple[int, str], float] = {}
_verrou = threading.Lock()


def _ip(texte: str | None) -> ipaddress.IPv4Address | None:
    try:
        return ipaddress.IPv4Address((texte or "").strip())
    except ValueError:
        return None


def _privee(ip) -> bool:
    return any(ip in plage for plage in PRIVEES)


def _locales() -> set[str]:
    """L'adresse du serveur dans le centre (jamais celle d'un VPN)."""
    # L'adresse publique n'est qu'un repli, hors de Windows : un centre a pu y
    # mettre celle de son VPN, qu'on refuserait alors à tort.
    connue = current_app.config.get("ADRESSE_LOCALE") or urlsplit(current_app.config.get("PUBLIC_BASE_URL") or "").hostname
    return {connue} if _ip(connue) and _ip(connue) not in TAILNET else set()


def _du_centre(ip) -> bool:
    """Le réseau du centre : la deuxième carte du serveur, les postes de l'accueil."""
    return any(ip in ipaddress.ip_network(f"{a}/24", strict=False) for a in _locales())


def declarees() -> set[str]:
    """Les noms et adresses que l'application accepte aujourd'hui."""
    brutes = [*(current_app.config.get("TRUSTED_HOSTS") or []), *(current_app.config.get("LAN_HOSTS") or [])]
    return {hostname(h) for h in brutes} - {""}


def _tailscale_declaree() -> str | None:
    return next((h for h in sorted(declarees()) if _ip(h) and _ip(h) in TAILNET), None)


def tapee() -> str | None:
    """L'adresse indiquée dans « J'ai déjà un VPN », acceptée ou pas encore."""
    from app.models import InstanceSettings

    ligne = InstanceSettings.query.first()
    return ligne.adresse_vpn if ligne else None


def adresse() -> str | None:
    """L'adresse du serveur dans le VPN : de préférence une qui marche déjà."""
    choisie, tailscale = tapee(), _tailscale_declaree()
    return choisie if choisie and (autorisee(choisie) or not tailscale) else tailscale


def de_la_machine() -> set[str]:
    """Les adresses IPv4 que porte cet ordinateur."""
    trouvees = set()
    try:
        trouvees.update(i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    # « Par quelle carte passerait-on pour joindre le réseau Tailscale ? »
    # Un connect() en UDP n'envoie rien : il ne fait que choisir la carte.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("100.100.100.100", 53))
            trouvees.add(s.getsockname()[0])
    except OSError:
        pass
    return trouvees


def tailscale_trouvee() -> str | None:
    return next((a for a in sorted(de_la_machine()) if _ip(a) and _ip(a) in TAILNET), None)


def autorisee(quelle: str | None) -> bool:
    return bool(quelle) and quelle in declarees()


def juger(texte: str) -> tuple[str | None, str]:
    """(adresse, "") si elle convient, sinon (None, pourquoi)."""
    brut = (texte or "").strip()
    propre = hostname(brut) if brut else ""
    ip = _ip(propre)
    if ip is None:
        return None, "Ce n'est pas une adresse complète : il faut quatre nombres séparés par des points."
    if str(ip) in _locales():
        return None, ("C'est l'adresse du serveur dans le centre. Il faut celle qu'il porte dans le VPN : "
                      "le VPN doit être installé sur le serveur lui-même, pas seulement sur la box.")
    if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved:
        return None, "Cette adresse ne désigne pas un serveur dans un VPN."
    if _du_centre(ip):
        return None, ("Cette adresse est dans le réseau du centre : tous vos postes passeraient pour des portables. "
                      "Il faut celle que le serveur porte dans le VPN.")
    if not _privee(ip):
        return None, "Cette adresse est visible depuis Internet. L'application ne s'ouvrira pas dessus."
    return str(ip), ""


def lien(quelle: str) -> str:
    """L'adresse à ouvrir sur le portable, avec le port de l'application."""
    from app.services.public_urls import public_base_url

    base = urlsplit(public_base_url())
    return f"{base.scheme or 'https'}://{quelle}" + (f":{base.port}" if base.port else "")


def port() -> int:
    from app.services.public_urls import public_base_url

    base = urlsplit(public_base_url())
    return base.port or (443 if base.scheme == "https" else 80)


# ------------------------------------------------------------------ entrées

def _reseaux() -> list:
    """Les réseaux d'où arrive un portable par le VPN."""
    connues, reseaux = declarees(), []
    if any((_ip(h) and _ip(h) in TAILNET) or h.endswith(".ts.net") for h in connues):
        reseaux.append(TAILNET)
    choisie = adresse()
    if choisie and choisie in connues and _ip(choisie) and _ip(choisie) not in TAILNET:
        # Le pare-feu de Windows ouvre la même plage (FirewallRemote).
        reseaux.append(ipaddress.ip_network(f"{choisie}/24", strict=False))
    return reseaux


def par_le_vpn() -> bool:
    """Cette demande vient-elle d'un portable, par le VPN ?

    L'adresse du visiteur décide, pas le nom demandé (que le visiteur choisit).
    Le serveur qui ouvre sa propre adresse n'est pas un portable."""
    ip = _ip(request.remote_addr)
    if ip is None or not _privee(ip) or _du_centre(ip) or str(ip) in declarees() or is_public_ingress():
        return False
    return any(ip in reseau for reseau in _reseaux())


def noter_entree(compte) -> None:
    """Retient qu'une personne connectée est entrée par le VPN, et quand.

    Jamais d'où, ni ce qu'elle a ouvert. Un souci ici ne doit pas empêcher de
    travailler : rien ne remonte."""
    cle, maintenant = (compte.id, request.remote_addr or ""), time.monotonic()
    with _verrou:
        if maintenant - _vues.get(cle, -PAUSE_SECONDES) < PAUSE_SECONDES:
            return
        if len(_vues) > 2000:
            _vues.clear()
        _vues[cle] = maintenant
    try:
        if not par_le_vpn():
            return
        from app.models import AccesDehors

        entree, heure = db.session.get(AccesDehors, compte.id), utcnow()
        if entree is None:
            entree = AccesDehors(user_id=compte.id)
            db.session.add(entree)
        entree.premiere_le = entree.premiere_le or heure
        entree.derniere_le = heure
        db.session.commit()
    except Exception:  # noqa: BLE001 — table absente pendant une mise à jour, deux pages à la fois
        db.session.rollback()


def entrees(depuis_minutes: int | None = None) -> list:
    """Les portables déjà entrés, le plus récent d'abord."""
    from app.models import AccesDehors

    q = AccesDehors.query.filter(AccesDehors.derniere_le.isnot(None))
    if depuis_minutes is not None:
        q = q.filter(AccesDehors.derniere_le >= utcnow() - timedelta(minutes=depuis_minutes))
    return q.order_by(AccesDehors.derniere_le.desc()).all()


def oublier(user_id: int) -> None:
    """Le portable ne sert plus. S'il revient par le VPN, il réapparaît."""
    from app.models import AccesDehors

    entree = db.session.get(AccesDehors, user_id)
    if entree is not None:
        if entree.perdu_le is None:
            db.session.delete(entree)
        else:
            entree.premiere_le = entree.derniere_le = None
        db.session.commit()
    with _verrou:
        for cle in [c for c in _vues if c[0] == user_id]:
            del _vues[cle]
