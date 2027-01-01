"""Comparer du texte français dans la base, accents compris.

Bug constaté : **un prénom commençant par une majuscule accentuée était
introuvable, même tapé exactement comme il est enregistré.** Chercher
« Étienne » ne rendait rien. Chercher « amelie » ne trouvait pas « Amélie ».

La cause : la recherche compare ``lower(colonne) LIKE lower(motif)``, mais
les deux ``lower`` ne sont pas le même. Celui de Python connaît l'Unicode
(« É » -> « é »), celui de SQLite ne met en minuscules que l'ASCII et laisse
« É » tel quel. Les deux côtés ne se rencontrent jamais.

On donne donc à SQLite une fonction qui fait exactement ce que fait Python :
minuscules Unicode, puis suppression des signes diacritiques. Le motif étant
normalisé par la MÊME fonction, les deux côtés sont garantis symétriques —
et « amelie », « Amélie », « AMÉLIE » se retrouvent mutuellement.

Coût : la fonction est rappelée pour chaque valeur parcourue. Mesuré sur
20 000 fiches et neuf colonnes, un balayage complet sans résultat passe de
~22 ms à ~220 ms ; dès qu'il y a des résultats, la limite arrête le
parcours et le surcoût disparaît. Une recherche qui ne trouve pas « Étienne »
coûte plus cher que 200 ms.

## Et PostgreSQL ?

Il ne tombe pas dans le même piège — son ``lower()`` connaît l'Unicode —,
mais il ne résout que la moitié du problème : « Étienne » s'y trouve
lui-même, tandis que « amelie » n'y trouve toujours pas « Amélie ». Or
c'est le cas le plus fréquent à l'accueil : on tape vite, sans accents.

PostgreSQL sait le faire avec son extension ``unaccent``. On la demande
au démarrage. ``CREATE EXTENSION`` réclame des droits que le compte
applicatif n'a pas forcément : si c'est refusé, la recherche retombe sur
``ILIKE`` — un peu moins tolérante, mais intacte. Une extension manquante
ne doit jamais empêcher l'application de démarrer.

L'ordre des opérations compte : ``lower(unaccent(colonne))`` et non
l'inverse. ``unaccent`` ramène d'abord « É » à « E » — de l'ASCII pur —,
que ``lower()`` sait alors traiter quelle que soit la locale du serveur.
Dans l'autre sens, une base créée en locale ``C`` laisserait « É » intact
et la comparaison échouerait de nouveau, exactement comme sur SQLite.
"""
from __future__ import annotations

import re
import unicodedata

from sqlalchemy import event
from sqlalchemy.engine import Engine

#: Nom de la fonction côté SQL. Volontairement distinct des fonctions
#: natives : on n'écrase aucun comportement existant de la base.
NOM_FONCTION_SQL = "sans_accent"

_installee = False


_LIGATURES = str.maketrans({"œ": "oe", "æ": "ae", "ß": "ss"})
#: Apostrophes droite, typographique (claviers des tablettes) et accents graves.
_APOSTROPHES = ("'", "\u2019", "\u2018", "\u02bc", "`")


def sans_accent(valeur) -> str | None:
    """Minuscules, sans diacritiques, ligatures développées.
    « Étienne » -> « etienne », « Lecœur » -> « lecoeur »."""
    if valeur is None:
        return None
    texte = str(valeur).lower().translate(_LIGATURES)
    return "".join(
        caractere
        for caractere in unicodedata.normalize("NFKD", texte)
        if not unicodedata.combining(caractere)
    )


def installer() -> None:
    """Branche la fonction sur chaque connexion SQLite ouverte.

    Idempotent : la fabrique d'application est appelée plusieurs fois en
    test, et empiler des écouteurs ferait travailler la même fonction
    autant de fois qu'il y a eu d'applications.
    """
    global _installee
    if _installee:
        return
    _installee = True

    @event.listens_for(Engine, "connect")
    def _ajouter_la_fonction(connexion_dbapi, _record):  # pragma: no cover - branché au runtime
        creer = getattr(connexion_dbapi, "create_function", None)
        if creer is None:
            return  # pas SQLite : rien à ajouter
        try:
            # deterministic=True autorise SQLite à mettre le résultat en
            # cache ; refusé par les vieilles versions, d'où le repli.
            creer(NOM_FONCTION_SQL, 1, sans_accent, deterministic=True)
        except (TypeError, ValueError):
            try:
                creer(NOM_FONCTION_SQL, 1, sans_accent)
            except Exception:  # noqa: BLE001 — une recherche dégradée vaut mieux qu'une base morte
                pass
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# PostgreSQL : l'extension unaccent
# ---------------------------------------------------------------------------

#: Résultat du sondage, par moteur (une URL = une base). Le sondage ouvre
#: une connexion : le refaire à chaque frappe dans la barre de recherche
#: coûterait plus cher que la recherche elle-même.
_UNACCENT: dict[str, bool] = {}

#: Mot témoin du sondage : il porte une majuscule accentuée (le cas qui
#: cassait) et sa réponse attendue ne laisse aucune place au doute.
_TEMOIN = "Étienne"
_TEMOIN_ATTENDU = "etienne"


def _unaccent_repond(connexion) -> bool:
    """La fonction est-elle là, et donne-t-elle le bon résultat ?

    On l'interroge plutôt que de lire ``pg_extension`` : une extension
    installée dans un schéma absent du ``search_path`` est présente au
    catalogue et introuvable à l'exécution. Seule la réponse fait foi.
    """
    from sqlalchemy import text

    try:
        valeur = connexion.execute(
            text("SELECT lower(unaccent(:mot))"), {"mot": _TEMOIN}
        ).scalar()
    except Exception:  # noqa: BLE001 — extension absente, droits, schéma…
        return False
    return valeur == _TEMOIN_ATTENDU


def _sonder(moteur) -> bool:
    try:
        with moteur.connect() as connexion:
            if _unaccent_repond(connexion):
                return True
    except Exception:  # noqa: BLE001
        return False

    # Absente : on tente de l'installer. Connexion neuve pour l'essai
    # suivant — après une erreur SQL, PostgreSQL refuse tout le reste de
    # la transaction, et le sondage répondrait « non » à tort.
    from sqlalchemy import text

    try:
        with moteur.connect() as connexion:
            connexion.execute(text("CREATE EXTENSION IF NOT EXISTS unaccent"))
            connexion.commit()
    except Exception:  # noqa: BLE001 — droits insuffisants, le plus souvent
        return False

    try:
        with moteur.connect() as connexion:
            return _unaccent_repond(connexion)
    except Exception:  # noqa: BLE001
        return False


def unaccent_disponible(moteur) -> bool:
    """Peut-on comparer sans accents DANS PostgreSQL, sur ce moteur ?

    Faux pour tout autre dialecte : SQLite a sa propre fonction (voir
    ``installer``), et d'une base inconnue on ne suppose rien.
    """
    try:
        if (moteur.dialect.name or "").lower() != "postgresql":
            return False
        cle = str(moteur.url)
    except Exception:  # noqa: BLE001
        return False

    if cle not in _UNACCENT:
        _UNACCENT[cle] = _sonder(moteur)
    return _UNACCENT[cle]


def oublier_le_sondage() -> None:
    """Vide le cache du sondage (bases de test, changement de moteur)."""
    _UNACCENT.clear()



# ---------------------------------------------------------------------------
# Recherche par nom : un seul filtre pour le kiosque et le personnel
# ---------------------------------------------------------------------------

def sans_apostrophe(texte: str) -> str:
    """« n'diaye » et « n’diaye » -> « ndiaye »."""
    for apostrophe in _APOSTROPHES:
        texte = texte.replace(apostrophe, "")
    return texte


def sans_apostrophe_sql(valeur, dialecte: str):
    """Le même retrait, côté base. PostgreSQL le fait en un seul passage."""
    from app.extensions import db
    if dialecte == "postgresql":
        return db.func.translate(valeur, "".join(_APOSTROPHES), "")
    for apostrophe in _APOSTROPHES:
        valeur = db.func.replace(valeur, apostrophe, "")
    return valeur


def _normaliseur(moteur=None):
    """(fonction colonne -> expression normalisée, les accents sont-ils
    retirés côté base ?). Même traitement que ``sans_accent`` en Python :
    minuscules, sans accents, « œ » développé, sans apostrophes."""
    from app.extensions import db
    moteur = moteur or db.engine
    dialecte = (moteur.dialect.name or "").lower()
    sans_accents = dialecte == "sqlite" or (dialecte == "postgresql" and unaccent_disponible(moteur))

    def colonne(col):
        valeur = db.func.coalesce(col, "")
        if dialecte == "sqlite":
            valeur = getattr(db.func, NOM_FONCTION_SQL)(valeur)
        elif sans_accents:
            valeur = db.func.lower(db.func.unaccent(db.func.replace(db.func.replace(valeur, "œ", "oe"), "Œ", "oe")))
        else:
            valeur = db.func.lower(valeur)
        return sans_apostrophe_sql(valeur, dialecte)

    return colonne, sans_accents


def normaliser_saisie(mot: str, sans_accents: bool = True) -> str:
    """Le mot tapé, ramené à la forme des colonnes normalisées."""
    return sans_apostrophe(sans_accent(mot) if sans_accents else mot.lower().translate(_LIGATURES))


def cles_de_tri(*colonnes) -> list:
    """De quoi classer des noms comme dans un annuaire : « Éloi » avec les E.

    Selon le réglage de la base, un tri ordinaire range les majuscules
    accentuées après le Z : dans une liste découpée en pages, ces personnes
    se retrouvent à la dernière, où personne ne va les chercher."""
    colonne, _sans_accents = _normaliseur()
    return [colonne(c).asc() for c in colonnes]


def filtre_mots(query, texte, colonnes, *, moteur=None, max_mots: int = 4):
    """Chaque mot tapé doit apparaître dans l'une des colonnes, sans tenir
    compte des accents, des majuscules, des apostrophes, des ligatures ni de
    l'ordre des mots : « celine michut », « michut céline », « ndiaye » pour
    « N'Diaye », « lecoeur » pour « Lecœur » (audit 5.6, mineur kiosque).

    Utilisé à l'identique par le kiosque et par les recherches de l'équipe :
    une personne que le kiosque retrouve, l'accueil la retrouve aussi.
    """
    from app.extensions import db
    colonne, sans_accents = _normaliseur(moteur)
    colonnes_normalisees = [colonne(c) for c in colonnes]
    for mot in (texte or "").split()[:max_mots]:
        mot = normaliser_saisie(mot, sans_accents)
        # « % » ne cherche rien. « _ » est cherché tel quel : il s'en trouve dans
        # les adresses et les références, et le retirer les rendait introuvables.
        mot = mot.replace("%", "").replace("\\", "")
        if not mot.strip("_"):
            continue
        query = query.filter(db.or_(*[c.contains(mot, autoescape=True) for c in colonnes_normalisees]))
    return query


# ---------------------------------------------------------------------------
# Retrouver un nom déjà enregistré
# ---------------------------------------------------------------------------

def _meme_ecriture(valeur) -> str:
    """Le nom sans ses majuscules ni ses espaces autour ; les accents comptent."""
    texte = unicodedata.normalize("NFC", str(valeur or "")).strip().lower()
    for apostrophe in _APOSTROPHES:
        texte = texte.replace(apostrophe, "'")
    return texte


#: Lettres que toutes les bases mettent en minuscules de la même façon.
_LETTRES_SURES = set("bdfghjklmpqrtvwxz0123456789 ")


def objets_du_meme_nom(query, *noms) -> list:
    """Les objets qui portent déjà ces noms, aux majuscules près.

    ``noms`` : des couples (colonne du modèle, texte). « ÉCOLE » et « école »
    sont le même nom, « École » et « Ecole » deux écritures qu'on ne confond pas
    d'office.

    ``lower(colonne) == texte.lower()`` ne suffit pas : SQLite et les bases
    PostgreSQL de l'installateur laissent « É » en majuscule, et le même nom
    était créé une deuxième fois. La base écarte donc ce qui ne peut pas
    correspondre, et c'est Python qui tranche.
    """
    from app.extensions import db
    voulus = [(colonne, _meme_ecriture(texte)) for colonne, texte in noms]
    for colonne, texte in voulus:
        morceaux = "".join(c if c in _LETTRES_SURES else "%" for c in texte)
        query = query.filter(db.func.lower(colonne).like(f"%{morceaux}%"))
    return [objet for objet in query
            if all(_meme_ecriture(getattr(objet, colonne.key)) == texte for colonne, texte in voulus)]


def objet_du_meme_nom(query, *noms):
    """Le premier de ``objets_du_meme_nom``, ou rien."""
    return next(iter(objets_du_meme_nom(query, *noms)), None)


_NUMERO = re.compile(r"[\d\s.+()/-]+")


def _chiffres_du_numero(texte: str) -> str:
    """« 06 55 50 10 03 », « 0655501003 », « +33 6 55 50 10 03 » -> « 655501003 »."""
    chiffres = re.sub(r"\D", "", texte)
    if texte.strip().startswith(("+33", "0033")):
        chiffres = chiffres.removeprefix("00").removeprefix("33")
    return chiffres.removeprefix("0")


def filtre_personnes(query, texte, *, email: bool = False, modele=None):
    """Une personne par son nom ou son téléphone, quelle que soit la façon de l'écrire.

    ``modele`` : une autre table qui porte nom, prénom, téléphone et e-mail (les
    bulletins d'inscription) ; par défaut, les fiches.

    Le numéro est comparé chiffre à chiffre : dicté d'un trait à l'accueil,
    il restait introuvable s'il avait été enregistré avec des espaces.
    """
    from app.extensions import db
    if modele is None:
        from app.models import Participant as modele
    chiffres = _chiffres_du_numero(texte or "")
    if len(chiffres) >= 3 and _NUMERO.fullmatch(texte or ""):
        numero = db.func.coalesce(modele.telephone, "")
        for signe in (" ", ".", "-", "/", "(", ")", "\u00a0", "\u202f"):
            numero = db.func.replace(numero, signe, "")
        return query.filter(numero.like(f"%{chiffres}%"))
    if email and "@" in (texte or ""):
        # L'adresse d'un bloc, accents compris.
        return query.filter(db.func.lower(modele.email).contains(texte.strip().lower(), autoescape=True))
    colonnes = [modele.nom, modele.prenom, modele.telephone]
    return filtre_mots(query, texte, colonnes + [modele.email] if email else colonnes)
