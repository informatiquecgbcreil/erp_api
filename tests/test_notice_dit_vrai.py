"""La notice ne ment pas : ses quatre derniers chapitres, rejoués sur l'application.

Une aide fausse est pire qu'une aide absente : la personne la suit, échoue, et
croit que c'est sa faute. Ces tests refont donc ce que la notice raconte
(salles, insertion, questionnaires, transitions). Si l'un d'eux tombe après une
modification de l'application, c'est la notice qu'il faut relire.
"""
import glob
import html
import re
from datetime import date, timedelta
from uuid import uuid4

import pytest
from conftest import ADMIN_EMAIL
from test_salles_locations import loc  # noqa: F401 — la salle, la grille et le preneur

from app.extensions import db
from app.models import (
    AtelierActivite,
    DefiTransition,
    Participant,
    PresenceActivite,
    Preneur,
    Question,
    Questionnaire,
    QuestionnaireResponseGroup,
    QuestionResponse,
    Reservation,
    SessionActivite,
    TransitionThematique,
)

CHAPITRES = ("salles", "insertion", "questionnaires", "transitions")

#: Guillemets qui ne citent pas un bouton : des façons de parler.
FACONS_DE_PARLER = {
    "tous les mardis de septembre à juin", "pas de tarif", "gratuit", "cinq personnes sur sept", "71 %",
    "km évités", "kilomètres évités", "avant", "après",
}


def _textes(chapitre):
    yield chapitre["intro"]
    for titre, paragraphes in chapitre["sections"]:
        yield titre
        yield from paragraphes


def _norme(texte):
    return html.unescape(texte).replace("’", "'").lower()


# ---------------------------------------------------------------------
# Les chapitres eux-mêmes
# ---------------------------------------------------------------------

def test_les_quatre_chapitres_sont_dans_la_notice(admin_client):
    from app.aide.contenu import NOTICE

    ids = [c["id"] for c in NOTICE]
    assert len(ids) == len(set(ids)), "deux chapitres partagent la même ancre du sommaire"
    page = admin_client.get("/aide/").get_data(as_text=True)
    for cid in CHAPITRES:
        assert cid in ids
        assert f'href="#{cid}"' in page and f'id="{cid}"' in page
    assert "de A à Z" in page
    # Les étapes se repèrent d'un coup d'œil, et le reste du texte est échappé.
    for n in range(1, 10):
        assert f"<strong>Étape {n}, " in page
    assert "Collectif par dispositif (N&amp;B)" in page


def test_les_chapitres_valent_pour_tous_les_centres():
    from app.aide.contenu import NOTICE

    for chapitre in NOTICE:
        assert "creil" not in " ".join(_textes(chapitre)).lower(), chapitre["id"]


def test_les_boutons_cites_existent(app):
    """Un libellé renommé dans un écran doit l'être aussi dans la notice."""
    from app.aide.contenu import AIDE_PAGES, NOTICE

    fichiers = [f for motif in ("templates/**/*.html", "**/*.py")
                for f in glob.glob(f"{app.root_path}/{motif}", recursive=True)]
    ecrans = _norme("\n".join(
        open(f, encoding="utf-8").read() for f in fichiers
        if "aide/contenu" not in f.replace("\\", "/") and "templates/aide/" not in f.replace("\\", "/")))
    connus = {_norme(a["titre"]) for a in AIDE_PAGES.values()} | FACONS_DE_PARLER
    absents = [(c["id"], cite) for c in NOTICE if c["id"] in CHAPITRES
               for cite in re.findall(r"« ([^»]+) »", " ".join(_textes(c)))
               if _norme(cite) not in connus and _norme(cite) not in ecrans]
    assert not absents, f"la notice cite des libellés introuvables dans l'application : {absents}"


# ---------------------------------------------------------------------
# Salles : « Prêter ou louer une salle, de A à Z »
# ---------------------------------------------------------------------

@pytest.fixture()
def demande(app, admin_client, loc):  # noqa: F811
    """Remplit le formulaire de demande comme la notice le décrit."""
    def _demande(jour, **champs):
        titre = f"Notice {uuid4().hex[:8]}"
        admin_client.post("/salles/reservation/nouvelle", data={
            "preneur_id": loc["preneur"], "espace_id": loc["salle"], "titre": titre,
            "date_debut": jour.isoformat(), "heure_debut": "09:00", "heure_fin": "11:00", **champs,
        })
        with app.app_context():
            return Reservation.query.filter_by(titre=titre).one().id
    return _demande


def _etat(app, rid):
    with app.app_context():
        r = db.session.get(Reservation, rid)
        return {"statut": r.statut, "du": r.montant_du, "reste": r.reste_du, "motif": r.motif_gratuite,
                "facture": r.facture_numero, "avoir": r.avoir_numero, "limite": r.option_expire_le,
                "impayee": r.impayee, "caution": r.caution_a_restituer,
                "libre": all(o.statut == "annule" for o in r.occupations)}


def _statut(client, rid, statut, **extra):
    return client.post(f"/salles/reservation/{rid}/statut", data={"statut": statut, **extra},
                       follow_redirects=True).get_data(as_text=True)


def test_la_case_option_est_cochee_d_avance(admin_client, loc):  # noqa: F811
    page = admin_client.get("/salles/reservation/nouvelle").get_data(as_text=True)
    assert re.search(r'name="poser_option"[^>]*\bchecked', page)


def test_location_payante_de_a_a_z(app, admin_client, loc, demande):  # noqa: F811
    demain = date.today() + timedelta(days=1)
    with app.app_context():
        db.session.get(Preneur, loc["preneur"]).assurance_rc_fin = None
        db.session.commit()
    rid = demande(demain, poser_option="1", option_expire_le=demain.isoformat(), acompte_montant="10")
    assert _etat(app, rid)["statut"] == "option"

    # Sans assurance : ni confirmation, ni contrat.
    _statut(admin_client, rid, "confirmee")
    assert _etat(app, rid)["statut"] == "option"
    contrat = admin_client.post(f"/salles/reservation/{rid}/document/contrat")
    assert contrat.status_code == 302, "le contrat est sorti malgré un point rouge"

    with app.app_context():
        db.session.get(Preneur, loc["preneur"]).assurance_rc_fin = date(2030, 12, 31)
        db.session.commit()
    _statut(admin_client, rid, "confirmee")
    etat = _etat(app, rid)
    assert etat["statut"] == "confirmee" and etat["limite"] is None
    assert etat["du"] == etat["reste"] == 24.0, "l'acompte demandé ne doit pas compter comme de l'argent reçu"

    admin_client.post(f"/salles/reservation/{rid}/encaissement",
                      data={"montant": "10", "mode": "virement", "jeton": uuid4().hex})
    assert _etat(app, rid)["reste"] == 14.0
    # Une location à venir ne figure pas encore dans les impayés.
    assert not _etat(app, rid)["impayee"]

    admin_client.post(f"/salles/reservation/{rid}/supprimer")
    assert _etat(app, rid)["statut"] == "confirmee", "un dossier avec un règlement ne se supprime pas"


def test_apres_la_date_impaye_et_caution_a_rendre(app, admin_client, loc, demande):  # noqa: F811
    rid = demande(date.today() - timedelta(days=2))
    admin_client.post(f"/salles/reservation/{rid}/reglements",
                      data={"caution_montant": "100", "caution_encaissee": "1"})
    etat = _etat(app, rid)
    assert etat["impayee"] and etat["caution"]
    assert etat["reste"] == 24.0, "la caution n'est pas un règlement"
    admin_client.post(f"/salles/reservation/{rid}/reglements", data={
        "caution_montant": "100", "caution_encaissee": "1", "caution_restituee_le": date.today().isoformat()})
    assert not _etat(app, rid)["caution"]


def test_option_expiree_liberee_a_l_ouverture_de_la_page(app, admin_client, loc, demande):  # noqa: F811
    futur, hier = date.today() + timedelta(days=30), (date.today() - timedelta(days=1)).isoformat()
    avec = demande(futur, poser_option="1", option_expire_le=hier)
    sans = demande(futur + timedelta(days=1), poser_option="1")
    assert _etat(app, avec)["statut"] == "option"
    admin_client.get("/salles/reservations")
    assert _etat(app, avec)["statut"] == "annulee" and _etat(app, avec)["libre"]
    assert _etat(app, sans)["statut"] == "option", "sans date limite, l'option ne se libère jamais seule"


def test_gratuite_motif_et_categorie(app, admin_client, loc, demande):  # noqa: F811
    futur = date.today() + timedelta(days=40)
    sans_motif = demande(futur, poser_option="1", gratuite="1")
    _statut(admin_client, sans_motif, "confirmee")
    assert _etat(app, sans_motif)["statut"] == "option", "gratuit sans motif : la confirmation doit être refusée"

    with app.app_context():
        db.session.get(Preneur, loc["preneur"]).categorie_id = loc["partenaire"]
        db.session.commit()
    auto = demande(futur + timedelta(days=1), poser_option="1")
    choisi = demande(futur + timedelta(days=2), poser_option="1", motif_gratuite="Fête du quartier")
    assert "gratuité de principe" in _etat(app, auto)["motif"] and _etat(app, auto)["du"] == 0
    assert _etat(app, choisi)["motif"] == "Fête du quartier"


def test_annuler_une_location_facturee(app, admin_client, loc, demande):  # noqa: F811
    rid = demande(date.today() + timedelta(days=50))
    admin_client.post(f"/salles/reservation/{rid}/document/facture")
    assert _etat(app, rid)["facture"]
    admin_client.post(f"/salles/reservation/{rid}/reglements",
                      data={"montant_manuel": "5", "motif_montant_manuel": "geste"})
    assert _etat(app, rid)["du"] == 24.0, "le montant facturé ne change plus"
    _statut(admin_client, rid, "annulee", motif="La personne renonce")
    etat = _etat(app, rid)
    assert etat["avoir"] and etat["libre"]
    _statut(admin_client, rid, "confirmee")
    assert _etat(app, rid)["statut"] == "annulee", "un dossier annulé par un avoir ne se réactive pas"


# ---------------------------------------------------------------------
# Un atelier, deux personnes, une séance
# ---------------------------------------------------------------------

@pytest.fixture()
def seance(app):
    with app.app_context():
        x = uuid4().hex[:8]
        atelier = AtelierActivite(secteur="Numérique", nom=f"Notice {x}", type_atelier="COLLECTIF")
        gens = [Participant(nom=f"Notice{x}{i}", prenom="Zoé", created_secteur="Numérique") for i in range(2)]
        db.session.add_all([atelier, *gens])
        db.session.flush()
        s = SessionActivite(atelier_id=atelier.id, secteur="Numérique", date_session=date.today(),
                            session_type="COLLECTIF")
        db.session.add(s)
        db.session.flush()
        for p in gens:
            db.session.add(PresenceActivite(session_id=s.id, participant_id=p.id))
        db.session.commit()
        return {"x": x, "atelier": atelier.id, "seance": s.id, "gens": [p.id for p in gens],
                "nom": gens[0].nom}


def test_insertion_la_personne_apparait_au_premier_parcours(app, admin_client, seance):
    pid, nom = seance["gens"][0], seance["nom"]
    synthese = admin_client.get(f"/participants/{pid}/synthese").get_data(as_text=True)
    assert f"/insertion/participants/{pid}" in synthese, "la notice envoie vers le bouton Insertion de la synthèse"
    # Le nom cherché reste affiché dans le champ : c'est le lien de la fiche qui fait foi.
    lien = f'/insertion/participants/{pid}"'
    assert lien not in admin_client.get(f"/insertion/?q={nom}").get_data(as_text=True)
    # Tous les champs sont facultatifs.
    admin_client.post(f"/insertion/participants/{pid}/parcours/new", data={"is_active": "1"})
    assert lien in admin_client.get(f"/insertion/?q={nom}").get_data(as_text=True)


# ---------------------------------------------------------------------
# Questionnaires : « Mesurer un avant et un après »
# ---------------------------------------------------------------------

def test_questionnaires_avant_apres(app, admin_client, seance):
    from app.services.acquis import _ressentis

    libelle = f"Je me sens à l’aise {seance['x']}"
    with app.app_context():
        avant = Questionnaire(nom=f"Début {seance['x']}", type_questionnaire="avant", is_active=True)
        db.session.add(avant)
        db.session.flush()
        db.session.add(Question(questionnaire_id=avant.id, label=libelle, kind="scale", is_required=True))
        db.session.commit()
        qid = avant.id

    # La copie garde les mêmes questions et part désactivée.
    admin_client.post(f"/questionnaires/{qid}/dupliquer")
    with app.app_context():
        copie = Questionnaire.query.filter_by(nom=f"Début {seance['x']} (copie)").one()
        assert not copie.is_active and [q.label for q in copie.questions] == [libelle]
        # Comme la notice le demande, on change aussi le nom : une « (copie) »
        # laissée en base se ferait passer pour celle d'un autre test.
        copie.nom, copie.is_active, copie.type_questionnaire = f"Fin {seance['x']}", True, "apres"
        db.session.commit()
        cid = copie.id
        questions = {qid: Question.query.filter_by(questionnaire_id=qid).one().id, cid: copie.questions[0].id}

    def repondre(questionnaire, valeur, personne=""):
        r = admin_client.post(f"/questionnaires/session/{seance['seance']}", data={
            "questionnaire_id": questionnaire, "participant_id": personne,
            f"question_{questions[questionnaire]}": valeur})
        assert r.status_code == (302 if valeur else 422)

    suivie = seance["gens"][0]
    repondre(qid, "2", suivie)
    repondre(cid, "4", suivie)
    repondre(cid, "1")                       # anonyme : hors du « Bilan des acquis »
    repondre(qid, "")                        # « Obligatoire » : refusé tel quel…
    repondre(qid, "refus")                   # … accepté avec « Ne souhaite pas répondre »

    with app.app_context():
        assert QuestionnaireResponseGroup.query.filter_by(questionnaire_id=cid, participant_id=None).count() == 1
        refus = (QuestionResponse.query.join(QuestionnaireResponseGroup)
                 .filter(QuestionnaireResponseGroup.questionnaire_id == qid,
                         QuestionResponse.value_text == "Ne souhaite pas répondre").count())
        assert refus == 1
        assert QuestionnaireResponseGroup.query.filter_by(questionnaire_id=qid).count() == 2
    with app.test_request_context():
        from flask_login import login_user

        from app.models import User
        login_user(User.query.filter_by(email=ADMIN_EMAIL).one())
        lignes = [r for r in _ressentis(seance["gens"], date.today() - timedelta(days=1),
                                        date.today() + timedelta(days=1)) if r["label"] == libelle]
        assert lignes == [{"label": libelle, "nb": 1, "avant": 2.0, "apres": 4.0}]


def test_le_depouillement_compte_aussi_les_anonymes(app, seance):
    """Ce que la fiche d'aide disait à l'envers : cette comparaison-là mélange tout le monde."""
    from app.models import Projet
    from app.questionnaires.stats import compute_projet_comparison

    with app.app_context():
        projet = Projet(nom=f"Projet {seance['x']}", secteur="Numérique")
        db.session.add(projet)
        db.session.flush()
        for genre, valeurs in (("avant", [(2, seance["gens"][0])]), ("apres", [(5, seance["gens"][0]), (1, None)])):
            q = Questionnaire(nom=f"{genre} {seance['x']}", type_questionnaire=genre, projet_id=projet.id)
            db.session.add(q)
            db.session.flush()
            question = Question(questionnaire_id=q.id, label="Confiance", kind="scale")
            db.session.add(question)
            db.session.flush()
            for valeur, pid in valeurs:
                g = QuestionnaireResponseGroup(questionnaire_id=q.id, participant_id=pid, secteur="Numérique")
                db.session.add(g)
                db.session.flush()
                db.session.add(QuestionResponse(response_group_id=g.id, question_id=question.id, value_number=valeur))
        db.session.commit()
        resultat = compute_projet_comparison(projet)
        assert (resultat["moy_avant"], resultat["moy_apres"]) == (2, 3)


# ---------------------------------------------------------------------
# Transitions
# ---------------------------------------------------------------------

def test_transitions_totaux_annee_et_defis(app, admin_client, seance):
    from app.services.transitions import construire_export, etiqueter_atelier, seed_thematiques, tableau_de_bord

    annee, secteur = date.today().year, "Numérique"
    with app.app_context():
        seed_thematiques()
        themes = TransitionThematique.query.filter_by(actif=True).limit(2).all()
        ids = [t.id for t in themes]
        avant = tableau_de_bord(annee, secteur)
        etiqueter_atelier(db.session.get(AtelierActivite, seance["atelier"]), ids, [])
        apres = tableau_de_bord(annee, secteur)
        # Deux thématiques : l'atelier est sur deux lignes, mais une seule fois dans le total.
        assert apres["totaux"]["seances"] == avant["totaux"]["seances"] + 1
        assert apres["totaux"]["uniques"] == avant["totaux"]["uniques"] + 2
        ligne = {l["thematique"].id: l["seances"] for l in apres["thematiques"]}
        reference = {l["thematique"].id: l["seances"] for l in avant["thematiques"]}
        assert all(ligne[i] == reference[i] + 1 for i in ids)
        # Une séance sans horaires compte pour zéro heure.
        assert apres["totaux"]["heures"] == avant["totaux"]["heures"]

    titre = f"Défi {seance['x']}"
    admin_client.post("/transitions/defis/creer", data={
        "titre": titre, "thematique_id": ids[0], "participant_id": seance["gens"][0],
        "date_engagement": f"{annee - 1}-12-20"})
    with app.app_context():
        defi = DefiTransition.query.filter_by(titre=titre).one().id
    admin_client.post(f"/transitions/defis/{defi}/statut", data={"statut": "realise"})
    with app.app_context():
        assert titre in [d.titre for d in tableau_de_bord(annee - 1)["defis"]]
        assert titre not in [d.titre for d in tableau_de_bord(annee)["defis"]]
        # La notice demande de retirer cette feuille avant un envoi : elle est nominative.
        feuille = construire_export(annee - 1)["Défis"]
        assert any(seance["nom"] in str(c.value) for rangee in feuille.iter_rows() for c in rangee)
