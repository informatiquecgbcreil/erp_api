"""Nouvelle interface, étape 2 : l'appel et la page « Séances ».

L'appel écrit dans les mêmes présences que la feuille d'émargement : ce qui
est vérifié ici, c'est qu'un appui n'efface jamais ce qui compte (signature,
motif), et que les droits, le journal et les chiffres ne changent pas.
"""
import base64
import uuid
from datetime import date, timedelta
from io import BytesIO

import pytest
from test_nouvelle_interface import _client_droits, _essayer, _texte, comptes_fermes_ensuite  # noqa: F401
from test_selecteur_ateliers import _client_role

AJAX = {"X-Appel": "1"}


def signature():
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (300, 100), "white")
    ImageDraw.Draw(image).line((10, 10, 200, 80), fill="black", width=4)
    tampon = BytesIO()
    image.save(tampon, "PNG")
    return "data:image/png;base64," + base64.b64encode(tampon.getvalue()).decode()


@pytest.fixture
def jeu(app):
    """Ana et Rosa inscrites ; Karim venu la semaine dernière sans inscription."""
    from app.extensions import db
    from app.models import AtelierActivite, InscriptionActivite, Participant, PresenceActivite, SessionActivite
    tag = uuid.uuid4().hex[:6]
    secteur = "Appel-" + tag
    auj = date.today()
    with app.app_context():
        atelier = AtelierActivite(nom="Ordi " + tag, secteur=secteur)
        ana, rosa, karim, loin = (Participant(nom=n + tag, prenom=p, created_secteur=s, ville="Ville " + tag)
                                  for p, n, s in (("Ana", "Silva", secteur), ("Rosa", "Moreno", secteur),
                                                  ("Karim", "Haddad", secteur), ("Zoé", "Loin", "Ailleurs-" + tag)))
        db.session.add_all([atelier, ana, rosa, karim, loin])
        db.session.flush()

        def seance(jour, statut="realisee", presents=(), a=atelier):
            s = SessionActivite(atelier_id=a.id, secteur=a.secteur, date_session=jour, heure_debut="09:30",
                                heure_fin="11:30", session_type="COLLECTIF", statut=statut)
            db.session.add(s)
            db.session.flush()
            db.session.add_all(PresenceActivite(session_id=s.id, participant_id=p.id) for p in presents)
            return s

        seance(auj - timedelta(days=7), presents=[rosa, karim])
        oubliee = seance(auj - timedelta(days=2))
        annulee = seance(auj - timedelta(days=3), statut="annulee")
        ici = seance(auj)
        demain = seance(auj + timedelta(days=1))
        db.session.add_all(InscriptionActivite(atelier_id=atelier.id, participant_id=p.id) for p in (ana, rosa))
        db.session.commit()
        return {"tag": tag, "secteur": secteur, "atelier": atelier.id, "ici": ici.id, "oubliee": oubliee.id,
                "annulee": annulee.id, "demain": demain.id, "ana": ana.id, "rosa": rosa.id, "karim": karim.id,
                "loin": loin.id}


def _presence(app, jeu, qui):
    from app.models import PresenceActivite
    with app.app_context():
        pr = PresenceActivite.query.filter_by(session_id=jeu["ici"], participant_id=jeu[qui]).first()
        return pr and {"id": pr.id, "type": pr.presence_type, "origine": pr.origine, "motif": pr.motif,
                       "signature": pr.signature_path, "validee": pr.validee_par_user_id}


def _modifier(app, jeu, qui, **valeurs):
    from app.extensions import db
    from app.models import PresenceActivite
    with app.app_context():
        pr = PresenceActivite.query.filter_by(session_id=jeu["ici"], participant_id=jeu[qui]).one()
        for champ, valeur in valeurs.items():
            setattr(pr, champ, valeur)
        db.session.commit()


def _noter(client, jeu, qui, etat, **suite):
    return client.post(f"/appel/{jeu['ici']}/noter", headers=AJAX,
                       data={"participant_id": jeu[qui], "etat": etat, **suite})


def _feuille(client, jeu, quoi="ici", suite=""):
    r = client.get(f"/activite/session/{jeu[quoi]}/emargement{suite}")
    assert r.status_code == 200
    return _texte(r)


# ------------------------------------------------------------------ la page

def test_la_feuille_habituelle_ne_change_pas(app, jeu):
    client, _ = _client_role(app, "animateur", jeu["secteur"])
    page = _feuille(client, jeu)
    assert 'id="presences-enregistrees"' in page and "ni-gens" not in page and "vue=complete" not in page


def test_l_appel_montre_les_inscrits_puis_les_habitues(app, jeu):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    page = _feuille(client, jeu)
    inscrits, habitues = page.split('id="ni-habitues"')
    assert inscrits.index("Ana Silva") < inscrits.index("Rosa Moreno")
    assert "Karim Haddad" not in inscrits and "Karim Haddad" in habitues
    assert "sur 2" in inscrits and "Encore 2 à noter" in inscrits
    assert "Première fois" in inscrits.split("Ana Silva")[1].split("</li>")[0]
    assert "1 séance" in inscrits.split("Rosa Moreno")[1].split("</li>")[0]
    # Ce qui touche à l'argent reste replié : la tablette circule.
    assert "Un appui sur un nom" in page  # l'aide parle de cet écran, pas de l'ancienne feuille
    assert "Règlement" not in inscrits.split("Ana Silva")[1].split("<details")[0]


def test_la_feuille_complete_reste_a_un_lien_et_on_y_revient(app, jeu):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    adresse = f"/activite/session/{jeu['ici']}/emargement"
    assert f'href="{adresse}?vue=complete#bilan-seance"' in _feuille(client, jeu)
    page = _feuille(client, jeu, suite="?vue=complete")
    assert 'id="bilan-seance"' in page and "ni-gens" not in page
    # Enregistrer sur la feuille complète y ramène, même par une autre adresse.
    r = client.post(adresse + "?vue=complete", data={"action": "bilan_seance", "bilan_qualitatif": "Bien"})
    assert r.status_code == 302 and "vue=complete" in r.location
    r = client.post(f"/activite/session/{jeu['ici']}/inscriptions/pointer",
                    data={"participant_id": jeu["ana"], "retour": "emargement"},
                    headers={"Referer": f"http://localhost{adresse}?vue=complete"})
    assert r.status_code == 302 and "vue=complete" in r.location
    # Depuis une autre page, on arrive sur l'appel.
    assert "vue=complete" not in _texte(client.get("/seances"))


def test_une_seance_annulee_ou_a_venir_le_dit(app, jeu):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    assert "Cette séance est annulée" in _feuille(client, jeu, "annulee")
    assert "pas encore eu lieu" in _feuille(client, jeu, "demain")


# ------------------------------------------------------------------- noter

def test_un_appui_note_un_second_retire(app, jeu):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    rep = _noter(client, jeu, "ana", "present").get_json()
    assert not rep["erreur"] and "Ana Silva" in rep["message"] and "Encore 1 à noter" in rep["liste"]
    assert _presence(app, jeu, "ana")["type"] == "present" and _presence(app, jeu, "ana")["origine"] == "personnel"
    premiere = _presence(app, jeu, "ana")["id"]
    # Deux tablettes, ou deux appuis trop rapides : une seule présence.
    _noter(client, jeu, "ana", "present")
    assert _presence(app, jeu, "ana")["id"] == premiere
    assert not _noter(client, jeu, "ana", "retirer").get_json()["erreur"]
    assert _presence(app, jeu, "ana") is None
    assert not _noter(client, jeu, "ana", "retirer").get_json()["erreur"]


def test_sans_javascript_on_revient_a_l_appel(app, jeu):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    r = client.post(f"/appel/{jeu['ici']}/noter", data={"participant_id": jeu["ana"], "etat": "present"})
    assert r.status_code == 302 and r.location.endswith(f"#p-{jeu['ana']}")
    assert "Ana Silva" in _texte(client.get(r.location))


@pytest.mark.parametrize("precieux", [{"signature_path": "/x/sig.png"}, {"motif": "Recherche d'emploi"},
                                      {"motif_autre": "Venue avec sa fille"}, {"presence_type": "retard"}])
def test_un_simple_appui_n_efface_rien_de_precieux(app, jeu, precieux):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    _noter(client, jeu, "ana", "present")
    _modifier(app, jeu, "ana", **precieux)
    rep = _noter(client, jeu, "ana", "retirer").get_json()
    assert rep["erreur"] and "rien n'est effacé" in rep["message"]
    assert _presence(app, jeu, "ana")
    _noter(client, jeu, "ana", "retirer", confirme="1")
    assert _presence(app, jeu, "ana") is None


def test_un_materiel_saisi_a_la_main_n_est_ni_efface_ni_remplace(app, jeu):
    from app.extensions import db
    from app.models import PresenceMaterielConsommation as Conso
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    _noter(client, jeu, "ana", "present")
    with app.app_context():
        db.session.add(Conso(presence_id=_presence(app, jeu, "ana")["id"], session_id=jeu["ici"],
                             participant_id=jeu["ana"], quantite=3, mode_calcul="manuel_ligne"))
        db.session.commit()
    assert _noter(client, jeu, "ana", "retirer").get_json()["erreur"]
    _noter(client, jeu, "ana", "retard")
    with app.app_context():
        assert Conso.query.filter_by(presence_id=_presence(app, jeu, "ana")["id"]).one().quantite == 3


def test_changer_de_statut_garde_signature_et_motif(app, jeu):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    _noter(client, jeu, "ana", "present")
    _modifier(app, jeu, "ana", motif="Courrier", signature_path="/x/sig.png")
    for etat in ("retard", "absent_excuse", "present"):
        rep = _noter(client, jeu, "ana", etat).get_json()
        pr = _presence(app, jeu, "ana")
        assert (pr["type"], pr["motif"], pr["signature"]) == (etat, "Courrier", "/x/sig.png"), rep


def test_une_absence_excusee_ne_compte_pas_comme_presente(app, jeu):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    liste = _noter(client, jeu, "ana", "absent_excuse").get_json()["liste"]
    assert "<strong>0</strong>" in liste and "1 excusé" in liste and "Encore 1 à noter" in liste


def test_tout_le_monde_est_la(app, jeu):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    _noter(client, jeu, "ana", "absent_excuse")
    rep = client.post(f"/appel/{jeu['ici']}/tous", headers=AJAX, data={"quoi": "tous"}).get_json()
    assert rep["message"] == "1 présence notée." and "Tout est noté" in rep["liste"]
    # L'excusée le reste, et Karim, jamais inscrit, n'est pas inventé présent.
    assert _presence(app, jeu, "ana")["type"] == "absent_excuse"
    assert _presence(app, jeu, "rosa")["type"] == "present" and _presence(app, jeu, "karim") is None


def test_une_arrivee_au_kiosque_se_confirme(app, jeu):
    from app.extensions import db
    from app.models import PresenceActivite
    with app.app_context():
        db.session.add_all(PresenceActivite(session_id=jeu["ici"], participant_id=jeu[q], origine="kiosque",
                                            signature_path="/x/s.png") for q in ("ana", "rosa"))
        db.session.commit()
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    page = _feuille(client, jeu)
    assert "2 arrivées à confirmer" in page and "À confirmer" in page
    _noter(client, jeu, "ana", "present")
    pr = _presence(app, jeu, "ana")
    assert pr["origine"] == "personnel" and pr["validee"] and pr["signature"] == "/x/s.png"
    client.post(f"/appel/{jeu['ici']}/tous", headers=AJAX, data={"quoi": "confirmer"})
    assert _presence(app, jeu, "rosa")["origine"] == "personnel"


def test_noter_quelqu_un_d_un_autre_secteur_est_trace(app, jeu):
    from app.models import AuditLog
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    assert not _noter(client, jeu, "loin", "present").get_json()["erreur"]
    _noter(client, jeu, "loin", "retirer")
    with app.app_context():
        lignes = AuditLog.query.filter(AuditLog.cible.like(f"session #{jeu['ici']} %")).all()
        assert {"presence.hors_secteur", "presence.delete"} <= {ligne.action for ligne in lignes}
        # Rien de nominatif dans le journal.
        assert not any("Loin" in f"{ligne.cible} {ligne.details}" for ligne in lignes)


def test_faire_signer(app, jeu):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    adresse = f"/appel/{jeu['ici']}/signer"
    assert client.post(adresse, headers=AJAX, data={"participant_id": jeu["ana"]}).get_json()["erreur"]
    assert _presence(app, jeu, "ana") is None
    _noter(client, jeu, "ana", "absent_excuse")
    rep = client.post(adresse, headers=AJAX, data={"participant_id": jeu["ana"], "signature_data": signature()}).get_json()
    pr = _presence(app, jeu, "ana")
    assert not rep["erreur"] and "signature faite" in rep["liste"]
    assert pr["signature"] and pr["type"] == "present"  # qui signe est là


# ------------------------------------------------------- quelqu'un en plus

def test_chercher_toute_la_structure_sans_rien_devoiler(app, jeu):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    page = _texte(client.get(f"/appel/{jeu['ici']}/chercher?q=zoe loin{jeu['tag']}", headers=AJAX))
    assert "Zoé Loin" in page and "Ville " + jeu["tag"] in page and "Ailleurs" not in page
    _noter(client, jeu, "loin", "present")
    page = _texte(client.get(f"/appel/{jeu['ici']}/chercher?q=zoe loin{jeu['tag']}", headers=AJAX))
    assert "Déjà dans l'appel : présent" in page
    # Sans JavaScript, la même recherche est une page entière.
    assert "Retour à l'appel" in _texte(client.get(f"/appel/{jeu['ici']}/chercher?q=zoe"))


def test_creer_une_fiche_et_noter_la_presence_en_un_geste(app, jeu):
    from app.models import Participant, PresenceActivite
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    adresse, nom = f"/appel/{jeu['ici']}/ajouter", "Kaci" + "".join(chr(97 + int(c, 16)) for c in jeu["tag"])
    page = _texte(client.get(f"/appel/{jeu['ici']}/chercher?q=zoubida {nom}", headers=AJAX))
    assert 'value="Zoubida"' in page and f'value="{nom}"' in page
    assert "prénom et un nom" in _texte_json(client.post(adresse, headers=AJAX, data={"prenom": "Zoubida"}), "ajout")
    saisie = {"prenom": "Zoubida", "nom": nom, "date_naissance": "1958-03-02", "ville": "Ailleurs"}
    rep = client.post(adresse, headers=AJAX, data=saisie).get_json()
    assert "fiche créée, présence notée" in rep["message"]
    with app.app_context():
        fiche = Participant.query.filter_by(nom=nom).one()
        assert fiche.created_secteur == jeu["secteur"] and fiche.date_naissance == date(1958, 3, 2)
        assert PresenceActivite.query.filter_by(session_id=jeu["ici"], participant_id=fiche.id).one()
    # La même, avec une faute de frappe : on propose la fiche avant d'en créer une deuxième.
    double = {**saisie, "prenom": "Zoubyda"}
    propose = _texte_json(client.post(adresse, headers=AJAX, data=double), "ajout")
    assert "Est-ce l'une de ces personnes" in propose and f"Zoubida {nom}" in propose
    with app.app_context():
        assert Participant.query.filter_by(nom=nom).count() == 1
    client.post(adresse, headers=AJAX, data={**double, "force_creation": "1"})
    with app.app_context():
        assert Participant.query.filter_by(nom=nom).count() == 2


def _texte_json(reponse, cle):
    import html
    return html.unescape(reponse.get_json()[cle])


# ------------------------------------------------------------------- droits

def test_lire_sans_pouvoir_noter(app, jeu):
    client = _client_droits(app, "emargement:view", "scope:all_secteurs")
    page = _feuille(client, jeu)
    assert "Ana Silva" in page and "pas la modifier" in page
    assert "<button" not in page.split('id="ni-appel"')[1].split("</section>")[0] and "Karim" not in page
    assert _noter(client, jeu, "ana", "present").status_code == 403
    for chemin in ("tous", "signer", "ajouter"):
        assert client.post(f"/appel/{jeu['ici']}/{chemin}", data={"prenom": "A", "nom": "B"}).status_code == 403
    assert client.get(f"/appel/{jeu['ici']}/chercher?q=ana").status_code == 403
    assert _presence(app, jeu, "ana") is None


def test_pas_l_appel_d_un_autre_secteur(app, jeu):
    client, _ = _essayer(app, "animateur", "Ailleurs-" + jeu["tag"])
    assert _noter(client, jeu, "ana", "present").status_code == 403
    assert client.get(f"/appel/{jeu['ici']}/chercher?q=ana").status_code == 403
    assert client.get(f"/activite/session/{jeu['ici']}/emargement").status_code == 302
    assert _presence(app, jeu, "ana") is None


def test_une_seance_en_corbeille_est_fermee(app, jeu):
    from app.extensions import db
    from app.models import SessionActivite
    with app.app_context():
        db.session.get(SessionActivite, jeu["ici"]).is_deleted = True
        db.session.commit()
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    assert _noter(client, jeu, "ana", "present").status_code == 404


def test_sans_l_outil_presences_ni_page_ni_menu(app, jeu, monkeypatch):
    from app.services import modules
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    assert "/seances" in _texte(client.get("/aujourdhui"))
    vrai = modules.enabled_modules
    monkeypatch.setattr(modules, "enabled_modules", lambda: set(vrai()) - {"presences"})
    assert 'href="/seances"' not in _texte(client.get("/aujourdhui"))
    assert client.get("/seances").status_code == 403
    assert _noter(client, jeu, "ana", "present").status_code == 403


# ------------------------------------------------------------------ séances

def test_la_page_seances(app, jeu):
    client, _ = _essayer(app, "animateur", jeu["secteur"])
    _noter(client, jeu, "ana", "present")
    page = _texte(client.get("/seances"))
    du_jour, reste = page.split('id="ni-jour"')[1].split("</section>", 1)
    assert f"/session/{jeu['ici']}/" in du_jour and "Une présence notée" in du_jour and "Continuer l'appel" in du_jour
    oublies, reste = reste.split('id="ni-oublies"')[1].split("</section>", 1)
    assert "Appels oubliés (1)" in oublies and f"/session/{jeu['oubliee']}/" in oublies
    assert f"/session/{jeu['annulee']}/" not in page  # une séance annulée n'est pas un oubli
    a_venir, reste = reste.split('id="ni-a-venir"')[1].split("</section>", 1)
    assert f"/session/{jeu['demain']}/" in a_venir and "Deux personnes inscrites" in a_venir
    assert f"/activite/atelier/{jeu['atelier']}/sessions" in reste
    # Le même nombre que la page « Émargements en attente ».
    attente = _texte(client.get("/activite/emargements-attente"))
    assert f"/session/{jeu['oubliee']}/" in attente


def test_la_page_seances_ne_montre_que_mon_secteur(app, jeu):
    client, _ = _essayer(app, "animateur", "Ailleurs-" + jeu["tag"])
    assert jeu["tag"] not in _texte(client.get("/seances")).split('<div class="ni-page">')[1]


def test_sans_la_nouvelle_interface_seances_mene_aux_ateliers(app, jeu):
    client, _ = _client_role(app, "animateur", jeu["secteur"])
    r = client.get("/seances")
    assert r.status_code == 302 and r.location.endswith("/activite/")
