"""Nouvelle interface, lot B : trouver une salle, la réserver, voir la semaine."""
import re
from datetime import timedelta

import pytest
from test_nouvelle_interface import _client_droits, _essayer, _texte, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_ateliers import AJAX, jeu, salles  # noqa: F401


@pytest.fixture
def accueil(app, jeu):  # noqa: F811
    return _essayer(app, "responsable_secteur", jeu["secteur"])[0]


def _occuper(app, espace, jour, debut, fin, origine="reunion", titre="Équipe", **plus):
    from app.extensions import db
    from app.models import Occupation
    with app.app_context():
        o = Occupation(espace_id=espace, date_jour=jour, minute_debut=debut, minute_fin=fin, origine=origine, titre=titre, **plus)
        db.session.add(o)
        db.session.commit()
        return o.id


def _occupations(app, espace, jour):
    from app.models import Occupation
    with app.app_context():
        return [(o.titre, o.origine, o.minute_debut, o.minute_fin, o.effectif_prevu)
                for o in Occupation.query.filter_by(espace_id=espace, date_jour=jour).order_by(Occupation.minute_debut)]


def _demande(jeu, **plus):  # noqa: F811
    return {"ecran": "simple", "site_id": jeu["site"], "semaine": jeu["mardi"].isoformat(), "jour": jeu["mardi"].isoformat(),
            "heure_debut": "14:00", "heure_fin": "16:00", "effectif_prevu": "", **plus}


def _libres(client, donnees):
    r = client.post("/salles/libres", data=donnees, headers=AJAX)
    assert r.status_code == 200
    return _texte(r)


def _planning(jeu, **args):  # noqa: F811
    return "/salles/planning?" + "&".join(f"{k}={v}" for k, v in {"site_id": jeu["site"], "semaine": jeu["mardi"], **args}.items())


def test_les_salles_libres_la_plus_juste_d_abord(accueil, jeu):  # noqa: F811
    page = _libres(accueil, _demande(jeu))  # l'atelier du mardi tient la salle informatique
    assert re.findall(r'name="prendre" value="(\d+)"', page) == [str(jeu["cuisine"]), str(jeu["grande"])]
    assert "2 salles libres mardi" in page
    page = _libres(accueil, _demande(jeu, effectif_prevu="20"))
    assert "Une salle libre mardi" in page and f"Libre aussi, mais trop petite : Cuisine {jeu['tag']} (6 places)." in page
    assert "Vérifiez les heures" in _libres(accueil, _demande(jeu, heure_fin="13:00"))
    assert "Quel jour ?" in _libres(accueil, _demande(jeu, jour="autre"))


def test_choisir_puis_reserver(app, accueil, jeu):  # noqa: F811
    page = _libres(accueil, _demande(jeu, prendre=jeu["cuisine"]))
    assert f"Cuisine {jeu['tag']}, mardi" in page and "de 14 h à 16 h" in page and "Réserver la salle" in page
    champs = dict(re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', page))
    r = accueil.post("/salles/occuper", data=_demande(jeu, origine="reunion", titre="Bénévoles", effectif_prevu="5", **champs),
                     follow_redirects=True)
    page = _texte(r)
    assert f"C'est réservé : Cuisine {jeu['tag']}, mardi" in page and "ni-semaine" in page and "Bénévoles" in page
    assert _occupations(app, jeu["cuisine"], jeu["mardi"]) == [("Bénévoles", "reunion", 840, 960, 5)]
    # Une salle prise entre-temps : on le dit, et on revient aux salles libres.
    page = _libres(accueil, _demande(jeu, espace_id=jeu["cuisine"]))
    assert "est prise de 14 h à 16 h : Bénévoles." in page and "Réserver la salle" not in page


def test_sans_javascript_la_page_entiere(accueil, jeu):  # noqa: F811
    page = _texte(accueil.post("/salles/libres", data=_demande(jeu, prendre=jeu["grande"])))
    assert "<h1>Salles</h1>" in page and "Réserver la salle" in page and 'class="ni-semaine"' in page


def test_la_semaine(app, accueil, jeu):  # noqa: F811
    from app.extensions import db
    from app.models import Preneur, Reservation
    jour = jeu["mardi"] + timedelta(days=1)
    with app.app_context():
        p = Preneur(nom="Tarot " + jeu["tag"])
        db.session.add(p)
        db.session.flush()
        r = Reservation(reference="T-" + jeu["tag"], preneur_id=p.id, espace_id=jeu["grande"], titre="Tournoi", statut="option")
        db.session.add(r)
        db.session.commit()
        numero = r.id
    _occuper(app, jeu["grande"], jour, 840, 1020, "location", "Tournoi", reservation_id=numero)
    note = _occuper(app, jeu["cuisine"], jour, 0, 1439, "blocage", "Four en panne")
    page = _texte(accueil.get(_planning(jeu)))
    assert f'ni-creneau--atelier" href="/activite/atelier/{jeu["atelier"]}/sessions">' in page
    assert "ni-creneau--option" in page and f"/salles/reservations?i={numero}" in page and "Fermée</strong> Four en panne" in page
    assert "Dimanche" not in page
    # « + » propose un créneau vraiment libre : 14 h est pris, ce sera 9 h.
    assert f"jour={jour}&espace_id={jeu['grande']}&heure_debut=09:00&heure_fin=11:00" in page.replace("&amp;", "&").replace("%3A", ":")
    page = _texte(accueil.get(_planning(jeu, note=note)))
    assert "Libérer la salle" in page and f"/salles/occupation/{note}/supprimer" in page


def test_une_moitie_prise_se_voit_sur_la_grande_salle(app, accueil, jeu):  # noqa: F811
    from app.extensions import db
    from app.models import Espace
    with app.app_context():
        moitie = Espace(site_id=jeu["site"], parent_id=jeu["grande"], nom="Moitié " + jeu["tag"], capacite_usage=30)
        db.session.add(moitie)
        db.session.commit()
        numero = moitie.id
    _occuper(app, numero, jeu["mardi"], 840, 960)
    page = _texte(accueil.get(_planning(jeu)))
    assert page.count(f"Équipe (Moitié {jeu['tag']})") == 1
    assert f'name="prendre" value="{jeu["grande"]}"' not in _libres(accueil, _demande(jeu))


def test_les_droits_et_l_ecran_complet(app, accueil, jeu):  # noqa: F811
    lecteur = _client_droits(app, "salles:view")
    lecteur.post("/nouvelle-interface", data={"choix": "nouvelle"})
    page = _texte(lecteur.get(_planning(jeu)))
    assert "salles libres" in page and 'name="prendre"' not in page and 'class="ni-libre" href' not in page
    assert "Louer une salle" not in page and "Les locations" not in page
    assert "Réserver la salle" not in _libres(lecteur, _demande(jeu))
    assert _client_droits(app, "participants:view").post("/salles/libres", data=_demande(jeu)).status_code == 403
    for suite in ("complete", None):
        page = _texte(accueil.get(_planning(jeu, vue="complete") if suite else _planning(jeu, impression=1)))
        assert "pl-grille" in page and "ni-salles" not in page


def test_l_accueil_reserve_et_loue_sans_toucher_aux_batiments(app, jeu):  # noqa: F811
    guichet = _essayer(app, "accueil", None)[0]
    page = _libres(guichet, _demande(jeu, prendre=jeu["cuisine"]))
    assert "Réserver la salle" in page and 'value="location"' in page
    champs = dict(re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', page))
    guichet.post("/salles/occuper", data=_demande(jeu, origine="reunion", titre="Équipe", **champs))
    assert _occupations(app, jeu["cuisine"], jeu["mardi"]) == [("Équipe", "reunion", 840, 960, None)]
    page = _texte(guichet.get(_planning(jeu)))
    assert "Fermer une salle pour travaux" in page and "Régler les salles" not in page
    assert guichet.get("/salles/occuper").status_code == 200
    for chemin in (f"/salles/site/{jeu['site']}/supprimer", f"/salles/espace/{jeu['cuisine']}/supprimer"):
        assert guichet.post(chemin).status_code == 403
    assert guichet.get(f"/salles/site/{jeu['site']}/modifier").status_code == 403


def test_louer_sans_le_droit_de_reserver(app, jeu):  # noqa: F811
    client = _client_droits(app, "salles:view", "locations:view", "locations:edit")
    client.post("/nouvelle-interface", data={"choix": "nouvelle"})
    page = _libres(client, _demande(jeu, prendre=jeu["cuisine"]))
    assert "Préparer la location" in page and 'value="location" checked' in page and 'value="reunion"' not in page
    assert client.post("/salles/occuper", data=_demande(jeu)).status_code == 403


def test_qui_gerait_les_salles_les_reserve_toujours(app, jeu):  # noqa: F811
    """Un rôle réglé à la main avant ce droit n'a que « salles:edit » : rien ne lui est retiré."""
    client = _client_droits(app, "salles:view", "salles:edit")
    assert client.get("/salles/occuper").status_code == 200


def test_les_conflits_en_lot_disent_comme_un_par_un(app, jeu):  # noqa: F811
    """``occupations_genantes`` et ``conflits`` ne doivent jamais se contredire."""
    from app.extensions import db
    from app.models import Espace
    from app.services.salles import conflits, occupations_genantes
    _occuper(app, jeu["cuisine"], jeu["mardi"], 600, 700)
    with app.app_context():
        cuisine = db.session.get(Espace, jeu["cuisine"])
        cuisine.battement_minutes = 30
        db.session.commit()
        espaces = Espace.query.filter_by(site_id=jeu["site"]).all()
        jours = [jeu["mardi"] + timedelta(days=i) for i in range(8)]
        for debut, fin in (("09:00", "09:40"), ("11:50", "12:30"), ("12:10", "13:00"), ("14:00", "16:00"), ("16:00", "18:00")):
            lot = occupations_genantes(espaces, jours, debut, fin)
            for e in espaces:
                for j in jours:
                    assert [o.id for o in lot[e.id].get(j, [])] == [o.id for o in conflits(e, j, debut, fin)], (e.nom, j, debut)
