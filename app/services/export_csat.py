"""Envoi des participants au portail CSAT (Centres Sociaux Acteurs des Transitions).

CSAT n'a pas d'API : on y importe un fichier à la main. Il n'est pas réputé
reconnaître une personne déjà importée, et la créerait une seconde fois.
L'application retient donc qui est déjà parti (``participant.exported_csat_at``),
comme elle le fait pour les séances.
"""
from __future__ import annotations

import csv
from datetime import date, datetime
from io import StringIO

from app.extensions import db
from app.models import Participant
from app.services.doublons import normaliser_nom
from app.services.genre import FEMININ, MASCULIN, normaliser
from app.utils.dates import utcnow

TAILLE_MAX = 5_000_000

_ENTETES = {
    "nom": {"lastname", "nom", "nomdefamille", "name"},
    "prenom": {"firstname", "prenom"},
    "naissance": {"birthdate", "datedenaissance", "datenaissance", "naissance", "birthday"},
}


def code_genre(genre: str | None) -> str:
    """Code attendu par CSAT (M / F / N).

    Passe par ``genre.normaliser`` : la base contient F et H, pas « Femme » et
    « Homme ». Comparer aux mots entiers envoyait tout le monde en « N »."""
    return {FEMININ: "F", MASCULIN: "M"}.get(normaliser(genre), "N")


def marquer(ids: list[int], quand: datetime | None = None) -> None:
    """Retient l'envoi. ``updated_at`` est gardé tel quel : il sert d'activité
    à la purge RGPD, et un envoi aurait repoussé l'effacement de la fiche."""
    quand = quand or utcnow()
    for debut in range(0, len(ids), 500):
        db.session.execute(
            db.update(Participant).where(Participant.id.in_(ids[debut:debut + 500]))
            .values(exported_csat_at=quand, updated_at=Participant.updated_at)
            .execution_options(synchronize_session=False))


def reunir(garde_id: int, absorbees: list[int]) -> None:
    """Fusion de fiches : si l'une était partie à CSAT, la fiche gardée l'est aussi."""
    dates = [d for (d,) in db.session.query(Participant.exported_csat_at).filter(
        Participant.id.in_([garde_id, *absorbees]), Participant.exported_csat_at.isnot(None))]
    if dates:
        marquer([garde_id], max(dates))


def _date(texte: str) -> date | None:
    for format_ in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(texte.strip(), format_).date()
        except ValueError:
            continue
    return None


def _lire(contenu: bytes) -> list[tuple[str, str, date | None]]:
    """(nom, prénom, naissance) de chaque ligne ; le reste du fichier est ignoré."""
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = contenu.decode("cp1252", errors="replace")
    if not texte.strip():
        raise ValueError("il est vide.")
    premiere = texte.lstrip().splitlines()[0]
    lignes = list(csv.reader(StringIO(texte.lstrip()), delimiter=max(";,\t", key=premiere.count)))
    entetes = [normaliser_nom(e) for e in lignes[0]]
    index = {cle: next((i for i, e in enumerate(entetes) if e in variantes), None)
             for cle, variantes in _ENTETES.items()}
    if index["nom"] is None or index["prenom"] is None:
        raise ValueError("colonnes nom et prénom introuvables (colonnes lues : "
                         + ", ".join(e[:30] for e in lignes[0][:8]) + ").")

    def valeur(ligne, cle):
        i = index[cle]
        return ligne[i].strip() if i is not None and i < len(ligne) else ""

    return [(valeur(x, "nom"), valeur(x, "prenom"), _date(valeur(x, "naissance")))
            for x in lignes[1:] if any(c.strip() for c in x)]


def rapprocher(contenu: bytes, personnes) -> dict:
    """Marque « déjà dans CSAT » les personnes d'un export CSV de CSAT.

    Prudent : nom et prénom sans accents ni casse ; entre homonymes, seule la
    date de naissance départage, sinon rien n'est marqué et la ligne est
    signalée. Le fichier n'est pas conservé. ``ValueError`` s'il est illisible."""
    connus: dict[tuple[str, str], list] = {}
    for p in personnes:
        connus.setdefault((normaliser_nom(p.nom), normaliser_nom(p.prenom)), []).append(p)

    resultat = {"lignes": 0, "marquees": 0, "deja": 0, "introuvables": [], "ambigues": []}
    a_marquer: set[int] = set()
    for nom, prenom, naissance in _lire(contenu):
        resultat["lignes"] += 1
        cle = (normaliser_nom(nom), normaliser_nom(prenom))
        # Nom sans lettre latine : la clé serait vide et rapprocherait n'importe qui.
        candidats = connus.get(cle, []) if all(cle) else []
        if naissance:
            candidats = ([p for p in candidats if p.date_naissance == naissance]
                         or [p for p in candidats if p.date_naissance is None])
        if not candidats:
            resultat["introuvables"].append(f"{nom} {prenom}".strip())
        elif len(candidats) > 1:
            resultat["ambigues"].append(f"{nom} {prenom}".strip())
        elif candidats[0].exported_csat_at is not None or candidats[0].id in a_marquer:
            resultat["deja"] += 1
        else:
            a_marquer.add(candidats[0].id)
            resultat["marquees"] += 1
    marquer(sorted(a_marquer))
    return resultat
