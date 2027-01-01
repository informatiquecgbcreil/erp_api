"""Équipe, partenaires et bilans dans la nouvelle interface.

Les quatre règles du centre : une signature vaut pour toutes les réponses
envoyées ensemble et reste sur chacune ; une séance le jour demandé prévient
sans bloquer ; on reprend des nouvelles au bout de deux semaines, réglable ;
les bénévoles cochés ensemble reçoivent tous la même durée.
"""
import io
import re
import uuid
from datetime import date, timedelta

import pytest
from test_espace_salarie import _bareme, _fiche
from test_nouvelle_interface import _client_droits, _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_finances import _lire, _vu

from tests.conftest import signature_tracee

AUJOURD_HUI = date.today()
#: Aucun autre test n'y écrit : les bilans comptent toute l'année, et ne nomment
#: que les deux premiers financements.
ANNEE_VIDE = 2011


def _ecran(page):
    """Le texte de l'écran, sans les scripts de la page."""
    return _vu(re.sub(r"(?s)<script.*?</script>", "", page))


def _suf():
    return uuid.uuid4().hex[:8]


def _jour_libre(n=0):
    """Un jour à venir sans autre test dessus : loin, et différent à chaque fois."""
    return AUJOURD_HUI + timedelta(days=400 + int(uuid.uuid4().int % 4000) + n)


def _personne(app, role="animateur", secteur="Numérique"):
    """Quelqu'un de l'équipe, sa fiche reliée à son compte, dans la nouvelle interface."""
    client, email = _essayer(app, role, secteur)
    suf = _suf()
    with app.app_context():
        from app.models import User
        uid = User.query.filter_by(email=email).first().id
    sid = _fiche(app, f"Nom{suf}", f"Pren{suf}", secteur=secteur, user_id=uid)
    return client, sid, f"Pren{suf} Nom{suf}"


def _seance(app, jour, secteur="Numérique", nom=None):
    from app.extensions import db
    from app.models import AtelierActivite, SessionActivite
    with app.app_context():
        a = AtelierActivite(nom=nom or f"Atelier {_suf()}", secteur=secteur, type_atelier="COLLECTIF")
        db.session.add(a)
        db.session.flush()
        s = SessionActivite(atelier_id=a.id, secteur=secteur, session_type="COLLECTIF", date_session=jour, heure_debut="14:00", heure_fin="16:30")
        db.session.add(s)
        db.session.commit()
        return a.nom, s.id


def _heures(app, sid, minutes):
    from app.extensions import db
    from app.models import HeureSupplementaire
    with app.app_context():
        db.session.add(HeureSupplementaire(salarie_id=sid, date_travail=AUJOURD_HUI, minutes=minutes, motif="Fête"))
        db.session.commit()


def _demande(app, sid, jour=None, minutes=120, statut="soumise"):
    from app.extensions import db
    from app.models import DemandeRecuperation
    with app.app_context():
        d = DemandeRecuperation(salarie_id=sid, date_recuperation=jour or _jour_libre(), minutes=minutes, motif="Rendez-vous", statut=statut)
        db.session.add(d)
        db.session.commit()
        return d.id


def _lue(app, modele, i, *champs):
    from app import models
    from app.extensions import db
    with app.app_context():
        o = db.session.get(getattr(models, modele), i)
        return tuple(getattr(o, c) for c in champs)


# ------------------------------------------------------------ mes heures

def test_noter_des_heures_pour_une_activite_de_l_agenda(app):
    # Un secteur à lui : l'agenda ne propose que quelques activités, et toute la
    # suite de tests remplit la journée du secteur « Numérique ».
    secteur = f"Agenda {_suf()}"
    client, sid, _ = _personne(app, secteur=secteur)
    nom, seance = _seance(app, AUJOURD_HUI, secteur=secteur)
    page = _lire(client.get("/salarie/recuperations"))
    assert "Vous n'avez pas d'heures à récupérer" in page
    r = client.post("/mes-heures/relire", data={"quoi": "plus", "jour": AUJOURD_HUI.isoformat()}, headers={"X-Appel": "1"})
    assert nom in _lire(r) and "de 14 h à 16 h 30" in _lire(r)
    r = client.post("/mes-heures/noter", data={"jour": AUJOURD_HUI.isoformat(), "duree": "2h30", "lien": f"seance:{seance}", "motif": "à oublier"},
                    follow_redirects=True)
    page = _vu(_lire(r))
    assert "2 h 30 en plus : c'est noté." in page and "Vous avez 2 h 30 à récupérer" in page and f"{nom} Aujourd" not in page
    assert re.search(re.escape(nom) + r" .{4,40} \+ 2 h 30", page)


@pytest.mark.parametrize("champs, phrase", [
    ({"jour": "autre", "jour_autre": "", "lien": "autre", "motif": "Fête"}, "Indiquez la date"),
    ({"jour": AUJOURD_HUI.isoformat(), "lien": "autre", "motif": ""}, "Précisez pour quoi"),
    ({"jour": (AUJOURD_HUI + timedelta(days=9)).isoformat(), "lien": "autre", "motif": "Fête"}, "à l'avance"),
])
def test_une_saisie_incomplete_garde_ce_qui_est_ecrit(app, champs, phrase):
    client, sid, _ = _personne(app)
    page = _lire(client.post("/mes-heures/noter", data={"duree": "3h30", **champs}), 400)
    assert phrase in page and "Rien n'a été enregistré." in page
    assert '<option value="3h30" selected>' in page
    from app.models import HeureSupplementaire
    with app.app_context():
        assert HeureSupplementaire.query.filter_by(salarie_id=sid).count() == 0


def test_une_seance_ce_jour_la_previent_sans_bloquer(app):
    client, sid, _ = _personne(app)
    _heures(app, sid, 300)
    jour = _jour_libre()
    nom, _ = _seance(app, jour)
    assert "il vous restera 3 h." in _lire(client.get("/salarie/recuperations")), "dit dès l'ouverture, sans rien toucher"
    champs = {"quoi": "recup", "jour": "autre", "jour_autre": jour.isoformat(), "duree": "2h00"}
    page = _lire(client.post("/mes-heures/relire", data=champs))
    assert f"{nom}, de 14 h à 16 h 30. Vous pouvez quand même demander." in page and "il vous restera 3 h." in page
    assert "Vous récupérez 1 h par avance." in _lire(client.post("/mes-heures/relire", data={**champs, "duree": "6h00"}))
    page = _lire(client.post("/mes-heures/recuperer", data=champs), 400)
    assert "Signez votre demande avant de l'envoyer. Rien n'a été enregistré." in page
    with app.app_context():
        from app.models import DemandeRecuperation
        assert DemandeRecuperation.query.filter_by(salarie_id=sid).count() == 0
    page = _vu(_lire(client.post("/mes-heures/recuperer", data={**champs, "signature_data": signature_tracee()}, follow_redirects=True)))
    assert "Envoyée" in page and "Elle doit être transmise à la direction." in page and "Déjà demandé, en attente d'une réponse : 2 h." in page
    with app.app_context():
        from app.models import DemandeRecuperation
        d = DemandeRecuperation.query.filter_by(salarie_id=sid).one()
        assert (d.statut, d.minutes, bool(d.signature_salarie_id)) == ("soumise", 120, True)
    assert client.post(f"/salarie/recuperations/demandes/{d.id}/annuler").status_code in (302, 303)
    assert "Aucune demande en cours." in _lire(client.get("/salarie/recuperations"))


def test_un_compte_sans_secteur_n_est_pas_alerte_pour_tout_le_centre(app):
    client, _, _ = _personne(app, "direction", None)
    jour = _jour_libre()
    _seance(app, jour)
    page = _lire(client.post("/mes-heures/relire", data={"quoi": "recup", "jour": "autre", "jour_autre": jour.isoformat(), "duree": "2h00"}))
    assert "Vous pouvez quand même demander" not in page


def test_l_ecran_complet_reste_ouvert_et_on_y_revient(app):
    client, _, _ = _personne(app)
    assert "ni-moi" not in _lire(client.get("/salarie/recuperations?vue=complete"))
    r = client.post("/salarie/recuperations/heures", data={"date_travail": AUJOURD_HUI.isoformat(), "duree": "1h00", "motif": "Réunion"},
                    headers={"Referer": "http://localhost/salarie/recuperations?vue=complete"})
    assert r.status_code == 302 and "vue=complete" in r.headers["Location"]
    assert "ni-moi" not in _lire(client.get("/salarie/frais-km?annee=2025"))


# ------------------------------------------------------ mes déplacements

def _voiture(app):
    cv = 100 + int(uuid.uuid4().int % 80000)
    _bareme(app, AUJOURD_HUI.year, cv)
    return f"voiture|{cv}"


def test_noter_un_trajet_puis_le_refaire_d_un_geste(app):
    client, sid, _ = _personne(app)
    voiture, lieu = _voiture(app), f"Mairie {_suf()}"
    champs = {"trajet": "ailleurs", "lieu": lieu, "distance_km": "20", "date_trajet": AUJOURD_HUI.isoformat(), "voiture": voiture}
    assert "12,72 €" in _lire(client.post("/mes-deplacements/relire", data=champs))
    for manque, phrase in (({"lieu": ""}, "Indiquez le lieu."), ({"motif": ""}, "Indiquez pour quoi faire."), ({}, "Signez la note")):
        page = _lire(client.post("/mes-deplacements/noter", data={**champs, "motif": "Réunion", **manque}), 400)
        assert phrase in page and "Rien n'a été enregistré." in page
    page = _vu(_lire(client.post("/mes-deplacements/noter", data={
        **champs, "motif": "Réunion", "signature_data": signature_tracee(), "justificatif": (io.BytesIO(b"x"), "")},
        content_type="multipart/form-data", follow_redirects=True)))
    assert "12,72 € : c'est noté." in page and "12,72 € à vous rembourser" in page and "1 trajet, 20 km" in page
    with app.app_context():
        from app.models import FraisKilometrique
        n = FraisKilometrique.query.filter_by(salarie_id=sid).one()
        assert (n.motif, n.montant_centimes, bool(n.signature_id)) == (f"{lieu} : Réunion", 1272, True)
        i = n.id
    page = _lire(client.get("/salarie/frais-km"))
    assert f'value="{i}" data-km="20" data-motif="Réunion" checked' in page
    # Le trajet habituel : ni lieu ni distance à retaper.
    r = client.post("/mes-deplacements/noter", data={"trajet": str(i), "date_trajet": AUJOURD_HUI.isoformat(), "voiture": voiture, "je_signe": "1"})
    assert r.status_code == 302
    with app.app_context():
        assert {n.motif for n in FraisKilometrique.query.filter_by(salarie_id=sid)} == {f"{lieu} : Réunion", lieu}


def test_le_trajet_d_un_collegue_ne_sert_pas_de_modele(app):
    client, sid, _ = _personne(app)
    autre, sid2, _ = _personne(app)
    voiture = _voiture(app)
    autre.post("/mes-deplacements/noter", data={"trajet": "ailleurs", "lieu": "Clinique", "motif": "Privé", "distance_km": "8",
                                               "date_trajet": AUJOURD_HUI.isoformat(), "voiture": voiture, "je_signe": "1"})
    with app.app_context():
        from app.models import FraisKilometrique
        i = FraisKilometrique.query.filter_by(salarie_id=sid2).one().id
    page = _lire(client.post("/mes-deplacements/noter", data={"trajet": str(i), "date_trajet": AUJOURD_HUI.isoformat(), "voiture": voiture, "je_signe": "1"}), 400)
    assert "Indiquez le lieu." in page and "Clinique" not in page


# ------------------------------------------------------------- l'équipe

def test_une_signature_pour_plusieurs_reponses_gardee_sur_chacune(app):
    client, _ = _essayer(app, "direction", None)
    sids = [_personne(app)[1:] for _ in range(3)]
    a, b, c = (_demande(app, s) for s, _ in sids)
    _heures(app, sids[0][0], 300)
    page = _lire(client.get("/rh"))
    assert "Prend 2 h par avance." in page and "Il lui restera 3 h à récupérer." in page and sids[2][1] in page
    reponses = {f"rep_{a}": "accepter", f"rep_{b}": "refuser", f"rep_{c}": ""}
    page = _lire(client.post("/equipe/repondre", data={**reponses, "signature_data": signature_tracee()}), 400)
    assert "Un refus doit être expliqué" in page and "Rien n'a été enregistré." in page
    page = _lire(client.post("/equipe/repondre", data={**reponses, f"raison_{b}": "On est trop peu ce jour-là"}), 400)
    assert "Signez avant d'envoyer." in page and 'value="On est trop peu ce jour-là"' in page
    assert "Répondez au moins à une demande." in _lire(client.post("/equipe/repondre", data={"signature_data": signature_tracee()}), 400)
    assert _lue(app, "DemandeRecuperation", a, "statut") == ("soumise",)
    r = client.post("/equipe/repondre", data={**reponses, f"raison_{a}": "écrite puis changée d'avis", f"raison_{b}": "On est trop peu ce jour-là",
                                             "signature_data": signature_tracee()}, follow_redirects=True)
    assert "Vos 2 réponses sont parties." in _lire(r)
    sa, ca, da = _lue(app, "DemandeRecuperation", a, "statut", "commentaire_direction", "signature_decision_id")
    sb, cb, db_ = _lue(app, "DemandeRecuperation", b, "statut", "commentaire_direction", "signature_decision_id")
    assert (sa, ca, sb, cb) == ("acceptee", None, "refusee", "On est trop peu ce jour-là")
    assert da and db_ and da != db_, "chaque demande garde sa signature"
    assert _lue(app, "DemandeRecuperation", c, "statut", "signature_decision_id") == ("soumise", None)
    with app.app_context():
        from app.models import AuditLog
        assert AuditLog.query.filter(AuditLog.cible.in_([f"demande_recuperation#{a}", f"demande_recuperation#{b}"]), AuditLog.action == "rh.recup_decision").count() == 2


def test_tout_passe_ou_rien(app):
    """Une signature illisible : aucune des deux réponses ne doit rester enregistrée."""
    client, _ = _essayer(app, "direction", None)
    a, b = (_demande(app, _personne(app)[1]) for _ in range(2))
    client.post("/equipe/repondre", data={f"rep_{a}": "accepter", f"rep_{b}": "accepter", "signature_data": "data:image/png;base64,AAAA"})
    assert {_lue(app, "DemandeRecuperation", i, "statut") for i in (a, b)} == {("soumise",)}


def test_deux_demandes_de_la_meme_personne_se_suivent(app):
    client, _ = _essayer(app, "direction", None)
    _, sid, nom = _personne(app)
    _heures(app, sid, 180)
    jour = _jour_libre()
    _demande(app, sid, jour), _demande(app, sid, jour + timedelta(days=1))
    page = _vu(_lire(client.get("/rh"))).split(nom)
    assert "Il lui restera 1 h à récupérer." in page[1] and "Prend 1 h par avance." in page[2]


def test_l_assistant_transmet_mais_ne_decide_pas(app):
    client, _ = _essayer(app, "assistant_direction", None)
    _, sid, nom = _personne(app)
    jour = _jour_libre()
    # Deux activités ce jour-là : le jour est tiré au sort, un autre test peut
    # y avoir posé la sienne, et l'écran les cite toutes les deux.
    autre, _ = _seance(app, jour)
    seance, _ = _seance(app, jour)
    a, deja = _demande(app, sid, jour), _demande(app, sid, statut="transmise")
    page = _lire(client.get("/salarie/equipe/recuperations"))
    assert "Transmettre" in page and ">Accepter" not in page and f"rep_{deja}" not in page
    prevu = re.search(r"Dans son secteur ce jour-là : ([^.]*(?:" + autre + "|" + seance + r")[^.]*)\.", _vu(page).replace("\u00a0", " ").replace("&nbsp;", " "))
    assert prevu and ("de plus" in prevu[1] or (autre in prevu[1] and seance in prevu[1]))
    client.post("/equipe/repondre", data={f"rep_{a}": "accepter", f"rep_{deja}": "accepter", "signature_data": signature_tracee()})
    assert _lue(app, "DemandeRecuperation", a, "statut") == ("soumise",)
    client.post("/equipe/repondre", data={f"rep_{a}": "transmettre", "signature_data": signature_tracee()})
    statut, signature = _lue(app, "DemandeRecuperation", a, "statut", "signature_transmission_id")
    assert statut == "transmise" and signature
    with app.app_context():
        from app.extensions import db
        from app.models import DemandeRecuperation
        db.session.get(DemandeRecuperation, a).statut = "acceptee"
        db.session.commit()
    assert "J'en ai pris connaissance" in _lire(client.get("/salarie/equipe/recuperations"))
    client.post("/equipe/pris-connaissance")
    assert _lue(app, "DemandeRecuperation", a, "notifiee_le")[0]


def test_ni_salaire_ni_demande_pour_qui_n_y_a_pas_droit(app):
    _, sid, nom = _personne(app)
    with app.app_context():
        from app.extensions import db
        from app.models import Salarie
        s = db.session.get(Salarie, sid)
        for champ in ("salaire_brut_annuel", "salaire_brut_mensuel", "salaire_brut", "cout_annuel_charge"):
            if hasattr(Salarie, champ):
                setattr(s, champ, 54321)
        db.session.commit()
    demande = _demande(app, sid)
    for role in ("direction", "assistant_direction"):
        page = _lire(_essayer(app, role, None)[0].get("/salarie/equipe/recuperations"))
        assert nom in page and not re.search(r"54.?321|\bbrut\b|masse salariale", _ecran(page), re.I)
    animateur, _ = _essayer(app, "animateur")
    assert animateur.get("/salarie/equipe/recuperations").status_code == 403
    assert animateur.get("/rh").status_code == 403
    assert animateur.post("/equipe/repondre", data={f"rep_{demande}": "accepter", "signature_data": signature_tracee()}).status_code == 403
    assert animateur.post("/equipe/pris-connaissance").status_code == 403


# ------------------------------------------- partenaires et orientations

@pytest.fixture
def aide(app):
    """Un partenaire qui sait aider pour le logement, une habitante, et ce qu'ils laissent derrière eux."""
    from app.extensions import db
    from app.models import OrientationAccesDroit, Partenaire, Participant
    suf = _suf()
    with app.app_context():
        p = Partenaire(nom=f"Maison {suf}", description="Dossiers HLM", tel_contact="03 00 00 00 12", contact_nom="Laurent",
                       competences_orientation_json='["logement", "caf"]', modalites_orientation="Sans rendez-vous, mardi matin")
        g = Participant(prenom="Élodie", nom=f"D'Aubigné{suf}", created_secteur="Numérique", ville="Ville")
        db.session.add_all([p, g])
        db.session.commit()
        d = {"suf": suf, "id": p.id, "nom": p.nom, "qui": g.id, "nom_qui": g.nom}
    yield d
    with app.app_context():
        OrientationAccesDroit.query.filter_by(partenaire_id=d["id"]).delete()
        db.session.commit()


def _orientation(app, aide, **k):
    from app.extensions import db
    from app.models import OrientationAccesDroit
    with app.app_context():
        o = OrientationAccesDroit(**{"domaine": "logement", "demande": "Impayé de loyer", "secteur": "Numérique", "statut": "oriente",
                                     "partenaire_id": aide["id"], "demandeur_libre": f"Fatou {_suf()}", "date_orientation": AUJOURD_HUI, **k})
        db.session.add(o)
        db.session.commit()
        return o.id, o.demandeur_libre


def test_trouver_un_partenaire_par_besoin_ou_par_nom(app, aide):
    client, _ = _essayer(app, "accueil", None)
    assert aide["nom"] in _lire(client.get("/partenaires/?filtre=logement")) and aide["nom"] not in _lire(client.get("/partenaires/?filtre=sante"))
    r = client.get(f"/partenaires/chercher?q=maison {aide['suf']}&filtre=sante", headers={"X-Appel": "1"})
    assert "1 partenaire peut aider" in _lire(r) and aide["nom"] in _lire(r)
    page = _lire(client.get(f"/partenaires/?i={aide['id']}"))
    assert "Dossiers HLM" in page and 'href="tel:0300000012"' in page and "Orienter une personne" in page
    assert client.get(f"/partenaires/{aide['id']}").status_code == 302, "sans script, on revient sur la page entière"
    assert "ni-partenaires" not in _lire(client.get("/partenaires/?vue=complete"))


@pytest.mark.parametrize("delai, jours", [("", 14), ("7", 7), ("30", 30), ("9999", 14)])
def test_orienter_retrouve_la_fiche_et_choisit_quand_reprendre_des_nouvelles(app, aide, delai, jours):
    client, _ = _essayer(app, "responsable_secteur")
    r = client.post(f"/partenaires/{aide['id']}/orienter", follow_redirects=True, data={
        "qui": f"{aide['nom_qui'].upper()} elodie", "demande": "Impayé de loyer", "domaine": "logement", "delai": delai})
    assert f"C'est noté pour Élodie {aide['nom_qui']}." in _lire(r)
    from app.models import OrientationAccesDroit
    with app.app_context():
        o = OrientationAccesDroit.query.filter_by(partenaire_id=aide["id"]).one()
        assert (o.participant_id, o.demandeur_libre, o.suite_prevue, o.statut, o.secteur, o.ville) == (
            aide["qui"], None, AUJOURD_HUI + timedelta(days=jours), "oriente", "Numérique", "Ville")


def test_orienter_quelqu_un_sans_fiche_ou_sans_rien_dire(app, aide):
    client, _ = _essayer(app, "accueil", None)
    adresse = f"/partenaires/{aide['id']}/orienter"
    assert "Indiquez la personne. Rien n'a été enregistré." in _lire(client.post(adresse, data={"demande": "Loyer"}), 400)
    assert "Indiquez pour quoi." in _lire(client.post(adresse, data={"qui": "Fatou"}), 400)
    r = client.post(adresse, data={"qui": f"Fatou {aide['suf']}", "demande": "x" * 400, "domaine": "caf"}, follow_redirects=True)
    assert "gardée avec le nom seul" in _lire(r)
    with app.app_context():
        from app.models import OrientationAccesDroit
        o = OrientationAccesDroit.query.filter_by(partenaire_id=aide["id"]).one()
        assert (o.participant_id, o.demandeur_libre, len(o.demande), o.domaine) == (None, f"Fatou {aide['suf']}", 255, "caf")


def test_un_autre_secteur_ne_retrouve_pas_la_fiche(app, aide):
    client, _ = _essayer(app, "responsable_secteur", "Familles")
    client.post(f"/partenaires/{aide['id']}/orienter", data={"qui": f"Élodie {aide['nom_qui']}", "demande": "Loyer"})
    with app.app_context():
        from app.models import OrientationAccesDroit
        assert OrientationAccesDroit.query.filter_by(partenaire_id=aide["id"]).one().participant_id is None


def test_une_venue_au_kiosque_ne_fait_pas_planter_l_orientation(app, aide):
    """Une présence posée par la personne elle-même laisse lire la fiche, pas agir dessus :
    l'orientation garde le nom, au lieu de finir sur une page d'erreur."""
    from app.extensions import db
    from app.models import OrientationAccesDroit, PresenceActivite
    client, _ = _essayer(app, "animateur", "Familles")
    _, seance = _seance(app, AUJOURD_HUI, "Familles")
    with app.app_context():
        db.session.add(PresenceActivite(session_id=seance, participant_id=aide["qui"], origine="kiosque"))
        db.session.commit()
    r = client.post(f"/partenaires/{aide['id']}/orienter", data={"qui": f"Élodie {aide['nom_qui']}", "demande": "Loyer"}, follow_redirects=True)
    assert "gardée avec le nom seul" in _lire(r)
    with app.app_context():
        assert OrientationAccesDroit.query.filter_by(partenaire_id=aide["id"]).one().participant_id is None


def test_qui_ressort_dans_les_suites(app, aide):
    client, _ = _essayer(app, "accueil", None)
    j = timedelta(days=1)
    attendus = {
        "à la date dite": (_orientation(app, aide, suite_prevue=AUJOURD_HUI), True),
        "pas encore": (_orientation(app, aide, suite_prevue=AUJOURD_HUI + j), False),
        "rendez-vous aujourd'hui": (_orientation(app, aide, suite_prevue=AUJOURD_HUI, statut="rdv_pris"), False),
        "rendez-vous hier": (_orientation(app, aide, suite_prevue=AUJOURD_HUI - j, statut="rdv_pris"), True),
        "réglé": (_orientation(app, aide, suite_prevue=AUJOURD_HUI - j, statut="resolu"), False),
        "sans date, deux semaines": (_orientation(app, aide, date_orientation=AUJOURD_HUI - 14 * j), True),
        "sans date, hier": (_orientation(app, aide, date_orientation=AUJOURD_HUI - j), False),
        "sans date, l'an dernier": (_orientation(app, aide, date_orientation=AUJOURD_HUI - 300 * j), False),
    }
    page = _lire(client.get("/partenaires/orientations"))
    for cas, ((_, qui), attendu) in attendus.items():
        assert (qui in page) == attendu, cas
    assert "Rendez-vous prévu hier" in page and "Orientation faite il y a 2 semaines" in page
    # Un collègue d'un autre secteur ne voit aucun de ces noms.
    autre = _lire(_essayer(app, "responsable_secteur", "Familles")[0].get("/partenaires/orientations"))
    assert not any(qui in autre for (_, qui), _ in attendus.values())


def test_repondre_puis_annuler(app, aide):
    client, _ = _essayer(app, "accueil", None)
    i, qui = _orientation(app, aide, suite_prevue=AUJOURD_HUI)
    lire = lambda: _lue(app, "OrientationAccesDroit", i, "statut", "suite_prevue")  # noqa: E731
    r = client.post(f"/partenaires/suites/{i}", data={"reponse": "resolu"}, follow_redirects=True)
    page = _lire(r)
    assert f"{qui} : c'est réglé." in page and lire() == ("resolu", None)
    champs = dict(re.findall(r'name="(avant|suite)" value="([^"]*)"', page))
    client.post(f"/partenaires/suites/{i}/revenir", data=champs)
    assert lire() == ("oriente", AUJOURD_HUI)
    client.post(f"/partenaires/suites/{i}", data={"reponse": "a_rappeler"})
    assert lire() == ("a_rappeler", AUJOURD_HUI + timedelta(days=7))
    assert "Indiquez le jour du rendez-vous." in _lire(client.post(f"/partenaires/suites/{i}", data={"reponse": "rdv_pris"}, follow_redirects=True))
    demain = AUJOURD_HUI + timedelta(days=1)
    client.post(f"/partenaires/suites/{i}", data={"reponse": "rdv_pris", "jour": demain.isoformat()})
    assert lire() == ("rdv_pris", demain)
    assert client.post(f"/partenaires/suites/{i}", data={"reponse": "nimporte"}).status_code == 400


def test_chercher_sans_pouvoir_ecrire(app, aide):
    client = _client_droits(app, "dashboard:view", "partenaires:view", "scope:all_secteurs")
    i, qui = _orientation(app, aide, suite_prevue=AUJOURD_HUI)
    assert "Orienter une personne" not in _lire(client.get(f"/partenaires/?i={aide['id']}"))
    page = _lire(client.get("/partenaires/orientations"))
    assert qui in page and "/partenaires/suites/" not in page
    for adresse in (f"/partenaires/{aide['id']}/orienter", f"/partenaires/suites/{i}", f"/partenaires/suites/{i}/revenir"):
        assert client.post(adresse, data={"reponse": "resolu", "qui": "X", "demande": "Y"}).status_code == 403
    autre, _ = _essayer(app, "responsable_secteur", "Familles")
    assert autre.post(f"/partenaires/suites/{i}", data={"reponse": "resolu"}).status_code == 403


def test_l_animation_oriente_sans_toucher_a_l_annuaire(app, aide):
    client, _ = _essayer(app, "animateur")
    page = _lire(client.get(f"/partenaires/?i={aide['id']}"))
    assert "Orienter une personne" in page and "Modifier cette fiche" not in page and "Ajouter un partenaire" not in page
    r = client.post(f"/partenaires/{aide['id']}/orienter", data={"qui": f"Élodie {aide['nom_qui']}", "demande": "Loyer"}, follow_redirects=True)
    assert "C'est noté pour Élodie" in _lire(r)
    i, qui = _orientation(app, aide, suite_prevue=AUJOURD_HUI)
    assert client.post(f"/partenaires/suites/{i}", data={"reponse": "resolu"}).status_code == 302
    assert _lue(app, "OrientationAccesDroit", i, "statut") == ("resolu",)
    complet = _lire(client.get("/partenaires/orientations?vue=complete"))
    assert "Nouvelle orientation" in complet and qui in complet and f"/orientations/{i}/delete" not in complet
    for adresse in (f"/partenaires/orientations/{i}/delete", f"/partenaires/{aide['id']}/edit", "/partenaires/new"):
        assert client.post(adresse, data={"nom": "X"}).status_code in (403, 404), adresse
    assert _lue(app, "Partenaire", aide["id"], "nom") == (aide["nom"],)


def test_sans_secteur_on_oriente_et_on_ne_suit_que_les_siennes(app, aide):
    """L'assistant·e de direction n'a souvent pas de secteur : le geste finissait en erreur."""
    client, _ = _essayer(app, "assistant_direction", None)
    ailleurs, d_un_secteur = _orientation(app, aide, suite_prevue=AUJOURD_HUI)
    direction, de_la_direction = _orientation(app, aide, suite_prevue=AUJOURD_HUI, secteur=None)
    r = client.post(f"/partenaires/{aide['id']}/orienter", data={"qui": f"Karim {aide['suf']}", "demande": "RSA"}, follow_redirects=True)
    assert "Votre compte n'a pas de secteur" in _lire(r)
    from app.extensions import db
    from app.models import OrientationAccesDroit
    with app.app_context():
        o = OrientationAccesDroit.query.filter_by(demandeur_libre=f"Karim {aide['suf']}").one()
        assert o.secteur is None and o.created_by_user_id
        o.suite_prevue, i = AUJOURD_HUI, o.id
        db.session.commit()
    for adresse in ("/partenaires/orientations", "/partenaires/orientations?vue=complete"):
        page = _lire(client.get(adresse))
        assert f"Karim {aide['suf']}" in page and d_un_secteur not in page and de_la_direction not in page, adresse
        assert aide["nom_qui"] not in page, "pas de liste de tout le centre à qui n'a pas de secteur"
    assert client.post(f"/partenaires/suites/{i}", data={"reponse": "resolu"}).status_code == 302
    for autre in (ailleurs, direction):
        assert client.post(f"/partenaires/suites/{autre}", data={"reponse": "resolu"}).status_code == 403
        assert client.post(f"/partenaires/orientations/{autre}/status", data={"statut": "resolu"}).status_code == 403
        assert _lue(app, "OrientationAccesDroit", autre, "statut") == ("oriente",)


def test_le_droit_d_orienter_atteint_les_centres_deja_installes(app):
    """Un droit nouveau n'est donné qu'à sa création : on rejoue la mise à jour."""
    from app.extensions import db
    from app.models import Permission, Role
    from app.rbac import bootstrap_rbac
    with app.app_context():
        perm = Permission.query.filter_by(code="partenaires:orienter").one()
        for role in Role.query.all():
            role.permissions = [p for p in role.permissions if p is not perm]
        db.session.delete(perm)
        db.session.commit()
        bootstrap_rbac()
        ont = {r.code for r in Role.query.all() if any(p.code == "partenaires:orienter" for p in r.permissions)}
        assert {"direction", "responsable_secteur", "accueil", "animateur", "assistant_direction", "admin_tech"} <= ont
        assert "finance" not in ont


def test_l_export_sans_nom_n_en_contient_vraiment_aucun(app, aide):
    from openpyxl import load_workbook
    client, _ = _essayer(app, "accueil", None)
    _, qui = _orientation(app, aide, note="Note confidentielle " + aide["suf"])
    adresse = f"/partenaires/orientations/export.xlsx?year={AUJOURD_HUI.year}"

    def contenu(url):
        classeur = load_workbook(io.BytesIO(client.get(url).data))
        return " ".join(str(c.value) for f in classeur for ligne in f.iter_rows() for c in ligne if c.value is not None)
    assert qui in contenu(adresse), "l'export habituel ne change pas"
    sans = contenu(adresse + "&sans_noms=1")
    assert qui not in sans and aide["suf"] not in sans.replace(aide["nom"], "") and "Logement" in sans
    assert "sans_noms=1" in _lire(client.get("/partenaires/orientations"))


# ------------------------------------------------------------- bénévoles

@pytest.fixture
def groupe(app):
    from app.extensions import db
    from app.models import BenevoleHeures, Participant
    suf = _suf()
    with app.app_context():
        gens = [Participant(prenom=f"Monique{i}", nom=f"Bene{suf}", created_secteur="Numérique", est_benevole=i < 3) for i in range(4)]
        db.session.add_all(gens)
        db.session.commit()
        d = {"suf": suf, "ids": [g.id for g in gens]}
    yield d
    with app.app_context():
        BenevoleHeures.query.filter(BenevoleHeures.participant_id.in_(d["ids"])).delete()
        for p in Participant.query.filter(Participant.id.in_(d["ids"])):
            p.est_benevole = False
        db.session.commit()


def _lignes_benevoles(app, ids):
    from app.models import BenevoleHeures
    with app.app_context():
        return sorted((b.participant_id, b.heures, b.mission, b.secteur) for b in BenevoleHeures.query.filter(BenevoleHeures.participant_id.in_(ids)))


def test_la_meme_duree_pour_tout_le_groupe(app, groupe):
    client, _ = _essayer(app, "responsable_secteur")
    a, b, c, nouvelle = groupe["ids"]
    fete = f"Fête {groupe['suf']}"
    page = _lire(client.get("/benevolat"))
    assert f"Monique0 Bene{groupe['suf']}" in page and f"Monique3 Bene{groupe['suf']}" not in page
    r = client.post("/benevoles/noter", follow_redirects=True, data={"mission": "autre", "mission_autre": fete, "jour": AUJOURD_HUI.isoformat(),
                    "duree": "2h30", "qui": [a, c], "en_plus": f"monique3 bene{groupe['suf']}"})
    page = _lire(r)
    assert f"7 h 30 de bénévolat ajoutées pour « {fete} »." in page
    assert _lignes_benevoles(app, groupe["ids"]) == [(i, 2.5, fete, "Numérique") for i in (a, c, nouvelle)]
    assert f"Monique3 Bene{groupe['suf']}" in page, "la personne ajoutée rejoint la liste"
    # La mission devient un bouton ; le total est celui du bilan de la CAF.
    assert f'name="mission" value="{fete}"' in page
    from app.services.benevolat import stats_annee
    with app.app_context():
        from app.nouvelle_interface.mon_espace import duree
        assert duree(round(stats_annee(AUJOURD_HUI.year, "Numérique")["total_heures"] * 60)).replace("\xa0", " ") in _vu(page)


@pytest.mark.parametrize("change, phrase", [
    ({"qui": []}, "Cochez au moins une personne."),
    ({"mission_autre": " "}, "Indiquez pour quoi."),
    ({"jour": (AUJOURD_HUI + timedelta(days=3)).isoformat()}, "à l'avance"),
    ({"en_plus": "Personne Quiexiste"}, "Aucune fiche au nom de Personne Quiexiste"),
])
def test_un_groupe_incomplet_n_enregistre_rien(app, groupe, change, phrase):
    client, _ = _essayer(app, "accueil", None)
    champs = {"mission": "autre", "mission_autre": "Fête", "jour": AUJOURD_HUI.isoformat(), "duree": "4h00", "qui": groupe["ids"][:2], **change}
    page = _lire(client.post("/benevoles/noter", data=champs), 400)
    assert phrase in page and "Rien n'a été enregistré." in page and '<option value="4h00" selected>' in page
    if change.get("qui") is None:
        assert f'value="{groupe["ids"][0]}" checked' in page
    assert _lignes_benevoles(app, groupe["ids"]) == []


def test_on_ne_note_pas_pour_un_benevole_d_un_autre_secteur(app, groupe):
    client, _ = _essayer(app, "responsable_secteur", "Familles")
    assert f"Bene{groupe['suf']}" not in _lire(client.get("/benevolat"))
    client.post("/benevoles/noter", data={"mission": "autre", "mission_autre": "Fête", "jour": AUJOURD_HUI.isoformat(), "duree": "1h00", "qui": groupe["ids"][:1]})
    assert _lignes_benevoles(app, groupe["ids"]) == []
    lecture = _client_droits(app, "dashboard:view", "participants:view", "scope:all_secteurs")
    assert "Noter ces heures" not in _lire(lecture.get("/benevolat"))
    assert lecture.post("/benevoles/noter", data={}).status_code == 403


# ---------------------------------------------------------------- bilans

def test_chaque_destinataire_a_ses_points_et_ses_documents(app):
    client, _ = _essayer(app, "direction", None)
    for pour, titre in (("caf", "Ce que la CAF va lire"), ("financeur", "Ce que le financeur va lire"),
                        ("ca", "Ce que le CA va voir"), ("equipe", "Ce que l'équipe va voir")):
        page = _lire(client.get(f"/bilans-hub?pour={pour}&year={AUJOURD_HUI.year}"))
        assert titre in page and "Avant d'envoyer" in page and "Les documents à joindre" in page
        manque = _vu(page).count("(à faire)")
        vide = f"Aucune présence notée en {AUJOURD_HUI.year}" in page   # le 1er janvier, par exemple
        assert vide or (f"Il manque {manque} choses" if manque > 1 else "Il manque une chose" if manque else "Tout est prêt") in page
        assert not re.search(r"masse salariale|\bsalaires?\b", _ecran(page), re.I)
    assert "ni-moi" not in _lire(client.get("/bilans-hub?vue=complete"))


def test_les_chiffres_de_la_caf_sont_ceux_de_l_enquete(app):
    from app.extensions import db
    from app.models import Participant, PresenceActivite, SessionActivite
    annee = ANNEE_VIDE
    client, _ = _essayer(app, "direction", None)
    _, seance = _seance(app, date(annee, 3, 4))
    with app.app_context():
        g = [Participant(nom=_suf(), prenom="Ana", created_secteur="Numérique", date_naissance=n) for n in (date(annee - 70, 1, 1), None)]
        db.session.add_all(g)
        db.session.flush()
        db.session.add_all([PresenceActivite(session_id=seance, participant_id=p.id) for p in g])
        db.session.get(SessionActivite, seance).heure_fin = None
        db.session.commit()
    page = _vu(_lire(client.get(f"/bilans-hub?pour=caf&year={annee}")))
    assert "2 personnes différentes" in re.sub(r"personnes différentes 2", "2 personnes différentes", page)
    assert "1 personne sans date de naissance" in page and "1 séance sans horaire" in page
    from app.services import senacs
    with app.test_request_context():
        with app.app_context():
            assert senacs.publics_annee(annee)["participants_uniques"] == 2


def test_un_metier_ne_voit_que_ses_bilans(app):
    client, _ = _essayer(app, "animateur")
    page = _lire(client.get("/bilans-hub"))
    assert "L'équipe" in page and "Enquête SENACS" not in page
    assert "Ce que la CAF va lire" not in _lire(client.get("/bilans-hub?pour=caf")), "un bilan interdit ramène au sien"


def test_qui_n_a_que_les_statistiques_ne_lit_rien_de_l_argent(app, aide):
    """La porte « Un financeur » s'ouvre aussi à l'animation, pour ses documents de statistiques."""
    from app.extensions import db
    from app.models import Subvention
    with app.app_context():
        db.session.add(Subvention(nom=f"Secret {aide['suf']}", secteur="Numérique", annee_exercice=ANNEE_VIDE, montant_attribue=4321,
                                  statut_cycle="accordee", est_archive=False))
        db.session.commit()
    adresse = f"/bilans-hub?pour=financeur&year={ANNEE_VIDE}"
    assert f"Secret {aide['suf']}" in _lire(_client_droits(app, "subventions:view", "statsimpact:view", "scope:all_secteurs").get(adresse))
    page = _lire(_essayer(app, "animateur")[0].get(adresse))
    assert "Justifier une subvention" in page and "Les documents à joindre" in page
    assert "Secret" not in page and not re.search(r"financement|dépens|accordé|€", _ecran(page))
    with app.app_context():
        Subvention.query.filter_by(nom=f"Secret {aide['suf']}").update({"est_archive": True})
        db.session.commit()


def test_sans_aucun_droit_de_bilan_la_page_reste_fermee(app):
    assert _client_droits(app, "salarie:espace").get("/bilans-hub").status_code == 403


# ------------------------------------------------------- ce qui est commun

@pytest.mark.parametrize("adresse", ["/salarie/recuperations", "/salarie/frais-km", "/salarie/equipe/recuperations", "/rh", "/partenaires/",
                                     "/partenaires/orientations", "/benevolat", "/bilans-hub"])
def test_l_interface_habituelle_ne_change_pas_et_chaque_lien_s_ouvre(app, adresse):
    from test_selecteur_ateliers import _client_role
    suf = _suf()
    ancien, email = _client_role(app, "direction", None)
    client, email2 = _essayer(app, "direction", None)
    with app.app_context():
        from app.models import User
        ids = [User.query.filter_by(email=e).first().id for e in (email, email2)]
    for uid in ids:
        _fiche(app, f"Dir{suf}{uid}", "Ada", user_id=uid)
    assert "ni-page" not in _lire(ancien.get(adresse))
    page = _lire(client.get(adresse))
    assert 'class="ni-page' in page
    assert 'class="ni-aide' in client.get(adresse).get_data(as_text=True), "chaque écran a sa fiche d'aide"
    corps = page.split('class="ni-page', 1)[1]
    for lien in dict.fromkeys(re.findall(r'href="(/[^"#]*)', corps)):
        assert client.get(lien).status_code in (200, 302), lien


@pytest.mark.parametrize("role", ["animateur", "accueil", "finance", "responsable_secteur", "assistant_direction"])
def test_chaque_metier_ouvre_les_ecrans_auxquels_il_a_droit(app, role):
    client, _, _ = _personne(app, role)
    for adresse in ("/salarie/recuperations", "/salarie/frais-km", "/salarie/equipe/recuperations", "/rh", "/partenaires/",
                    "/partenaires/orientations", "/benevolat", "/bilans-hub"):
        r = client.get(adresse)
        assert r.status_code in (200, 403), adresse
        if r.status_code == 200:
            corps = _lire(r).split('class="ni-page', 1)[1]
            for lien in dict.fromkeys(re.findall(r'href="(/[^"#]*)', corps)):
                assert client.get(lien).status_code in (200, 302), (adresse, lien)
