from __future__ import annotations

import json
import re
import unicodedata

from flask import current_app
from app.extensions import db


def _slugify(s: str) -> str:
    s = (s or "").strip()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "secteur"


#: Proposés à cocher par l'assistant de premier démarrage. Seul le premier l'est
#: d'avance : le secteur répartit les chiffres des bilans, chaque centre choisit
#: les siens (décision de l'architecte fonctionnelle, décembre 2026).
SECTEURS_PROPOSES = ("Animation globale", "Petite enfance", "Enfance", "Jeunesse", "Familles", "Seniors", "Numérique",
                     "Insertion", "Santé")


def bootstrap_secteurs_from_config() -> None:
    """
    Initialise la table Secteur depuis config.SECTEURS (non destructif).
    Ne fait rien si la table est déjà peuplée, ni avant le premier démarrage :
    un nouveau centre choisit ses secteurs dans l'assistant. Reste utile aux
    bases d'avant la table Secteur, dont les fiches portent ces six noms.
    """
    try:
        from app.models import InstanceSettings, Secteur, User
        if Secteur.query.count() > 0 or User.query.first() is None:
            return
        # Centre neuf installé sans l'assistant (installateur Windows) : lui
        # aussi choisit ses secteurs, dans le guide de démarrage. Les lui poser
        # d'office lui donnait ceux d'un autre centre.
        reglages = InstanceSettings.query.first()
        if reglages is not None and reglages.guide_depart:
            return
        secteurs = list(current_app.config.get("SECTEURS", []) or [])
        for label in secteurs:
            label = (label or "").strip()
            if not label:
                continue
            code = _slugify(label)
            s = Secteur.query.filter((Secteur.code == code) | (Secteur.label == label)).first()
            if not s:
                db.session.add(Secteur(code=code, label=label, is_active=True))
        db.session.commit()
    except Exception:
        db.session.rollback()
        # Ne jamais casser le boot de l'app à cause des secteurs.
        current_app.logger.exception("bootstrap_secteurs_from_config failed")


def poses_d_office() -> bool:
    """Les secteurs en place sont-ils exactement ceux qu'une ancienne version
    posait d'elle-même ? Alors personne ne les a choisis."""
    from app.models import Secteur
    return {_cle(nom) for (nom,) in db.session.query(Secteur.label)} == {_cle(nom) for nom in current_app.config.get("SECTEURS") or ()}


def get_secteur_labels(active_only: bool = True) -> list[str]:
    """
    Retourne la liste des labels secteurs (compat avec Projet.secteur, Subvention.secteur, etc.)
    Source prioritaire : DB (Secteur), fallback : config.SECTEURS
    """
    try:
        from app.models import Secteur
        q = Secteur.query
        if active_only:
            q = q.filter_by(is_active=True)
        q = q.order_by(Secteur.label.asc())
        rows = q.all()
        return [s.label for s in rows]
    except Exception:
        return list(current_app.config.get("SECTEURS", []) or [])


def get_secteurs_filtre(*colonnes, presents=()) -> list[str]:
    """Les secteurs proposés par un FILTRE : les actifs, puis ceux que des
    données portent encore.

    Une fiche garde le nom du secteur sous lequel elle a été créée. Un secteur
    désactivé ne se propose plus à la saisie (``get_secteur_labels``), et un
    secteur renommé change de nom sans ses anciennes fiches : sans eux dans les
    filtres, leurs subventions ou leurs séances deviendraient introuvables.

    ``colonnes`` : celles que l'écran filtre (``Subvention.secteur``…) ;
    ``presents`` : des secteurs déjà lus.
    """
    actifs = get_secteur_labels(active_only=True)
    trouves = {valeur for colonne in colonnes for (valeur,) in db.session.query(colonne).distinct()}
    trouves.update(presents)
    return actifs + sorted({v.strip() for v in trouves if (v or "").strip()} - set(actifs))


#: La plus petite colonne « secteur » des fiches (PostgreSQL refuse au-delà).
LONGUEUR_NOM = 80


class SecteurRefuse(ValueError):
    """Demande impossible ; le message s'affiche tel quel."""


def _cle(nom: str | None) -> str:
    from app.services.recherche_texte import sans_accent
    return (sans_accent(nom) or "").strip()


def _nom_valide(nom: str | None) -> str:
    nom = " ".join((nom or "").split())
    if not nom:
        raise SecteurRefuse("Indiquez un nom de secteur.")
    if len(nom) > LONGUEUR_NOM:
        raise SecteurRefuse(f"Ce nom est trop long : {LONGUEUR_NOM} caractères au maximum.")
    if nom.startswith("__"):
        raise SecteurRefuse("Un nom de secteur ne peut pas commencer par « __ ».")
    return nom


def creer_secteur(nom: str, code: str | None = None):
    """Crée un secteur, ou réactive celui qui porte déjà ce nom.

    Ne renomme jamais un secteur existant : « Jeunes », devenu « Jeunesse »,
    garde le code « jeunes » ; recréer un secteur « Jeunes » le débaptisait.
    """
    from app.models import Secteur
    nom = _nom_valide(nom)
    existants = Secteur.query.all()
    homonyme = next((s for s in existants if _cle(s.label) == _cle(nom)), None)
    if homonyme is not None:
        homonyme.is_active = True
        db.session.commit()
        return homonyme
    pris = {s.code: s.label for s in existants}
    base = _slugify(code or nom)[:LONGUEUR_NOM]
    if code and base in pris:
        raise SecteurRefuse(f"Le code « {base} » est déjà celui du secteur « {pris[base]} ».")
    choisi, rang = base, 2
    while choisi in pris:
        choisi, rang = f"{base[:LONGUEUR_NOM - 5]}_{rang}", rang + 1
    secteur = Secteur(code=choisi, label=nom, is_active=True)
    db.session.add(secteur)
    db.session.commit()
    return secteur


def choix_de_depart(formulaire) -> list[str]:
    """Les secteurs cochés ou écrits dans l'assistant, sans doublon.

    Lève SecteurRefuse si un nom ne convient pas, ou s'il n'y en a aucun :
    sans secteur, on ne peut ouvrir ni atelier ni projet.
    """
    noms: dict[str, str] = {}
    for brut in [*formulaire.getlist("secteurs"), *(formulaire.get("autres_secteurs") or "").splitlines()]:
        if brut.strip():
            nom = _nom_valide(brut)
            noms.setdefault(_cle(nom), nom)
    if not noms:
        raise SecteurRefuse("Choisissez au moins un secteur d'activité.")
    return list(noms.values())


def poser_secteurs_de_depart(noms: list[str]) -> None:
    """Les secteurs d'une base neuve ; ne valide pas la session.

    Une version précédente avait pu y mettre d'office les six secteurs du
    centre d'origine : ceux que personne n'a choisis s'en vont.
    """
    from app.models import Secteur
    voulus = {_cle(nom) for nom in noms}
    for ancien in Secteur.query.all():
        if _cle(ancien.label) in voulus:
            voulus.discard(_cle(ancien.label))
            ancien.is_active = True
        elif nb_fiches(ancien.label) == 0:
            db.session.delete(ancien)
    db.session.flush()
    pris = {code for (code,) in db.session.query(Secteur.code)}
    for nom in noms:
        if _cle(nom) not in voulus:
            continue
        base = _slugify(nom)[:LONGUEUR_NOM]
        code, rang = base, 2
        while code in pris:
            code, rang = f"{base[:LONGUEUR_NOM - 5]}_{rang}", rang + 1
        pris.add(code)
        db.session.add(Secteur(code=code, label=nom, is_active=True))


# ---------------------------------------------------------------------------
# Renommer : les fiches portent le NOM du secteur, elles doivent suivre
# ---------------------------------------------------------------------------

#: Ce qui garde le nom d'époque : un arrêté de répartition « ne bougera plus »,
#: et le journal des imports dit ce qui a été importé ce jour-là.
COLONNES_FIGEES = {("repartition_arretee_ligne", "secteur"), ("historical_import_batch", "secteurs_json")}


def colonnes_de_secteur() -> list:
    """Toutes les colonnes qui contiennent un nom de secteur.

    Lues dans le schéma plutôt que listées à la main : une table ajoutée
    demain suivra les renommages sans qu'on y pense.
    """
    return [c for table in db.metadata.sorted_tables for c in table.columns
            if "secteur" in c.name and isinstance(c.type, db.String)
            and (table.name, c.name) not in COLONNES_FIGEES]


def nb_fiches(nom: str) -> int:
    return sum(db.session.scalar(db.select(db.func.count()).select_from(c.table).where(c == nom))
               for c in colonnes_de_secteur())


def _fusionner_les_doublons(ancien: str, nouveau: str) -> None:
    """Prépare les tables où un secteur ne peut figurer qu'une fois."""
    from app.models import BilanLourdNarratif, PartenaireSecteur, QuestionnaireSecteur

    # Un partenaire lié aux deux noms : un seul lien suffit.
    for modele, parent in ((PartenaireSecteur, PartenaireSecteur.partenaire_id),
                           (QuestionnaireSecteur, QuestionnaireSecteur.questionnaire_id)):
        deja = [pid for (pid,) in db.session.query(parent).filter(modele.secteur == nouveau)]
        modele.query.filter(modele.secteur == ancien, parent.in_(deja)).delete(synchronize_session=False)

    # Deux notes de bilan pour la même année : on les met bout à bout, rien ne se perd.
    for note in BilanLourdNarratif.query.filter_by(secteur=ancien).all():
        cible = BilanLourdNarratif.query.filter_by(secteur=nouveau, annee=note.annee).first()
        if cible is None:
            continue
        for champ in ("faits_marquants", "difficultes", "perspectives"):
            textes = [x for x in (getattr(cible, champ), getattr(note, champ)) if (x or "").strip()]
            setattr(cible, champ, "\n\n".join(dict.fromkeys(textes)) or None)
        for champ in ("photos_json", "timeline_json"):
            listes = [x for brut in (getattr(cible, champ), getattr(note, champ)) for x in _liste(brut)]
            setattr(cible, champ, json.dumps(listes, ensure_ascii=False) if listes else None)
        db.session.delete(note)
    db.session.flush()


def _liste(brut: str | None) -> list:
    try:
        valeur = json.loads(brut or "[]")
    except ValueError:
        return []
    return valeur if isinstance(valeur, list) else []


def _deplacer_les_fiches(ancien: str, secteur, nouveau: str) -> int:
    """Donne à toutes les fiches de « ancien » le nom « nouveau », puis valide.

    Tout ou rien : fiches, comptes, nom du secteur et modèles d'émargement
    (un fichier, remis en état si la base refuse).
    """
    from app.activite.services.emargement_models import load_models, save_models

    modeles = load_models()
    fichier_ecrit = False
    try:
        _fusionner_les_doublons(ancien, nouveau)
        total = 0
        for colonne in colonnes_de_secteur():
            table = colonne.table
            # Sans cela, chaque fiche se dirait « modifiée aujourd'hui ».
            valeurs = {c.name: c for c in table.columns if c.onupdate is not None}
            valeurs[colonne.name] = nouveau
            total += db.session.execute(table.update().where(colonne == ancien).values(valeurs)).rowcount
        noms = [n for n in _liste(secteur.anciens_noms) if n not in (ancien, nouveau)]
        secteur.anciens_noms = json.dumps([*noms, ancien], ensure_ascii=False)
        secteur.label = nouveau
        db.session.flush()
        if any(m["secteur"] == ancien for m in modeles):
            fichier_ecrit = True
            save_models([{**m, "secteur": nouveau} if m["secteur"] == ancien else m for m in modeles])
        db.session.commit()
    except Exception:
        db.session.rollback()
        if fichier_ecrit:
            save_models(modeles)
        raise
    return total


def renommer_secteur(secteur, nouveau: str) -> int:
    """Renomme le secteur ET tout ce qui porte son nom. Rend le nombre de fiches."""
    from app.models import Secteur
    nouveau = _nom_valide(nouveau)
    if nouveau == secteur.label:
        return 0
    if any(_cle(s.label) == _cle(nouveau) for s in Secteur.query.filter(Secteur.id != secteur.id)):
        raise SecteurRefuse(f"Un autre secteur s'appelle déjà « {nouveau} ». Choisissez un autre nom.")
    return _deplacer_les_fiches(secteur.label, secteur, nouveau)


def noms_orphelins() -> list[dict]:
    """Les noms de secteur portés par des fiches et inconnus de la liste.

    Ils viennent des renommages d'avant décembre 2026, qui ne touchaient pas
    aux fiches, ou d'une saisie libre (« Numerique »).
    """
    connus = set(get_secteur_labels(active_only=False))
    trouves: dict[str, dict] = {}
    for colonne in colonnes_de_secteur():
        lignes = db.session.execute(db.select(colonne, db.func.count()).where(colonne.isnot(None)).group_by(colonne))
        for nom, nombre in lignes:
            # « __ALL__ » : les notes de bilan de tout le centre.
            if not nom.strip() or nom in connus or nom.startswith("__"):
                continue
            case = trouves.setdefault(nom, {"nom": nom, "fiches": 0, "comptes": 0})
            case["comptes" if colonne.table.name == "user" else "fiches"] += nombre
    return sorted(trouves.values(), key=lambda case: _cle(case["nom"]))


def rattacher_ancien_nom(ancien: str, secteur) -> int:
    """Range les fiches d'un nom orphelin sous un secteur de la liste."""
    if ancien not in {case["nom"] for case in noms_orphelins()}:
        raise SecteurRefuse("Plus aucune fiche ne porte ce nom.")
    return _deplacer_les_fiches(ancien, secteur, secteur.label)


def noms_du_secteur(nom: str) -> set[str]:
    """Le nom et ceux d'avant, pour lire les pièces qui gardent le nom d'époque.

    Un ancien nom redonné depuis à un autre secteur n'est plus le sien.
    """
    from app.models import Secteur
    secteur = Secteur.query.filter_by(label=nom).first()
    anciens = set(_liste(secteur.anciens_noms)) if secteur is not None else set()
    return {nom} | (anciens - set(get_secteur_labels(active_only=False)))
