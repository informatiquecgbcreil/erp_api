"""Un centre qui n'est pas dans l'Oise : secteurs, veille, jours fériés, vacances, budget."""
import uuid
from datetime import date

import pytest

from app.services import veille_financements as vf
from app.services.departements import DEPARTEMENTS, REGIONS, du_code_postal
from app.services.temps_ouverture import feries_entre, jour_ferie, jours_feries
from app.services.territoire import Territoire, financeurs_locaux
from app.services.vacances_officielles import ZONES

MOT_DE_PASSE = "un-mot-de-passe-long"


# --- Le département -------------------------------------------------------

@pytest.mark.parametrize("cp, code, nom", [
    ("60100", "60", "Oise"), ("68 000", "68", "Haut-Rhin"), ("01000", "01", "Ain"), ("13001", "13", "Bouches-du-Rhône"),
    ("20000", "2A", "Corse-du-Sud"), ("20137", "2A", "Corse-du-Sud"), ("20200", "2B", "Haute-Corse"),
    ("20600", "2B", "Haute-Corse"), ("97400", "974", "La Réunion"), ("97600", "976", "Mayotte"),
])
def test_le_code_postal_dit_le_departement(cp, code, nom):
    assert (du_code_postal(cp).code, du_code_postal(cp).nom) == (code, nom)


@pytest.mark.parametrize("cp", [None, "", "60", "601000", "ABCDE", "99000", "00100", "97150", "97133", "98800"])
def test_un_code_inconnu_ne_designe_personne(cp):
    assert du_code_postal(cp) is None


def test_la_carte_est_complete():
    assert len(DEPARTEMENTS) == 101 and len(REGIONS) == 18
    assert {d.zone_vacances for d in DEPARTEMENTS.values()} <= set(ZONES)
    par_zone = {z: {c for c, d in DEPARTEMENTS.items() if d.zone_vacances == z} for z in ZONES}
    # Académies : A = 4+5+4+4+5+3+3+4, C = 3+5+1+8+4, B = le reste de la métropole.
    assert [len(par_zone[z]) for z in ("Zone A", "Zone B", "Zone C")] == [32, 41, 21]
    # Une région redessinée en 2016 a une ancienne région pour chacun de ses départements.
    for region in ("Hauts-de-France", "Grand Est", "Nouvelle-Aquitaine", "Occitanie", "Normandie",
                   "Auvergne-Rhône-Alpes", "Bourgogne-Franche-Comté"):
        assert all(d.ancienne_region for d in DEPARTEMENTS.values() if d.region == region)
    assert DEPARTEMENTS["60"].ancienne_region == "Picardie" and DEPARTEMENTS["29"].ancienne_region is None


# --- La veille ------------------------------------------------------------

def _score(texte, **territoire):
    return vf.calculer_score(texte, vf.profil_du_centre(Territoire(**territoire)))


COLMAR = {"ville_siege": "Colmar", "code_postal": "68000", "qpv_suivis": ("Europe - Schweitzer",)}


def test_chaque_centre_voit_les_siennes():
    alsace = "Appel à projets jeunesse du Haut-Rhin, à Colmar (Grand Est)"
    assert {"colmar", "haut rhin", "grand est"} <= set(_score(alsace, **COLMAR)[1])
    assert _score(alsace, **COLMAR)[0] > 0 > _score(alsace, ville_siege="Creil", code_postal="60100")[0]
    oise = "Appel à projets jeunesse des Hauts-de-France"
    assert _score(oise, **COLMAR)[0] < 0 < _score(oise, ville_siege="Creil", code_postal="60100")[0]
    # Les anciens noms servent toujours ; une aide nationale n'est jamais écartée.
    assert "alsace" in _score("Fonds Alsace pour la culture", **COLMAR)[1]
    assert _score("Appel à projets national parentalité", **COLMAR)[0] > 0
    assert "europe schweitzer" in _score("Quartier Europe-Schweitzer", **COLMAR)[1]


def test_sans_code_postal_la_veille_reste_nationale():
    for texte in ("Appel à projets de la Région Bretagne", "Appel à projets des Hauts-de-France"):
        score, mots = _score(texte)
        assert score >= 0 and not any("hors territoire" in m for m in mots)


@pytest.mark.parametrize("cp, ville, texte", [
    ("80000", "Amiens", "Une somme de 500 € ; la somme demandée ; Somme maximale : 3 000 €"),
    ("18000", "Bourges", "Cher partenaire, c'est moins cher"),
    ("01000", "Bourg-en-Bresse", "Un certain nombre d'associations"),
    ("60000", "Beauvais", "Projet autour de la framboise dans le Val-d'Oise"),
    ("42000", "Saint-Étienne", "Appel des Pays de la Loire"),
    ("89100", "Sens", "Donner du sens à l'action"),
    ("97400", "Saint-Denis", "Compte rendu de la réunion publique"),
])
def test_un_nom_de_lieu_n_est_pas_un_mot_courant(cp, ville, texte):
    profil = vf.profil_du_centre(Territoire(ville_siege=ville, code_postal=cp))
    assert not {mot for mot, _, _ in profil.lieux} & set(vf.calculer_score(texte, profil)[1])


@pytest.mark.parametrize("cp, ville, texte, mot", [
    ("80000", "Amiens", "Département de la Somme", "somme"), ("80000", "Amiens", "AIDES (Somme)", "somme"),
    ("89100", "Sens", "Ville de SENS : subventions", "sens"), ("42000", "Saint-Étienne", "saint etienne", "saint etienne"),
    ("60100", "Creil", "le bassin creillois", "creil"), ("97400", "Saint-Denis", "Région Réunion : aides à La Réunion", "la reunion"),
])
def test_un_lieu_se_reconnait_sous_ses_ecritures(cp, ville, texte, mot):
    assert mot in _score(texte, ville_siege=ville, code_postal=cp)[1]


def test_la_reunion_du_conseil_n_est_pas_une_ile():
    score, mots = _score("Compte rendu de la réunion sur la jeunesse", **COLMAR)
    assert score > 0 and not any("hors territoire" in m for m in mots)


@pytest.fixture()
def veille(app):
    from app.extensions import db
    from app.models import VeilleOpportunite, VeilleSource

    def vider():
        VeilleOpportunite.query.delete()
        VeilleSource.query.delete()
        db.session.commit()

    with app.app_context():
        vider()
    yield
    with app.app_context():
        vider()


def _codes():
    from app.models import VeilleSource
    return {s.code_defaut for s in VeilleSource.query}


NATIONALES = {"aides_territoires", "fondation_de_france", "associations_gouv"}
LOCALES = {"oise_departement", "region_hdf_guide_aides", "europe_hdf", "acc_creil"}


@pytest.mark.parametrize("ville, cp, locales", [
    ("Creil", "60100", LOCALES), ("Beauvais", "60000", LOCALES - {"acc_creil"}),
    ("Lille", "59000", {"region_hdf_guide_aides", "europe_hdf"}), ("Colmar", "68000", set()), (None, None, set()),
])
def test_les_sources_de_depart_suivent_le_territoire(app, veille, regler_territoire, ville, cp, locales):
    regler_territoire(territoire_ville=ville, territoire_code_postal=cp)
    with app.app_context():
        vf.seed_sources_par_defaut()
        assert _codes() == NATIONALES | locales


def test_un_centre_deja_installe_perd_les_sources_d_ailleurs(app, veille, regler_territoire):
    """Rien ne disparaît sans savoir où est le centre, ni ce qu'il a changé, ni ses trouvailles."""
    from app.extensions import db
    from app.models import VeilleOpportunite, VeilleSource

    regler_territoire(territoire_ville="Creil", territoire_code_postal="60100")
    with app.app_context():
        vf.seed_sources_par_defaut()
        adaptee = VeilleSource.query.filter_by(code_defaut="acc_creil").one()
        adaptee.url = "https://agglo.example/"
        partie = VeilleSource.query.filter_by(code_defaut="oise_departement").one()
        db.session.add(VeilleOpportunite(source_id=partie.id, titre="Suivie", url="https://o.example/1",
                                         url_hash=uuid.uuid4().hex, statut="a_etudier"))
        db.session.commit()
    regler_territoire()
    with app.app_context():
        vf.seed_sources_par_defaut()
        assert LOCALES <= _codes()
    regler_territoire(territoire_ville="Colmar", territoire_code_postal="68000")
    with app.app_context():
        vf.seed_sources_par_defaut()
        assert _codes() == NATIONALES | {"acc_creil"}
        suivie = VeilleOpportunite.query.filter_by(titre="Suivie").one()
        assert suivie.statut == "a_etudier" and suivie.source_id is None
    # Un code postal corrigé les fait revenir.
    regler_territoire(territoire_ville="Creil", territoire_code_postal="60100")
    with app.app_context():
        vf.seed_sources_par_defaut()
        assert LOCALES <= _codes()


@pytest.mark.parametrize("cp, attendu", [("68000", "Haut-Rhin"), ("60100", "Oise"), (None, None)])
def test_aides_territoires_cherche_dans_le_bon_departement(app, regler_territoire, monkeypatch, cp, attendu):
    from urllib.parse import unquote

    from app.models import VeilleSource

    vues = []

    def faux(url, en_tetes=None, **_):
        vues.append(unquote(url))
        if "connexion" in url:
            return b'{"token": "t"}'
        if "perimeters" in url:
            return ('{"results": [{"id": "p1", "name": "%s", "scale": "department"}]}' % attendu).encode()
        return b'{"results": [], "next": null}'

    monkeypatch.setattr(vf, "_telecharger", faux)
    regler_territoire(territoire_ville="X", territoire_code_postal=cp)
    with app.app_context():
        vf._collecter_aides_territoires(VeilleSource(nom="AT", type_source="aides_territoires",
                                                     url="https://at.example/?a=1", api_cle="k"))
    assert ("perimeter=p1" in vues[-1]) == bool(attendu)
    assert [u.split("q=")[1] for u in vues if "perimeters" in u] == ([attendu] if attendu else [])


def test_la_page_des_sources_dit_ou_elle_cherche(app, admin_client, veille, regler_territoire):
    regler_territoire(territoire_ville="Colmar", territoire_code_postal="68000")
    page = admin_client.get("/veille-financements/sources").get_data(as_text=True)
    assert "Haut-Rhin" in page and "Grand Est" in page
    assert "oise.fr" not in page and "Hauts-de-France" not in page and "creilsudoise" not in page
    regler_territoire()
    assert "toute la France" in admin_client.get("/veille-financements/sources").get_data(as_text=True)


# --- Jours fériés, vacances, budget ---------------------------------------

def test_les_feries_locaux():
    assert len(jours_feries(2026)) == 11 and len(jours_feries(2026, "60")) == 11
    alsace = jours_feries(2026, "68")
    assert alsace[date(2026, 4, 3)] == "Vendredi saint" and alsace[date(2026, 12, 26)] == "Saint-Étienne"
    assert len(alsace) == 13
    for code, jour in {"971": date(2027, 5, 27), "972": date(2027, 5, 22), "973": date(2027, 6, 10),
                       "974": date(2027, 12, 20), "976": date(2027, 4, 27)}.items():
        assert "Abolition" in jours_feries(2027, code)[jour] and len(jours_feries(2027, code)) == 12


def test_les_feries_suivent_les_reglages(app, regler_territoire):
    regler_territoire(territoire_ville="Colmar", territoire_code_postal="68000")
    with app.app_context():
        assert jour_ferie(date(2026, 12, 26)) == "Saint-Étienne"
        assert date(2026, 4, 3) in feries_entre(date(2026, 4, 1), date(2026, 4, 30))
    regler_territoire(territoire_ville="Creil", territoire_code_postal="60100")
    with app.app_context():
        assert jour_ferie(date(2026, 12, 26)) is None and len(jours_feries(2026)) == 11


def test_le_budget_nomme_les_financeurs_du_centre():
    noms = financeurs_locaux(Territoire(**COLMAR))
    assert noms == {"region": "Grand Est", "departement": "HAUT-RHIN", "caf": " HAUT-RHIN", "agglomeration": "", "commune": "COLMAR"}
    creil = financeurs_locaux(Territoire(ville_siege="Creil", code_postal="60100"))
    assert creil["agglomeration"] == "Creil ACSO" and creil["departement"] == "OISE"


def test_la_zone_de_vacances_est_cochee_d_avance(app, regler_territoire):
    from app.extensions import db
    from app.models import InstanceSettings

    regler_territoire(territoire_ville="Toulouse", territoire_code_postal="31000")
    with app.app_context():
        reglages = InstanceSettings.query.first()
        avant, reglages.vacances_zone = reglages.vacances_zone, None
        db.session.commit()

    try:
        with app.test_request_context():
            from app.nouvelle_interface.reglages_centre import _vacances
            retenues = [z["nom"] for z in _vacances(2026)["zones"] if z["ici"]]
            assert retenues == ["Zone C"]
            assert [z["nom"] for z in _vacances(2026, zone="Zone A")["zones"] if z["ici"]] == ["Zone A"]
    finally:
        with app.app_context():
            InstanceSettings.query.first().vacances_zone = avant
            db.session.commit()


def test_la_reprise_du_vieux_classeur_reste_au_centre_d_origine(admin_client, regler_territoire):
    regler_territoire(territoire_ville="Colmar", territoire_code_postal="68000")
    assert "Migration historique" not in admin_client.get("/admin/import-excel").get_data(as_text=True)
    assert "Hauts de Creil" not in admin_client.get("/quartiers/").get_data(as_text=True)
    regler_territoire(territoire_ville="Creil", territoire_code_postal="60100", territoire_qpv_suivis="Hauts de Creil")
    assert "Migration historique" in admin_client.get("/admin/import-excel").get_data(as_text=True)
    assert "Hauts de Creil" in admin_client.get("/quartiers/").get_data(as_text=True)


# --- Le premier démarrage -------------------------------------------------

@pytest.fixture()
def neuve(monkeypatch):
    import conftest

    from app.services import territoire
    monkeypatch.setattr(territoire, "localiser_ville_siege", lambda *_: None)
    nom = f"neuve_{uuid.uuid4().hex[:8]}.db"
    app = conftest._create_app(nom)
    yield app
    with app.app_context():
        from app.extensions import db
        db.session.remove()
        db.engine.dispose()
    if conftest._SUR_POSTGRES:
        conftest._supprimer_base(nom.removesuffix(".db"))


def _installer(app, **champs):
    return app.test_client().post("/setup/", data={
        "app_name": "Mon appli", "organization_name": "Centre des Tilleuls", "admin_name": "Direction",
        "admin_email": "premiere@exemple.org", "admin_password": MOT_DE_PASSE, "territoire_ville": "Colmar",
        "territoire_code_postal": "68000", **champs})


def _secteurs(app):
    from app.models import Secteur
    with app.app_context():
        return {s.label: s.code for s in Secteur.query}


def test_un_nouveau_centre_choisit_ses_secteurs(neuve):
    assert _secteurs(neuve) == {}
    page = neuve.test_client().get("/setup/").get_data(as_text=True)
    assert page.count("checked>\n        <span>") == 1 and 'value="Animation globale" checked' in page
    assert "EPE" not in page
    r = _installer(neuve, secteurs=["Animation globale", "Seniors"], autres_secteurs="Jardin partagé\n\n seniors \nFLE")
    assert r.status_code == 302
    assert _secteurs(neuve) == {"Animation globale": "animation_globale", "Seniors": "seniors",
                                "Jardin partagé": "jardin_partage", "FLE": "fle"}
    # Un redémarrage n'ajoute rien.
    with neuve.app_context():
        from app.secteurs import bootstrap_secteurs_from_config
        bootstrap_secteurs_from_config()
    assert len(_secteurs(neuve)) == 4


@pytest.mark.parametrize("champs, message", [
    ({}, "au moins un secteur"), ({"autres_secteurs": "x" * 90}, "trop long"),
    ({"secteurs": "Familles", "admin_password": "court"}, "12"),
])
def test_une_erreur_ne_fait_pas_tout_retaper(neuve, champs, message):
    from app.models import User
    page = _installer(neuve, **champs).get_data(as_text=True)
    assert message in page and "Centre des Tilleuls" in page and 'value="68000"' in page
    assert MOT_DE_PASSE not in page and 'value="Animation globale" checked' not in page
    assert ('value="Familles" checked' in page) == ("secteurs" in champs)
    with neuve.app_context():
        assert User.query.first() is None
    assert _secteurs(neuve) == {}


def test_les_six_secteurs_poses_d_office_s_en_vont(neuve):
    """Base ouverte par une version précédente, jamais installée."""
    from app.extensions import db
    from app.models import Secteur
    with neuve.app_context():
        db.session.add_all([Secteur(code="epe", label="EPE"), Secteur(code="familles", label="Familles")])
        db.session.commit()
    assert _installer(neuve, secteurs="Familles", autres_secteurs="Enfance").status_code == 302
    assert _secteurs(neuve) == {"Familles": "familles", "Enfance": "enfance"}


def test_une_ancienne_base_garde_ses_six_secteurs(neuve):
    """Des comptes, mais pas de table remplie : les fiches portent ces noms."""
    from app.extensions import db
    from app.models import User
    from app.secteurs import bootstrap_secteurs_from_config
    with neuve.app_context():
        compte = User(email="ancien@exemple.org", nom="Ancien")
        compte.set_password(MOT_DE_PASSE)
        db.session.add(compte)
        db.session.commit()
        bootstrap_secteurs_from_config()
        assert set(_secteurs(neuve)) == set(neuve.config["SECTEURS"])
