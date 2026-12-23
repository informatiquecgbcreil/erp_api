"""Lecture des montants et nombres saisis par un humain.

Un seul endroit pour transformer « 1 255,50 € » en nombre. Python accepte
``float("nan")`` et ``float("inf")`` et les contrôles ``montant <= 0`` sont
FAUX pour NaN : un « nan » tapé à l'accueil passait tous les garde-fous et
rendait la caisse définitivement incalculable. Ici, une valeur non finie
est toujours refusée (retour ``None`` ou valeur par défaut).

Filet de sécurité : ``installer_garde_nombres`` refuse, au moment d'écrire
en base, toute valeur non finie dans une colonne numérique, quel que soit
le chemin de code qui l'a produite.
"""
from __future__ import annotations

import math
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Au-delà, c'est une faute de frappe (ou une tentative) : aucun flux du
# centre n'approche le million d'euros sur une seule ligne.
MONTANT_MAX = Decimal("1000000")
#: Une subvention pluriannuelle ou un budget entier peut dépasser le million.
BUDGET_MAX = Decimal("100000000")

_ESPACES = (" ", " ", " ", "\t")


def lire_decimal(raw) -> Decimal | None:
    """Décimal fini lu depuis une saisie (virgule, espaces, symbole €), sinon None."""
    s = str(raw if raw is not None else "").strip()
    for espace in _ESPACES:
        s = s.replace(espace, "")
    s = s.replace("€", "").replace(",", ".")
    if not s:
        return None
    try:
        d = Decimal(s)
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def parse_montant(raw, defaut=None, *, negatif: bool = False, maxi: Decimal = MONTANT_MAX,
                  nom: str = "Le montant"):
    """Montant arrondi au centime (float), ou ``defaut`` si la saisie est vide,
    illisible, non finie, négative (sauf ``negatif=True``) ou hors bornes.

    Un texte à double sens (« 5.000 ») lève ``MontantAmbigu`` au lieu de rendre
    ``defaut`` : un don de 5 000 € s'enregistrait à 5 €, reçu fiscal compris.
    L'écran qui ne l'attrape pas est couvert par le gestionnaire d'erreur de
    l'application : rien n'est enregistré et la question est posée. Un nombre
    déjà calculé (12.344) n'a, lui, qu'un sens.
    """
    if isinstance(raw, str):
        try:
            d = _lire_strict(raw, nom=nom, maxi=maxi, exemple="1255,50")[0]
        except MontantAmbigu:
            raise
        except MontantIllisible:
            return defaut
    else:
        d = lire_decimal(raw)
        if d is None:
            return defaut
    if abs(d) > maxi:  # avant quantize, qui échoue sur « 1e999 »
        return defaut
    d = d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if abs(d) > maxi or (d < 0 and not negatif):
        return defaut
    return float(d)


def nombre_fini(raw, defaut=None, *, decimales: int | None = None):
    """Nombre fini quelconque (taux, pourcentage, ETP, coordonnées…), ou ``defaut``."""
    d = lire_decimal(raw)
    if d is None:
        return defaut
    valeur = float(d)
    if not math.isfinite(valeur):  # débordement d'un Decimal gigantesque
        return defaut
    return round(valeur, decimales) if decimales is not None else valeur


class MontantIllisible(ValueError):
    """Saisie refusée ; le message s'affiche tel quel à l'utilisateur."""


class MontantAmbigu(MontantIllisible):
    """« 5.000 » : cinq mille ou cinq ? Seul celui qui tape le sait."""


# Au clavier d'une tablette ou en recopiant un tableur, le « moins » n'est
# pas toujours celui du clavier.
_MOINS = str.maketrans({"\u2212": "-", "\u2013": "-"})
_NOMBRE_SIMPLE = re.compile(r"[+-]?(\d+([.,]\d*)?|[.,]\d+)", re.ASCII)
#: « 1.255,50 », « 1,255.50 », « 1.255.000 » : le séparateur de milliers se
#: reconnaît sans hésitation (deux signes différents, ou le même répété).
_MILLIERS = re.compile(
    r"[+-]?\d{1,3}(?:(?:\.\d{3})+,\d{1,2}|(?:,\d{3})+\.\d{1,2}|(?:\.\d{3}){2,}|(?:,\d{3}){2,})", re.ASCII)
#: « 12€50 » se dit douze euros cinquante, pas mille deux cent cinquante.
_EURO_CENTRAL = re.compile(r"^([+-]?\d+)€(\d{2})$", re.ASCII)
#: « 1.255 » : 1 255 € ou 1,26 € ? Personne ne peut le dire à la place de
#: celui qui tape.
_AMBIGU = re.compile(r"[+-]?[1-9]\d{0,2}[.,]\d{3}", re.ASCII)


#: Borne des nombres sans limite métier (objectif d'indicateur, quantité).
NOMBRE_MAX = Decimal("1000000000")


def _lire_strict(raw, *, nom: str, maxi: Decimal, exemple: str) -> tuple[Decimal, str]:
    """``(valeur exacte, saisie à réafficher)``, ou ``MontantIllisible``."""
    brut = str(raw if raw is not None else "").strip()
    affiche = brut if len(brut) <= 30 else f"{brut[:30]}…"
    s = re.sub(r"\s+", "", brut.translate(_MOINS))
    s = _EURO_CENTRAL.sub(r"\1,\2", s)
    s = s.removeprefix("€").removesuffix("€")
    if not s:
        raise MontantIllisible(f"{nom} est à indiquer.")
    if _AMBIGU.fullmatch(s):
        entier = s.replace(".", "").replace(",", "")
        # « 33,333 » % ne peut pas vouloir dire 33 333 : une seule lecture tient.
        if abs(Decimal(entier)) <= maxi:
            centimes = Decimal(s.replace(",", ".")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            raise MontantAmbigu(
                f"{nom} « {affiche} » peut se lire de deux façons : "
                f"écrivez {entier} ou {str(centimes).replace('.', ',')}."
            )
    if _MILLIERS.fullmatch(s):
        decimale = max(s.rfind("."), s.rfind(",")) if ("." in s and "," in s) else len(s)
        entier = s[:decimale].replace(".", "").replace(",", "")
        s = f"{entier}.{s[decimale + 1:] or '0'}"
    elif not _NOMBRE_SIMPLE.fullmatch(s):
        raise MontantIllisible(f"{nom} « {affiche} » n'est pas lisible. Écrivez par exemple {exemple}.")
    return Decimal(s.replace(",", ".")), affiche


def lire_montant_strict(raw, *, nom: str = "Le montant", maxi: Decimal = MONTANT_MAX) -> float:
    """Montant d'argent, ou ``MontantIllisible`` : jamais de zéro par défaut.

    Pourquoi : « 12o » ou « 1.255,50 » s'enregistraient à 0,00 € avec un
    message de réussite, et le bilan du financeur perdait la dépense. Ici une
    saisie qu'on ne sait pas lire est refusée, avec de quoi la corriger.

    La lecture est reproduite à l'identique dans ``static/js/montants.js``
    (contrôle avant envoi) ; un test vérifie que les deux concordent.
    """
    valeur, affiche = _lire_strict(raw, nom=nom, maxi=maxi, exemple="1255,50")
    if abs(valeur) <= maxi:  # au-delà, quantize peut lui-même échouer
        valeur = valeur.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if abs(valeur) > maxi:
        plafond = "un million d'euros" if maxi == MONTANT_MAX else f"{maxi:,.0f} €".replace(",", " ")
        raise MontantIllisible(f"{nom} « {affiche} » dépasse {plafond} : vérifiez la saisie.")
    return float(valeur) + 0.0  # « -0 » redevient 0


def lire_nombre_strict(raw, *, nom: str, mini=None, maxi=None, decimales: int | None = 2) -> float:
    """Nombre qui n'est pas de l'argent (ETP, part en %, objectif…), ou ``MontantIllisible``.

    Même lecture que les montants. Hors bornes, la saisie est refusée et non
    ramenée à la borne : « 35 » (des heures) devenait 2 ETP dans SENACS.
    """
    haut = Decimal(str(maxi)) if maxi is not None else NOMBRE_MAX
    valeur, affiche = _lire_strict(raw, nom=nom, maxi=haut, exemple="12,5")
    if (mini is not None and valeur < mini) or abs(valeur) > haut:
        if mini is None or maxi is None:
            attendu = f"ne peut pas être inférieur à {mini}" if mini is not None and valeur < mini else "est trop grand"
        else:
            attendu = f"doit être compris entre {mini} et {maxi}"
        raise MontantIllisible(f"{nom} « {affiche} » {attendu}.")
    nombre = float(valeur) + 0.0
    return round(nombre, decimales) if decimales is not None else nombre


class NombreNonFini(ValueError):
    """Une valeur NaN ou infinie allait être écrite en base."""


def _non_fini(valeur) -> bool:
    if isinstance(valeur, bool):
        return False
    if isinstance(valeur, float):
        return not math.isfinite(valeur)
    if isinstance(valeur, Decimal):
        return not valeur.is_finite()
    return False


def _refuser_non_finis(session, _flush_context, _instances):
    from sqlalchemy import Float, Numeric, inspect

    for obj in list(session.new) + list(session.dirty):
        try:
            etat = inspect(obj)
        except Exception:
            continue
        valeurs = etat.dict  # seulement ce qui est chargé ou modifié : aucun accès base
        for col in etat.mapper.columns:
            if not isinstance(col.type, (Float, Numeric)):
                continue
            try:
                attr = etat.mapper.get_property_by_column(col).key
            except Exception:
                continue
            if _non_fini(valeurs.get(attr)):
                raise NombreNonFini(
                    f"Valeur non numérique refusée pour {etat.mapper.class_.__name__}.{attr}"
                )


def installer_garde_nombres() -> None:
    """Refuse d'écrire NaN ou ±inf dans une colonne Float/Numeric (toutes sessions)."""
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    if not event.contains(Session, "before_flush", _refuser_non_finis):
        event.listen(Session, "before_flush", _refuser_non_finis)
