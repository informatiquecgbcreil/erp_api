"""Le dossier des moins de 18 ans : les cinq règles décidées avec le centre.

1. la consigne de santé, jamais la maladie, et seulement si les parents acceptent ;
2. lue par l'accueil, la direction et l'équipe des ateliers de l'enfant, pas par la compta ;
3. un dossier incomplet prévient, il n'empêche rien ;
4. départ non précisé : on vient chercher l'enfant ;
5. les numéros restent ; l'accord et la consigne ne passent pas le 31 août.
"""
import uuid
from datetime import date, timedelta
from html import unescape

import pytest
from test_nouvelle_interface import _client_droits, _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_appel import AJAX, signature

AUJ = date.today()
ANNEE = AUJ.year if AUJ.month >= 9 else AUJ.year - 1
CONSIGNE = "Pas de noisette"


def lire(reponse, code=200):
    assert reponse.status_code == code, reponse.status_code
    return unescape(reponse.get_data(as_text=True)).replace("\u00a0", " ").replace("’", "'")


def ne_il_y_a(ans, jours=-30):
    """La date de naissance de quelqu'un qui a cet âge, sans tomber sur son anniversaire."""
    return (AUJ.replace(day=min(AUJ.day, 28)) + timedelta(days=jours)).replace(year=(AUJ + timedelta(days=jours)).year - ans)


@pytest.fixture
def jeu(app):
    """Inaya (9 ans) au dossier complet, Sami (11 ans) au dossier vide, et leur atelier aujourd'hui."""
    from app.extensions import db
    from app.models import AtelierActivite, DossierMineur, Foyer, InscriptionActivite, Participant, ProcheMineur, SessionActivite
    tag = uuid.uuid4().hex[:6]
    secteur = "Mineurs-" + tag
    with app.app_context():
        foyer = Foyer(nom="Keller " + tag)
        atelier = AtelierActivite(nom="Devoirs " + tag, secteur=secteur)
        db.session.add_all([foyer, atelier])
        db.session.flush()
        inaya = Participant(nom="Morel" + tag, prenom="Inaya", genre="F", created_secteur=secteur, date_naissance=ne_il_y_a(9))
        sami = Participant(nom="Keller" + tag, prenom="Sami", genre="H", created_secteur=secteur, date_naissance=ne_il_y_a(11),
                           foyer_id=foyer.id)
        nora = Participant(nom="Keller" + tag, prenom="Nora", genre="F", created_secteur=secteur, date_naissance=ne_il_y_a(38),
                           telephone="06 55 50 10 31", foyer_id=foyer.id)
        seance = SessionActivite(atelier_id=atelier.id, secteur=secteur, date_session=AUJ, heure_debut="16:30", heure_fin="18:00",
                                 session_type="COLLECTIF", statut="realisee")
        db.session.add_all([inaya, sami, nora, seance])
        db.session.flush()
        db.session.add_all(InscriptionActivite(atelier_id=atelier.id, participant_id=p.id) for p in (inaya, sami, nora))
        db.session.add_all([
            ProcheMineur(participant_id=inaya.id, rang=0, nom="Sonia Morel" + tag, lien="sa mère", telephone="06 55 50 10 21",
                         vient_chercher=True),
            ProcheMineur(participant_id=inaya.id, rang=1, nom="Odile Petit", lien="sa grand-mère", telephone="06 55 50 10 23",
                         precision="le mardi", vient_chercher=True),
            DossierMineur(participant_id=inaya.id, annee_scolaire=ANNEE, depart="cherche", accord_le=AUJ, accord_par="Sonia Morel" + tag,
                          accord_sur="papier", accord_activites=True, accord_sortie=True, sante="consigne", consigne=CONSIGNE,
                          consigne_accord_le=AUJ, pai=True, pai_lieu="Armoire bleue")])
        db.session.commit()
        return {"tag": tag, "secteur": secteur, "atelier": atelier.id, "seance": seance.id, "inaya": inaya.id, "sami": sami.id,
                "nora": nora.id}


def fiche(client, jeu, qui):
    return lire(client.get(f"/participants/{jeu[qui]}/synthese"))


def appel(client, jeu):
    return lire(client.get(f"/activite/session/{jeu['seance']}/emargement"))


SAISIE = {"proche_nom": ["Nora Keller", ""], "proche_lien": ["sa mère", ""], "proche_telephone": ["06 55 50 10 31", ""],
          "proche_precision": ["", ""], "proche_vient": ["0"], "depart": "cherche", "sante": "rien", "signe": ""}


def remplir(client, jeu, qui="sami", annee=None, **suite):
    return client.post(f"/personnes/{jeu[qui]}/dossier" + (f"?annee={annee}" if annee else ""), data={**SAISIE, **suite})


def en_base(app, jeu, qui="sami", annee=ANNEE):
    from app.models import DossierMineur, ProcheMineur
    with app.app_context():
        d = DossierMineur.query.filter_by(participant_id=jeu[qui], annee_scolaire=annee).first()
        return (d and {c.name: getattr(d, c.name) for c in DossierMineur.__table__.columns},
                [(c.nom, c.telephone, c.vient_chercher) for c in
                 ProcheMineur.query.filter_by(participant_id=jeu[qui]).order_by(ProcheMineur.rang)])


# ------------------------------------------------------------- qui est mineur

def test_l_age_se_lit_a_la_date_du_jour_et_le_doute_ne_cree_pas_un_enfant(app):
    from app.models import Participant
    from app.services.mineurs import mineur
    jour = date(2027, 1, 12)
    with app.app_context():
        assert mineur(Participant(date_naissance=date(2009, 1, 13)), jour)
        assert not mineur(Participant(date_naissance=date(2009, 1, 12)), jour), "dix-huit ans aujourd'hui"
        assert mineur(Participant(annee_naissance=2010), jour)
        assert not mineur(Participant(annee_naissance=2009), jour), "peut-être déjà majeur : on ne devine pas"
        assert not mineur(Participant(), jour)


@pytest.mark.parametrize("jour", [date(2027, 1, 12), date(2028, 2, 29), date(2026, 2, 28), date(2026, 3, 1)])
def test_la_base_et_la_fiche_sont_d_accord_sur_qui_est_mineur(app, jour):
    from app.extensions import db
    from app.models import Participant
    from app.services.mineurs import filtre_mineurs, mineur
    tag = uuid.uuid4().hex[:6]
    an = jour.year - 18
    dates = [date(an, 2, 28), date(an, 3, 1), date(an, 1, 12), date(an, 1, 13), date(an, 1, 11), date(an + 5, 6, 1), date(an - 5, 6, 1)]
    if an % 4 == 0:
        dates.append(date(an, 2, 29))
    with app.app_context():
        gens = [Participant(nom="Age" + tag, prenom=str(n), date_naissance=d) for n, d in enumerate(dates)]
        gens += [Participant(nom="Age" + tag, prenom=f"a{a}", annee_naissance=a) for a in (an - 1, an, an + 1)]
        db.session.add_all([*gens, Participant(nom="Age" + tag, prenom="?")])
        db.session.commit()
        en_sql = {p.prenom for p in Participant.query.filter(Participant.nom == "Age" + tag, filtre_mineurs(jour))}
        assert en_sql == {p.prenom for p in gens if mineur(p, jour)}


# -------------------------------------------------------------- la fiche

def test_la_fiche_dit_d_abord_qui_appeler(app, jeu):
    client, _ = _essayer(app, "accueil")
    html = fiche(client, jeu, "inaya")
    assert "En cas de besoin, appelez d'abord" in html and f"Sonia Morel{jeu['tag']}, sa mère" in html
    assert 'href="tel:0655501021"' in html and "Si personne ne répond : Odile Petit, sa grand-mère." in html
    assert "Elle ne repart pas seule." in html and "Vient la chercher (le mardi)." in html
    assert "Valable jusqu'au 31 août" in html and CONSIGNE in html and "Armoire bleue" in html
    assert "droit à l'image" not in html and "Ni téléphone" not in html and "ville, téléphone" not in html, "pour un enfant, la réponse vient de l'accord des parents"


def test_la_fiche_vide_propose_de_completer_sans_rien_bloquer(app, jeu):
    client, _ = _essayer(app, "accueil")
    html = fiche(client, jeu, "sami")
    assert "son dossier est vide" in html and "Qui prévenir s'il se blesse ?" in html
    assert "Il peut venir quand même" in html and "06 55 50 10 31" in html, "le numéro de sa mère est déjà connu"
    page = lire(client.get(f"/personnes/{jeu['sami']}/dossier"))
    assert f'value="Nora Keller{jeu["tag"]}"' in page and "est déjà proposé" in page


def test_un_adulte_n_a_pas_de_dossier(app, jeu):
    client, _ = _essayer(app, "accueil")
    html = fiche(client, jeu, "nora")
    assert "L'accord des parents" not in html and "Qui prévenir" not in html
    for page in ("dossier", "papier-des-parents"):
        assert client.get(f"/personnes/{jeu['nora']}/{page}").status_code == 404


# ------------------------------------------------- règle 2 : qui lit la consigne

@pytest.mark.parametrize("role,lit", [("accueil", True), ("direction", True), ("finance", False), ("admin_tech", False)])
def test_la_compta_ne_sait_meme_pas_qu_une_consigne_existe(app, jeu, role, lit):
    client, _ = _essayer(app, role)
    pages = [fiche(client, jeu, "inaya"), appel(client, jeu), lire(client.get(f"/personnes/{jeu['inaya']}/papier-des-parents")),
             lire(client.get(f"/appel/{jeu['seance']}/papier?telephones=1"))]
    if role != "admin_tech":  # qui n'a pas le droit de modifier une fiche
        pages.append(lire(client.get(f"/personnes/{jeu['inaya']}/dossier")))
    for n, html in enumerate(pages):
        assert (CONSIGNE in html) is lit, n
        assert lit or "Armoire bleue" not in html, n


def test_l_animateur_lit_la_consigne_des_enfants_de_ses_ateliers_et_d_eux_seuls(app, jeu):
    from app.extensions import db
    from app.models import AtelierActivite, InscriptionActivite, Participant, PresenceActivite, SessionActivite
    client, _ = _essayer(app, "animateur", secteur=jeu["secteur"])
    assert CONSIGNE in fiche(client, jeu, "inaya") and CONSIGNE in appel(client, jeu)
    # Elle vient une fois dans un autre secteur, qui ouvre donc sa fiche : lui aussi l'anime.
    ailleurs = "Ailleurs-" + jeu["tag"]
    voisin, _ = _essayer(app, "animateur", secteur=ailleurs)
    with app.app_context():
        a = AtelierActivite(nom="Autre " + jeu["tag"], secteur=ailleurs)
        db.session.add(a)
        db.session.flush()
        # Une année qu'aucun autre test ne compte : la base est partagée, et SENACS totalise 2025.
        s = SessionActivite(atelier_id=a.id, secteur=ailleurs, date_session=date(2011, 11, 3), session_type="COLLECTIF",
                            statut="realisee")
        db.session.add(s)
        db.session.flush()
        db.session.add(PresenceActivite(session_id=s.id, participant_id=jeu["inaya"]))
        db.session.commit()
        atelier = a.id
    html = fiche(voisin, jeu, "inaya")
    assert "Sonia Morel" in html and CONSIGNE not in html, "venue il y a des années : ce n'est plus son atelier"
    with app.app_context():
        db.session.add(InscriptionActivite(atelier_id=atelier, participant_id=jeu["inaya"]))
        db.session.commit()
    assert CONSIGNE in fiche(voisin, jeu, "inaya")
    with app.app_context():
        assert db.session.get(Participant, jeu["inaya"]) is not None


def test_enregistrer_sans_pouvoir_lire_n_efface_pas_la_consigne(app, jeu):
    client, _ = _essayer(app, "finance")
    page = lire(client.get(f"/personnes/{jeu['inaya']}/dossier"))
    assert "se remplit avec l'accueil" in page and 'name="consigne"' not in page
    assert remplir(client, jeu, "inaya", signe="garder", activites="1", sante="rien", consigne="effacée").status_code == 302
    d, _ = en_base(app, jeu, "inaya")
    assert d["sante"] == "consigne" and d["consigne"] == CONSIGNE


def test_les_metiers_deja_en_place_recoivent_le_droit_sauf_la_compta(app):
    from app.extensions import db
    from app.models import Permission, Role
    from app.rbac import bootstrap_rbac
    with app.app_context():
        perm = Permission.query.filter_by(code="mineurs:consigne").one()
        for r in Role.query.all():
            r.permissions = [x for x in r.permissions if x.id != perm.id]
        db.session.delete(perm)
        db.session.commit()
        bootstrap_rbac()  # ce que fait le démarrage après la mise à jour
        ont = {r.code for r in Role.query.all() if "mineurs:consigne" in {x.code for x in r.permissions}}
    assert {"direction", "accueil", "animateur", "responsable_secteur"} <= ont
    assert not ont & {"finance", "admin_tech", "assistant_direction"}


# ------------------------------------------------------------- le dossier

def test_remplir_le_dossier_au_doigt(app, jeu):
    from app.extensions import db
    from app.models import AuditLog, Participant
    client, _ = _essayer(app, "accueil")
    r = remplir(client, jeu, signe="doigt", activites="1", sortie="1", accord_par="Nora Keller", signature_data=signature(),
                sante="consigne", consigne="  Sans   gluten ", consigne_accord="1")
    assert r.status_code == 302 and r.location.endswith(f"/participants/{jeu['sami']}/synthese")
    d, proches = en_base(app, jeu)
    assert proches == [("Nora Keller", "06 55 50 10 31", True)]
    assert (d["depart"], d["accord_le"], d["accord_par"], d["accord_sur"]) == ("cherche", AUJ, "Nora Keller", "tablette")
    assert d["accord_activites"] and d["accord_sortie"] and not d["accord_photos"] and d["signature_path"]
    assert (d["consigne"], d["consigne_accord_le"]) == ("Sans gluten", AUJ)
    with app.app_context():
        p = db.session.get(Participant, jeu["sami"])
        assert p.droit_image_statut == "refuse", "sans l'accord des deux parents, pas de photo"
        trace = AuditLog.query.filter_by(action="mineur.dossier").order_by(AuditLog.id.desc()).first()
        assert trace.cible == f"participant #{jeu['sami']}"
        assert "gluten" not in str(vars(trace)).lower(), "jamais la consigne dans le journal"
    html = fiche(client, jeu, "sami")
    assert "Signé par Nora Keller" in html and "Sans gluten" in html and "Il manque" not in html.split("Ses venues")[0].split("À compléter")[0]
    accord = lire(client.get(f"/personnes/{jeu['sami']}/papier-des-parents"))
    assert "L'accord signé" in accord and "data:image/png;base64," in accord


@pytest.mark.parametrize("suite,dit", [
    ({"proche_nom": ["", ""], "proche_telephone": ["", ""], "proche_lien": ["", ""]}, "Indiquez au moins une personne à prévenir"),
    ({"proche_nom": ["Nora", "Ali"], "proche_telephone": ["0655501031", ""]}, "Il manque le téléphone de Ali."),
    ({"proche_nom": ["Nora", ""], "proche_telephone": ["0655501031", "0655501032"]}, "Il manque le nom de la personne qui répond au 0655501032."),
    ({"proche_telephone": ["06 55", ""]}, "semble trop court"),
    ({"sante": "consigne", "consigne": "", "consigne_accord": "1"}, "Écrivez la consigne"),
    ({"sante": "consigne", "consigne": "Sans porc"}, "Sans l'accord des parents, cette consigne ne peut pas être enregistrée."),
    ({"signe": "papier", "accord_par": "Nora", "accord_le": AUJ.isoformat()}, "Cochez ce que les parents acceptent"),
    ({"signe": "papier", "activites": "1", "accord_le": AUJ.isoformat()}, "Écrivez le nom de la personne qui signe."),
    ({"signe": "papier", "activites": "1", "accord_par": "Nora", "accord_le": ""}, "Indiquez la date écrite sur le papier."),
    ({"signe": "papier", "activites": "1", "accord_par": "Nora", "accord_le": (AUJ + timedelta(days=2)).isoformat()}, "dans le futur"),
    ({"signe": "papier", "activites": "1", "accord_par": "Nora", "accord_le": (AUJ - timedelta(days=400)).isoformat()}, "plus d'un an"),
    ({"signe": "doigt", "activites": "1", "accord_par": "Nora"}, "Le parent n'a pas signé"),
])
def test_un_refus_explique_et_ne_perd_rien(app, jeu, suite, dit):
    client, _ = _essayer(app, "accueil")
    html = lire(remplir(client, jeu, **{"proche_precision": ["le lundi", ""], **suite}), 400)
    assert dit in html and 'value="le lundi"' in html
    assert en_base(app, jeu) == (None, [])


def test_ce_qui_manque_peut_attendre(app, jeu):
    """Règle 3 : le numéro seul suffit pour enregistrer, et l'enfant est noté présent sans dossier."""
    client, _ = _essayer(app, "accueil")
    assert client.post(f"/appel/{jeu['seance']}/noter", headers=AJAX, data={"participant_id": jeu["sami"], "etat": "present"}).status_code == 200
    assert remplir(client, jeu, depart="", sante="").status_code == 302
    d, proches = en_base(app, jeu)
    assert proches and d["depart"] is None and d["accord_le"] is None and not d["accord_activites"]
    assert "Il manque comment il repart et l'accord des parents." in fiche(client, jeu, "sami")


def test_une_autorisation_en_plus_se_signe_une_autorisation_en_moins_non(app, jeu):
    client, _ = _essayer(app, "accueil")
    garder = {"qui": "inaya", "signe": "garder", "activites": "1", "sante": "sans_reponse"}
    assert "se signe" in lire(remplir(client, jeu, sortie="1", photos="1", **garder), 400)
    assert en_base(app, jeu, "inaya")[0]["sante"] == "consigne", "rien n'est enregistré à moitié"
    assert remplir(client, jeu, **garder).status_code == 302
    d, _ = en_base(app, jeu, "inaya")
    assert d["accord_le"] and not d["accord_sortie"]
    assert d["sante"] == "sans_reponse" and d["consigne"] is None and d["pai_lieu"] is None and not d["pai"]


def test_les_parents_peuvent_retirer_leur_accord(app, jeu):
    from app.extensions import db
    from app.models import Participant, PendingFileDeletion
    client, _ = _essayer(app, "accueil")
    remplir(client, jeu, signe="doigt", activites="1", photos="1", accord_par="Nora", signature_data=signature())
    chemin = en_base(app, jeu)[0]["signature_path"]
    with app.app_context():
        assert db.session.get(Participant, jeu["sami"]).droit_image_statut == "accepte"
    assert remplir(client, jeu, signe="retire").status_code == 302
    d, proches = en_base(app, jeu)
    assert d["accord_le"] is None and d["signature_path"] is None and proches, "les numéros, eux, restent"
    import os
    with app.app_context():
        assert db.session.get(Participant, jeu["sami"]).droit_image_statut == "refuse"
        assert not os.path.exists(chemin) or PendingFileDeletion.query.filter_by(file_path=os.path.realpath(chemin)).count()


def test_ajouter_une_personne_sans_javascript(app, jeu):
    client, _ = _essayer(app, "accueil")
    html = lire(remplir(client, jeu, ajouter="1", proche_nom=["Nora", "Ali"], proche_telephone=["0655501031", "0655501032"]))
    assert html.count('name="proche_nom"') == 3 and 'value="Ali"' in html
    assert en_base(app, jeu) == (None, [])


def test_qui_ne_peut_pas_modifier_la_fiche_ne_touche_pas_au_dossier(app, jeu):
    client, _ = _essayer(app, "animateur", secteur="Loin-" + jeu["tag"])
    for reponse in (client.get(f"/personnes/{jeu['sami']}/dossier"), remplir(client, jeu),
                    client.get(f"/personnes/{jeu['sami']}/papier-des-parents"),
                    client.post(f"/personnes/{jeu['sami']}/papier-revenu")):
        assert reponse.status_code == 403
    lecteur, _ = _essayer(app, "admin_tech")
    assert remplir(lecteur, jeu).status_code == 403
    assert en_base(app, jeu) == (None, [])
    assert "Compléter<" not in fiche(lecteur, jeu, "sami")


# --------------------------------------------------------------- l'appel

def test_l_appel_dit_qui_attend_quelqu_un(app, jeu):
    client, _ = _essayer(app, "animateur", secteur=jeu["secteur"])
    html = appel(client, jeu)
    assert 'class="ni-sortie"' not in html, "personne n'est arrivé"
    assert "On vient la chercher" in html and CONSIGNE in html
    assert "On vient le chercher" in html, "départ non précisé : par prudence"
    assert "On ne sait pas qui prévenir." in html and "06 55 50 10 21" in html
    for qui in ("inaya", "sami", "nora"):
        r = client.post(f"/appel/{jeu['seance']}/noter", headers=AJAX, data={"participant_id": jeu[qui], "etat": "present"})
    liste = unescape(r.get_json()["liste"]).replace("\u00a0", " ")
    assert "À 18 h :</strong> deux enfants attendent quelqu'un." in liste
    assert remplir(client, jeu, depart="seul").status_code == 302
    html = appel(client, jeu)
    assert "un enfant attend quelqu'un, un rentre seul." in html and "Rentre seul" in html
    assert "L'accord de ses parents manque." in html


def test_qui_fait_l_appel_voit_les_numeros_meme_d_un_enfant_suivi_ailleurs(app, jeu):
    """L'enfant se blesse : ce n'est pas le moment de découvrir que sa fiche est à un autre secteur."""
    from app.extensions import db
    from app.models import Participant
    with app.app_context():
        for qui in ("inaya", "nora"):
            db.session.get(Participant, jeu[qui]).created_secteur = "Familles-" + jeu["tag"]
        db.session.commit()
    client, _ = _essayer(app, "animateur", secteur=jeu["secteur"])
    html = appel(client, jeu)
    assert "06 55 50 10 21" in html and "06 55 50 10 31" not in html, "le numéro d'une adulte reste à sa fiche"
    lecteur = _client_droits(app, "dashboard:view", "emargement:view", "scope:all_secteurs")
    html = appel(lecteur, jeu)
    assert "On vient la chercher" in html and "06 55 50 10 21" not in html, "qui ne fait pas l'appel n'en a pas besoin"


def test_une_seance_passee_ne_montre_plus_ni_numero_ni_consigne(app, jeu):
    from app.extensions import db
    from app.models import SessionActivite
    with app.app_context():
        db.session.get(SessionActivite, jeu["seance"]).date_session = AUJ - timedelta(days=1)
        db.session.commit()
    client, _ = _essayer(app, "direction")
    html = appel(client, jeu)
    assert "Inaya" in html and CONSIGNE not in html and "06 55 50 10 21" not in html


def test_la_feuille_de_sortie_porte_les_numeros_des_parents(app, jeu):
    client, _ = _essayer(app, "accueil")
    simple = lire(client.get(f"/appel/{jeu['seance']}/papier"))
    assert "On vient la chercher" in simple and "06 55 50 10 21" not in simple and CONSIGNE not in simple
    sortie = lire(client.get(f"/appel/{jeu['seance']}/papier?telephones=1"))
    assert "06 55 50 10 21" in sortie and CONSIGNE in sortie and "et des consignes de santé" in sortie
    assert sortie.count("Pas d'accord pour sortir à pied") == 1, "Sami, pas Inaya"


# -------------------------------------------------------- papier et liste

def test_le_papier_est_prerempli_et_se_note_revenu(app, jeu):
    client, _ = _essayer(app, "accueil")
    html = lire(client.get(f"/personnes/{jeu['sami']}/papier-des-parents"))
    assert f"Accord des parents, {ANNEE}-{ANNEE + 1}" in html and "né le" in html and "Second parent, pour les photos" in html
    assert CONSIGNE not in html and "Je suis d'accord pour qu'il" in html
    assert f"Sami Keller{jeu['tag']}" in lire(client.get("/moins-de-18-ans/papiers"))
    assert client.post(f"/personnes/{jeu['sami']}/papier-revenu", data={"geste": "revenu"}).status_code == 302
    assert "Le papier est revenu le" in fiche(client, jeu, "sami")
    assert f"Sami Keller{jeu['tag']}" not in lire(client.get("/moins-de-18-ans/papiers")), "déjà revenu : on ne le réimprime pas"
    page = lire(client.get(f"/personnes/{jeu['sami']}/dossier"))
    assert 'name="signe" value="papier" checked' in page
    client.post(f"/personnes/{jeu['sami']}/papier-revenu", data={"geste": "annuler"})
    assert en_base(app, jeu)[0]["papier_revenu_le"] is None


def test_la_liste_compte_et_trie_ce_qui_manque(app, jeu):
    client, _ = _essayer(app, "animateur", secteur=jeu["secteur"])
    html = lire(client.get("/moins-de-18-ans"))
    assert "<strong>1</strong> dossier complet sur 2" in html, "les enfants, pas leur mère"
    assert f"Sami Keller{jeu['tag']}" in html and f"Inaya Morel{jeu['tag']}" not in html
    assert "Il manque qui prévenir, comment il repart et l'accord des parents." in html
    assert f"Prochaine séance : Devoirs {jeu['tag']}" in html and "Imprimer le papier à signer" in html
    assert "06 55 50 10 31" in html and f"Nora Keller{jeu['tag']}<br>" in html, "le numéro de sa mère est déjà connu"
    remplir(client, jeu)
    assert "Il manque l'accord des parents." in lire(client.get("/moins-de-18-ans?manque=accord"))
    assert "Rien ne manque de ce côté." in lire(client.get("/moins-de-18-ans?manque=prevenir"))
    remplir(client, jeu, signe="papier", activites="1", accord_par="Nora", accord_le=AUJ.isoformat())
    assert "Tous les dossiers sont complets." in lire(client.get("/moins-de-18-ans"))


def test_la_liste_signale_les_personnes_sans_date_de_naissance(app, jeu):
    from app.extensions import db
    from app.models import Participant
    with app.app_context():
        p = db.session.get(Participant, jeu["nora"])
        p.date_naissance = p.annee_naissance = None
        db.session.commit()
    client, _ = _essayer(app, "animateur", secteur=jeu["secteur"])
    assert "1 personne n'a pas de date de naissance" in lire(client.get("/moins-de-18-ans"))


def test_juste_apres_l_inscription_on_propose_le_dossier(app, jeu):
    from app.extensions import db
    from app.models import InscriptionAnnuelle, InscriptionAnnuelleMembre
    with app.app_context():
        i = InscriptionAnnuelle(nom="Keller" + jeu["tag"], prenom="Nora", annee_scolaire=ANNEE, participant_id=jeu["nora"],
                                type_inscription="familiale", date_inscription=AUJ)
        db.session.add(i)
        db.session.flush()
        db.session.add(InscriptionAnnuelleMembre(inscription_id=i.id, prenom="Sami", participant_id=jeu["sami"]))
        db.session.commit()
        numero = i.id
    client, _ = _essayer(app, "accueil")
    html = lire(client.get(f"/inscriptions/{numero}/faite"))
    assert "Le dossier de Sami" in html and "Le dossier d'Inaya" in lire(client.get(f"/personnes/{jeu['inaya']}/dossier")) and "Le dossier de Nora" not in html
    assert "Les moins de 18 ans" in lire(client.get("/inscriptions-annuelles/"))


# ------------------------------------------------- règle 5 : le 31 août

def _vieillir(app, jeu, qui="inaya"):
    from app.extensions import db
    from app.models import DossierMineur
    with app.app_context():
        d = DossierMineur.query.filter_by(participant_id=jeu[qui], annee_scolaire=ANNEE).one()
        d.annee_scolaire = ANNEE - 1
        db.session.commit()


def test_a_la_rentree_les_numeros_restent_et_le_reste_est_a_redemander(app, jeu):
    _vieillir(app, jeu)
    client, _ = _essayer(app, "direction")
    html = fiche(client, jeu, "inaya")
    assert "06 55 50 10 21" in html and "Pas encore demandé" in html
    assert "Il manque comment elle repart et l'accord des parents." in html
    # Même si le ménage du jour n'est pas passé.
    for page in (html, appel(client, jeu), lire(client.get(f"/personnes/{jeu['inaya']}/dossier"))):
        assert CONSIGNE not in page and "Armoire bleue" not in page
    assert "L'an dernier : on vient la chercher." in lire(client.get(f"/personnes/{jeu['inaya']}/dossier"))


def test_le_menage_efface_la_sante_et_garde_la_preuve_de_l_accord(app, jeu):
    from app.extensions import db
    from app.models import DossierMineur, Participant
    from app.services.maintenance import executer
    from app.services.mineurs import nettoyer
    with app.app_context():
        nettoyer()
        assert DossierMineur.query.filter_by(participant_id=jeu["inaya"]).one().consigne == CONSIGNE, "l'année n'est pas finie"
        d = DossierMineur.query.filter_by(participant_id=jeu["inaya"]).one()
        d.accord_photos = True
        p = db.session.get(Participant, jeu["inaya"])
        p.droit_image_statut, p.droit_image_date = "accepte", d.accord_le
        db.session.commit()
    _vieillir(app, jeu)
    with app.app_context():
        assert executer()["consignes_effacees"] >= 1, "même quand la purge RGPD est éteinte"
        d = DossierMineur.query.filter_by(participant_id=jeu["inaya"]).one()
        assert (d.sante, d.consigne, d.consigne_accord_le, d.pai, d.pai_lieu) == (None, None, None, False, None)
        assert d.accord_le == AUJ and d.accord_par
        p = db.session.get(Participant, jeu["inaya"])
        assert p.droit_image_statut == "non_renseigne", "l'accord pour les photos finit avec l'année"
        # Renoté depuis par l'équipe : on n'y revient pas chaque nuit.
        p.droit_image_statut, p.droit_image_date = "accepte", AUJ + timedelta(days=1)
        db.session.commit()
        nettoyer()
        assert db.session.get(Participant, jeu["inaya"]).droit_image_statut == "accepte"


@pytest.mark.parametrize("jour,annees", [(date(2027, 1, 12), [2026]), (date(2027, 4, 30), [2026]), (date(2027, 5, 2), [2026, 2027]),
                                         (date(2027, 8, 31), [2026, 2027]), (date(2027, 9, 1), [2027])])
def test_des_mai_on_peut_faire_signer_pour_la_rentree(app, jour, annees):
    from app.nouvelle_interface.mineurs import annees_ouvertes
    assert annees_ouvertes(jour) == annees


def test_l_annee_suivante_ne_touche_pas_a_celle_en_cours(app, jeu, monkeypatch):
    from app.nouvelle_interface import mineurs as ecrans
    monkeypatch.setattr(ecrans, "annees_ouvertes", lambda jour=None: [ANNEE, ANNEE + 1])
    client, _ = _essayer(app, "accueil")
    avant = en_base(app, jeu, "inaya")[0]
    assert remplir(client, jeu, "inaya", annee=ANNEE + 1, depart="seul", signe="papier", activites="1", accord_par="Sonia",
                   accord_le=AUJ.isoformat()).status_code == 302
    apres = en_base(app, jeu, "inaya")[0]
    assert {**avant, "updated_at": 0} == {**apres, "updated_at": 0}
    assert en_base(app, jeu, "inaya", ANNEE + 1)[0]["depart"] == "seul"
    assert f"Pour {ANNEE + 1}-{ANNEE + 2} : accord déjà signé." in fiche(client, jeu, "inaya")


# ------------------------------------------- effacer, remettre, réunir

def test_anonymiser_et_supprimer_ne_laissent_rien(app, jeu):
    from app.extensions import db
    from app.models import DossierMineur, Participant, ProcheMineur
    from app.services.participant_suppression import analyser, supprimer_definitivement
    from app.services.purge_rgpd import anonymiser_participant
    client, _ = _essayer(app, "accueil")
    remplir(client, jeu, signe="doigt", activites="1", accord_par="Nora", signature_data=signature())
    with app.app_context():
        anonymiser_participant(db.session.get(Participant, jeu["sami"]))
        inaya = db.session.get(Participant, jeu["inaya"])
        assert ("personnes à prévenir", 2) in analyser(inaya)["details"]
        supprimer_definitivement(inaya)
        db.session.commit()
        for modele in (DossierMineur, ProcheMineur):
            assert not modele.query.filter(modele.participant_id.in_([jeu["sami"], jeu["inaya"]])).count()


def test_la_copie_rgpd_contient_le_dossier_et_la_signature(app, jeu):
    from app.extensions import db
    from app.models import Participant
    from app.services.rgpd_export import construire_export_rgpd, fichiers_de_la_personne
    client, _ = _essayer(app, "accueil")
    remplir(client, jeu, signe="doigt", activites="1", accord_par="Nora", signature_data=signature())
    with app.app_context():
        classeur = construire_export_rgpd(db.session.get(Participant, jeu["inaya"]))
        proches = [[c.value for c in ligne] for ligne in classeur["Personnes à prévenir"]]
        accord = [[c.value for c in ligne] for ligne in classeur["Accord des parents"]]
        fichiers = fichiers_de_la_personne(db.session.get(Participant, jeu["sami"]))
    assert proches[1][1:3] == ["sa mère", "06 55 50 10 21"] and CONSIGNE in accord[1]
    assert [nom for nom, _ in fichiers] == [f"signatures/accord-parents-{ANNEE}.png"]


def test_reunir_deux_fiches_ne_perd_ni_numero_ni_allergie(app, jeu, admin_client):
    """La fiche gardée n'a qu'un numéro et « rien à signaler » ; l'autre porte l'accord et l'allergie."""
    from app.extensions import db
    from app.models import DossierMineur, ProcheMineur
    with app.app_context():
        db.session.add_all([
            DossierMineur(participant_id=jeu["sami"], annee_scolaire=ANNEE, depart="seul", sante="rien"),
            DossierMineur(participant_id=jeu["inaya"], annee_scolaire=ANNEE - 1, depart="cherche"),
            ProcheMineur(participant_id=jeu["sami"], rang=0, nom="Sonia M.", telephone="+33 6 55 50 10 21")])
        db.session.commit()
    r = admin_client.post("/participants/merge", data={"keep_id": jeu["sami"], "merge_ids": [jeu["inaya"]]})
    assert r.status_code == 302
    d, proches = en_base(app, jeu)
    assert d["depart"] == "cherche", "réponses contraires : on vient le chercher, par prudence"
    assert d["accord_le"] == AUJ and d["consigne"] == CONSIGNE
    assert [(nom, tel) for nom, tel, _ in proches] == [("Sonia M.", "+33 6 55 50 10 21"), ("Odile Petit", "06 55 50 10 23")]
    assert en_base(app, jeu, annee=ANNEE - 1)[0]["depart"] == "cherche"


def test_le_nom_d_un_proche_est_masque_dans_les_textes_transmis(app, jeu):
    from app.services.anonymisation_texte import anonymiser, identites_connues
    with app.app_context():
        assert "Odile" not in anonymiser("Vu avec Odile Petit ce matin.", identites_connues())
