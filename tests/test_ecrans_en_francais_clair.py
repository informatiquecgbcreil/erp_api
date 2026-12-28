"""Des écrans parlaient encore la langue du développeur (codes bruts, anglais,
brouillons, tutoiement). On relit ici ce qui s'affiche vraiment."""
import re
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest

from app.extensions import db
from app.models import Depense, LigneBudget, Participant, Subvention

GABARITS = Path(__file__).resolve().parent.parent / "app" / "templates"


def _texte(page: str) -> str:
    corps = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", corps))


@pytest.mark.parametrize("url", ["/controle", "/setup-start", "/admin/debug_rbac", "/rbac-test"])
def test_pas_de_langage_de_developpeur(admin_client, url):
    reponse = admin_client.get(url)
    assert reponse.status_code == 200
    texte = _texte(reponse.get_data(as_text=True))
    for mot in ("soft delete", "Legacy", "Debug", "“safe”", "Retour dashboard", "Prochaine étape (quand", "blindage", "REFUS "):
        assert mot not in texte, (url, mot)


def test_le_type_de_public_est_ecrit_en_toutes_lettres(app, admin_client):
    with app.app_context():
        p = Participant(nom=f"Type{uuid4().hex[:8]}", prenom="Zoé", created_secteur="Familles", type_public="B")
        db.session.add(p)
        db.session.commit()
        pid = p.id
        url = next(str(r) for r in app.url_map.iter_rules() if r.endpoint == "activite.participant_edit")
    page = admin_client.get(re.sub(r"<[^>]*participant_id>", str(pid), url).replace("<secteur>", "Familles")).get_data(as_text=True)
    liste = page.split('id="participant-type-public"')[1].split("</select>")[0]
    assert re.findall(r">([^<>]+)</option>", liste) == ["Habitant", "Partenaire", "Bénévole", "Salarié", "Autre"]
    assert re.search(r'value="B" selected>Bénévole', liste)


def test_on_ne_tutoie_personne():
    fautes = [
        f"{g.relative_to(GABARITS)} : {m.group(0)}"
        for g in GABARITS.rglob("*.html")
        for m in re.finditer(r"\b(?:veux|peux|dois)-tu\b|\b(?:retire|clique|choisis)-(?:la|le|les)\b", g.read_text(encoding="utf-8"), re.I)
    ]
    assert not fautes


def test_l_export_des_depenses_oublie_les_supprimees(app, admin_client):
    jeton = uuid4().hex[:8]
    with app.app_context():
        sub = Subvention(nom=f"Sub {jeton}", secteur="Familles", annee_exercice=date.today().year)
        db.session.add(sub)
        db.session.flush()
        ligne = LigneBudget(subvention_id=sub.id, nature="charge", compte="60", libelle="Achats",
                            montant_base=100, montant_reel=100)
        db.session.add(ligne)
        db.session.flush()
        for nom, etat in (("vivante", False), ("ancienne", None), ("supprimee", True)):
            db.session.add(Depense(libelle=f"{nom} {jeton}", montant=10, ligne_budget_id=ligne.id, est_supprimee=etat))
        db.session.commit()
        # Les bases anciennes ont des dépenses sans réponse à cette question.
        db.session.execute(db.update(Depense).where(Depense.libelle == f"ancienne {jeton}").values(est_supprimee=None))
        db.session.commit()
    texte = admin_client.get("/export/depenses.csv").get_data(as_text=True)
    assert f"vivante {jeton}" in texte and f"ancienne {jeton}" in texte
    assert f"supprimee {jeton}" not in texte


def test_un_lien_abime_ne_casse_pas_les_statistiques(app):
    from app.statsimpact.engine import _entier_ou_rien, normalize_filters
    from app.models import User

    assert [_entier_ou_rien(v) for v in ("12", "", None, "None", "12abc")] == [12, None, None, None, None]
    with app.app_context():
        filtres = normalize_filters({"atelier_id": "12abc", "periode_id": "x"}, user=User(nom="X", email="x@example.org"))
        assert filtres.atelier_id is None and filtres.periode_id is None
