"""Les composants livrés aux centres ont-ils des failles connues ?

Le 2 janvier 2027, trois bibliothèques et deux moteurs livrés par
l'installateur avaient des failles publiées depuis des semaines, et rien ne le
signalait. Ce contrôle relit ce que l'installateur livre vraiment et interroge
les sources publiques :

- bibliothèques Python, JavaScript et Caddy : la base OSV (osv.dev) ;
- PostgreSQL : la dernière version corrective annoncée par postgresql.org ;
- Python : une version corrective plus récente, disponible pour Windows.

Il n'envoie que des noms de composants et leurs versions, déjà publics dans le
dépôt. ``.github/workflows/veille-failles.yml`` le lance chaque lundi et ouvre
un ticket s'il trouve quelque chose.

    python tools/veille_failles.py                 # affiche le résultat
    python tools/veille_failles.py --rapport r.md  # et l'écrit dans un fichier

Code de sortie : 0 rien à signaler, 1 quelque chose à corriger, 2 le contrôle
n'a pas pu aller au bout (une source ne répond pas : on ne conclut pas).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
OSV = "https://api.osv.dev/v1/query"
POSTGRESQL = "https://www.postgresql.org/versions.json"
PYTHON = "https://www.python.org/ftp/python/{v}/python-{v}-embed-amd64.zip"

#: Failles examinées et sans effet ici, avec la raison. Une entrée se retire
#: dès que la version corrigée est installée.
ACCEPTEES = {
    "CVE-2026-137940": "Pillow, fonctions de calcul ImageMath : l'application ne les appelle jamais.",
}


@dataclass(frozen=True)
class Composant:
    nom: str
    version: str
    #: Écosystème OSV, ou « postgresql » / « python » pour les deux moteurs.
    source: str


@dataclass(frozen=True)
class Alerte:
    composant: Composant
    references: tuple[str, ...]
    corrige_dans: str = ""


def composants(racine: Path = RACINE) -> list[Composant]:
    """Tout ce que l'installateur livre, lu dans les fichiers qui le construisent."""
    trouves = [Composant(nom, version, "PyPI") for nom, version in re.findall(
        r"^([A-Za-z0-9_.-]+)==(\S+)", (racine / "desktop/requirements-windows.lock").read_text(encoding="utf-8"), re.M)]
    construction = (racine / "desktop/build.py").read_text(encoding="utf-8")
    moteurs = (
        ("python", r'"python-([\d.]+)-embed', "python"),
        ("postgresql", r'"postgresql-([\d.]+)-windows', "postgresql"),
        ("github.com/caddyserver/caddy/v2", r'"caddy_([\d.]+)_windows', "Go"),
    )
    for nom, motif, source in moteurs:
        versions = sorted(set(re.findall(motif, construction)))
        if not versions:
            # Un fichier renommé rendrait le contrôle muet sans prévenir.
            raise ValueError(f"Version introuvable dans desktop/build.py : {nom}")
        trouves += [Composant(nom, version, source) for version in versions]
    paquets = json.loads((racine / "desktop/vendor-package-lock.json").read_text(encoding="utf-8"))["packages"]
    trouves += [Composant(chemin.removeprefix("node_modules/"), paquet["version"], "npm")
                for chemin, paquet in paquets.items() if chemin]
    leaflet = (racine / "app/static/vendor/leaflet/leaflet.js").read_text(encoding="utf-8")[:300]
    trouves.append(Composant("leaflet", re.search(r"Leaflet ([\d.]+)", leaflet)[1], "npm"))
    return trouves


def telecharger(url: str, donnees: dict | None = None) -> bytes:
    corps = json.dumps(donnees).encode() if donnees is not None else None
    demande = urllib.request.Request(url, data=corps, headers={"Content-Type": "application/json"} if corps else {})
    with urllib.request.urlopen(demande, timeout=30) as reponse:
        return reponse.read()


def existe(url: str) -> bool:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30):
            return True
    except urllib.error.HTTPError as erreur:
        if erreur.code == 404:
            return False
        raise


def _ordre(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version))


def _osv(c: Composant, lire) -> list[Alerte]:
    """Une alerte par composant : la version qui corrige tout ce qui peut l'être."""
    reponse = json.loads(lire(OSV, {"version": c.version, "package": {"name": c.nom, "ecosystem": c.source}}))
    references, corrections = set(), set()
    for faille in reponse.get("vulns", []):
        noms = {faille["id"], *faille.get("aliases", [])}
        if faille.get("withdrawn") or noms & ACCEPTEES.keys():
            continue
        references.add(min((n for n in noms if n.startswith("CVE-")), default=faille["id"]))
        suivantes = [e["fixed"] for a in faille.get("affected", []) if a.get("package", {}).get("name", "").lower() == c.nom.lower()
                     for r in a.get("ranges", []) if r.get("type") != "GIT" for e in r.get("events", [])
                     if "fixed" in e and _ordre(e["fixed"]) > _ordre(c.version)]
        if suivantes:
            corrections.add(min(suivantes, key=_ordre))
    if not references:
        return []
    return [Alerte(c, tuple(sorted(references)), max(corrections, key=_ordre, default=""))]


def _postgresql(c: Composant, lire) -> list[Alerte]:
    majeure, mineure = c.version.split(".")
    for ligne in json.loads(lire(POSTGRESQL)):
        if ligne["major"] == majeure:
            if not ligne["supported"]:
                return [Alerte(c, ("version abandonnée par PostgreSQL",))]
            if int(ligne["latestMinor"]) > int(mineure):
                return [Alerte(c, ("mise à jour corrective publiée",), f"{majeure}.{ligne['latestMinor']}")]
            return []
    raise ValueError(f"PostgreSQL {majeure} absent de la liste officielle")


def _python(c: Composant, disponible) -> list[Alerte]:
    branche, _, corrective = c.version.rpartition(".")
    # Certaines versions correctives ne sortent pas pour Windows : on ne
    # signale que ce que l'installateur pourrait vraiment livrer.
    suivantes = [v for v in (f"{branche}.{n}" for n in range(int(corrective) + 1, int(corrective) + 6))
                 if disponible(PYTHON.format(v=v))]
    return [Alerte(c, ("mise à jour corrective publiée",), suivantes[-1])] if suivantes else []


def chercher(liste: list[Composant], lire=telecharger, disponible=existe) -> list[Alerte]:
    alertes = []
    for c in liste:
        if c.source == "postgresql":
            alertes += _postgresql(c, lire)
        elif c.source == "python":
            alertes += _python(c, disponible)
        else:
            alertes += _osv(c, lire)
    return alertes


def rapport(alertes: list[Alerte], nombre: int) -> str:
    if not alertes:
        return f"Aucune faille connue dans les {nombre} composants livrés.\n"
    lignes = [
        "Des composants livrés par l'installateur ont une faille connue ou un correctif disponible.",
        "", "| Composant | Version livrée | Passer à | Références |", "|---|---|---|---|",
    ]
    for a in alertes:
        refs = ", ".join(a.references[:5]) + (f" et {len(a.references) - 5} autres" if len(a.references) > 5 else "")
        lignes.append(f"| {a.composant.nom} | {a.composant.version} | {a.corrige_dans or 'pas encore corrigé'} | {refs} |")
    lignes += [
        "", "**Que faire ?** Demander la mise à jour de ces composants sur une branche, laisser passer les tests "
        "et la construction de l'installateur, puis livrer la nouvelle version aux centres.",
        "", "Une faille examinée et sans effet pour l'application se note, avec sa raison, dans "
        "`ACCEPTEES` (`tools/veille_failles.py`).",
    ]
    return "\n".join(lignes) + "\n"


def main(argv=None) -> int:
    options = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    options.add_argument("--rapport", type=Path)
    args = options.parse_args(argv)
    try:
        liste = composants()
        alertes = chercher(liste)
    except (OSError, ValueError, KeyError, TypeError) as erreur:
        print(f"Contrôle interrompu, aucune conclusion : {type(erreur).__name__} : {erreur}", file=sys.stderr)
        return 2
    texte = rapport(alertes, len(liste))
    print(texte)
    if args.rapport:
        args.rapport.write_text(texte, encoding="utf-8")
    return 1 if alertes else 0


if __name__ == "__main__":
    sys.exit(main())
