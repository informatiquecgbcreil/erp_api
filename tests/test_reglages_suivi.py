"""Vue d'ensemble, sauvegardes, messages et historique dans la nouvelle interface."""
import ast
import datetime as dt
import re
import uuid
from pathlib import Path

import pytest
from test_nouvelle_interface import _client_droits, _entrees, _essayer, _liens, _texte, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_finances import _lire, _vu
from test_verrou_comptes import _compte

pytestmark = pytest.mark.usefixtures("comptes_fermes_ensuite")
APP = Path(__file__).resolve().parents[1] / "app"


@pytest.fixture(scope="module")
def direction(app):
    return _essayer(app, "direction")[0]


# --------------------------------------------------------- l'historique dit tout

def _codes_du_journal():
    """Chaque code passé à journaliser(…) dans l'application, sans l'exécuter."""
    codes = {}
    for f in APP.rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call) or getattr(n.func, "id", getattr(n.func, "attr", "")) not in ("journaliser", "_journaliser", "tracer", "_tracer"):
                continue
            for a in n.args[:1]:
                for c in ast.walk(a):
                    if isinstance(c, ast.Constant) and isinstance(c.value, str) and re.fullmatch(r"[a-z_]+\.[a-z_]+", c.value):
                        codes[c.value] = f"{f.name}:{n.lineno}"
    return codes


def test_chaque_geste_note_a_sa_phrase():
    from app.services.journal_phrases import PHRASES
    codes = _codes_du_journal()
    assert len(codes) > 60, "la recherche des codes ne trouve plus rien"
    oublies = {c: ou for c, ou in codes.items() if c not in PHRASES}
    assert not oublies, f"À écrire dans journal_phrases.py : {oublies}"


def test_l_historique_se_lit_en_phrases_et_se_filtre(app, direction):
    from app.extensions import db
    from app.models import User
    uid, email = _compte(app, "animateur")
    with app.app_context():
        nom = f"Zora {uuid.uuid4().hex[:6]}"
        db.session.get(User, uid).nom = nom
        db.session.commit()
    direction.post(f"/reglages/comptes/{uid}/fermer")
    page = _vu(_lire(direction.get("/admin/journal")))
    assert f"a fermé l'accès de {nom}" in page and "Aujourd'hui" in page and "user.disable" not in page
    assert nom in _vu(_lire(direction.get(f"/admin/journal?theme=acces&q={nom.split()[1]}")))
    assert f"l'accès de {nom}" not in _vu(_lire(direction.get("/admin/journal?theme=argent")))
    assert "Rien ne correspond." in _vu(_lire(direction.get("/admin/journal?q=introuvablexyz")))


def test_une_fiche_de_participant_n_est_jamais_nommee(app, direction):
    from app.extensions import db
    from app.models import AuditLog, Participant
    with app.app_context():
        p = Participant(nom=f"Secret{uuid.uuid4().hex[:6]}", prenom="Aïcha", created_secteur="Numérique")
        db.session.add(p)
        db.session.flush()
        db.session.add(AuditLog(action="participant.edit", cible=f"participant#{p.id}", user_email="admin@example.org"))
        db.session.commit()
        nom, pid = p.nom, p.id
    page = _vu(_lire(direction.get("/admin/journal?theme=fiches")))
    assert nom not in page and str(pid) in page


def test_l_ancien_filtre_par_code_ouvre_l_ecran_complet(direction):
    page = _lire(direction.get("/admin/journal?action=user.disable"))
    assert "ni-reglages" not in page and "Journal d'audit" in page
    assert '<input type="hidden" name="vue" value="complete">' in _lire(direction.get("/admin/journal?vue=complete"))


# ------------------------------------------------------------- sauvegardes

@pytest.fixture()
def copies(app, tmp_path, monkeypatch):
    """Deux copies complètes dans un dossier à part, dont une d'il y a dix jours."""
    import os

    from app.services import sauvegarde
    monkeypatch.setattr(sauvegarde, "dossier_sauvegardes", lambda: tmp_path)
    noms = []
    for n, jours in enumerate((0, 10)):
        base = f"centre_{n}_{uuid.uuid4().hex[:6]}"
        for fin in (".db", "_uploads.zip"):
            f = tmp_path / (base + fin)
            f.write_bytes(b"copie")
            quand = (dt.datetime.now() - dt.timedelta(days=jours)).timestamp()
            os.utime(f, (quand, quand))
        noms.append(base)
    return noms


def test_revenir_en_arriere_dit_ce_qui_sera_perdu_et_demande_le_mot(app, direction, copies, monkeypatch):
    from app.extensions import db
    from app.models import Participant
    from app.services import sauvegarde
    faits = []
    monkeypatch.setattr(sauvegarde, "restaurer_lot", lambda base: faits.append(base) or {"securite": "avant"})
    with app.app_context():
        db.session.add(Participant(nom=f"Neuf{uuid.uuid4().hex[:6]}", prenom="Ali", created_secteur="Numérique"))
        db.session.commit()
    page = _vu(_lire(direction.get("/admin/sauvegardes")))
    assert "Les trois endroits" in page and "Quel jour ?" in page
    page = _vu(_lire(direction.get(f"/admin/sauvegardes?revenir={copies[1]}")))
    assert "Tout le centre revient au" in page and re.search(r"Seront effacés : .*nouvelles? fiches?", page)
    page = _vu(_lire(direction.post("/reglages/sauvegardes/revenir", data={"base": copies[1], "mot": "oui"}), 400))
    assert "Écrivez REVENIR pour confirmer. Rien n'a changé." in page and faits == []
    assert direction.post("/reglages/sauvegardes/revenir", data={"base": copies[1], "mot": " revenir "}).status_code == 302
    assert faits == [copies[1]]


def test_une_copie_recente_ne_promet_pas_de_tout_perdre(direction, copies, app):
    page = _vu(_lire(direction.get(f"/admin/sauvegardes?revenir={copies[0]}")))
    assert "Écrivez REVENIR" in page and "sera effacé" in page or "Seront effacés" in page


def test_la_copie_hors_du_centre_manque(direction, copies):
    page = _lire(direction.get("/admin/sauvegardes"))
    assert "Il manque la copie sur un autre disque" in _vu(page) and "vue=complete" in page


def test_pendant_une_restauration_inachevee_l_ecran_de_reparation_reste(direction, monkeypatch):
    from app.services import sauvegarde
    monkeypatch.setattr(sauvegarde, "restauration_inachevee", lambda *a, **k: {"lot": "x", "etat": "en cours", "securite": "y"})
    page = direction.get("/admin/sauvegardes").get_data(as_text=True)
    assert "ni-reglages" not in page


# ---------------------------------------------------------------- messages

@pytest.fixture()
def alertes(app):
    from app.extensions import db
    from app.models import NotificationReglage
    champs = ("actif", "destinataires", "frequence", "seuil_jours")
    with app.app_context():
        avant = {r.code: {c: getattr(r, c) for c in champs} for r in NotificationReglage.query.all()}
    yield
    with app.app_context():
        for r in NotificationReglage.query.all():
            if r.code in avant:
                for c, v in avant[r.code].items():
                    setattr(r, c, v)
            else:
                db.session.delete(r)
        db.session.commit()


def _alerte(app, code):
    from app.services.notifications import reglages_effectifs
    with app.app_context():
        return next(r for r in reglages_effectifs() if r["code"] == code)


def test_cocher_quelqu_un_suffit_a_le_prevenir(app, direction, alertes):
    _, email = _compte(app, "accueil")
    seuil = _alerte(app, "impayes")["seuil_jours"]
    direction.post("/reglages/messages", data={"la_impayes": "1", "qui_impayes": [email], "autres_impayes": "Tresorier@ex.org", "quand_impayes": "hebdomadaire"})
    r = _alerte(app, "impayes")
    assert r["actif"] and email in r["destinataires"] and "tresorier@ex.org" in r["destinataires"].lower()
    assert r["frequence"] == "hebdomadaire" and r["seuil_jours"] == seuil
    page = _lire(direction.get("/admin/notifications"))
    assert "les adhésions à régler (le lundi)" in _vu(page) and f'value="{email}" checked' in page


def test_decocher_tout_le_monde_eteint_sans_oublier(app, direction, alertes):
    _, email = _compte(app, "accueil")
    direction.post("/reglages/messages", data={"la_rappels": "1", "qui_rappels": [email], "quand_rappels": "quotidien"})
    direction.post("/reglages/messages", data={"la_rappels": "1", "quand_rappels": "quotidien"})
    r = _alerte(app, "rappels")
    assert not r["actif"] and email in r["destinataires"]


def test_une_alerte_absente_du_formulaire_ne_bouge_pas(app, direction, alertes):
    _, email = _compte(app, "accueil")
    direction.post("/reglages/messages", data={"la_rappels": "1", "qui_rappels": [email], "quand_rappels": "quotidien"})
    direction.post("/reglages/messages", data={"la_impayes": "1"})
    assert _alerte(app, "rappels")["actif"]


# ------------------------------------------------------- la vue d'ensemble

def test_la_vue_d_ensemble_ne_montre_que_ce_qui_s_ouvre(app, direction):
    page = _lire(direction.get("/reglages"))
    assert "Que voulez-vous faire ?" in _vu(page) and "Où en est le centre" in _vu(page)
    for client in (direction, _client_droits(app, "admin:users"), _essayer(app, "admin_tech")[0]):
        corps = _texte(client.get("/reglages")).split('class="ni-page')[1].split("</main>")[0]
        for url in _liens(corps):
            assert client.get(url, follow_redirects=True).status_code == 200, url


def test_reglages_reserves(app):
    assert _essayer(app, "animateur")[0].get("/reglages").status_code == 403
    page = _lire(_client_droits(app, "admin:users").get("/reglages"))
    assert "Ouvrir un accès" in page and "Où en est le centre" not in _vu(page) and "Changer le nom ou le logo" not in page


def test_le_menu_reglages_mene_a_la_vue_d_ensemble(direction):
    page = _texte(direction.get("/reglages"))
    assert "Réglages" in _entrees(page) and re.search(r'<a href="/reglages"[^>]*aria-current', page)
    # On reste dans « Réglages » sur chacun des écrans.
    for url in ("/admin/users", "/admin/droits", "/admin/instance", "/admin/sauvegardes", "/admin/notifications", "/admin/journal"):
        page = _texte(direction.get(url))
        assert re.search(r'<a href="/reglages"[^>]*aria-current', page), url
        assert page.count('class="ni-aide') >= 1, f"pas de fiche d'aide sur {url}"


def test_les_vacances_oubliees_se_voient(app, direction):
    from app.extensions import db
    from app.models import InstanceSettings
    with app.app_context():
        ligne = InstanceSettings.query.first() or InstanceSettings()
        db.session.add(ligne)
        avant, ligne.vacances_scolaires_json = ligne.vacances_scolaires_json, None
        db.session.commit()
    try:
        assert "ne sont pas notées." in _vu(_lire(direction.get("/reglages")))
    finally:
        with app.app_context():
            InstanceSettings.query.first().vacances_scolaires_json = avant
            db.session.commit()
