"""« Le centre » : chaque bloc s'enregistre seul, et les vacances se relisent avant de se garder."""
import io
import json
import uuid
from datetime import date

import pytest
from test_nouvelle_interface import _client_droits, _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_finances import _lire, _vu

pytestmark = pytest.mark.usefixtures("comptes_fermes_ensuite")
COLONNES = ("organization_name", "organization_logo_path", "territoire_ville", "territoire_code_postal", "territoire_qpv_suivis",
            "vacances_scolaires_json", "vacances_zone", "enabled_modules_json", "smtp_host", "smtp_sender")


@pytest.fixture(scope="module")
def direction(app):
    return _essayer(app, "direction")[0]


@pytest.fixture(autouse=True)
def centre(app):
    """Rend au centre ses réglages : les autres tests lisent les mêmes."""
    from app.extensions import db
    from app.models import InstanceSettings
    with app.app_context():
        ligne = InstanceSettings.query.first()
        neuve = ligne is None
        if neuve:
            ligne = InstanceSettings()
            db.session.add(ligne)
            db.session.commit()
        avant = {c: getattr(ligne, c) for c in COLONNES}
    yield
    with app.app_context():
        ligne = InstanceSettings.query.first()
        for c, v in avant.items():
            setattr(ligne, c, v)
        db.session.commit()


def _r(app, *champs):
    from app.models import InstanceSettings
    with app.app_context():
        ligne = InstanceSettings.query.first()
        return tuple(getattr(ligne, c) for c in champs)


def _poser(app, **valeurs):
    from app.extensions import db
    from app.models import InstanceSettings
    with app.app_context():
        for c, v in valeurs.items():
            setattr(InstanceSettings.query.first(), c, v)
        db.session.commit()


def _annee():
    from app.services.vacances_officielles import annee_scolaire
    return annee_scolaire()


# ------------------------------------------------------------- nom et logo

def test_enregistrer_le_nom_ne_touche_ni_la_messagerie_ni_les_quartiers(app, direction, monkeypatch):
    monkeypatch.setattr("app.services.territoire.localiser_ville", lambda *a, **k: None, raising=False)
    _poser(app, smtp_host="smtp.ex.org", smtp_sender="centre@ex.org", territoire_qpv_suivis='["QN00000A"]')
    ville, cp = _r(app, "territoire_ville", "territoire_code_postal")
    r = direction.post("/reglages/centre/identite", data={"nom": "Centre des Lilas", "ville": ville or "", "code_postal": cp or ""})
    assert r.status_code == 302
    assert _r(app, "organization_name", "smtp_host", "smtp_sender", "territoire_qpv_suivis") == (
        "Centre des Lilas", "smtp.ex.org", "centre@ex.org", '["QN00000A"]')
    assert 'data-ni-colle="nom">Centre des Lilas<' in _lire(direction.get("/admin/instance"))


@pytest.mark.parametrize("donnees,phrase", [
    ({"nom": "", "ville": "X", "code_postal": ""}, "Indiquez le nom du centre."),
    ({"nom": "Les Lilas", "ville": "X", "code_postal": "601"}, "Le code postal a cinq chiffres."),
    ({"nom": "Les Lilas", "ville": "", "code_postal": "", "organization_logo": (io.BytesIO(b"x"), "logo.exe")}, "Le logo doit être une image")])
def test_une_erreur_n_enregistre_rien(app, direction, donnees, phrase):
    avant = _r(app, *COLONNES)
    page = _lire(direction.post("/reglages/centre/identite", data=donnees, content_type="multipart/form-data"), 400)
    assert phrase in _vu(page) and "Rien n'a été enregistré." in _vu(page) and _r(app, *COLONNES) == avant


# --------------------------------------------------------------- vacances

@pytest.fixture()
def officielles(monkeypatch):
    """La réponse du ministère, sans aller la chercher : les tests ne sortent pas sur Internet."""
    from app.services import veille_financements
    a, demandes = _annee(), []
    lignes = [{"description": "Vacances de la Toussaint", "population": "-", "start_date": f"{a}-10-16T22:00:00+00:00", "end_date": f"{a}-11-01T23:00:00+00:00"},
              {"description": "Vacances de Noël", "population": "Élèves", "start_date": f"{a}-12-18T23:00:00+00:00", "end_date": f"{a + 1}-01-03T23:00:00+00:00"},
              {"description": "Prérentrée", "population": "Enseignants", "start_date": f"{a}-08-30T22:00:00+00:00", "end_date": f"{a}-08-31T22:00:00+00:00"}]

    def faux(adresse, *a, **k):
        demandes.append(adresse)
        return json.dumps({"results": lignes}).encode()
    monkeypatch.setattr(veille_financements, "_telecharger", faux)
    return demandes


def test_les_dates_officielles_se_relisent_puis_se_gardent(app, direction, officielles):
    a = _annee()
    _poser(app, vacances_scolaires_json=json.dumps([{"nom": "Été", "du": f"{a - 1}-07-10", "au": f"{a - 1}-08-31"},
                                                    {"nom": "Faux", "du": f"{a}-11-03", "au": f"{a}-11-04"}]))
    page = _lire(direction.post("/reglages/centre/vacances/chercher", data={"annee": a, "zone": "Zone B"}))
    assert "Voici les dates officielles" in _vu(page) and "Rien n'est encore enregistré." in _vu(page)
    # La reprise du lundi n'est pas un jour de vacances.
    assert f'value="{a}-10-17"' in page and f'value="{a}-11-01"' in page and "Prérentrée" not in page
    assert "Faux" in _r(app, "vacances_scolaires_json")[0]
    r = direction.post("/reglages/centre/vacances/garder", data={
        "annee": a, "zone": "Zone B", "garder": ["0"], "vacances_nom": ["Toussaint", "Noël"],
        "vacances_du": [f"{a}-10-17", f"{a}-12-19"], "vacances_au": [f"{a}-11-01", f"{a + 1}-01-03"]})
    assert r.status_code == 302
    texte, zone = _r(app, "vacances_scolaires_json", "vacances_zone")
    # L'année d'avant reste, l'année choisie est remplacée, la ligne décochée est laissée.
    assert [p["nom"] for p in json.loads(texte)] == ["Été", "Toussaint"] and zone == "Zone B"


def test_rien_sur_le_centre_ne_part_avec_la_demande(app, direction, officielles):
    _poser(app, organization_name="Centre Secret", territoire_ville="Villeneuve-Test")
    direction.post("/reglages/centre/vacances/chercher", data={"annee": _annee(), "zone": "Zone A"})
    assert len(officielles) == 1 and officielles[0].startswith("https://data.education.gouv.fr/")
    assert "Secret" not in officielles[0] and "Villeneuve" not in officielles[0]


def test_sans_internet_on_note_a_la_main(app, direction, monkeypatch):
    from app.services import veille_financements

    def panne(*a, **k):
        raise OSError("réseau coupé")
    monkeypatch.setattr(veille_financements, "_telecharger", panne)
    page = _lire(direction.post("/reglages/centre/vacances/chercher", data={"annee": _annee(), "zone": "Zone C"}), 400)
    assert "Vérifiez la connexion à Internet" in _vu(page) and "à la main" in _vu(page) and "réseau coupé" not in page
    assert 'value="Zone C" selected' in page
    assert _lire(direction.get(f"/admin/instance?annee={_annee()}&vacances=main")).count('name="vacances_du"') >= 3


@pytest.mark.parametrize("du,au,phrase", [("{a}-10-20", "{a}-10-10", "finit avant de commencer"), ("{b}-10-20", "{b}-10-25", "n'est pas dans l'année"),
                                          ("{a}-10-20", "", "n'a pas ses deux dates")])
def test_une_date_fausse_garde_la_saisie(app, direction, du, au, phrase):
    a = _annee()
    du, au = (x.format(a=a, b=a + 1) for x in (du, au))
    avant = _r(app, "vacances_scolaires_json")
    page = _lire(direction.post("/reglages/centre/vacances/garder", data={"annee": a, "garder": ["0"], "vacances_nom": ["Automne"],
                                                                           "vacances_du": [du], "vacances_au": [au]}), 400)
    assert phrase in _vu(page) and f'value="{du}"' in page and 'value="Automne"' in page
    assert _r(app, "vacances_scolaires_json") == avant


def test_les_seances_deja_posees_sont_signalees_pas_annulees(app, direction):
    from app.extensions import db
    from app.models import AtelierActivite, SessionActivite
    a = _annee() + 1
    jour = date(a, 10, 21)
    with app.app_context():
        atelier = AtelierActivite(nom=f"Atelier {uuid.uuid4().hex[:6]}", secteur="Numérique", type_atelier="COLLECTIF")
        db.session.add(atelier)
        db.session.flush()
        s = SessionActivite(atelier_id=atelier.id, secteur="Numérique", session_type="COLLECTIF", date_session=jour, heure_debut="14:00", heure_fin="16:00")
        db.session.add(s)
        db.session.commit()
        sid = s.id
    r = direction.post("/reglages/centre/vacances/garder", data={"annee": a, "garder": ["0"], "vacances_nom": ["Toussaint"], "vacances_du": [f"{a}-10-20"],
                                                                  "vacances_au": [f"{a}-10-22"]}, follow_redirects=True)
    assert "un jour de vacances. Rien n'a été annulé" in _lire(r)
    with app.app_context():
        s = db.session.get(SessionActivite, sid)
        assert s.statut != "annulee" and not s.is_deleted
        s.is_deleted = True
        db.session.commit()


# ------------------------------------------------------- secteurs et outils

def test_renommer_un_secteur_revient_sur_cet_ecran(app, direction):
    from app.extensions import db
    from app.models import Secteur
    nom = f"Secteur {uuid.uuid4().hex[:6]}"
    r = direction.post("/admin/secteurs", data={"label": nom, "ecran": "centre"})
    assert r.headers["Location"].endswith("/admin/instance#secteurs")
    with app.app_context():
        sid = Secteur.query.filter_by(label=nom).one().id
    try:
        assert f"Nouveau nom de « {nom} »" in _vu(_lire(direction.get(f"/admin/instance?renommer={sid}")))
        r = direction.post(f"/admin/secteurs/{sid}/rename", data={"label": nom + " bis", "ecran": "centre"})
        assert r.headers["Location"].endswith("/admin/instance#secteurs")
        assert nom + " bis" in _vu(_lire(direction.get("/admin/instance")))
    finally:
        with app.app_context():
            db.session.get(Secteur, sid).is_active = False
            db.session.commit()


def test_un_outil_decoche_disparait_du_menu_et_revient(app, direction):
    from app.services.modules import CATALOG
    page = _lire(direction.get("/admin/instance"))
    assert all(f'name="outils" value="{cle}"' in page for cle in CATALOG)
    try:
        direction.post("/reglages/centre/outils", data={"outils": [c for c in CATALOG if c != "ressources"]})
        assert 'href="/salles' not in _lire(direction.get("/toutes-les-pages"))
        assert "ressources" not in json.loads(_r(app, "enabled_modules_json")[0])
    finally:
        direction.post("/reglages/centre/outils", data={"outils": list(CATALOG)})
    assert 'href="/salles' in _lire(direction.get("/toutes-les-pages"))
    assert "ressources" in json.loads(_r(app, "enabled_modules_json")[0])
    assert direction.post("/reglages/centre/outils", data={"outils": ["inconnu"]}).status_code == 400


def test_l_ecran_complet_reste(direction):
    page = _lire(direction.get("/admin/instance?vue=complete"))
    assert 'name="smtp_host"' in page and "ni-reglages" not in page


def test_il_faut_gerer_les_droits(app):
    client = _client_droits(app, "admin:users")
    for url in ("identite", "vacances/chercher", "vacances/garder", "outils"):
        assert client.post(f"/reglages/centre/{url}", data={}).status_code == 403, url
