"""Nouvelle interface, lot B : un atelier, créer un atelier et ses séances.

Le point surveillé : ce qui est montré avant de créer est exactement ce qui
est créé (dates retirées à la main, fériés, vacances, salle), et les séances
en rendez-vous ou d'un autre secteur gardent leurs règles.
"""
import uuid
from datetime import date, timedelta

import pytest
from test_nouvelle_interface import _client_droits, _essayer, _texte, comptes_fermes_ensuite  # noqa: F401
from test_selecteur_ateliers import _client_role

AJAX = {"X-Appel": "1"}


def prochain(jour_semaine, apres=1):
    d = date.today() + timedelta(days=apres)
    return d + timedelta(days=(jour_semaine - d.weekday()) % 7)


@pytest.fixture
def salles(app):
    """Trois salles à nous seuls : l'informatique (12), la grande (80), la cuisine (6)."""
    from app.extensions import db
    from app.models import Espace, Site
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        site = Site(nom="Centre " + tag, code="t-" + tag)
        db.session.add(site)
        db.session.flush()
        espaces = {c: Espace(site=site, nom=f"{n} {tag}", capacite_usage=p, louable=True)
                   for c, n, p in (("info", "Salle informatique", 12), ("grande", "Grande salle", 80), ("cuisine", "Cuisine", 6))}
        db.session.add_all(espaces.values())
        db.session.commit()
        ids = {"tag": tag, "site": site.id, **{c: e.id for c, e in espaces.items()}}
    yield ids
    from app.models import Encaissement, Reservation
    with app.app_context():
        # PostgreSQL refuse de supprimer une salle où une location tient encore.
        locations = Reservation.query.filter(Reservation.espace_id.in_([ids[c] for c in espaces])).all()
        Encaissement.query.filter(Encaissement.reservation_id.in_([r.id for r in locations])).delete()
        db.session.expire_all()
        for r in locations:
            db.session.delete(r)
        db.session.flush()
        reste = db.session.get(Site, ids["site"])
        if reste is not None:
            db.session.delete(reste)
            db.session.commit()


@pytest.fixture
def jeu(app, salles):
    """Un atelier du mardi : 3 séances à venir (la 1re demain au plus tôt), 4 passées dont une oubliée."""
    from app.extensions import db
    from app.models import AtelierActivite, InscriptionActivite, Participant, PresenceActivite, SessionActivite
    tag, secteur = salles["tag"], "Atelier-" + salles["tag"]
    with app.app_context():
        a = AtelierActivite(nom="Mardi " + tag, secteur=secteur, capacite_defaut=2)
        gens = [Participant(nom="N" + tag, prenom=f"P{i}", created_secteur=secteur) for i in range(3)]
        db.session.add_all([a, *gens])
        db.session.flush()

        def seance(jour, presents=0, statut="realisee"):
            s = SessionActivite(atelier=a, secteur=secteur, session_type="COLLECTIF", date_session=jour, statut=statut,
                                heure_debut="14:00", heure_fin="16:00", espace_id=salles["info"], capacite=2)
            db.session.add(s)
            db.session.flush()
            db.session.add_all(PresenceActivite(session_id=s.id, participant_id=p.id) for p in gens[:presents])
            return s.id

        mardi = prochain(1)
        dernier = date.today() - timedelta(days=(date.today().weekday() - 1) % 7 or 7)  # jamais aujourd'hui
        venir = [seance(mardi + timedelta(weeks=i)) for i in range(3)]
        passees = [seance(dernier - timedelta(weeks=i), n) for i, n in enumerate((3, 0, 1, 2))]
        db.session.add_all(InscriptionActivite(atelier_id=a.id, participant_id=p.id, statut=s)
                           for p, s in zip(gens, ("inscrit", "inscrit", "attente")))
        db.session.commit()
        return {**salles, "secteur": secteur, "atelier": a.id, "venir": venir, "passees": passees, "mardi": mardi}


@pytest.fixture
def anim(app, jeu):
    return _essayer(app, "responsable_secteur", jeu["secteur"])[0]


@pytest.fixture
def vacances(app):
    """Pose les vacances du centre, puis remet ce qu'il y avait."""
    from test_vacances_scolaires import regler
    yield lambda *periodes: regler(app, *periodes)
    regler(app)


def _page(atelier, **args):
    return f"/activite/atelier/{atelier}/sessions" + ("?" + "&".join(f"{k}={v}" for k, v in args.items()) if args else "")


def _seances(app, atelier):
    from app.models import SessionActivite
    with app.app_context():
        return SessionActivite.query.filter_by(atelier_id=atelier, is_deleted=False).order_by(SessionActivite.date_session).all()


def _atelier(app, nom):
    from app.models import AtelierActivite
    with app.app_context():
        return AtelierActivite.query.filter_by(nom=nom).first()


def _dates_montrees(page):
    """[(date, cochée ?, proposée d'office ?)] d'après la page."""
    import re
    return [(date.fromisoformat(d), " checked" in reste, office == "1") for d, reste, office in re.findall(
        r'name="seance" value="([\d-]+)"([^>]*)>.*?value="\1:(\d)"', page)]


def saisie(jeu, **plus):
    lundi = prochain(0, 7)
    return {"ecran": "simple", "nom": "Couture " + jeu["tag"], "type_atelier": "COLLECTIF", "is_active": "1",
            "weekday": ["0"], "date_debut": lundi.isoformat(), "fin": "date", "date_fin": (lundi + timedelta(weeks=3)).isoformat(),
            "heure_debut": "10:00", "heure_fin": "12:00", "espace_id": str(jeu["cuisine"]), "capacite_defaut": "5", **plus}


# --------------------------------------------------------------- un atelier

def test_la_page_d_un_atelier(anim, jeu):
    page = _texte(anim.get(_page(jeu["atelier"])))
    assert "Le mardi de 14 h à 16 h, salle informatique" in page
    assert "À venir : 3" in page and "Passées : 4" in page and page.count('name="sid"') == 3
    assert "2 inscrits, toutes les places sont prises" in page
    assert "2 inscrits</strong> pour 2 places" in page and "1 personne</strong> attend qu'une place" in page
    # L'appel oublié ne tire pas la moyenne vers le bas : (3 + 1 + 2) / 3.
    assert "2 personnes en moyenne" in page and "Présents aux 3 dernières séances, pour 2 places : 2, 1, 3." in page


def test_les_seances_passees(anim, jeu):
    page = _texte(anim.get(_page(jeu["atelier"], quand="passees")))
    assert page.count('name="sid"') == 4 and ">Appel oublié<" in page and "3 venus" in page and "1 venu<" in page
    assert "Changer la salle" not in page and "n'a pas eu lieu" in page


def test_annuler_garde_la_trace_et_dit_qui_prevenir(app, anim, jeu):
    deux = jeu["venir"][:2]
    r = anim.post(f"/activite/atelier/{jeu['atelier']}/sessions/actions",
                  data={"sid": deux, "action": "annuler", "retour": _page(jeu["atelier"])}, follow_redirects=True)
    page = _texte(r)
    assert "Pensez à prévenir les 2 inscrits." in page and page.count(">Annulée<") == 2
    assert [s.statut for s in _seances(app, jeu["atelier"])][-3:] == ["annulee", "annulee", "realisee"]
    from app.models import Occupation
    with app.app_context():
        assert Occupation.query.filter_by(espace_id=jeu["info"], date_jour=jeu["mardi"]).filter(
            Occupation.statut.in_(["confirme", "option"])).count() == 0
    # Une séance passée qui n'a pas eu lieu : personne à prévenir.
    r = anim.post(f"/activite/atelier/{jeu['atelier']}/sessions/actions",
                  data={"sid": jeu["passees"][1], "action": "annuler", "retour": _page(jeu["atelier"], quand="passees")}, follow_redirects=True)
    assert "Pensez à prévenir" not in _texte(r) and ">Appel oublié<" not in _texte(r)


def test_changer_de_salle_depuis_la_liste(app, anim, jeu):
    r = anim.post(f"/activite/atelier/{jeu['atelier']}/sessions/actions",
                  data={"sid": jeu["venir"][0], "action": "salle", "espace_id": jeu["grande"], "retour": _page(jeu["atelier"])}, follow_redirects=True)
    assert f"14 h à 16 h, Grande salle {jeu['tag']}" in _texte(r)


def test_l_ecran_complet_reste_ouvert_et_y_ramene(app, anim, jeu):
    complet = anim.get(_page(jeu["atelier"], vue="complete"))
    assert "ni-atelier" not in _texte(complet)
    assert "ni-atelier" not in _texte(anim.get(_page(jeu["atelier"], corbeille=1)))
    # Un geste depuis l'écran complet ramène à l'écran complet, pas à l'écran simple.
    r = anim.post(f"/activite/atelier/{jeu['atelier']}/sessions/actions", data={"sid": jeu["venir"][0], "action": "annuler"},
                  headers={"Referer": "http://localhost" + _page(jeu["atelier"], vue="complete")})
    assert "vue=complete" in r.headers["Location"]


def test_sans_la_nouvelle_interface_rien_ne_change(app, jeu):
    client, _ = _client_role(app, "responsable_secteur", jeu["secteur"])
    for chemin in (_page(jeu["atelier"]), "/activite/atelier/new", f"/activite/atelier/{jeu['atelier']}/sessions/bulk"):
        r = client.get(chemin)
        assert r.status_code == 200 and "ni-atelier" not in _texte(r)


def test_les_droits(app, jeu):
    ailleurs = _essayer(app, "responsable_secteur", "Ailleurs-" + jeu["tag"])[0]
    assert "Mardi " + jeu["tag"] not in _texte(ailleurs.get(_page(jeu["atelier"]), follow_redirects=True))
    assert ailleurs.post(f"/ateliers/dates?atelier_id={jeu['atelier']}", data=saisie(jeu)).status_code == 403
    lecteur = _client_droits(app, "ateliers:view", "scope:all_secteurs")
    lecteur.post("/nouvelle-interface", data={"choix": "nouvelle"})
    page = _texte(lecteur.get(_page(jeu["atelier"])))
    assert "Mardi " + jeu["tag"] in page and "Ajouter des séances" not in page and "data-ni-annuler" not in page
    assert "Inscrits</h2>" not in page and "Ouvrir la feuille" not in page
    assert lecteur.post("/ateliers/dates", data=saisie(jeu)).status_code == 403


# ------------------------------------------------------ les dates proposées

def _calcul(client, donnees, atelier=None):
    r = client.post("/ateliers/dates" + (f"?atelier_id={atelier}" if atelier else ""), data=donnees, headers=AJAX)
    assert r.status_code == 200
    return _texte(r)


def test_les_dates_se_voient_avant_de_creer(anim, jeu, vacances):
    d = saisie(jeu)
    lundi = date.fromisoformat(d["date_debut"])
    vacances(("Hiver", lundi + timedelta(weeks=1), lundi + timedelta(weeks=1, days=4)))
    d["sauter_vacances"] = "1"
    page = _calcul(anim, d)
    assert _dates_montrees(page) == [(lundi + timedelta(weeks=i), i != 1, i != 1) for i in range(4)]
    assert ">3 séances<" in page and "Créer l'atelier et ses 3 séances" in page and "data-ni-manque" not in page
    assert "Le lundi, de 10 h à 12 h, du " in page and "pas de séance (Hiver)" in page
    # On garde la date des vacances malgré tout, on retire la dernière : le choix
    # tient quand autre chose change.
    d["proposee"] = [f"{x}:{int(o)}" for x, _on, o in _dates_montrees(page)]
    d["seance"] = [(lundi + timedelta(weeks=i)).isoformat() for i in (0, 1, 2)]
    d["heure_debut"] = "09:30"
    assert [on for _x, on, _o in _dates_montrees(_calcul(anim, d))] == [True, True, True, False]


def test_une_salle_prise_se_signale_sans_bloquer(app, anim, jeu):
    d = saisie(jeu, weekday=["1"], date_debut=jeu["mardi"].isoformat(), date_fin=(jeu["mardi"] + timedelta(weeks=3)).isoformat(),
               heure_debut="15:00", heure_fin="17:00", espace_id=str(jeu["info"]))
    page = _calcul(anim, d)
    assert f"Salle informatique {jeu['tag']} est déjà prise 3 fois" in page and page.count("data-prise") == 3
    assert "Prise 3 fois" in page and "Libre à chaque fois" in page and "data-ni-manque" not in page
    # Retirer les trois dates règle le problème.
    d["proposee"] = [f"{x}:{int(o)}" for x, _on, o in _dates_montrees(page)]
    d["seance"] = [(jeu["mardi"] + timedelta(weeks=3)).isoformat()]
    assert "déjà prise" not in _calcul(anim, d)


@pytest.mark.parametrize("change, attendu", [
    ({"nom": " "}, "Donnez un nom à l'atelier."),
    ({"weekday": []}, "Choisissez au moins un jour."),
    ({"heure_fin": "09:00"}, "Vérifiez les heures : la fin vient après le début."),
    ({"heure_debut": ""}, "Vérifiez les heures : la fin vient après le début."),
    ({"date_debut": "bientôt"}, "Indiquez la date de la première séance."),
    ({"date_fin": ""}, "Indiquez la dernière date."),
    ({"date_fin": "2020-01-01"}, "La dernière date vient avant la première."),
    ({"date_fin": "2099-01-01"}, "La dernière date est trop loin : un an au plus."),
    ({"capacite_defaut": "douze"}, "Le nombre de places s'écrit en chiffres."),
    ({"capacite_defaut": "²"}, "Le nombre de places s'écrit en chiffres."),
])
def test_ce_qui_manque_se_dit_et_rien_n_est_cree(app, anim, jeu, change, attendu):
    d = saisie(jeu, **change)
    assert attendu in _calcul(anim, d)
    r = anim.post("/activite/atelier/new", data=d)
    page = _texte(r)
    assert r.status_code == 200 and f'role="alert">{attendu}' in page and 'value="12:00"' in page or change.get("heure_fin")
    assert _atelier(app, "Couture " + jeu["tag"]) is None


# ------------------------------------------------------------ créer, ajouter

def test_creer_l_atelier_et_toutes_ses_seances(app, anim, jeu):
    from app.models import Occupation
    d = saisie(jeu)
    lundi = date.fromisoformat(d["date_debut"])
    d["proposee"] = [f"{lundi + timedelta(weeks=i)}:1" for i in range(4)]
    d["seance"] = [(lundi + timedelta(weeks=i)).isoformat() for i in (0, 2, 3)]
    r = anim.post("/activite/atelier/new", data=d)
    a = _atelier(app, "Couture " + jeu["tag"])
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/ateliers/{a.id}/cree")
    page = _texte(anim.get(r.headers["Location"]))
    assert f"Couture {jeu['tag']} : atelier créé avec 3 séances" in page and "La salle est réservée à chaque date." in page
    assert (a.secteur, a.capacite_defaut, a.duree_defaut_minutes, a.espace_id, a.is_active) == (jeu["secteur"], 5, 120, jeu["cuisine"], True)
    s = _seances(app, a.id)
    assert [x.date_session for x in s] == [lundi, lundi + timedelta(weeks=2), lundi + timedelta(weeks=3)]
    assert {(x.heure_debut, x.heure_fin, x.capacite, x.espace_id, x.secteur, x.session_type) for x in s} == {
        ("10:00", "12:00", 5, jeu["cuisine"], jeu["secteur"], "COLLECTIF")}
    with app.app_context():
        assert Occupation.query.filter_by(espace_id=jeu["cuisine"]).count() == 3


def test_creer_sans_javascript_ni_dates_cochees(app, anim, jeu):
    """Sans « Voir les dates », ce sont les dates de la règle qui sont créées."""
    anim.post("/activite/atelier/new", data=saisie(jeu, espace_id="0"))
    s = _seances(app, _atelier(app, "Couture " + jeu["tag"]).id)
    assert len(s) == 4 and {x.espace_id for x in s} == {None}
    assert "ni-atelier__cadre" in _texte(anim.post("/ateliers/dates", data=saisie(jeu)))


def test_une_seule_fois(app, anim, jeu):
    d = saisie(jeu, fin="une", weekday=[])
    assert "Créer l'atelier et sa séance" in _calcul(anim, d)
    anim.post("/activite/atelier/new", data=d)
    assert [str(x.date_session) for x in _seances(app, _atelier(app, "Couture " + jeu["tag"]).id)] == [d["date_debut"]]


def test_un_atelier_en_rendez_vous_n_a_pas_de_serie(app, anim, jeu):
    d = saisie(jeu, type_atelier="INDIVIDUEL_MENSUEL")
    assert "En rendez-vous</h2>" in _calcul(anim, d)
    r = anim.post("/activite/atelier/new", data=d, follow_redirects=True)
    a = _atelier(app, "Couture " + jeu["tag"])
    assert "Ajouter un rendez-vous" in _texte(r) and _seances(app, a.id) == []
    page = _texte(anim.get(_page(a.id)))
    assert "En rendez-vous, une personne à la fois" in page and "Documents du mois" in page


def test_la_direction_choisit_le_secteur(app, jeu):
    direction = _essayer(app, "direction", None)[0]
    page = _texte(direction.get("/activite/atelier/new"))
    assert 'name="secteur" required' in page
    d = saisie(jeu)
    assert "Choisissez le secteur de l'atelier." in _calcul(direction, d)
    direction.post("/activite/atelier/new", data=d)
    assert _atelier(app, "Couture " + jeu["tag"]) is None
    direction.post("/activite/atelier/new", data=d | {"secteur": "Numérique"})
    assert _atelier(app, "Couture " + jeu["tag"]).secteur == "Numérique"


def test_ajouter_des_seances_reprend_les_habitudes(app, anim, jeu):
    chemin = f"/activite/atelier/{jeu['atelier']}/sessions/bulk"
    page = _texte(anim.get(chemin))
    assert 'name="weekday" value="1" checked' in page and 'name="heure_debut" value="14:00"' in page
    assert f'value="{jeu["info"]}" checked' in page and 'name="capacite"' in page and 'name="nom"' not in page
    suite = jeu["mardi"] + timedelta(weeks=2)  # la dernière déjà au programme
    d = saisie(jeu, weekday=["1"], date_debut=suite.isoformat(), date_fin=(suite + timedelta(weeks=2)).isoformat(),
               heure_debut="14:00", heure_fin="16:00", espace_id=str(jeu["info"]), capacite_defaut="", capacite="")
    calcul = _calcul(anim, d, jeu["atelier"])
    assert "pas de séance (déjà une séance ce jour-là)" in calcul and "Ajouter 2 séances" in calcul
    r = anim.post(chemin, data=d, follow_redirects=True)
    assert "2 séances ajoutées." in _texte(r) and "À venir : 5" in _texte(r)
    assert _seances(app, jeu["atelier"])[-1].capacite == 2  # vide : la capacité de l'atelier


def test_le_materiel_se_note_sur_chaque_seance(app, anim, jeu):
    from app.extensions import db
    from app.models import MaterielType, SessionMateriel
    with app.app_context():
        m = MaterielType(nom="Ordi " + jeu["tag"])
        db.session.add(m)
        db.session.commit()
        numero = m.id
    anim.post("/activite/atelier/new", data=saisie(jeu) | {f"quantite_{numero}": "3"})
    ids = [s.id for s in _seances(app, _atelier(app, "Couture " + jeu["tag"]).id)]
    with app.app_context():
        assert [x.quantite for x in SessionMateriel.query.filter(SessionMateriel.session_id.in_(ids))] == [3] * 4
