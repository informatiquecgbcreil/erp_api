"""La documentation et l'aide ne citent que ce qui existe encore.

L'aide intégrée envoyait vers un vieux script d'installation qui refuse de
démarrer, et le README vers une commande d'import qui échouait.
"""
import re
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).parents[1]


@pytest.mark.parametrize("document", ["README.md", "docs/PASSATION.md", "docs/GUIDE-LINUX.md", "app/aide/contenu.py"])
def test_les_fichiers_cites_existent(document):
    texte = (RACINE / document).read_text("utf-8")
    cites = set(re.findall(r"(?<![\w/])((?:docs|tools|desktop|deploy|installation|data|app|tests)/[\w./-]+\.\w+)", texte))
    assert cites, document
    assert sorted(c for c in cites if not (RACINE / c).exists()) == []


def test_l_aide_decrit_l_installateur_actuel():
    from app.aide.contenu import NOTICE
    installation = str(next(c for c in NOTICE if c["id"] == "installation"))
    assert "Installer.ps1" not in installation and "PowerShell" not in installation
    assert "Setup-x64.exe" in installation and "docs/GUIDE-LINUX.md" in installation


@pytest.mark.parametrize("outil", ["import_skills_csv.py", "verify_backup.py", "backup_instance.py", "restore_instance.py"])
def test_les_outils_se_lancent_depuis_n_importe_ou(outil, tmp_path):
    r = subprocess.run([sys.executable, str(RACINE / "tools" / outil), "--help"], cwd=tmp_path,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
    assert r.returncode == 0, r.stderr[-800:]
