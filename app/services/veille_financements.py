"""Veille financements : collecte automatique des appels à projets.

Objectif : automatiser ~90 % de la veille « financements » d'une association
loi 1901 (agréments CAF et Jeunesse & Éducation Populaire) — appels à
projets (AAP), appels à manifestation d'intérêt (AMI), appels à
candidatures, subventions, prix — publiés par les fondations privées et les
pouvoirs publics (villes, agglos, départements, régions, FEDER/FSE,
État...).

Trois collecteurs, AUCUNE dépendance externe (urllib/xml/html de la stdlib,
même principe que le géocodage) :

- ``aides_territoires`` : l'API publique nationale Aides-territoires
  (aides-territoires.beta.gouv.fr) qui agrège État, régions, départements,
  agences et fonds européens. Nécessite une clé API gratuite (compte sur le
  site → « Mon compte » → jeton API), collée dans la fiche source.
- ``rss`` : n'importe quel flux RSS/Atom (fondations, collectivités...).
- ``html_liens`` : pour les sites sans flux — on extrait de la page les
  liens dont le libellé ressemble à un appel (« appel à projets »...).

Chaque trouvaille est scorée contre le profil de l'association
(mots-clés pondérés : éducation populaire, CAF, jeunesse… et son
territoire, lu dans les réglages : ville, département, région, QPV)
puis dédoublonnée par empreinte d'URL : les statuts de suivi posés par
l'équipe (« à étudier », « déposé »...) survivent aux rafraîchissements.

Cadence : rafraîchissement automatique TOUS LES 3 JOURS, déclenché
paresseusement à la première requête (même mécanique que la purge RGPD :
aucun planificateur externe), exécuté dans un thread d'arrière-plan pour ne
jamais ralentir une page. Une erreur réseau sur une source n'interrompt
jamais les autres : elle est simplement journalisée sur la fiche source.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import json
import re
import ssl
import threading
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

try:  # Analyse XML durcie (entités, bombes XML) quand defusedxml est présent.
    from defusedxml.ElementTree import fromstring as _xml_fromstring
except ImportError:  # pragma: no cover - dépendance déclarée, repli prudent
    _xml_fromstring = ET.fromstring
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

from flask import current_app

from app.extensions import db
from app.models import VeilleOpportunite, VeilleSource
from app.services.territoire import territoire
from app.utils.dates import utcnow

# ---------------------------------------------------------------------------
# Réglages
# ---------------------------------------------------------------------------

INTERVALLE_JOURS = 3  # cadence de rafraîchissement automatique
DELAI_HTTP = 25  # secondes par requête
# User-Agent de navigateur : plusieurs sites publics renvoient
# 403 aux clients qui s'annoncent comme des scripts, alors que la page est
# librement consultable. On lit des pages publiques, à petite cadence.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
MAX_PAGES_AIDES_TERRITOIRES = 3  # 3 pages de 50 = les ~150 aides les plus récentes

AIDES_TERRITOIRES_BASE = "https://aides-territoires.beta.gouv.fr"

# Profil de pertinence de l'association : mots-clés pondérés.
# Le score d'une opportunité est la somme des poids des mots-clés retrouvés
# dans son titre + sa description (comparaison sans accents, apostrophes ni
# tirets). Plus le score est haut, plus l'appel « ressemble » à
# l'association (centre social loi 1901, agréments CAF et JEP). Le
# territoire, le plus discriminant, s'y ajoute : voir ``profil_du_centre``.
PROFIL_MOTS_CLES: dict[str, int] = {
    # Politique de la ville / QPV
    "qpv": 5,
    "quartier prioritaire": 5,
    "quartiers prioritaires": 5,
    "contrat de ville": 4,
    "renovation urbaine": 2,
    # Cœur de métier
    "education populaire": 5,
    "jeunesse": 3,
    "centre social": 4,
    "animation de la vie sociale": 4,
    "caf": 3,
    "parentalite": 3,
    "famille": 2,
    "cohesion sociale": 3,
    "politique de la ville": 3,
    "quartier": 2,
    "vie associative": 3,
    "fdva": 4,
    "insertion": 2,
    "mediation": 2,
    "inclusion numerique": 3,
    "numerique": 1,
    "benevolat": 2,
    "association": 1,
    "jeunes": 2,
    "enfance": 2,
    "culture": 1,
    "sport": 1,
    "solidarite": 2,
    # Europe
    "feder": 3,
    "fse": 3,
    "erasmus": 2,
}

# Poids du territoire : QPV suivi, ville siège, département, région, région
# d'avant 2016 (encore nommée par bien des financeurs).
POIDS_QPV, POIDS_VILLE, POIDS_DEPARTEMENT, POIDS_REGION, POIDS_ANCIENNE_REGION = 6, 5, 5, 4, 3

# Autres régions (et outre-mer) : quand une aide les mentionne SANS
# mentionner notre territoire, c'est presque toujours un dispositif
# régional qui ne nous concerne pas → malus par région citée. Les aides
# nationales (qui ne citent aucune région) ne sont pas touchées.
MALUS_HORS_TERRITOIRE = -6
AUTRES_TERRITOIRES = ("Nouvelle-Calédonie", "Polynésie")

# Départements dont le nom est aussi un mot courant : « la somme de 500 € »,
# « cher partenaire », « un lot ». Comptés seulement avec leur majuscule et
# leur article (« la Somme », « du Cher »).
NOMS_COURANTS = {"Aube", "Cher", "Creuse", "Landes", "Lot", "Manche", "Nord", "Somme"}

# Détection du type de dispositif à partir du texte (formes normalisées :
# minuscules, sans accents, apostrophes et tirets remplacés par des espaces).
TYPES_DISPOSITIF: list[tuple[str, str]] = [
    ("ami", "appel a manifestation"),
    ("ami", "manifestation d interet"),
    ("candidature", "appel a candidature"),
    ("aap", "appel a projet"),
    ("aap", "appels a projet"),
    ("prix", "concours"),
    ("prix", "prix "),
    ("prix", "trophee"),
    ("subvention", "subvention"),
    ("subvention", "aide financiere"),
    ("subvention", "fonds "),
]

# Libellés déclencheurs pour le collecteur ``html_liens`` : un lien n'est
# retenu que si son texte contient l'un de ces fragments (sans accents).
DECLENCHEURS_LIENS = [
    "appel a projet",
    "appels a projet",
    "appel a manifestation",
    "appel a candidature",
    "appels a candidature",
    "appel a initiative",
    "subvention",
    "fonds de soutien",
    "concours",
]

# ---------------------------------------------------------------------------
# Catalogue de sources livré par défaut (modifiable / désactivable dans l'UI).
# Chaque entrée : (code stable, nom, type, url)
# ---------------------------------------------------------------------------
SOURCES_PAR_DEFAUT: list[tuple[str, str, str, str]] = [
    (
        "aides_territoires",
        "Aides-territoires (État, régions, départements, Europe)",
        "aides_territoires",
        AIDES_TERRITOIRES_BASE + "/api/aids/?targeted_audiences=association&order_by=publication_date",
    ),
    (
        "oise_departement",
        "Département de l'Oise — aides et appels à projets",
        "html_liens",
        "https://www.oise.fr/",
    ),
    (
        "region_hdf_guide_aides",
        "Région Hauts-de-France — guide des aides",
        "html_liens",
        "https://guide-aides.hautsdefrance.fr/",
    ),
    (
        "europe_hdf",
        "L'Europe s'engage en Hauts-de-France (FEDER / FSE+)",
        "html_liens",
        "https://www.europe-en-hautsdefrance.eu/appels-a-projets/",
    ),
    (
        "fondation_de_france",
        "Fondation de France — appels à projets",
        "html_liens",
        "https://www.fondationdefrance.org/fr/appels-a-projets",
    ),
    (
        "associations_gouv",
        "Associations.gouv.fr (FDVA, vie associative)",
        "html_liens",
        "https://www.associations.gouv.fr/",
    ),
    (
        "acc_creil",
        "Agglomération Creil Sud Oise",
        "html_liens",
        "https://www.creilsudoise.fr/",
    ),
]

# Sources qui n'ont de sens que chez elles : proposées aux centres du
# département (ou de la commune) concerné, retirées ailleurs. Un autre centre
# ajoute à l'écran la page de sa ville, de son département ou de sa région.
_HAUTS_DE_FRANCE = {"02", "59", "60", "62", "80"}
SOURCES_LOCALES: dict[str, set[str]] = {
    "oise_departement": {"60"},
    "region_hdf_guide_aides": _HAUTS_DE_FRANCE,
    "europe_hdf": _HAUTS_DE_FRANCE,
}
SOURCES_COMMUNALES: dict[str, set[str]] = {
    "acc_creil": {
        "Cramoisy", "Creil", "Maysel", "Montataire", "Nogent-sur-Oise", "Rousseloy", "Saint-Leu-d'Esserent",
        "Saint-Maximin", "Saint-Vaast-lès-Mello", "Thiverny", "Villers-Saint-Paul"},
}

# Anciennes adresses des sources par défaut : quand une ligne porte encore
# l'ancienne URL (donc jamais personnalisée par l'utilisateur), le seed la
# met à jour vers la nouvelle. Une URL modifiée à la main n'est jamais touchée.
ANCIENNES_URLS_DEFAUT: dict[str, list[str]] = {
    "europe_hdf": ["https://www.europe-en-hautsdefrance.eu/"],
}

# Sources par défaut retirées du catalogue (ex : caf.fr est une application
# JavaScript — le HTML ne contient aucun lien, la collecte ne peut pas y
# fonctionner ; les appels à projets des Caf remontent via Aides-territoires).
# La ligne n'est supprimée que si l'utilisateur ne l'a pas repointée ailleurs.
DEFAUTS_RETIRES: dict[str, list[str]] = {
    "caf_partenaires": ["https://www.caf.fr/partenaires"],
}


# ---------------------------------------------------------------------------
# Petits utilitaires texte
# ---------------------------------------------------------------------------

def _casse_gardee(texte: str) -> str:
    """Sans accents, apostrophes/tirets/slashs remplacés par des espaces,
    mais avec les majuscules d'origine."""
    texte = unicodedata.normalize("NFKD", texte or "")
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[-'’/_.]", " ", texte))


def _sans_accents(texte: str) -> str:
    """Forme canonique pour la comparaison de mots-clés : en minuscules, pour
    que « Hauts-de-France », « Hauts de France » et « d'intérêt » matchent."""
    return _casse_gardee(texte).lower()


def _nettoyer_html(fragment: str) -> str:
    """Réduit un fragment HTML en texte brut (descriptions de flux RSS...)."""
    sans_balises = re.sub(r"<[^>]+>", " ", fragment or "")
    return re.sub(r"\s+", " ", html_lib.unescape(sans_balises)).strip()


def _motif(nom: str) -> re.Pattern:
    """Reconnaît un nom de lieu, et lui seul.

    En mot entier : « Oise » n'est pas dans « framboise », ni « Ain » dans
    « certain ». Un nom d'un seul mot garde sa majuscule (la ville de Sens
    n'est pas « le sens de l'action »), et un nom qui est aussi un mot courant
    doit être précédé de son article.
    """
    propre = _casse_gardee(nom).strip()
    if nom == "La Réunion":  # et non « la réunion du conseil »
        return re.compile(r"\b(?:[Ll]a Reunion|LA REUNION)\b")
    if " " in propre and nom != "Grand Est":  # ni « le plus grand est… »
        return re.compile(rf"\b{re.escape(propre)}\b", re.IGNORECASE)
    formes = f"{re.escape(propre)}|{re.escape(propre.upper())}"
    if nom in NOMS_COURANTS:
        return re.compile(rf"\b(?:[Ll]a|[Ll]e|[Dd]u|LA|LE|DU) (?:{formes})\b|\((?:{formes})\b")
    if len(propre) >= 5:  # « le bassin creillois » parle bien de Creil
        formes += rf"|(?i:{re.escape(propre)}[lnt]?(?:ois|ais|ien|ain)(?:n?es?|s)?)"
    return re.compile(rf"\b(?:{formes})\b")


@dataclass(frozen=True)
class Profil:
    """Ce qui rend une aide intéressante pour CE centre."""

    lieux: tuple = ()  # (mot-clé affiché, motif, poids)
    voisins: re.Pattern | None = None  # « Val-d'Oise » ne parle pas de l'Oise
    ailleurs: tuple = ()  # (région, motif)


def profil_du_centre(terr=None) -> Profil:
    """Le profil territorial, lu dans les réglages. Sans code postal reconnu,
    ni bonus de département ni malus : la veille reste nationale."""
    from app.services.departements import DEPARTEMENTS, REGIONS
    from app.services.territoire import territoire

    terr = terr or territoire()
    ici = terr.departement
    poids: dict[str, int] = {}
    noms = [(qpv, POIDS_QPV) for qpv in terr.qpv_suivis] + [(terr.ville_siege, POIDS_VILLE)]
    if ici:
        noms += [(ici.nom, POIDS_DEPARTEMENT), (ici.region, POIDS_REGION), (ici.ancienne_region, POIDS_ANCIENNE_REGION)]
    for nom, valeur in noms:
        if nom:
            poids[nom] = max(valeur, poids.get(nom, 0))
    connus = {d.nom for d in DEPARTEMENTS.values()} | set(REGIONS)
    # Noms plus longs qui contiennent l'un des nôtres : ils désignent un voisin.
    voisins = sorted({_sans_accents(c) for c in connus - set(poids)
                      if any(re.search(rf"\b{re.escape(_sans_accents(n))}\b", _sans_accents(c)) for n in poids)},
                     key=len, reverse=True)
    return Profil(
        lieux=tuple((_sans_accents(nom), _motif(nom), valeur) for nom, valeur in poids.items()),
        voisins=re.compile(r"\b(?:" + "|".join(map(re.escape, voisins)) + r")\b", re.IGNORECASE) if voisins else None,
        ailleurs=tuple((_sans_accents(r), _motif(r)) for r in (*REGIONS, *AUTRES_TERRITOIRES) if r != ici.region) if ici else (),
    )


def calculer_score(texte: str, profil: Profil | None = None) -> tuple[int, list[str]]:
    """Score de pertinence + liste des mots-clés du profil retrouvés.

    Une aide qui cite une autre région sans citer notre territoire reçoit un
    malus (score négatif possible) : la veille la masque par défaut.
    """
    profil = profil or profil_du_centre()
    corpus, original = _sans_accents(texte), _casse_gardee(texte)
    chez_nous = profil.voisins.sub(" ", original) if profil.voisins else original
    score = 0
    trouves: list[str] = []
    for mot, motif, poids in profil.lieux:
        if motif.search(chez_nous):
            score += poids
            trouves.append(mot)
    local = bool(trouves)
    for mot, poids in PROFIL_MOTS_CLES.items():
        if mot in corpus:
            score += poids
            trouves.append(mot)
    if not local:
        for region, motif in profil.ailleurs:
            if motif.search(original):
                score += MALUS_HORS_TERRITOIRE
                trouves.append("hors territoire : " + region)
    return score, trouves


def detecter_type(texte: str) -> str:
    corpus = _sans_accents(texte)
    for code, fragment in TYPES_DISPOSITIF:
        if fragment in corpus:
            return code
    return "autre"


def _hash_url(url: str) -> str:
    # Normalisation légère : schéma/hôte insensibles à la casse, pas de
    # slash final ni de fragment — la même page revue deux fois doit donner
    # la même empreinte.
    decoupe = urllib.parse.urlsplit((url or "").strip())
    normalisee = urllib.parse.urlunsplit(
        (decoupe.scheme.lower(), decoupe.netloc.lower(), decoupe.path.rstrip("/"), decoupe.query, "")
    )
    return hashlib.sha256(normalisee.encode("utf-8")).hexdigest()


def _parser_date(valeur) -> date | None:
    """Accepte ISO (2026-09-30), RFC 2822 (flux RSS) ou datetime — sinon None."""
    if not valeur:
        return None
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    brut = str(valeur).strip()
    try:
        return date.fromisoformat(brut[:10])
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(brut).date()
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# Téléchargement
# ---------------------------------------------------------------------------

def _contexte_certifi() -> ssl.SSLContext | None:
    """Contexte TLS basé sur le magasin de certificats du paquet certifi.

    Secours pour les installations Windows dont le magasin système est
    incomplet (erreur « CERTIFICATE_VERIFY_FAILED : unable to get local
    issuer certificate » sur des sites pourtant valides). La vérification
    TLS reste TOUJOURS active : on change seulement d'autorités de
    confiance, on ne les désactive jamais.
    """
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return None


def url_source_valide(url: str) -> bool:
    """Seules les adresses web (http/https) avec un nom d'hôte sont lues.

    urllib sait aussi ouvrir « file:// » : sans ce contrôle, une source
    pointant sur file:///C:/ProgramData/... ferait lire au serveur ses
    propres fichiers (configuration, mots de passe).
    """
    try:
        morceaux = urllib.parse.urlsplit((url or "").strip())
    except ValueError:
        return False
    return morceaux.scheme in {"http", "https"} and bool(morceaux.hostname)


#: En-têtes qui ne suivent jamais une redirection vers un autre site
#: (mineur sécurité de l'audit : le jeton Aides-territoires partait vers
#: l'hôte de destination d'une redirection).
EN_TETES_SECRETS = {"authorization", "cookie", "x-api-key"}


def hote_public(hote: str) -> bool:
    """Le nom ne désigne-t-il que des adresses de l'Internet public ?

    Mineur sécurité de l'audit : une source de veille (réglable dans
    l'application) pouvait faire interroger par le serveur le réseau interne
    (box, NAS, imprimantes, 127.0.0.1, 169.254.169.254…). Les adresses
    privées, locales, réservées ou de lien local sont refusées ; la
    vérification est refaite à chaque redirection. Limite connue : un nom
    qui change d'adresse entre la vérification et la connexion (rebinding
    DNS) n'est pas couvert."""
    import ipaddress
    import socket
    try:
        adresses = {info[4][0] for info in socket.getaddrinfo(hote, None)}
    except (socket.gaierror, UnicodeError, OSError):
        return False
    if not adresses:
        return False
    for brute in adresses:
        adresse = ipaddress.ip_address(brute.split("%", 1)[0])
        if not adresse.is_global or adresse.is_multicast:
            return False
    return True


def _url_autorisee(url: str) -> bool:
    if not url_source_valide(url):
        return False
    try:
        from flask import current_app as _app
        if _app.config.get("VEILLE_AUTORISER_RESEAU_LOCAL"):
            return True
    except RuntimeError:
        pass
    return hote_public(urllib.parse.urlsplit(url).hostname or "")


class _RedirectionSure(urllib.request.HTTPRedirectHandler):
    """Redirection revérifiée (même contrôle que l'adresse de départ) ; les
    en-têtes secrets ne suivent pas vers un autre hôte."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _url_autorisee(newurl):
            raise urllib.error.HTTPError(newurl, code, "Redirection refusée : adresse interne ou non web.",
                                         headers, fp)
        nouvelle = super().redirect_request(req, fp, code, msg, headers, newurl)
        if nouvelle is not None and urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            for nom in list(nouvelle.headers):
                if nom.lower() in EN_TETES_SECRETS:
                    del nouvelle.headers[nom]
            for nom in list(nouvelle.unredirected_hdrs):
                if nom.lower() in EN_TETES_SECRETS:
                    del nouvelle.unredirected_hdrs[nom]
        return nouvelle


def _ouvrir(requete, timeout, contexte=None):
    gestionnaires = [_RedirectionSure()]
    if contexte is not None:
        gestionnaires.append(urllib.request.HTTPSHandler(context=contexte))
    return urllib.request.build_opener(*gestionnaires).open(requete, timeout=timeout)


def _telecharger(url: str, en_tetes: dict | None = None, timeout: int = DELAI_HTTP) -> bytes:
    if not url_source_valide(url):
        raise ValueError("Adresse refusée : seules les adresses http:// et https:// sont lues.")
    if not _url_autorisee(url):
        raise ValueError("Adresse refusée : elle désigne le réseau interne, pas un site de l'Internet.")
    entetes = {
        "User-Agent": USER_AGENT,
        "Accept-Language": "fr",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.9,*/*;q=0.8",
    }
    if en_tetes:
        entetes.update(en_tetes)
    requete = urllib.request.Request(url, headers=entetes)
    try:
        with _ouvrir(requete, timeout) as reponse:
            return reponse.read()
    except urllib.error.URLError as exc:
        # Magasin de certificats système incomplet : on retente avec certifi.
        if isinstance(getattr(exc, "reason", None), ssl.SSLCertVerificationError):
            contexte = _contexte_certifi()
            if contexte is not None:
                with _ouvrir(requete, timeout, contexte) as reponse:
                    return reponse.read()
        raise


# ---------------------------------------------------------------------------
# Collecteur 1 : API Aides-territoires
# ---------------------------------------------------------------------------

def _resoudre_perimetre(entetes: dict, nom: str) -> str | None:
    """Retrouve l'identifiant Aides-territoires du périmètre (ex : « Haut-Rhin »).

    Meilleur effort : en cas d'échec (API indisponible, format inattendu),
    on renvoie None et la collecte continue sans filtre territorial — le
    malus « hors territoire » du scoring prend alors le relais.
    """
    try:
        brut = _telecharger(
            AIDES_TERRITOIRES_BASE + "/api/perimeters/?q=" + urllib.parse.quote(nom),
            en_tetes=entetes,
        )
        resultats = (json.loads(brut.decode("utf-8", "replace")) or {}).get("results") or []
        cible = _sans_accents(nom)
        # Priorité au département portant exactement ce nom.
        for p in resultats:
            if _sans_accents(p.get("name") or "") == cible and (p.get("scale") or "") == "department":
                return p.get("id")
        for p in resultats:
            if _sans_accents(p.get("name") or "") == cible:
                return p.get("id")
        return resultats[0].get("id") if resultats else None
    except Exception:
        return None

def _collecter_aides_territoires(source: VeilleSource) -> list[dict]:
    """Interroge l'API Aides-territoires (agrégateur public national).

    Authentification en deux temps : la clé API (fiche source) est échangée
    contre un jeton Bearer sur /api/connexion/, puis on pagine sur l'URL de
    la source (pré-filtrée « associations », triée par date de publication).
    """
    if not (source.api_cle or "").strip():
        raise RuntimeError(
            "Clé API manquante. Créez un compte gratuit sur aides-territoires.beta.gouv.fr, "
            "récupérez votre jeton API (Mon compte → API) et collez-le dans cette source."
        )

    try:
        brut = _telecharger(
            AIDES_TERRITOIRES_BASE + "/api/connexion/",
            en_tetes={"X-AUTH-TOKEN": source.api_cle.strip(), "Accept": "application/json"},
        )
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise RuntimeError(
                "Clé API refusée par Aides-territoires : vérifiez le jeton copié depuis "
                "Mon compte → API (il expire parfois, il suffit d'en régénérer un)."
            ) from exc
        raise
    jeton = (json.loads(brut.decode("utf-8", "replace")) or {}).get("token")
    if not jeton:
        raise RuntimeError("Connexion à l'API refusée : vérifiez la clé API.")

    entetes = {"Authorization": "Bearer " + jeton, "Accept": "application/json"}
    url = source.url
    # Filtre territorial : sans lui, l'API renvoie le flux national brut,
    # y compris les dispositifs propres aux autres régions. Le département du
    # centre restreint aux aides qui le couvrent (donc aussi les aides de sa
    # région, nationales et européennes). Si l'URL de la source contient déjà
    # un perimeter=..., on respecte ce choix manuel.
    departement = territoire().departement
    if "perimeter=" not in url and departement:
        perimetre_id = _resoudre_perimetre(entetes, departement.nom)
        if perimetre_id:
            url += ("&" if "?" in url else "?") + "perimeter=" + urllib.parse.quote(str(perimetre_id))
    items: list[dict] = []
    for _ in range(MAX_PAGES_AIDES_TERRITOIRES):
        if not url:
            break
        donnees = json.loads(_telecharger(url, en_tetes=entetes).decode("utf-8", "replace"))
        for aide in donnees.get("results") or []:
            lien = aide.get("url") or ""
            if lien.startswith("/"):
                lien = AIDES_TERRITOIRES_BASE + lien
            if not lien:
                continue
            financeurs = aide.get("financers") or []
            items.append(
                {
                    "titre": (aide.get("name") or "Sans titre").strip(),
                    "url": lien,
                    "financeur": ", ".join(str(f) for f in financeurs)[:200] or None,
                    "description": _nettoyer_html(aide.get("description") or "")[:2000] or None,
                    "date_cloture": _parser_date(aide.get("submission_deadline")),
                    "date_publication": _parser_date(
                        aide.get("date_published") or aide.get("date_created")
                    ),
                }
            )
        url = donnees.get("next")
    return items


# ---------------------------------------------------------------------------
# Collecteur 2 : flux RSS / Atom
# ---------------------------------------------------------------------------

_ATOM = "{http://www.w3.org/2005/Atom}"


def _collecter_rss(source: VeilleSource) -> list[dict]:
    racine = _xml_fromstring(_telecharger(source.url))
    items: list[dict] = []

    # RSS 2.0 : <channel><item>...
    for item in racine.iter("item"):
        titre = (item.findtext("title") or "").strip()
        lien = (item.findtext("link") or "").strip()
        if not titre or not lien:
            continue
        items.append(
            {
                "titre": titre,
                "url": lien,
                "financeur": None,
                "description": _nettoyer_html(item.findtext("description") or "")[:2000] or None,
                "date_cloture": None,
                "date_publication": _parser_date(item.findtext("pubDate")),
            }
        )

    # Atom : <entry>...
    for entree in racine.iter(_ATOM + "entry"):
        titre = (entree.findtext(_ATOM + "title") or "").strip()
        lien = ""
        for balise_lien in entree.findall(_ATOM + "link"):
            if balise_lien.get("rel") in (None, "alternate"):
                lien = balise_lien.get("href") or ""
                break
        if not titre or not lien:
            continue
        items.append(
            {
                "titre": titre,
                "url": lien,
                "financeur": None,
                "description": _nettoyer_html(entree.findtext(_ATOM + "summary") or "")[:2000] or None,
                "date_cloture": None,
                "date_publication": _parser_date(
                    entree.findtext(_ATOM + "published") or entree.findtext(_ATOM + "updated")
                ),
            }
        )
    return items


# ---------------------------------------------------------------------------
# Collecteur 3 : extraction de liens dans une page HTML
# ---------------------------------------------------------------------------

class _ExtracteurLiens(HTMLParser):
    """Récupère (href, texte du lien) pour chaque <a> de la page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.liens: list[tuple[str, str]] = []
        self._href: str | None = None
        self._texte: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._texte = []

    def handle_data(self, data):
        if self._href is not None:
            self._texte.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            texte = re.sub(r"\s+", " ", "".join(self._texte)).strip()
            if texte:
                self.liens.append((self._href, texte))
            self._href = None
            self._texte = []


def _collecter_html(source: VeilleSource) -> list[dict]:
    brut = _telecharger(source.url).decode("utf-8", "replace")
    extracteur = _ExtracteurLiens()
    extracteur.feed(brut)

    items: list[dict] = []
    deja_vus: set[str] = set()
    for href, texte in extracteur.liens:
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        corpus = _sans_accents(texte)
        if len(texte) < 12 or not any(d in corpus for d in DECLENCHEURS_LIENS):
            continue
        absolu = urllib.parse.urljoin(source.url, href)
        empreinte = _hash_url(absolu)
        if empreinte in deja_vus:
            continue
        deja_vus.add(empreinte)
        items.append(
            {
                "titre": texte[:300],
                "url": absolu,
                "financeur": source.nom[:200],
                "description": None,
                "date_cloture": None,
                "date_publication": None,
            }
        )
    return items


COLLECTEURS = {
    "aides_territoires": _collecter_aides_territoires,
    "rss": _collecter_rss,
    "html_liens": _collecter_html,
}

TYPES_SOURCE_LABELS = {
    "aides_territoires": "API Aides-territoires",
    "rss": "Flux RSS / Atom",
    "html_liens": "Page web (extraction de liens)",
}


# ---------------------------------------------------------------------------
# Enregistrement / dédoublonnage
# ---------------------------------------------------------------------------

def enregistrer_items(source: VeilleSource, items: list[dict]) -> int:
    """Insère les nouveautés, met à jour l'existant. Retourne le nb de nouveaux.

    Le statut de suivi (« à étudier », « déposé »...) n'est JAMAIS écrasé :
    seule l'information factuelle (dates, description) est rafraîchie.
    """
    nouveaux = 0
    profil = profil_du_centre()
    for item in items:
        empreinte = _hash_url(item["url"])
        existante = VeilleOpportunite.query.filter_by(url_hash=empreinte).first()
        texte_complet = (item.get("titre") or "") + " " + (item.get("description") or "")
        score, mots = calculer_score(texte_complet, profil)
        if existante is None:
            db.session.add(
                VeilleOpportunite(
                    source_id=source.id,
                    titre=(item.get("titre") or "Sans titre")[:300],
                    financeur=(item.get("financeur") or None),
                    description=item.get("description"),
                    url=item["url"][:600],
                    url_hash=empreinte,
                    type_dispositif=detecter_type(texte_complet),
                    date_cloture=item.get("date_cloture"),
                    date_publication=item.get("date_publication"),
                    score=score,
                    mots_cles=", ".join(mots)[:300] or None,
                )
            )
            nouveaux += 1
        else:
            if item.get("date_cloture"):
                existante.date_cloture = item["date_cloture"]
            if item.get("description"):
                existante.description = item["description"]
                existante.score = score
                existante.mots_cles = ", ".join(mots)[:300] or None
    db.session.commit()
    return nouveaux


# ---------------------------------------------------------------------------
# Catalogue par défaut
# ---------------------------------------------------------------------------

def _concerne_le_centre(code: str, terr) -> bool | None:
    """Cette source par défaut est-elle d'ici ? None : territoire non réglé."""
    if code in SOURCES_LOCALES:
        return terr.departement.code in SOURCES_LOCALES[code] if terr.departement else None
    if code in SOURCES_COMMUNALES:
        return any(terr.habite_ville_siege(v) for v in SOURCES_COMMUNALES[code]) if terr.ville_siege else None
    return True


def seed_sources_par_defaut() -> int:
    """Ajoute les sources du catalogue absentes de la base (idempotent).

    Une source par défaut supprimée ou modifiée par l'utilisateur n'est pas
    recréée tant que sa ligne existe ; supprimée, elle réapparaîtra au
    prochain appel — c'est le comportement voulu du bouton « réinitialiser ».

    Les sources locales ne sont proposées que chez elles. Un centre d'ailleurs
    qui les avait reçues les perd, sauf s'il en a changé l'adresse ; un centre
    qui n'a pas réglé son territoire garde celles qu'il a.
    """
    terr = territoire()
    lignes = {
        s.code_defaut: s for s in VeilleSource.query.filter(VeilleSource.code_defaut.isnot(None))
    }
    changements = 0
    ajouts = 0
    for code, nom, type_source, url in SOURCES_PAR_DEFAUT:
        ligne = lignes.get(code)
        ici = _concerne_le_centre(code, terr)
        if not ici:
            if ici is False and ligne is not None and ligne.url in (url, *ANCIENNES_URLS_DEFAUT.get(code, [])):
                VeilleOpportunite.query.filter_by(source_id=ligne.id).update({"source_id": None})
                db.session.delete(ligne)
                changements += 1
            continue
        if ligne is None:
            db.session.add(VeilleSource(nom=nom, type_source=type_source, url=url, code_defaut=code))
            ajouts += 1
        elif ligne.url in ANCIENNES_URLS_DEFAUT.get(code, []):
            # L'utilisateur n'a pas touché l'URL : on applique la correction
            # du catalogue (et on efface l'erreur mémorisée, désormais caduque).
            ligne.url = url
            ligne.dernier_statut = None
            ligne.dernier_message = None
            changements += 1
    for code, urls_defaut in DEFAUTS_RETIRES.items():
        ligne = lignes.get(code)
        if ligne is not None and ligne.url in urls_defaut:
            VeilleOpportunite.query.filter_by(source_id=ligne.id).update({"source_id": None})
            db.session.delete(ligne)
            changements += 1
    if ajouts or changements:
        db.session.commit()
    return ajouts


# ---------------------------------------------------------------------------
# Rafraîchissement
# ---------------------------------------------------------------------------

def rescorer_toutes_les_opportunites() -> None:
    """Recalcule score, mots-clés et type de TOUTES les opportunités.

    Appelé à chaque rafraîchissement : ainsi, une évolution du profil de
    mots-clés (nouveaux termes, malus hors territoire...) s'applique aussi
    aux trouvailles déjà en base, pas seulement aux prochaines.
    """
    profil = profil_du_centre()
    for opp in VeilleOpportunite.query.all():
        texte = (opp.titre or "") + " " + (opp.description or "")
        score, mots = calculer_score(texte, profil)
        opp.score = score
        opp.mots_cles = ", ".join(mots)[:300] or None
        opp.type_dispositif = detecter_type(texte)
    db.session.commit()


def rafraichir_toutes_sources() -> dict:
    """Collecte toutes les sources actives. Retourne un résumé par source.

    Chaque source est isolée : une erreur (réseau, format, clé API...) est
    consignée sur sa fiche et n'empêche pas les suivantes.
    """
    seed_sources_par_defaut()
    resume = {"nouveaux": 0, "sources_ok": 0, "sources_erreur": 0}
    for source in VeilleSource.query.filter_by(actif=True).all():
        collecteur = COLLECTEURS.get(source.type_source)
        source.derniere_verification = utcnow()
        try:
            if collecteur is None:
                raise RuntimeError(f"Type de source inconnu : {source.type_source}")
            items = collecteur(source)
            nouveaux = enregistrer_items(source, items)
            source.dernier_statut = "ok"
            source.dernier_message = f"{len(items)} élément(s) lu(s), {nouveaux} nouveau(x)."
            source.dernieres_trouvailles = nouveaux
            resume["nouveaux"] += nouveaux
            resume["sources_ok"] += 1
        except Exception as exc:  # réseau, parsing, clé API... : tout est non fatal
            db.session.rollback()
            source.derniere_verification = utcnow()
            source.dernier_statut = "erreur"
            source.dernier_message = str(exc)[:500]
            source.dernieres_trouvailles = 0
            resume["sources_erreur"] += 1
        db.session.commit()
    rescorer_toutes_les_opportunites()
    return resume


def veille_est_due() -> bool:
    """Vrai si aucune source active n'a été vérifiée depuis INTERVALLE_JOURS."""
    if VeilleSource.query.count() == 0:
        return True  # premier passage : le seed + la collecte initiale
    derniere = (
        db.session.query(db.func.max(VeilleSource.derniere_verification))
        .filter(VeilleSource.actif.is_(True))
        .scalar()
    )
    if derniere is None:
        return True
    return derniere < utcnow() - timedelta(days=INTERVALLE_JOURS)


# Un seul rafraîchissement d'arrière-plan à la fois par processus.
_verrou_rafraichissement = threading.Lock()


def lancer_rafraichissement_arriere_plan(app) -> bool:
    """Rafraîchit en thread démon si la veille est due. Retourne True si lancé."""
    with app.app_context():
        try:
            if not veille_est_due():
                return False
        except Exception:
            # Table pas encore créée (tout premier démarrage) : on réessaiera.
            return False

    def _tache():
        if not _verrou_rafraichissement.acquire(blocking=False):
            return
        try:
            with app.app_context():
                try:
                    resume = rafraichir_toutes_sources()
                    app.logger.info("Veille financements rafraîchie : %s", resume)
                except Exception:
                    app.logger.exception("Veille financements : échec du rafraîchissement")
        finally:
            _verrou_rafraichissement.release()

    threading.Thread(target=_tache, name="veille-financements", daemon=True).start()
    return True
