"""Nouvelle interface, étape 3 : chercher une personne, lire sa fiche, l'ajouter.

Ce qui est vérifié ici : une fiche fermée dans l'annuaire habituel l'est aussi
ici, rien de déjà noté n'est écrasé, et les venues sont celles des statistiques.
"""
import uuid
from datetime import date, timedelta

import pytest
from test_nouvelle_interface import _client_droits, _essayer, _texte, comptes_fermes_ensuite  # noqa: F401
from test_selecteur_ateliers import _client_role

AJAX = {"X-Appel": "1"}


def _lettres():
    """Un suffixe sans chiffre : l'application normalise les noms de ville, et un nom n'en contient pas."""
    return "".join(chr(ord("a") + int(c, 16)) for c in uuid.uuid4().hex[:6])


def _corps(reponse):
    """La page seule, sans le menu ni la fiche d'aide."""
    page = _texte(reponse)
    assert 'class="ni-page ' in page
    return page.split('class="ni-page ')[1].split('class="ni-aide')[0]


@pytest.fixture
def jeu(app):
    """Ana vient souvent, sa fiche est pleine ; Rosa n'est jamais venue, sa fiche
    est vide ; Zoé est d'un autre secteur."""
    from app.extensions import db
    from app.models import AtelierActivite, Participant, PresenceActivite, Quartier, SessionActivite
    tag = _lettres()
    secteur, auj = "Pers-" + tag, date.today()
    tel = str(uuid.uuid4().int)[:8]
    with app.app_context():
        q, q2 = Quartier(nom="Tilleuls " + tag, ville="Ville" + tag), Quartier(nom="Gare " + tag, ville="Autre" + tag)
        atelier = AtelierActivite(nom="Ordi " + tag, secteur=secteur)
        ailleurs = AtelierActivite(nom="Cuisine " + tag, secteur="Ailleurs-" + tag)
        db.session.add_all([q, q2, atelier, ailleurs])
        db.session.flush()
        ana = Participant(nom="Silva" + tag, prenom="Ana", created_secteur=secteur, ville=q.ville, quartier_id=q.id,
                          genre="Femme", date_naissance=date(auj.year - 70, 1, 1), droit_image_statut="accepte",
                          telephone=" ".join(["06"] + [tel[i:i + 2] for i in range(0, 8, 2)]), email=f"ana{tag}@exemple.fr")
        rosa = Participant(nom="Moreno" + tag, prenom="Rosa", created_secteur=secteur)
        zoe = Participant(nom="Loin" + tag, prenom="Zoé", created_secteur="Ailleurs-" + tag, ville="Ville" + tag,
                          date_naissance=date(1950, 5, 6), telephone="01" + tel, email=f"zoe{tag}@exemple.fr",
                          adresse="3 rue Secrète")
        db.session.add_all([ana, rosa, zoe])
        db.session.flush()

        def seance(jour, a=atelier, statut="realisee", etat=None):
            s = SessionActivite(atelier_id=a.id, secteur=a.secteur, date_session=jour, heure_debut="09:30",
                                heure_fin="11:30", session_type="COLLECTIF", statut=statut)
            db.session.add(s)
            db.session.flush()
            if etat:
                db.session.add(PresenceActivite(session_id=s.id, participant_id=ana.id, presence_type=etat))
            return s

        seance(auj - timedelta(days=2), etat="present")
        seance(auj - timedelta(days=9), etat="retard")
        seance(auj - timedelta(days=5), etat="absent_excuse")
        seance(auj - timedelta(days=4), etat="present", statut="annulee")
        seance(auj - timedelta(days=3), a=ailleurs, etat="present")
        demain, chez_eux = seance(auj + timedelta(days=1)), seance(auj + timedelta(days=1), a=ailleurs)
        db.session.commit()
        return {"tag": tag, "secteur": secteur, "tel": tel, "atelier": atelier.id, "ailleurs": ailleurs.id,
                "demain": demain.id, "chez_eux": chez_eux.id, "quartier": q.id, "quartier2": q2.id,
                "ana": ana.id, "rosa": rosa.id, "zoe": zoe.id}


@pytest.fixture
def client(app, jeu):
    return _essayer(app, "animateur", jeu["secteur"])[0]


def _fiche(jeu, qui):
    return f"/participants/{jeu[qui]}/synthese"


def _chercher(client, texte):
    return _texte(client.get("/personnes/chercher", query_string={"q": texte}, headers=AJAX))


def _personne(app, numero):
    from app.extensions import db
    from app.models import Participant
    with app.app_context():
        p = db.session.get(Participant, numero)
        return {c.name: getattr(p, c.name) for c in Participant.__table__.columns}


# ------------------------------------------------------------- l'ancienne reste

def test_les_ecrans_habituels_ne_changent_pas(app, jeu):
    client, _ = _client_role(app, "animateur", jeu["secteur"])
    for url in ("/participants/", _fiche(jeu, "ana"), "/participants/new"):
        r = client.get(url)
        assert r.status_code == 200
        assert 'class="ni-' not in _texte(r)
        assert 'name="vue"' not in _texte(r)


def test_les_ecrans_complets_restent_ouverts(client, jeu):
    for url in ("/participants/?vue=complete", _fiche(jeu, "ana") + "?vue=complete", "/participants/new?vue=complete",
                _fiche(jeu, "ana") + "?q_famille=Mor", f"/participants/?quartier_id={jeu['quartier']}",
                "/participants/?naissance=sans"):
        r = client.get(url)
        assert r.status_code == 200, url
        assert 'class="ni-page ' not in _texte(r), url
    assert "ni-personnes" in _texte(client.get("/participants/?q=ana&ville="))


def test_les_filtres_de_la_liste_complete_y_restent(client):
    page = _texte(client.get("/participants/?vue=complete"))
    assert '<input type="hidden" name="vue" value="complete">' in page
    for texte in ("Réinitialiser", "Avec e-mail"):
        assert "vue=complete" in page.split(f">{texte}</a>")[0].rsplit("<a ", 1)[1], texte


def test_la_famille_se_lit_sur_la_fiche(app, jeu):
    client = _essayer(app, "direction", jeu["secteur"])[0]
    assert "Sa famille" not in _corps(client.get(_fiche(jeu, "ana")))
    client.post(f"/participants/{jeu['ana']}/foyer/rapprocher", data={"autre_participant_id": jeu["rosa"]})
    page = _corps(client.get(_fiche(jeu, "ana")))
    assert 'id="famille"' in page and "Rosa Moreno" + jeu["tag"] in page and _fiche(jeu, "rosa") in page


def test_apres_un_enregistrement_on_reste_sur_la_fiche_complete(app, jeu):
    client = _essayer(app, "direction", jeu["secteur"])[0]
    url = f"/participants/{jeu['ana']}/foyer/rapprocher"
    avant = "http://localhost" + _fiche(jeu, "ana")
    for referer, attendu in ((avant + "?vue=complete", True), (avant + "?q_famille=x", True), (avant, False), (None, False)):
        r = client.post(url, data={"autre_participant_id": jeu["rosa"]}, headers={"Referer": referer} if referer else {})
        assert r.status_code in (302, 303)
        assert ("vue=complete" in r.location) is attendu, referer
        assert f"/participants/{jeu['ana']}/synthese" in r.location


# ------------------------------------------------------------------ la recherche

def test_sans_recherche_les_dernieres_venues(client, jeu):
    page = _texte(client.get("/participants/"))
    assert "Personnes venues récemment" in page
    assert "Silva" + jeu["tag"] in page
    assert "Moreno" + jeu["tag"] not in page  # jamais venue
    assert "Loin" + jeu["tag"] not in page


@pytest.mark.parametrize("ecrire", [
    lambda j: "silva" + j["tag"], lambda j: f"ANA silva{j['tag']}", lambda j: f"Silva{j['tag']} ana",
    lambda j: f"ana{j['tag']}@exemple", lambda j: "06" + j["tel"], lambda j: "+33 6 " + j["tel"],
    lambda j: "0033 6" + j["tel"], lambda j: "06." + ".".join(j["tel"][i:i + 2] for i in range(0, 8, 2)),
])
def test_retrouver_quelqu_un(client, jeu, ecrire):
    page = _chercher(client, ecrire(jeu))
    assert "1 personne trouvée" in page
    assert _fiche(jeu, "ana") in page
    assert "Dernière venue" in page


def test_le_telephone_enregistre_sans_espaces_se_retrouve_aussi_avec(app, client, jeu):
    from app.extensions import db
    from app.models import Participant
    autre = str(uuid.uuid4().int)[:8]
    with app.app_context():
        db.session.get(Participant, jeu["rosa"]).telephone = "+337" + autre
        db.session.commit()
    assert _fiche(jeu, "rosa") in _chercher(client, "07 " + " ".join(autre[i:i + 2] for i in range(0, 8, 2)))


def test_un_signe_special_ne_trouve_pas_tout_le_monde(client):
    for texte in ("%%", "__", "((", "''", "% _"):
        assert "Personnes venues récemment" in _chercher(client, texte), texte


def test_une_adresse_avec_un_tiret_bas_se_retrouve(app, client, jeu):
    from app.extensions import db
    from app.models import Participant
    with app.app_context():
        db.session.get(Participant, jeu["rosa"]).email = f"Rosa_M.{jeu['tag']}@exemple.fr"
        db.session.commit()
    assert _fiche(jeu, "rosa") in _chercher(client, f"rosa_m.{jeu['tag']}@ex")
    assert _fiche(jeu, "rosa") not in _chercher(client, f"rosaxm.{jeu['tag']}@ex")


def test_une_personne_d_un_autre_secteur_se_reconnait_sans_ses_coordonnees(client, jeu):
    page = _chercher(client, "zoé loin" + jeu["tag"])
    assert "Suivies par un autre secteur" in page and "Loin" + jeu["tag"] in page and "1950" in page
    for secret in (_fiche(jeu, "zoe"), jeu["tel"], "exemple.fr", "rue Secrète", "06/05", "5 mai"):
        assert secret not in page
    # Ni la page, ni le résumé, ni les gestes ne s'ouvrent.
    assert client.get(_fiche(jeu, "zoe")).status_code == 403
    assert client.get(f"/personnes/{jeu['zoe']}/resume", headers=AJAX).status_code == 403
    assert client.post(f"/personnes/{jeu['zoe']}/completer", data={"telephone": "1"}).status_code == 403
    assert client.post(f"/personnes/{jeu['zoe']}/inscrire", data={"choix": f"atelier-{jeu['atelier']}"}).status_code == 403


def test_une_fiche_sans_secteur_est_signalee_elle_aussi(app, client, jeu):
    from app.extensions import db
    from app.models import Participant
    with app.app_context():
        db.session.add(Participant(nom="Orphelin" + jeu["tag"], prenom="Luc"))
        db.session.commit()
    assert "Orphelin" + jeu["tag"] in _chercher(client, "orphelin" + jeu["tag"])


def test_la_direction_ouvre_tout(app, jeu):
    client = _essayer(app, "direction", "Numérique")[0]
    page = _chercher(client, jeu["tag"])
    assert "3 personnes trouvées" in page and "autre secteur" not in page
    assert client.get(_fiche(jeu, "zoe")).status_code == 200


def test_personne_a_ce_nom_propose_de_l_ajouter(client, jeu):
    page = _chercher(client, "inès durand" + jeu["tag"])
    assert "Personne à ce nom" in page
    assert "Ajouter Inès Durand" + jeu["tag"] in page
    lien = page.split('href="')[1].split('"')[0]
    formulaire = _texte(client.get(lien))
    assert 'name="prenom" required autocomplete="off" maxlength="120" value="Inès"' in formulaire
    assert f'value="Durand{jeu["tag"]}"' in formulaire


def test_les_fiches_anonymisees_ne_sortent_pas(app, client, jeu):
    from app.extensions import db
    from app.models import Participant
    with app.app_context():
        db.session.add(Participant(nom="ANONYME-" + jeu["tag"], prenom="X", created_secteur=jeu["secteur"]))
        db.session.commit()
    assert "ANONYME" not in _chercher(client, jeu["tag"])


def test_les_morceaux_de_page_ouverts_seuls_menent_a_la_page(client, jeu):
    r = client.get("/personnes/chercher?q=ana")
    assert r.status_code == 302 and r.location.endswith("/participants/?q=ana")
    r = client.get(f"/personnes/{jeu['ana']}/resume")
    assert r.status_code == 302 and r.location.endswith(_fiche(jeu, "ana"))


def test_sans_secteur_un_message_pas_une_erreur(app):
    client = _client_droits(app, "participants:view")
    from app.extensions import db
    from app.models import User
    with app.app_context():
        u = User.query.order_by(User.id.desc()).first()
        u.secteur_assigne = None
        db.session.commit()
    r = client.get("/participants/")
    assert r.status_code == 200 and "pas encore de secteur" in _texte(r)
    assert "Ajouter une personne" not in _texte(r)


def test_sans_le_droit_rien_ne_s_ouvre(app, jeu):
    client = _client_droits(app, "dashboard:view")
    for url in ("/participants/", "/personnes/chercher", f"/personnes/{jeu['ana']}/resume", _fiche(jeu, "ana")):
        assert client.get(url, headers=AJAX).status_code == 403, url


# ---------------------------------------------------------------------- la fiche

def test_les_venues_sont_celles_des_statistiques(app, client, jeu):
    page = _corps(client.get(_fiche(jeu, "ana")))
    assert "Ana Silva" + jeu["tag"] in page and "70 ans" in page and "Tilleuls " + jeu["tag"] in page
    # Deux venues chez nous : ni l'excusée, ni la séance annulée, ni l'autre secteur.
    assert "2 venues depuis le" in page
    assert "Cuisine " + jeu["tag"] not in page
    assert "Excus" in page  # l'excuse se lit dans les séances, sans compter
    # La direction voit aussi l'autre secteur.
    page = _texte(_essayer(app, "direction", "Numérique")[0].get(_fiche(jeu, "ana")))
    assert "3 venues depuis le" in page and "Cuisine " + jeu["tag"] in page


def test_les_barres_disent_la_meme_chose_que_la_phrase(app):
    from app.nouvelle_interface.personnes import _par_mois
    auj = date(2026, 3, 15)
    r = _par_mois([date(2026, 3, 1), date(2026, 3, 8), date(2026, 1, 5), date(2025, 4, 1), date(2025, 3, 31)], auj)
    assert [b["nb"] for b in r["barres"]] == [1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 2]
    assert r["barres"][0]["nom"] == "avril 2025" and r["barres"][-1]["nom"] == "mars 2026"
    assert r["barres"][-1]["part"] == 1 and r["barres"][0]["part"] == 0.5
    assert r["phrase"] == "Sur douze mois : 4 venues, réparties sur 3 mois."
    assert _par_mois([date(2020, 1, 1)], auj) is None  # pas de graphique vide


def test_une_personne_jamais_venue(client, jeu):
    page = _texte(client.get(_fiche(jeu, "rosa")))
    assert "Aucune venue notée dans vos séances." in page and "ni-mois" not in page
    assert "Il manque : date de naissance, genre, ville, quartier, téléphone, droit à l'image." in page


def test_une_fiche_pleine_ne_reclame_rien(client, jeu):
    assert "À compléter" not in _corps(client.get(_fiche(jeu, "ana")))


def test_completer_ne_remplit_que_les_vides(app, client, jeu):
    avant = _personne(app, jeu["ana"])
    client.post(f"/personnes/{jeu['ana']}/completer", data={
        "telephone": "0100000000", "ville": "Ailleurs", "date_naissance": "2000-01-01", "genre": "Homme",
        "quartier_id": jeu["quartier2"], "droit_image_statut": "refuse", "nom": "Pirate", "created_secteur": "Pirate"})
    assert {**_personne(app, jeu["ana"]), "updated_at": None} == {**avant, "updated_at": None} \
        if "updated_at" in avant else _personne(app, jeu["ana"]) == avant

    r = client.post(f"/personnes/{jeu['rosa']}/completer", follow_redirects=True, data={
        "telephone": "06 11 22 33 44", "ville": "Ville" + jeu["tag"], "date_naissance": "1961-02-03", "genre": "Femme",
        "quartier_id": jeu["quartier"], "droit_image_statut": "accepte", "nom": "Pirate"})
    assert "La fiche est complétée." in _texte(r) and "À compléter" not in _corps(r)
    p = _personne(app, jeu["rosa"])
    assert (p["telephone"], p["ville"], p["date_naissance"], p["quartier_id"], p["droit_image_statut"], p["nom"]) == (
        "06 11 22 33 44", "Ville" + jeu["tag"], date(1961, 2, 3), jeu["quartier"], "accepte", "Moreno" + jeu["tag"])
    assert p["genre"] and p["droit_image_date"] == date.today() and p["droit_image_recueilli_par"]


def test_completer_en_partie_garde_le_reste_vide(app, client, jeu):
    client.post(f"/personnes/{jeu['rosa']}/completer", data={"telephone": "0611223344", "date_naissance": "", "ville": ""})
    p = _personne(app, jeu["rosa"])
    assert p["telephone"] == "0611223344" and p["date_naissance"] is None and not p["ville"]
    r = client.post(f"/personnes/{jeu['rosa']}/completer", data={}, follow_redirects=True)
    assert "Rien n'était rempli" in _texte(r)


def test_un_quartier_d_une_autre_ville_est_refuse(app, client, jeu):
    client.post(f"/personnes/{jeu['rosa']}/completer", data={"ville": "Ville" + jeu["tag"], "quartier_id": jeu["quartier2"]})
    p = _personne(app, jeu["rosa"])
    assert p["ville"] == "Ville" + jeu["tag"] and p["quartier_id"] is None


@pytest.mark.parametrize("jour", ["2999-01-01", "0202-05-06", "hier"])
def test_une_date_de_naissance_impossible_ne_s_enregistre_pas(app, client, jeu, jour):
    r = client.post(f"/personnes/{jeu['rosa']}/completer", data={"date_naissance": jour, "telephone": "0611"},
                    follow_redirects=True)
    assert "date de naissance" in _texte(r) and "est complétée" not in _texte(r)
    assert _personne(app, jeu["rosa"])["telephone"] is None


def test_lire_sans_pouvoir_modifier(app, jeu):
    client = _client_droits(app, "participants:view", "participants:view_all")
    page = _corps(client.get(_fiche(jeu, "rosa")))
    assert "Vous pouvez lire cette fiche, pas la modifier" in page
    for absent in ("Compléter maintenant", ">Modifier<", "Inscrire à", "Passeport", "Adhésion et participation",
                   "Parcours d'insertion", "Bulletin"):
        assert absent not in page, absent
    assert client.post(f"/personnes/{jeu['rosa']}/completer", data={"telephone": "1"}).status_code == 403
    assert client.post(f"/personnes/{jeu['rosa']}/inscrire", data={"choix": "atelier-1"}).status_code == 403


@pytest.mark.parametrize("role", ["animateur", "accueil", "direction", "responsable_secteur"])
def test_chaque_lien_de_la_fiche_s_ouvre(app, jeu, role):
    import re
    client = _essayer(app, role, jeu["secteur"])[0]
    liens = set(re.findall(r'href="(/[^"#]*)', _corps(client.get(_fiche(jeu, "ana")))))
    assert len(liens) >= 3
    for url in liens:
        assert client.get(url, follow_redirects=True).status_code == 200, (role, url)


# ---------------------------------------------------------------- les inscriptions

def test_inscrire_a_un_atelier_puis_a_une_seance(app, client, jeu):
    from app.models import InscriptionActivite
    page = _texte(client.get(_fiche(jeu, "rosa")))
    assert f'value="atelier-{jeu["atelier"]}"' in page and f'value="seance-{jeu["demain"]}"' in page
    assert f'atelier-{jeu["ailleurs"]}"' not in page and f'seance-{jeu["chez_eux"]}"' not in page

    adresse = f"/personnes/{jeu['rosa']}/inscrire"
    page = _texte(client.post(adresse, data={"choix": f"seance-{jeu['demain']}"}, follow_redirects=True))
    assert "Inscription faite" in page and f'value="seance-{jeu["demain"]}"' not in page
    page = _texte(client.post(adresse, data={"choix": f"atelier-{jeu['atelier']}"}, follow_redirects=True))
    assert "Toutes les séances" in page and f'value="atelier-{jeu["atelier"]}"' not in page
    # Deux fois de suite (double clic) : pas de doublon.
    page = _texte(client.post(adresse, data={"choix": f"atelier-{jeu['atelier']}"}, follow_redirects=True))
    assert "figure déjà sur la liste" in page
    with app.app_context():
        assert InscriptionActivite.query.filter_by(participant_id=jeu["rosa"]).count() == 2


def test_un_atelier_complet_met_en_liste_d_attente(app, client, jeu):
    from app.extensions import db
    from app.models import AtelierActivite
    with app.app_context():
        db.session.get(AtelierActivite, jeu["atelier"]).capacite_defaut = 1
        db.session.commit()
    choix = {"choix": f"atelier-{jeu['atelier']}"}
    assert "Inscription faite" in _texte(client.post(f"/personnes/{jeu['ana']}/inscrire", data=choix, follow_redirects=True))
    page = _texte(client.post(f"/personnes/{jeu['rosa']}/inscrire", data=choix, follow_redirects=True))
    assert "passe en liste d'attente" in page and "<span>Liste d'attente</span>" in page


def test_on_n_inscrit_pas_chez_les_autres(client, jeu):
    adresse = f"/personnes/{jeu['rosa']}/inscrire"
    for choix in (f"atelier-{jeu['ailleurs']}", f"seance-{jeu['chez_eux']}"):
        assert client.post(adresse, data={"choix": choix}).status_code == 403
    for choix in ("", "atelier-", "atelier-abc", "autre-1", "seance-99999999"):
        r = client.post(adresse, data={"choix": choix}, follow_redirects=True)
        assert r.status_code == 200 and "Inscription faite" not in _texte(r)


# ---------------------------------------------------------------------- l'ajout

def test_ajouter_une_personne(app, client, jeu):
    from app.models import Participant
    nom = "Neuf" + jeu["tag"]
    r = client.post("/participants/new", data={"prenom": "Inès", "nom": nom, "ville": "Ville" + jeu["tag"],
                                               "quartier_id": jeu["quartier"], "droit_image_statut": "refuse"})
    with app.app_context():
        p = Participant.query.filter_by(nom=nom).one()
        assert (p.prenom, p.created_secteur, p.quartier_id, p.droit_image_statut) == (
            "Inès", jeu["secteur"], jeu["quartier"], "refuse")
        numero = p.id
    assert r.location.endswith(f"/participants/{numero}/synthese")
    page = _texte(client.get(r.location))
    assert "est créée" in page and "Photos et vidéos : la personne refuse" in page


def test_une_erreur_ne_fait_pas_tout_retaper(app, client, jeu):
    from app.models import Participant
    r = client.post("/participants/new", data={"prenom": "Inès", "nom": "Neuf" + jeu["tag"], "email": "pas une adresse",
                                               "telephone": "0612", "adresse": "4 rue du Test"})
    page = _texte(r)
    assert r.status_code == 200 and "Adresse e-mail invalide" in page
    for garde in ("Inès", "Neuf" + jeu["tag"], "0612", "4 rue du Test", "pas une adresse"):
        assert f'value="{garde}"' in page
    page = _texte(client.post("/participants/new", data={"prenom": "Inès", "nom": " "}))
    assert "sont obligatoires" in page and 'value="Inès"' in page
    with app.app_context():
        assert Participant.query.filter_by(nom="Neuf" + jeu["tag"]).count() == 0


def test_une_fiche_en_double_est_signalee_avant(app, client, jeu):
    from app.models import Participant
    saisie = {"prenom": "Zoé", "nom": "Loin" + jeu["tag"], "telephone": "0612"}
    page = _texte(client.post("/participants/new", data=saisie))
    assert "a peut-être déjà une fiche" in page and 'value="0612"' in page
    assert _fiche(jeu, "zoe") not in page and jeu["tel"] not in page  # autre secteur : ni lien, ni téléphone
    page = _texte(client.post("/participants/new", data={"prenom": "Ana", "nom": "Silva" + jeu["tag"]}))
    assert _fiche(jeu, "ana") in page and "C'est cette personne" in page
    client.post("/participants/new", data={**saisie, "force_creation": "1"})
    with app.app_context():
        assert Participant.query.filter_by(nom="Loin" + jeu["tag"]).count() == 2
