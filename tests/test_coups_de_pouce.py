"""Les dix petits services : appeler, écrire au groupe, l'appel au stylo, qui ne
vient plus, qui est là, les affiches, le mot du jour, les anniversaires.

Le point surveillé partout : aucun de ces raccourcis ne donne à voir un nom ou
des coordonnées que le compte n'a pas le droit de lire ailleurs.
"""
import uuid
from datetime import date, datetime, timedelta

import pytest
from test_nouvelle_interface import _client_droits, _essayer, _texte, comptes_fermes_ensuite  # noqa: F401
from test_selecteur_ateliers import _client_role

AUJ = date.today()


class Atelier:
    """Un atelier à nous, dans un secteur à nous."""

    def __init__(self, app, secteur=None, **champs):
        from app.extensions import db
        from app.models import AtelierActivite
        self.app, self.tag = app, uuid.uuid4().hex[:6]
        self.secteur = secteur or "Pouce-" + self.tag
        with app.app_context():
            a = AtelierActivite(nom="Tricot " + self.tag, secteur=self.secteur, **champs)
            db.session.add(a)
            db.session.commit()
            self.id, self.nom = a.id, a.nom

    def personne(self, prenom, secteur=None, inscrire=False, **champs):
        from app.extensions import db
        from app.models import InscriptionActivite, Participant
        with self.app.app_context():
            p = Participant(prenom=prenom, nom="N" + self.tag, created_secteur=secteur or self.secteur, **champs)
            db.session.add(p)
            db.session.flush()
            if inscrire:
                db.session.add(InscriptionActivite(atelier_id=self.id, participant_id=p.id))
            db.session.commit()
            return p.id

    def seance(self, jour=AUJ, presents=(), excuses=(), debut="09:30", fin="11:30", **champs):
        from app.extensions import db
        from app.models import PresenceActivite, SessionActivite
        with self.app.app_context():
            s = SessionActivite(**{"atelier_id": self.id, "secteur": self.secteur, "date_session": jour,
                                   "heure_debut": debut, "heure_fin": fin, "session_type": "COLLECTIF", **champs})
            db.session.add(s)
            db.session.flush()
            db.session.add_all([PresenceActivite(session_id=s.id, participant_id=p) for p in presents]
                               + [PresenceActivite(session_id=s.id, participant_id=p, presence_type="absent_excuse")
                                  for p in excuses])
            db.session.commit()
            return s.id


@pytest.fixture
def atelier(app):
    return Atelier(app)


def _anim(app, atelier, role="animateur"):
    return _essayer(app, role, atelier.secteur)[0]


def _connecte(app, client, fonction, *args, **kw):
    """Appelle le moteur comme le ferait une page ouverte par ce compte."""
    from flask_login import login_user

    from app.models import User
    with client.session_transaction() as sess:
        uid = int(str(sess["_user_id"]).split(".")[0])
    with app.test_request_context():
        from app.extensions import db
        login_user(db.session.get(User, uid))
        return fonction(*args, **kw)


# ------------------------------------------------------ 1 et 5 : sur l'appel

def test_le_numero_est_la_tant_que_la_personne_n_est_pas_notee(app, atelier):
    lina = atelier.personne("Lina", inscrire=True, telephone="06 11 22 33 44")
    s, c = atelier.seance(), _anim(app, atelier)
    page = _texte(c.get(f"/activite/session/{s}/emargement"))
    assert 'ni-gens__tel" href="tel:0611223344"' in page and "06 11 22 33 44" in page
    c.post(f"/appel/{s}/noter", data={"participant_id": lina, "etat": "present"})
    page = _texte(c.get(f"/activite/session/{s}/emargement"))
    assert "ni-gens__tel" not in page
    assert 'Téléphone : <a class="ni-lien" href="tel:0611223344">' in page


def test_pas_de_numero_sans_droit_sur_les_fiches_ni_pour_un_autre_secteur(app, atelier):
    atelier.personne("Lina", inscrire=True, telephone="0611223344")
    # Suivie ailleurs, inscrite ici, jamais venue : sa fiche n'est pas ouverte à l'animateur.
    atelier.personne("Omar", secteur="Ailleurs-" + atelier.tag, inscrire=True, telephone="0655667788")
    s = atelier.seance()
    page = _texte(_anim(app, atelier).get(f"/activite/session/{s}/emargement"))
    assert "Omar" in page and "0611223344" in page and "0655667788" not in page
    sans = _client_droits(app, "emargement:view", "emargement:edit", "scope:all_secteurs")
    page = _texte(sans.get(f"/activite/session/{s}/emargement"))
    assert "Lina" in page and "0611223344" not in page


def test_les_refus_de_photo_se_voient_et_se_taire_n_est_pas_accepter(app, atelier):
    atelier.personne("Lina", inscrire=True, droit_image_statut="refuse")
    s, c = atelier.seance(), _anim(app, atelier)
    page = _texte(c.get(f"/activite/session/{s}/emargement"))
    assert page.count('class="ni-sans-photo"') == 1 and "Photos : 1 refus." in page
    atelier.personne("Omar", inscrire=True)
    atelier.personne("Zoé", inscrire=True, droit_image_statut="accepte")
    page = _texte(c.get(f"/activite/session/{s}/emargement"))
    assert "Photos : 1 refus, 1 sans réponse. Sans réponse, demandez avant" in page


# -------------------------------------------------------- 3 : l'appel au stylo

def test_la_feuille_au_stylo_a_la_liste_et_des_lignes_vides(app, atelier):
    lina = atelier.personne("Lina", inscrire=True, telephone="0611223344", droit_image_statut="refuse")
    atelier.personne("Omar", inscrire=True)
    s, c = atelier.seance(presents=[lina]), _anim(app, atelier)
    page = _texte(c.get(f"/appel/{s}/papier"))
    assert page.count("<tr><td>") == 10 and "déjà noté présent" in page and "Pas de photo" in page
    assert "0611223344" not in page.split('class="ni-affiche"')[1], "les numéros ne s'impriment pas sans l'avoir demandé"
    page = _texte(c.get(f"/appel/{s}/papier?telephones=1"))
    assert "0611223344" in page and "détruisez-la au retour" in page
    assert f"/appel/{s}/papier" in _texte(c.get(f"/activite/session/{s}/emargement"))


def test_la_feuille_au_stylo_a_les_portes_de_l_emargement(app, atelier):
    s = atelier.seance()
    assert _essayer(app, "animateur", "Loin-" + atelier.tag)[0].get(f"/appel/{s}/papier").status_code == 403
    assert _client_droits(app, "participants:view").get(f"/appel/{s}/papier").status_code == 403


# ------------------------------------------------------ 4 : écrire au groupe

def test_les_courriels_du_groupe_sans_doublon_ni_adresse_cassee(app, atelier):
    atelier.personne("Lina", inscrire=True, email="Foyer@exemple.org")
    atelier.personne("Omar", inscrire=True, email="foyer@exemple.org ")
    atelier.personne("Rosa", inscrire=True, email="rosa@exemple.org")
    atelier.personne("Karim", inscrire=True, email="karim@exemple", telephone="0611223344")
    atelier.personne("Zoé", secteur="Ailleurs-" + atelier.tag, inscrire=True, email="zoe@exemple.org")
    page = _texte(_anim(app, atelier).get(f"/ateliers/{atelier.id}/courriels"))
    assert "readonly data-ni-courriels>Foyer@exemple.org; rosa@exemple.org</textarea>" in page
    assert 'href="mailto:?bcc=Foyer@exemple.org,rosa@exemple.org"' in page
    assert "Adresse mal écrite : karim@exemple" in page and "tel:0611223344" in page
    assert "zoe@exemple.org" not in page and "1 fiche suivie par un autre secteur" in page


def test_un_atelier_sans_inscription_propose_les_venues_recentes(app, atelier):
    lina = atelier.personne("Lina", email="lina@exemple.org")
    atelier.seance(AUJ - timedelta(days=7), presents=[lina])
    page = _texte(_anim(app, atelier).get(f"/ateliers/{atelier.id}/courriels"))
    assert "lina@exemple.org" in page and "Venues récentes : 1" in page


def test_les_courriels_restent_fermes_aux_autres(app, atelier):
    assert _essayer(app, "animateur", "Loin-" + atelier.tag)[0].get(
        f"/ateliers/{atelier.id}/courriels").status_code == 403
    assert _client_droits(app, "emargement:view", "scope:all_secteurs").get(
        f"/ateliers/{atelier.id}/courriels").status_code == 403


# --------------------------------------------------- 2 : on ne les voit plus

def _semaines(atelier, nombre, decalage=1):
    """Les ``nombre`` dernières dates hebdomadaires, de la plus récente à la plus ancienne."""
    return [AUJ - timedelta(days=decalage + 7 * i) for i in range(nombre)]


def test_trois_seances_manquees_et_on_s_inquiete(app, atelier):
    partie = atelier.personne("Partie", telephone="0611223344")
    excusee, fidele, passage = (atelier.personne(p) for p in ("Excusée", "Fidèle", "Passage"))
    for i, jour in enumerate(_semaines(atelier, 6)):
        anciens = [partie, excusee] if i >= 3 else []
        atelier.seance(jour, presents=[fidele, *anciens, *([passage] if i == 5 else [])],
                       excuses=[excusee] if i == 0 else [])
    page = _texte(_anim(app, atelier).get("/on-ne-les-voit-plus"))
    assert "Partie N" in page and "3 venues cette année" in page and "tel:0611223344" in page
    assert not any(f"{nom} N" in page for nom in ("Excusée", "Fidèle", "Passage"))


def test_deux_seances_manquees_ce_n_est_pas_encore_une_disparition(app, atelier):
    p, fidele = atelier.personne("Presque"), atelier.personne("Fidèle")
    for i, jour in enumerate(_semaines(atelier, 6)):
        atelier.seance(jour, presents=[fidele, *([p] if i >= 2 else [])])
    # Une séance dont personne n'a fait l'appel, une annulée et celle du jour ne prouvent rien.
    atelier.seance(AUJ - timedelta(days=50))
    atelier.seance(AUJ - timedelta(days=2), presents=[fidele], statut="annulee")
    atelier.seance(AUJ, presents=[fidele])
    assert "Presque" not in _texte(_anim(app, atelier).get("/on-ne-les-voit-plus"))


def test_qui_vient_le_lundi_n_a_pas_manque_le_jeudi(app, atelier):
    lundi, autre = atelier.personne("Lundi"), atelier.personne("Jeudi")
    for i in range(5):
        if i:  # n'a manqué qu'un seul de « ses » jours
            atelier.seance(AUJ - timedelta(days=4 + 7 * i), presents=[lundi])
        else:
            atelier.seance(AUJ - timedelta(days=4), presents=[autre])
        atelier.seance(AUJ - timedelta(days=1 + 7 * i), presents=[autre])
    assert "Lundi N" not in _texte(_anim(app, atelier).get("/on-ne-les-voit-plus"))


def test_un_atelier_qui_change_de_jour_ne_cache_pas_les_departs():
    from app.nouvelle_interface import ateliers  # noqa: F401  (ordre d'import)
    from app.nouvelle_interface.coups_de_pouce import _ne_vient_plus
    lundis = [date(2026, 3, 2) + timedelta(days=7 * i) for i in range(4)]
    mardis = [date(2026, 3, 31) + timedelta(days=7 * i) for i in range(6)]
    dates = sorted(lundis + mardis, reverse=True)
    assert _ne_vient_plus(set(lundis), set(), dates)
    assert not _ne_vient_plus(set(lundis), set(), sorted(lundis + mardis[:5], reverse=True))
    assert not _ne_vient_plus(set(lundis), {mardis[-1]}, dates)


def test_revue_ailleurs_au_centre_c_est_dit(app, atelier):
    p, fidele = atelier.personne("Voyageuse"), atelier.personne("Fidèle")
    for i, jour in enumerate(_semaines(atelier, 6)):
        atelier.seance(jour, presents=[fidele, *([p] if i >= 3 else [])])
    c = _anim(app, atelier)
    assert "Toujours au centre : revue" not in _texte(c.get("/on-ne-les-voit-plus"))
    Atelier(app).seance(AUJ - timedelta(days=2), presents=[p])
    page = _texte(c.get("/on-ne-les-voit-plus"))
    assert "Voyageuse N" in page and "Toujours au centre : revue" in page
    # Un autre secteur ne voit pas les absents du nôtre.
    assert "Voyageuse" not in _texte(_essayer(app, "animateur", "Loin-" + atelier.tag)[0].get("/on-ne-les-voit-plus"))


# ------------------------------------------------------- 9 : qui est là

def test_les_presents_maintenant_salle_par_salle(app, atelier):
    from app.nouvelle_interface import ateliers  # noqa: F401
    from app.nouvelle_interface.coups_de_pouce import dans_les_murs
    la, excuse, matin = (atelier.personne(p) for p in ("Lina", "Omar", "Rosa"))
    atelier.personne("Attendue", inscrire=True)
    atelier.seance(debut="14:00", fin="16:00", presents=[la], excuses=[excuse])
    atelier.seance(debut="09:00", fin="10:00", presents=[matin])
    atelier.seance(debut="14:30", fin="15:30")
    ailleurs = Atelier(app)
    ailleurs.seance(debut="14:00", fin="16:00", presents=[ailleurs.personne("Secrète")])
    c = _anim(app, atelier)
    vue = _connecte(app, c, dans_les_murs, datetime(AUJ.year, AUJ.month, AUJ.day, 15, 0))
    ici = [x for x in vue["lignes"] if x["nom"] == atelier.nom]
    assert sorted((x["nb"], x["attendus"]) for x in ici) == [(0, 1), (1, 1)]
    assert [g for x in ici for g in x["gens"]] == [f"Lina N{atelier.tag}"]
    autre = next(x for x in vue["lignes"] if x["nom"] == ailleurs.nom)
    assert autre["nb"] == 1 and autre["gens"] == [] and not autre["lien"], "un nombre, jamais les noms d'un autre secteur"
    assert vue["total"] >= 2 and vue["sans_appel"] >= 1
    # Un quart d'heure de marge, pas plus.
    noms = [x["nom"] for x in _connecte(app, c, dans_les_murs, datetime(AUJ.year, AUJ.month, AUJ.day, 13, 44))["lignes"]]
    assert atelier.nom not in noms
    page = _texte(c.get("/qui-est-la"))
    assert "Qui est là maintenant" in page and "ne remplace pas le tour des salles" in page and "Secrète" not in page


# -------------------------------------------------- 6 : l'affiche de la semaine

def test_l_affiche_de_la_semaine_ne_nomme_personne(app, atelier):
    lundi = date(2031, 3, 3)
    nom = f"Lina N{atelier.tag}"
    atelier.seance(lundi, presents=[atelier.personne("Lina", inscrire=True)], debut="14:00", fin="16:00")
    atelier.seance(lundi + timedelta(days=1), statut="annulee", debut="17:00", fin="18:00")
    rdv, autre = Atelier(app, type_atelier="INDIVIDUEL_MENSUEL"), Atelier(app)
    rdv.seance(None, session_type="INDIVIDUEL_MENSUEL", rdv_date=lundi)
    autre.seance(lundi + timedelta(days=6))
    c = _anim(app, atelier)
    page = _texte(c.get("/affiche-de-la-semaine?semaine=2031-03-05"))
    affiche = page.split('class="ni-affiche__tete"')[1]
    assert "Du 3 au 9 mars 2031" in affiche and "14 h à 16 h" in affiche
    assert atelier.nom in affiche and autre.nom in affiche, "tout le centre, comme le programme public"
    assert nom not in page and rdv.nom not in page and "17 h" not in affiche
    # Décocher un atelier : il quitte l'affiche, et le reste la semaine d'après.
    page = _texte(c.get(f"/affiche-de-la-semaine?semaine=2031-03-03&vu={atelier.id}&vu={autre.id}&a={atelier.id}"))
    assert autre.nom not in page.split('class="ni-affiche__tete"')[1] and autre.nom in page
    assert f"semaine=2031-03-10&sans={autre.id}" in page.replace("&amp;", "&")
    assert c.get("/affiche-de-la-semaine?semaine=nimporte").status_code == 200


def test_le_vendredi_on_prepare_la_semaine_suivante():
    from app.nouvelle_interface import ateliers  # noqa: F401
    from app.nouvelle_interface.coups_de_pouce import semaine_par_defaut
    assert semaine_par_defaut(date(2026, 3, 5)) == date(2026, 3, 2)
    assert semaine_par_defaut(date(2026, 3, 6)) == semaine_par_defaut(date(2026, 3, 8)) == date(2026, 3, 9)


# -------------------------------------------------------- 8 : l'affiche Wi-Fi

def test_l_affiche_wifi_ne_garde_rien(app):
    c, cle = _essayer(app, "accueil")[0], "Lilas;" + uuid.uuid4().hex[:10]
    r = c.post("/affiche-wifi", data={"reseau": "Centre Public", "cle": cle})
    page = _texte(r)
    assert r.status_code == 200 and "<svg" in page and cle in page and "Centre Public" in page
    assert r.headers["Cache-Control"] == "no-store"
    assert cle not in _texte(c.get("/affiche-wifi"))
    from app.extensions import db
    from app.models import AuditLog, InstanceSettings
    with app.app_context():
        assert not AuditLog.query.filter(db.or_(AuditLog.details.contains(cle), AuditLog.cible.contains(cle))).count()
        reglages = InstanceSettings.query.first()
        assert reglages is None or all(cle not in str(getattr(reglages, col.name)) for col in InstanceSettings.__table__.columns)


def test_le_code_wifi_est_celui_que_les_telephones_lisent(app, monkeypatch):
    from app.nouvelle_interface import ateliers  # noqa: F401
    from app.nouvelle_interface import coups_de_pouce
    lus, vrai = [], coups_de_pouce.segno.make
    monkeypatch.setattr(coups_de_pouce.segno, "make", lambda texte, **k: lus.append(texte) or vrai(texte, **k))
    coups_de_pouce.wifi("Centre; public", 'mot:de"passe', False)
    coups_de_pouce.wifi("Ouvert", "", True)
    # Les ; et les : du mot de passe doivent être protégés, sinon le téléphone lit un mot de passe tronqué.
    assert lus[0] == r'WIFI:T:WPA;S:Centre\; public;P:mot\:de\"passe;;'
    assert "T:WPA" not in lus[1] and "P:" not in lus[1] and "H:true" in lus[1]


@pytest.mark.parametrize("reseau, cle, mot", [("", "12345678", "nom du réseau"), ("Centre", "court", "entre 8 et 63"),
                                              ("é" * 20, "12345678", "trop long")])
def test_un_wifi_mal_rempli_garde_la_saisie(app, reseau, cle, mot):
    r = _essayer(app, "accueil")[0].post("/affiche-wifi", data={"reseau": reseau, "cle": cle})
    assert r.status_code == 400 and mot in _texte(r) and "L'affiche n'est pas faite" in _texte(r) and cle in _texte(r)


# --------------------------------------------------------- 7 : le mot du jour

@pytest.fixture
def sans_mot(app):
    from app.nouvelle_interface import ateliers  # noqa: F401
    from app.nouvelle_interface.coups_de_pouce import noter_mot
    yield
    with app.app_context():
        noter_mot("", "0", "")


def test_le_mot_du_jour_se_lit_dans_les_deux_interfaces(app, sans_mot):
    auteur, ancien = _essayer(app, "accueil")[0], _client_role(app, "animateur", "Numérique")[0]
    mot = "Chaudière en panne " + uuid.uuid4().hex[:6] + " <b>"
    auteur.post("/mot-du-jour", data={"mot": mot, "duree": "0"})
    for page in (auteur.get("/aujourdhui"), ancien.get("/dashboard")):
        texte = page.get_data(as_text=True)
        assert mot.replace("<b>", "&lt;b&gt;") in texte and "Rôle test, aujourd" in texte
    from app.models import AuditLog
    with app.app_context():
        trace = AuditLog.query.filter_by(action="mot_du_jour.ecrit").order_by(AuditLog.id.desc()).first()
        assert trace and "Chaudière" not in f"{trace.details}{trace.cible}"
    # Toute l'équipe peut le remplacer ou l'effacer, même depuis l'ancienne interface.
    ancien.post("/mot-du-jour", data={"geste": "effacer"})
    assert "Chaudière en panne" not in _texte(auteur.get("/aujourdhui"))


def test_le_mot_du_jour_s_efface_tout_seul(app, sans_mot):
    from app.nouvelle_interface.coups_de_pouce import mot_du_jour, noter_mot
    with app.app_context():
        for duree, jours in (("0", 0), ("1", 1), ("7", 7)):
            noter_mot("Bonjour", duree, "Dominique")
            assert mot_du_jour(AUJ + timedelta(days=jours))["texte"] == "Bonjour"
            assert mot_du_jour(AUJ + timedelta(days=jours + 1)) is None


def test_un_mot_vide_ou_trop_long_ne_remplace_rien(app, sans_mot):
    c = _essayer(app, "accueil")[0]
    c.post("/mot-du-jour", data={"mot": "Réunion à 14 h", "duree": "1"})
    for mauvais in ("   ", "a" * 201):
        page = _texte(c.post("/mot-du-jour", data={"mot": mauvais}, follow_redirects=True))
        assert "Rien n'a été enregistré" in page and "Réunion à 14 h" in page


# ------------------------------------------------------- 10 : les anniversaires

def test_les_anniversaires_de_la_semaine(app, atelier):
    from app.nouvelle_interface import ateliers  # noqa: F401
    from app.nouvelle_interface.coups_de_pouce import anniversaires
    lundi = date(2027, 5, 3)
    ici = {"Lina": date(1950, 5, 3), "Omar": date(1980, 5, 9), "Tard": date(1980, 5, 10), "Hier": date(1980, 5, 2)}
    gens = {p: atelier.personne(p, date_naissance=d) for p, d in ici.items()}
    atelier.personne("Jamais", date_naissance=date(1990, 5, 4))  # pas encore venue
    atelier.seance(AUJ - timedelta(days=3), presents=list(gens.values()))
    c = _anim(app, atelier)

    def qui(jour):
        lignes = (_connecte(app, c, anniversaires, jour) or {"lignes": []})["lignes"]
        return [(x["nom"].split()[0], x["quand"]) for x in lignes]

    assert qui(lundi) == [("Lina", "Aujourd'hui"), ("Omar", "Dimanche 9 mai")]


def test_le_premier_janvier_et_le_29_fevrier(app, atelier):
    from app.nouvelle_interface import ateliers  # noqa: F401
    from app.nouvelle_interface.coups_de_pouce import anniversaires
    gens = [atelier.personne(p, date_naissance=d) for p, d in (("Inconnu", date(1960, 1, 1)), ("Deux", date(1960, 1, 2)),
                                                               ("Bissextile", date(1960, 2, 29)))]
    atelier.seance(AUJ - timedelta(days=3), presents=gens)
    c = _anim(app, atelier)
    noms = lambda j: [x["nom"].split()[0] for x in (_connecte(app, c, anniversaires, j) or {"lignes": []})["lignes"]]  # noqa: E731
    assert noms(date(2027, 1, 1)) == ["Deux"], "le 1er janvier est la date des naissances inconnues"
    assert noms(date(2027, 2, 27)) == ["Bissextile"] and noms(date(2024, 2, 29)) == ["Bissextile"]


def test_les_anniversaires_suivent_la_portee(app, atelier):
    p = atelier.personne("Lina", date_naissance=AUJ.replace(year=1960) if (AUJ.month, AUJ.day) != (1, 1) else date(1960, 1, 2))
    atelier.seance(AUJ - timedelta(days=3), presents=[p])
    assert f"Lina N{atelier.tag}" in _texte(_anim(app, atelier).get("/aujourdhui"))
    for c in (_essayer(app, "animateur", "Loin-" + atelier.tag)[0], _client_droits(app, "dashboard:view", "emargement:view")):
        assert f"Lina N{atelier.tag}" not in _texte(c.get("/aujourdhui"))


# ---------------------------------------------------------------- ensemble

@pytest.mark.parametrize("url", ["/on-ne-les-voit-plus", "/qui-est-la", "/affiche-de-la-semaine", "/affiche-wifi"])
def test_l_ancienne_interface_n_ouvre_pas_ces_ecrans(app, url):
    r = _client_role(app, "animateur", "Numérique")[0].get(url)
    assert r.status_code == 302 and r.location.endswith("/dashboard")
    assert _essayer(app, "animateur")[0].get(url).status_code == 200
    assert app.test_client().get(url).status_code in (302, 401)
