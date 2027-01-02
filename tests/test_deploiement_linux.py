"""Le déploiement Linux fourni doit marcher tel quel.

Joué sur un Ubuntu 24.04 vierge, rien ne passait : l'application voulait créer
« /opt/data », nginx refusait son fichier, la sauvegarde planifiée écrivait dans
un journal interdit et ne se lançait donc jamais, et la restauration cherchait
les sauvegardes un dossier trop haut.
"""
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).parents[1]
LINUX = RACINE / "deploy/linux"
GUIDE = (RACINE / "docs/GUIDE-LINUX.md").read_text("utf-8")
MODELE = (LINUX / "app-gestion.env").read_text("utf-8")


def _reglages(texte):
    return dict(ligne.split("=", 1) for ligne in texte.splitlines() if "=" in ligne and not ligne.startswith("#"))


def _python(code, **env):
    propre = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "TEMP", "TMP")}
    return subprocess.run([sys.executable, "-c", code], cwd=RACINE, env={**propre, **env, "PYTHONIOENCODING": "utf-8"},
                          capture_output=True, text=True, encoding="utf-8", timeout=60)


def test_le_programme_n_ecrit_rien_a_cote_de_son_dossier(tmp_path):
    """Sous /opt, le dossier d'à côté appartient à root : l'application ne démarrait pas."""
    import shutil
    programme = tmp_path / "opt" / "app-gestion"
    programme.mkdir(parents=True)
    shutil.copy(RACINE / "config.py", programme)
    code = f"import sys; sys.path.insert(0, {str(programme)!r}); import config"
    r = _python(code, MCS_INSTANCE_DIR=str(tmp_path / "instance"))
    assert r.returncode == 0, r.stderr
    assert [d.name for d in (tmp_path / "opt").iterdir()] == ["app-gestion"]
    r = _python(code, MCS_INSTANCE_DIR=str(tmp_path / "instance"), APP_DATA_DIR=str(tmp_path / "donnees"))
    assert r.returncode == 0 and (tmp_path / "donnees").is_dir()


def test_la_restauration_cherche_les_sauvegardes_au_meme_endroit(app, monkeypatch, tmp_path):
    """tools/restore_instance.py monte une application réduite, dont la racine est
    le dossier courant : même dossier de sauvegardes que l'application complète."""
    from flask import Flask
    from app.services.sauvegarde import dossier_sauvegardes
    monkeypatch.setitem(app.config, "BACKUP_DIR", None)
    monkeypatch.chdir(tmp_path)
    with app.app_context():
        attendu = dossier_sauvegardes()
    with Flask("restore-offline").app_context():
        assert dossier_sauvegardes() == attendu == RACINE / "backups"


def test_le_modele_de_reglages_evite_les_pieges_connus():
    r = _reglages(MODELE)
    assert r["ERP_ENV"] == "production" and r["ERP_HOST"] == "127.0.0.1"
    assert r["ERP_TRUSTED_PROXY"] == "127.0.0.1", "sinon trente erreurs sur un poste bloquent tout le centre"
    for cle in ("APP_DATA_DIR", "APP_UPLOAD_DIR", "MCS_INSTANCE_DIR", "MCS_BACKUP_DIR"):
        assert r[cle].startswith("/var/lib/app-gestion"), cle
    # Aucune valeur secrète livrée, et le guide remplit chaque chevron.
    chevrons = set(re.findall(r"<[^>\s]+>", "\n".join(f"{k}={v}" for k, v in r.items())))
    assert chevrons == {"<clé>", "<mot-de-passe>", "<nom-du-serveur>"}
    assert all(f"s|{c}|" in GUIDE for c in chevrons)


def test_les_reglages_du_modele_sont_tous_lus_par_l_application():
    code = "\n".join(f.read_text("utf-8") for f in [RACINE / "config.py", RACINE / "run_waitress.py",
                                                    *(RACINE / "app").rglob("*.py")])
    assert [cle for cle in _reglages(MODELE) if f'"{cle}"' not in code] == []


@pytest.mark.parametrize("retire, mot", [
    ("ERP_TRUSTED_PROXY", "même adresse"), ("APP_DATA_DIR", "registres"), ("BACKUP_OFFSITE_DIRS", "machine qu'elles protègent")])
def test_le_controle_previent_de_ce_qui_manque(tmp_path, retire, mot):
    complet = {"ERP_ENV": "production", "SECRET_KEY": "x" * 40, "ERP_PUBLIC_BASE_URL": "https://gestion.exemple",
               "ERP_TRUSTED_PROXY": "127.0.0.1", "APP_DATA_DIR": str(tmp_path / "d"), "APP_UPLOAD_DIR": str(tmp_path / "u"),
               "MCS_INSTANCE_DIR": str(tmp_path / "i"), "BACKUP_OFFSITE_DIRS": str(tmp_path),
               "DATABASE_URL": "postgresql://a:b@127.0.0.1/c"}
    code = "import runpy; runpy.run_path('tools/preflight_deploy.py', run_name='__main__')"
    # Vide et non absent : un .env de développement ne doit pas le remplir.
    r = _python(code, **{**complet, retire: ""})
    assert r.returncode == 0 and mot in r.stdout, r.stdout + r.stderr
    assert mot not in _python(code, **complet).stdout


def test_nginx_accepte_le_fichier_fourni():
    """« http2 on; » n'existe pas avant nginx 1.25 : Ubuntu 24.04 livre la 1.24."""
    conf = "\n".join(l for l in (LINUX / "nginx/app-gestion.conf").read_text("utf-8").splitlines() if not l.strip().startswith("#"))
    assert "http2" not in conf and conf.count("server_name app-gestion.example.org;") == 2
    assert "X-Forwarded-For" in conf and "proxy_pass http://127.0.0.1:8000;" in conf


def test_la_sauvegarde_de_la_nuit():
    unites = LINUX / "systemd"
    service = (unites / "app-gestion-sauvegarde.service").read_text("utf-8")
    minuteur = (unites / "app-gestion-sauvegarde.timer").read_text("utf-8")
    script = re.search(r"^ExecStart=\S+ (\S+)$", service, re.M).group(1)
    assert (RACINE / script).is_file()
    assert "Persistent=true" in minuteur, "serveur éteint la nuit : la sauvegarde doit se rattraper"
    for texte in (service, (unites / "app-gestion.service").read_text("utf-8")):
        assert "UMask=0077" in texte and "User=appgestion" in texte
    assert "app-gestion-sauvegarde.timer" in GUIDE


def test_le_guide_ne_cite_que_des_fichiers_qui_existent():
    for chemin in set(re.findall(r"(?:deploy/linux|tools)/[\w./-]+", GUIDE)):
        assert (RACINE / chemin).exists() or list(RACINE.glob(chemin + "*")), chemin


@pytest.mark.skipif(os.name == "nt" or not (RACINE / ".git").exists(), reason="droits de fichier Unix")
def test_le_script_de_demarrage_se_lance():
    assert (RACINE / "start_linux.sh").stat().st_mode & stat.S_IXUSR
