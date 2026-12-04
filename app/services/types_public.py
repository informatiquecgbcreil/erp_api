"""Types de public d'un atelier : déclaration de l'équipe et suggestion.

Les bilans de financeurs (bilan Contrat de ville, etc.) demandent de cocher
le type de public d'une action : tous publics, familles, jeunes, personnes
âgées, intergénération, autres. C'est une intention : l'équipe la déclare
sur la fiche de l'atelier. L'ERP propose en plus une SUGGESTION tirée des
venues réelles, qui n'est jamais cochée à sa place : un atelier
parents-enfants reste « familles » même si les fiches foyer sont mal
remplies, et inversement des chiffres peuvent trahir une dérive à signaler.

Seuils de la suggestion (validés avec l'architecte fonctionnelle) :
- jeunes : plus de la moitié des personnes d'âge connu ont moins de 26 ans ;
- personnes âgées : plus de la moitié ont 60 ans ou plus ;
- intergénération : au moins 20 % de moins de 26 ans ET au moins 20 % de
  60 ans et plus ;
- familles : au moins deux personnes d'un même foyer sont venues.
« Tous publics » et « autres » ne se devinent pas.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from app.extensions import db

TYPES_PUBLIC = (
    ("tous_publics", "Tous publics"),
    ("familles", "Familles"),
    ("jeunes", "Jeunes"),
    ("personnes_agees", "Personnes âgées"),
    ("intergeneration", "Intergénération"),
    ("autres", "Autres"),
)
LIBELLES = dict(TYPES_PUBLIC)
ORDRE = {code: rang for rang, (code, _) in enumerate(TYPES_PUBLIC)}

AGE_JEUNE_MAX = 25          # « moins de 26 ans »
AGE_SENIOR_MIN = 60
PART_MAJORITE = 0.5         # strictement plus de la moitié
PART_INTERGENERATION = 0.2  # au moins 20 % de chaque côté


def types_declares(atelier_id: int) -> list[str]:
    from app.models import AtelierTypePublic
    codes = [c for (c,) in db.session.query(AtelierTypePublic.type_public)
             .filter(AtelierTypePublic.atelier_id == atelier_id).all()]
    return sorted((c for c in codes if c in LIBELLES), key=ORDRE.get)


def declares_par_atelier(atelier_ids) -> dict[int, list[str]]:
    from app.models import AtelierTypePublic
    ids = list(atelier_ids)
    resultat: dict[int, list[str]] = {aid: [] for aid in ids}
    if not ids:
        return resultat
    for aid, code in (db.session.query(AtelierTypePublic.atelier_id, AtelierTypePublic.type_public)
                      .filter(AtelierTypePublic.atelier_id.in_(ids)).all()):
        if code in LIBELLES:
            resultat[aid].append(code)
    return {aid: sorted(codes, key=ORDRE.get) for aid, codes in resultat.items()}


def enregistrer_types(atelier, codes) -> None:
    """Remplace les types déclarés. Dans la transaction de l'appelant.

    Les codes inconnus sont ignorés : le formulaire est la seule source et
    un code forgé ne doit pas finir dans un bilan."""
    from app.models import AtelierTypePublic
    voulus = {c for c in codes if c in LIBELLES}
    if atelier.id is None:
        db.session.flush()
    db.session.query(AtelierTypePublic).filter(
        AtelierTypePublic.atelier_id == atelier.id).delete(synchronize_session=False)
    for code in sorted(voulus, key=ORDRE.get):
        db.session.add(AtelierTypePublic(atelier_id=atelier.id, type_public=code))


def suggerer(personnes, reference: date) -> dict[str, str]:
    """Suggestion {code: raison chiffrée} pour des personnes venues.

    ``personnes`` : les participants distincts venus (objets Participant).
    L'âge est pris au jour de référence (dernier jour de la période du bilan). Les parts
    d'âge se calculent sur les seules personnes d'âge connu : la base est
    rappelée dans la raison pour qu'on juge de sa solidité."""
    suggestion: dict[str, str] = {}
    ages = [a for a in (p.age_au(reference) for p in personnes) if a is not None]
    if ages:
        base = len(ages)
        jeunes = sum(1 for a in ages if a <= AGE_JEUNE_MAX)
        seniors = sum(1 for a in ages if a >= AGE_SENIOR_MIN)
        if jeunes / base > PART_MAJORITE:
            suggestion["jeunes"] = f"{jeunes} personnes de moins de 26 ans sur {base} d’âge connu"
        if seniors / base > PART_MAJORITE:
            suggestion["personnes_agees"] = f"{seniors} personnes de 60 ans et plus sur {base} d’âge connu"
        if jeunes / base >= PART_INTERGENERATION and seniors / base >= PART_INTERGENERATION:
            suggestion["intergeneration"] = (f"{jeunes} de moins de 26 ans et {seniors} de 60 ans et plus "
                                            f"sur {base} d’âge connu")
    foyers = Counter(p.foyer_id for p in personnes if getattr(p, "foyer_id", None))
    familles = sum(1 for n in foyers.values() if n >= 2)
    if familles:
        suggestion["familles"] = f"{familles} foyer(s) venu(s) à plusieurs"
    return dict(sorted(suggestion.items(), key=lambda kv: ORDRE[kv[0]]))


def suggestion_recente(atelier, jours: int = 365) -> dict[str, str]:
    """Suggestion pour la fiche de l'atelier : venues des douze derniers mois."""
    from app.models import Participant, PresenceActivite, SessionActivite
    from app.services.presences_comptees import date_seance, seance_tenue, venue_reelle

    if not atelier or not atelier.id:
        return {}
    aujourd_hui = date.today()
    ids = (db.session.query(PresenceActivite.participant_id)
           .join(SessionActivite, SessionActivite.id == PresenceActivite.session_id)
           .filter(SessionActivite.atelier_id == atelier.id,
                   SessionActivite.is_deleted.is_(False),
                   venue_reelle(), seance_tenue(aujourd_hui),
                   date_seance() >= aujourd_hui - timedelta(days=jours))
           .distinct().subquery())
    personnes = Participant.query.filter(Participant.id.in_(db.select(ids.c.participant_id))).all()
    return suggerer(personnes, aujourd_hui)
