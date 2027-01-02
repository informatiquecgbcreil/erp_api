"""Les composants livrés aux centres : versions cohérentes, veille des failles.

Aucun appel réseau : les sources publiques sont remplacées par des réponses
fabriquées, au format de osv.dev et de postgresql.org.
"""
import base64
import io
import json
import re
from pathlib import Path

import pytest

from tools import veille_failles as veille

RACINE = Path(__file__).resolve().parents[1]


def _versions(chemin):
    return {nom.lower().replace("_", "-"): version for nom, version in re.findall(
        r"^([A-Za-z0-9_.-]+)(?:\[\w+\])?==(\S+)", (RACINE / chemin).read_text(encoding="utf-8"), re.M)}


def test_les_tests_portent_sur_les_versions_livrees():
    """Une bibliothèque corrigée d'un seul côté : testée ici, pas chez les centres (ou l'inverse)."""
    livrees = _versions("desktop/requirements-windows.lock")
    demandees = _versions("requirements.txt")
    assert demandees and {n: livrees.get(n) for n in demandees} == demandees
    fabrication = (RACINE / ".github/workflows/windows-installer.yml").read_text(encoding="utf-8")
    assert f"Pillow=={livrees['pillow']}" in fabrication


def test_la_veille_couvre_tout_ce_qui_est_livre():
    liste = veille.composants()
    noms = {c.nom.lower() for c in liste}
    assert {"flask", "pillow", "python", "postgresql", "github.com/caddyserver/caddy/v2",
            "bootstrap", "chart.js", "leaflet"} <= noms
    # L'installateur embarque deux générations de PostgreSQL : les deux comptent.
    assert len([c for c in liste if c.source == "postgresql"]) == 2
    assert all(re.match(r"\d", c.version) for c in liste)


def _osv(*failles):
    return lambda url, donnees=None: json.dumps({"vulns": list(failles)}).encode()


def _faille(ident, *corrigees, alias=(), nom="exemple", **plus):
    return {"id": ident, "aliases": list(alias), "affected": [
        {"package": {"name": nom}, "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": v}]}]}
        for v in corrigees], **plus}


EXEMPLE = veille.Composant("exemple", "1.9.0", "PyPI")


def test_la_version_proposee_corrige_toutes_les_failles():
    # 1.10 est plus récent que 1.9 (et non l'inverse, comme en ordre alphabétique) ;
    # la branche 0.8 corrigée ne concerne pas la version livrée.
    lire = _osv(_faille("GHSA-a", "0.8.3", "1.9.2", alias=["CVE-1-1"]), _faille("PYSEC-b", "1.10.0"))
    [alerte] = veille.chercher([EXEMPLE], lire=lire)
    assert alerte.corrige_dans == "1.10.0"
    assert alerte.references == ("CVE-1-1", "PYSEC-b")


def test_faille_sans_correctif_signalee_quand_meme():
    [alerte] = veille.chercher([EXEMPLE], lire=_osv(_faille("GHSA-a")))
    assert alerte.corrige_dans == ""
    assert "pas encore corrigé" in veille.rapport([alerte], 1)


def test_faille_examinee_ou_retiree_ignoree(monkeypatch):
    monkeypatch.setattr(veille, "ACCEPTEES", {"CVE-1-1": "sans effet"})
    lire = _osv(_faille("GHSA-a", "2.0", alias=["CVE-1-1"]), _faille("GHSA-b", "2.0", withdrawn="2026-12-01"))
    assert veille.chercher([EXEMPLE], lire=lire) == []


@pytest.mark.parametrize("version, attendu", [("18.6", "18.7"), ("18.7", None)])
def test_postgresql_compare_a_la_derniere_corrective(version, attendu):
    lire = lambda url, donnees=None: json.dumps(
        [{"major": "18", "latestMinor": "7", "supported": True}]).encode()
    alertes = veille.chercher([veille.Composant("postgresql", version, "postgresql")], lire=lire)
    assert [a.corrige_dans for a in alertes] == ([attendu] if attendu else [])


def test_postgresql_abandonne_signale():
    lire = lambda url, donnees=None: json.dumps(
        [{"major": "18", "latestMinor": "7", "supported": False}]).encode()
    assert len(veille.chercher([veille.Composant("postgresql", "18.7", "postgresql")], lire=lire)) == 1


def test_python_ne_propose_que_ce_qui_existe_pour_windows():
    """3.13.18 n'est sorti qu'en code source : l'installateur ne pourrait pas le livrer."""
    python = [veille.Composant("python", "3.13.15", "python")]
    disponible = lambda url: "3.13.16" in url or "3.13.17" in url
    assert veille.chercher(python, disponible=disponible)[0].corrige_dans == "3.13.17"
    assert veille.chercher(python, disponible=lambda url: False) == []


@pytest.mark.parametrize("situation, code", [("rien", 0), ("faille", 1), ("panne", 2)])
def test_une_source_muette_ne_veut_pas_dire_tout_va_bien(monkeypatch, tmp_path, situation, code):
    def chercher(liste):
        if situation == "panne":
            raise OSError("source injoignable")
        return [veille.Alerte(EXEMPLE, ("CVE-1-1",), "2.0")] if situation == "faille" else []

    monkeypatch.setattr(veille, "chercher", chercher)
    rapport = tmp_path / "rapport.md"
    assert veille.main(["--rapport", str(rapport)]) == code
    assert rapport.exists() is (situation != "panne")


def test_signature_seul_le_lecteur_png_est_essaye(tmp_path, monkeypatch):
    """Un fichier d'un autre format n'atteint jamais le lecteur de ce format.

    Le kiosque reçoit des images de visiteurs : les failles de Pillow se
    trouvent presque toutes dans ses lecteurs TIFF, BMP et autres.
    """
    from PIL import Image

    from app.services.signatures import save_signature

    Image.init()
    essayes = []
    for nom, (fabrique, accepte) in list(Image.OPEN.items()):
        if nom != "PNG":
            monkeypatch.setitem(Image.OPEN, nom, (
                lambda *a, _n=nom, _f=fabrique: (essayes.append(_n), _f(*a))[1], accepte))
    tampon = io.BytesIO()
    Image.new("RGB", (40, 20)).save(tampon, "BMP")
    donnees = "data:image/png;base64," + base64.b64encode(tampon.getvalue()).decode()
    with pytest.raises(ValueError):
        save_signature(donnees, tmp_path, "essai")
    assert essayes == []
