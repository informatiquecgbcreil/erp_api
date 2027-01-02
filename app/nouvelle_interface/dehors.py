"""Réglages, « Travailler hors du centre » : ce que montrent les six écrans.

L'application guide et constate ; elle n'ouvre rien elle-même
(``app/services/acces_dehors.py``). Le premier écran sert d'abord à dire non :
la plupart des besoins se règlent avec une feuille imprimée.
"""
from __future__ import annotations

import datetime as dt
import hashlib

from flask import request, url_for

from app.models import User
from app.nouvelle_interface.ateliers import dire_date
from app.nouvelle_interface.finances import compter, liens
from app.services import acces_dehors, connexion_appareils
from app.services.public_urls import public_base_url
from app.utils.dates import utcnow

ACCUEIL = "nouvelle.reglages_dehors"
#: Au-delà, on demande si le portable sert encore.
JOURS_SANS_ENTREE = 90
#: « Vérifier l'accès » : une entrée compte si elle date de moins d'un quart d'heure.
MINUTES_ESSAI = 15

#: clé : (question, titre, conseil, geste, page, droit). Sans page : un accès se justifie.
BESOINS = {
    "appel": ("Faire l'appel dans une autre salle", "Une feuille suffit",
              "Imprimez la feuille d'appel avant de partir. Au retour, recopiez les présences et rangez la feuille avec les autres.",
              "Choisir la séance", "nouvelle.seances", "emargement:view"),
    "bilan": ("Écrire un bilan chez moi", "Emportez le document",
              "Téléchargez le bilan en Word avant de partir. Un bilan contient des chiffres, pas de noms : il peut voyager. Une liste d'habitants, non.",
              "Choisir un bilan", "main.hub_bilans", "bilans:view"),
    "agenda": ("Voir mes séances sur mon téléphone", "Votre agenda suffit",
               "Reliez votre agenda une fois. Vos séances y arrivent toutes seules, sans ouvrir l'application.",
               "Relier mon agenda", "main.mon_agenda", "emargement:view"),
    "annexe": ("Inscrire ou encaisser dans une annexe",),
    "rendez-vous": ("Consulter les fiches en rendez-vous extérieur",),
    "souvent": ("Télétravailler souvent",),
}

ETAPES = ("Le portable est-il prêt ?", "Sur le serveur", "Sur le portable", "L'essai")

#: « Que voyez-vous sur le portable ? » : clé, réponse, diagnostic, gestes, phrase pour qui dépanne.
VUES = (
    ("inaccessible", "« Ce site est inaccessible »", "Le portable ne voit pas le serveur",
     ("Sur le portable, ouvrez le VPN : il doit être connecté. Tailscale affiche « Connected ».",
      "Vérifiez qu'il est relié au compte du centre, pas à un compte personnel.",
      "Au centre, vérifiez que le serveur est allumé et qu'il ne se met pas en veille."),
     "Le portable ne joint pas {adresse}, port {port}."),
    ("certificat", "« Votre connexion n'est pas privée »", "Le tunnel marche, il manque le certificat",
     ("Ne cliquez pas sur « Continuer quand même ».",
      "Installez le certificat du centre sur le portable, avec la page « Connecter un appareil ».",
      "Fermez le navigateur, puis rouvrez l'adresse."),
     "Le certificat du centre n'est pas connu de ce portable."),
    ("refusee", "« Bad Request » ou « not trusted »", "L'application ne connaît pas cette adresse",
     ("Comparez l'adresse tapée sur le portable avec {adresse}.",
      "Si celle du serveur a changé dans le VPN, autorisez la nouvelle à l'étape 2.",
      "Recommencez l'essai."),
     "L'adresse demandée n'est pas dans les adresses d'accès au serveur (erreur 400)."),
    ("mot-de-passe", "La page de connexion, mais le mot de passe est refusé", "L'accès marche, c'est le compte",
     ("Essayez ce mot de passe au centre.",
      "Après plusieurs erreurs, attendez quelques minutes : l'application bloque les essais.",
      "Sinon, demandez un nouveau mot de passe à la personne qui gère les comptes."),
     "L'accès à distance marche, le compte est refusé."),
)

#: « Son disque était-il chiffré ? » : clé, réponse, titre, ce que ça veut dire, la suite.
DISQUE = (
    ("oui", "Oui", "Les fichiers du portable sont illisibles", "Sans le mot de passe, personne ne peut lire le disque.",
     "Notez l'incident au registre. Le plus souvent, cela suffit : demandez l'avis de votre délégué à la protection des données."),
    ("non", "Non", "Des fichiers ont pu être lus", "Les listes et les bilans téléchargés depuis l'application y sont encore.",
     "Si des habitants risquent d'en souffrir, prévenez la CNIL dans les 72 heures, sur cnil.fr."),
    ("inconnu", "Je ne sais pas", "Faites comme s'il ne l'était pas", "Demandez à la personne quels fichiers elle avait téléchargés.",
     "Le délai pour prévenir la CNIL est de 72 heures : n'attendez pas d'en être sûr."),
)


def _ici(moment: dt.datetime) -> dt.datetime:
    return moment.replace(tzinfo=dt.timezone.utc).astimezone()


def dire_quand(moment: dt.datetime) -> str:
    """« hier à 18 h 40 », « le 2 septembre »."""
    local, jour = _ici(moment), dt.date.today()
    heure = f"à {local.hour} h {local.minute:02d}"
    ecart = (jour - local.date()).days
    if ecart <= 0:
        return f"aujourd'hui {heure}"
    if ecart == 1:
        return f"hier {heure}"
    texte = dire_date(local.date())
    return f"le {texte[:1].lower()}{texte[1:]}"


def _nombre(n: int) -> str:
    return f"{('Un', 'Deux', 'Trois', 'Quatre', 'Cinq', 'Six')[n - 1] if n <= 6 else n} portable{'s' if n > 1 else ''}"


def _seul_ordinateur() -> bool:
    """Installation « ce poste uniquement » : rien ne peut entrer, même du centre."""
    return connexion_appareils.adresse_locale_seulement(public_base_url())


# ------------------------------------------------------------------- écrans

def page_besoin() -> dict:
    choisi = request.args.get("besoin") or "appel"
    b = BESOINS.get(choisi) or BESOINS["appel"]
    entrees = [e for e in acces_dehors.entrees() if e.perdu_le is None]
    papier = None
    if len(b) > 1:
        _nom, titre, conseil, geste, page, droit = b
        papier = {"titre": titre, "dit": conseil, "gestes": liens((geste, page, droit, {}))}
    return {
        "besoins": [{"nom": v[0], "lien": url_for(ACCUEIL, besoin=cle, _anchor="reponse"), "ici": v is b} for cle, v in BESOINS.items()],
        "papier": papier,
        "entrent": f"{_nombre(len(entrees))}." if entrees else "",
        "dernier": dire_quand(entrees[0].derniere_le) if entrees else "",
    }


def autoriser(adresse: str | None) -> dict | None:
    """De quoi faire accepter l'adresse, ou constater qu'elle l'est."""
    if not adresse:
        return None
    from app.services.registre_externe import dossier_runtime

    return {"adresse": adresse, "faite": acces_dehors.autorisee(adresse), "windows": dossier_runtime() is not None}


def signature() -> str:
    """Change quand une adresse devient acceptée ou quand un portable arrive."""
    arrives = ",".join(f"{e.user_id}:{e.derniere_le:%H%M%S}" for e in acces_dehors.entrees(MINUTES_ESSAI))
    return hashlib.sha256(f"{'|'.join(sorted(acces_dehors.declarees()))};{arrives}".encode()).hexdigest()[:16]


def page_preparer(etape: int, manque: str = "") -> dict:
    etape = min(max(etape, 1), len(ETAPES))
    trouvee = acces_dehors.tailscale_trouvee()
    adresse = trouvee or acces_dehors.adresse()
    return {
        "etape": etape, "manque": manque, "trouvee": trouvee, "autoriser": autoriser(adresse),
        "lien": acces_dehors.lien(adresse) if adresse else "", "seul": _seul_ordinateur(),
        "certificat": connexion_appareils.etat().guide_certificat, "signature": signature(),
        "etapes": [{"n": n, "nom": nom, "fait": n < etape, "ici": n == etape, "lien": url_for("nouvelle.reglages_dehors_preparer", etape=n)}
                   for n, nom in enumerate(ETAPES, 1)],
    }


def page_vpn(saisie: str | None = None, probleme: str = "") -> dict:
    adresse = acces_dehors.tapee() or acces_dehors.adresse()
    return {"saisie": saisie if saisie is not None else adresse or "", "probleme": probleme, "seul": _seul_ordinateur(),
            "autoriser": None if probleme else autoriser(adresse), "port": acces_dehors.port(), "signature": signature()}


def page_verifier() -> dict:
    adresse = acces_dehors.adresse()
    arrives = acces_dehors.entrees(MINUTES_ESSAI)
    choisie = next((v for v in VUES if v[0] == request.args.get("vu")), VUES[0])
    _cle, _nom, titre, gestes, mot = choisie
    valeurs = {"adresse": adresse or "", "port": acces_dehors.port()}
    return {
        "prete": acces_dehors.autorisee(adresse), "adresse": adresse, "signature": signature(),
        "arrives": [{"nom": e.user.nom, "quand": dire_quand(e.derniere_le)} for e in arrives],
        "vues": [{"nom": v[1], "ici": v is choisie, "lien": url_for("nouvelle.reglages_dehors_verifier", vu=v[0], _anchor="reponse")} for v in VUES],
        "titre": titre, "gestes": [g.format(**valeurs) for g in gestes], "mot": mot.format(**valeurs),
        "certificat": choisie[0] == "certificat",
    }


def _metier(u) -> str:
    return ", ".join(sorted(r.label or r.code for r in u.roles)) or "Sans métier"


def page_portables() -> dict:
    lignes = []
    for e in acces_dehors.entrees():
        jours = (utcnow() - e.derniere_le).days
        mois = jours // 30
        lignes.append({
            "id": e.user_id, "nom": f"Portable de {e.user.nom}",
            "dit": f"{_metier(e.user)}. Dernière entrée {dire_quand(e.derniere_le)}.",
            "etat": "Déclaré perdu ou volé : son compte est fermé." if e.perdu_le else
                    "Le compte de cette personne est fermé." if not e.user.actif else
                    f"Rien depuis {compter(mois, 'mois', 'mois')}. Sert-il encore ?" if jours >= JOURS_SANS_ENTREE else ""})
    return {"portables": lignes}


def page_perdu(qui: int | None = None, probleme: str = "", moi: int | None = None, papier: dict | None = None) -> dict:
    """Les quatre gestes. « qui » : le compte choisi ; sans lui, on le demande d'abord.

    « papier » : le mot de passe provisoire, juste après la réouverture."""
    from app.models import AccesDehors

    lignes = AccesDehors.query.all()
    connus = sorted((e.user for e in lignes if e.perdu_le or (e.derniere_le and e.user.actif)), key=lambda u: u.nom.lower())
    u = User.query.filter_by(id=qui).first() if qui else None
    perdu = bool(u and not u.actif and u.acces_dehors is not None and u.acces_dehors.perdu_le)
    return {
        "connus": [{"nom": c.nom, "ici": u is not None and c.id == u.id, "lien": url_for("nouvelle.reglages_dehors_perdu", qui=c.id)} for c in connus],
        "autres": [{"id": a.id, "nom": a.nom, "ici": u is not None and a.id == u.id} for a in
                   User.query.filter(User.actif.is_(True)).order_by(User.nom) if a not in connus],
        "qui": u and {"id": u.id, "nom": u.nom, "moi": u.id == moi, "perdu": perdu, "ferme": not u.actif and not perdu,
                      "quand": dire_quand(u.acces_dehors.perdu_le) if perdu else ""},
        "probleme": probleme, "papier": papier, "disque": [{"cle": c, "nom": n, "titre": t, "dit": d, "suite": s} for c, n, t, d, s in DISQUE],
    }
