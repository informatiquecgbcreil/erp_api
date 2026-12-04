"""Code pseudonyme des participants (exports pseudonymisés).

Un export pseudonymisé remplace le nom par un code aléatoire et stable :
d'un export à l'autre, la même personne garde le même code, ce qui permet de
la suivre et, en interne, de retrouver sa fiche (recherche globale) pour
corriger une erreur dans l'ERP.

Pourquoi un code dédié :
- l'identifiant interne est séquentiel (il révèle l'ordre d'inscription) et
  apparaît dans les adresses des pages ;
- le code portail est un identifiant de connexion : il ne doit jamais sortir.

Pseudonymiser n'est pas anonymiser : la table de correspondance existe dans
l'ERP, les fichiers produits restent des données personnelles. Le code est
effacé à l'anonymisation de la fiche (purge RGPD comprise) : les anciens
exports ne sont alors plus reliables à personne.
"""
from __future__ import annotations

import re
import secrets

from app.extensions import db

PREFIXE = "P-"
# Sans 0/O ni 1/I/L : le code se lit et se recopie sans erreur.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
LONGUEUR = 6                    # 31^6 ≈ 887 millions de codes possibles
FORME = re.compile(rf"^{PREFIXE}[{ALPHABET}]{{{LONGUEUR}}}$")


def nouveau_code() -> str:
    return PREFIXE + "".join(secrets.choice(ALPHABET) for _ in range(LONGUEUR))


def est_un_code(texte: str | None) -> bool:
    return bool(texte) and bool(FORME.match(texte.strip().upper()))


def assurer_codes(personnes) -> dict[int, str]:
    """Codes des personnes données ({id de fiche: code}), créés si besoin.

    Les codes déjà attribués ne changent jamais. Commit si un code a été
    créé : l'export qui suit doit pouvoir être refait à l'identique."""
    from app.models import CodePseudonyme
    ids = [p.id for p in personnes]
    if not ids:
        return {}
    codes = dict(db.session.query(CodePseudonyme.participant_id, CodePseudonyme.code)
                 .filter(CodePseudonyme.participant_id.in_(ids)).all())
    sans_code = [pid for pid in ids if pid not in codes]
    if not sans_code:
        return codes
    libres = set()
    while len(libres) < len(sans_code):
        candidats = {nouveau_code() for _ in range(len(sans_code) - len(libres))} - libres
        deja_pris = {c for (c,) in db.session.query(CodePseudonyme.code)
                     .filter(CodePseudonyme.code.in_(candidats)).all()}
        libres |= candidats - deja_pris
    # Ordre tiré au hasard : les personnes arrivent triées par nom, et des
    # codes distribués dans l'ordre feraient de l'ordre des codes celui des noms.
    tirage = list(libres)
    secrets.SystemRandom().shuffle(tirage)
    for pid, code in zip(sans_code, tirage):
        db.session.add(CodePseudonyme(participant_id=pid, code=code))
        codes[pid] = code
    db.session.commit()
    return codes


def effacer_code(participant_id: int) -> None:
    """À l'anonymisation : sans correspondance, les exports déjà sortis ne
    désignent plus personne. Dans la transaction de l'appelant."""
    from app.models import CodePseudonyme
    db.session.query(CodePseudonyme).filter_by(participant_id=participant_id).delete(
        synchronize_session=False)
