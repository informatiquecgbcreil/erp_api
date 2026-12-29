"""Séance, passeport, feuille remise et bilan : ce que les personnes ont appris.

Ces écrans servent à prouver des acquis à des financeurs, et l'un d'eux est
remis à la personne. Deux fautes seraient graves : un chiffre faux, et une
note d'équipe imprimée sur la feuille.
"""
import datetime as dt
import html as h
import uuid
from types import SimpleNamespace

import pytest
from test_secteurs_partout import _creer
from test_selecteur_ateliers import _client_role

# Saison réservée à ces tests : les bilans SENACS comptent TOUTES les présences
# d'une année, des séances en 2025 ou 2026 fausseraient leurs propres tests.
OCT, JAN, MARS = dt.date(2006, 10, 7), dt.date(2007, 1, 13), dt.date(2007, 3, 10)
PERIODE = "du=2006-09-01&au=2007-03-31"


@pytest.fixture()
def monde(app):
    """Un atelier, trois séances, deux compétences ; ``evaluer`` pose un niveau."""
    suf = uuid.uuid4().hex[:6]
    m = SimpleNamespace(suf=suf, mail=f"Envoyer un mail {suf}", souris=f"Tenir la souris {suf}")
    m.uid = _creer(app, "User", email=f"acq_{suf}@test.local", nom=f"Camille{suf}", password_hash="x")
    ref = _creer(app, "Referentiel", nom=f"Ref-{suf}")
    m.c_mail = _creer(app, "Competence", referentiel_id=ref, code=f"M-{suf}", nom=m.mail)
    m.c_souris = _creer(app, "Competence", referentiel_id=ref, code=f"S-{suf}", nom=m.souris)
    m.atelier = _creer(app, "AtelierActivite", nom=f"Atelier-{suf}", secteur="Numérique")
    m.seances = {j: _creer(app, "SessionActivite", atelier_id=m.atelier, secteur="Numérique", date_session=j)
                 for j in (OCT, JAN, MARS)}

    def personne(nom, venue="present", secteur="Numérique"):
        pid = _creer(app, "Participant", nom=f"{nom}{suf}", prenom="Jeanne", created_secteur=secteur)
        for sid in m.seances.values():
            _creer(app, "PresenceActivite", session_id=sid, participant_id=pid, presence_type=venue)
        return pid

    def evaluer(pid, comp, jour, etat, **autres):
        valeurs = {"session_id": m.seances.get(jour), "user_id": m.uid, **autres}
        return _creer(app, "Evaluation", participant_id=pid, competence_id=comp, etat=etat,
                      date_evaluation=jour, **valeurs)

    with app.app_context():
        from app.extensions import db
        from app.models import Competence, SessionActivite
        for sid in m.seances.values():
            db.session.get(SessionActivite, sid).competences = [
                db.session.get(Competence, m.c_mail), db.session.get(Competence, m.c_souris)]
        db.session.commit()
    m.personne, m.evaluer = personne, evaluer
    return m


def _evals(app, pid):
    with app.app_context():
        from app.models import Evaluation
        return [(e.competence_id, e.date_evaluation, e.etat, e.user_id) for e in
                Evaluation.query.filter_by(participant_id=pid).order_by(Evaluation.date_evaluation, Evaluation.id)]


def _lire(client, url):
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code)
    return h.unescape(r.get_data(as_text=True))


def _seance(m, jour):
    return f"/activite/session/{m.seances[jour]}/evaluation_batch"


# ---------------- La séance ----------------

def test_la_seance_enregistre_niveaux_et_phrases(app, admin_client, monde):
    m = monde
    a, b = m.personne("Durand"), m.personne("Benali")
    m.evaluer(a, m.c_mail, JAN, 1)
    page = _lire(admin_client, _seance(m, MARS))
    assert "La dernière fois : avec de l’aide" in page and "Première évaluation" in page
    r = admin_client.post(_seance(m, MARS), data={
        f"etat_{a}_{m.c_mail}": "2", f"etat_{b}_{m.c_souris}": "1", "competence": m.c_souris,
        f"phrase_{a}": "J'ai écrit à mon petit-fils", f"lecteur_{a}": "parole",
        f"phrase_{b}": "Préfère le binôme", f"lecteur_{b}": "n'importe quoi"})
    assert r.status_code == 302 and f"competence={m.c_souris}" in r.location
    assert [x[:3] for x in _evals(app, a)] == [(m.c_mail, JAN, 1), (m.c_mail, MARS, 2)]
    assert [x[:3] for x in _evals(app, b)] == [(m.c_souris, MARS, 1)]
    with app.app_context():
        from app.models import PasseportNote
        notes = {n.participant_id: n for n in PasseportNote.query.filter_by(session_id=m.seances[MARS])}
        assert (notes[a].categorie, notes[a].partage_personne, notes[a].secteur) == ("temoignage", True, "Numérique")
        # Choix illisible : la note reste dans l'équipe, jamais l'inverse.
        assert (notes[b].categorie, notes[b].partage_personne) == ("session", False)


def test_enregistrer_sans_rien_changer_garde_l_evaluateur(app, admin_client, monde):
    """Resoumettre la grille signait toutes les lignes du nom de la dernière personne."""
    m = monde
    a = m.personne("Durand")
    m.evaluer(a, m.c_mail, MARS, 2)
    m.evaluer(a, m.c_souris, MARS, 1)
    admin_client.post(_seance(m, MARS), data={f"etat_{a}_{m.c_mail}": "2", f"etat_{a}_{m.c_souris}": "3"})
    lignes = {c: (etat, uid) for c, _, etat, uid in _evals(app, a)}
    assert lignes[m.c_mail] == (2, m.uid)
    assert lignes[m.c_souris][0] == 3 and lignes[m.c_souris][1] != m.uid


def test_un_niveau_ne_s_efface_que_volontairement(app, admin_client, monde):
    m = monde
    a = m.personne("Durand")
    m.evaluer(a, m.c_mail, MARS, 2)
    m.evaluer(a, m.c_mail, JAN, 1)
    admin_client.post(_seance(m, MARS), data={})
    admin_client.post(_seance(m, MARS), data={f"etat_{a}_{m.c_mail}": "9"})
    assert len(_evals(app, a)) == 2
    admin_client.post(_seance(m, MARS), data={f"efface_{a}_{m.c_mail}": "1"})
    assert [x[1] for x in _evals(app, a)] == [JAN]


def test_une_personne_excusee_n_est_pas_evaluee(app, admin_client, monde):
    m = monde
    excusee, venue = m.personne("Excusee", "absent_excuse"), m.personne("Venue", "retard")
    page = _lire(admin_client, _seance(m, MARS))
    assert f"Venue{m.suf}" in page and f"Excusee{m.suf}" not in page
    admin_client.post(_seance(m, MARS), data={f"etat_{excusee}_{m.c_mail}": "2"})
    # « Tout valider » depuis l'émargement suit la même règle.
    admin_client.post(f"/activite/session/{m.seances[MARS]}/emargement", data={"action": "bulk_validate"})
    assert _evals(app, excusee) == []
    assert {x[2] for x in _evals(app, venue)} == {2}


def test_la_meme_echelle_partout(app, admin_client, monde):
    """« 2 » voulait dire « avec aide » à la saisie et « acquis » dans les bilans."""
    m = monde
    a = m.personne("Durand")
    for url in (_seance(m, MARS), f"/activite/session/{m.seances[MARS]}/emargement",
                f"/pedagogie/participant/{a}/passeport"):
        page = _lire(admin_client, url)
        assert all(mot in page for mot in ("Découvre", "Avec de l’aide", "Sait le faire", "Peut l’expliquer")), url
        assert "Fait avec aide" not in page and "Réalisé avec aide" not in page, url


def test_ecrans_vides_de_la_seance(app, admin_client, monde):
    sid = _creer(app, "SessionActivite", atelier_id=monde.atelier, secteur="Numérique", date_session=MARS)
    assert "Choisir les compétences" in _lire(admin_client, f"/activite/session/{sid}/evaluation_batch")
    assert "encore noté présent" in _lire(admin_client, _seance(monde, MARS))
    # Sans compétence choisie, l'émargement mène quand même à l'évaluation.
    pid = monde.personne("Durand")
    _creer(app, "PresenceActivite", session_id=sid, participant_id=pid)
    assert f"/activite/session/{sid}/evaluation_batch" in _lire(admin_client, f"/activite/session/{sid}/emargement")


# ---------------- Le passeport ----------------

def test_une_evaluation_hors_seance_garde_le_point_de_depart(app, admin_client, monde):
    """Réévaluer hors séance écrasait la première évaluation : plus de progression."""
    m = monde
    a = m.personne("Durand")
    ancien = m.evaluer(a, m.c_mail, JAN, 0, session_id=None)
    url = f"/pedagogie/participant/{a}/passeport/evaluation"
    for etat in ("1", "2"):  # deux saisies le même jour : une correction, pas deux preuves
        admin_client.post(url, data={"competence_id": m.c_mail, "etat": etat, "session_id": "0"})
    assert ancien and [x[1:3] for x in _evals(app, a)] == [(JAN, 0), (dt.date.today(), 2)]


def test_le_passeport_rassemble_tout(app, admin_client, monde):
    m = monde
    a = m.personne("Durand")
    m.evaluer(a, m.c_mail, OCT, 0)
    m.evaluer(a, m.c_mail, MARS, 2, commentaire="A demandé le clavier agrandi")
    _creer(app, "HartEvaluation", participant_id=a, niveau=5, date_evaluation=MARS,
           temoignage="On m'écoute", remarque_pro="Encore réservée")
    oid = _creer(app, "Objectif", titre=f"Oser cliquer {m.suf}", type="operationnel", session_id=m.seances[MARS])
    _creer(app, "ObjectifSuivi", objectif_id=oid, session_id=m.seances[MARS], participant_id=a, etat=2,
           date_saisie=MARS, user_id=m.uid)
    qid = _creer(app, "Questionnaire", nom=f"Bienvenue {m.suf}", type_questionnaire="avant")
    q1 = _creer(app, "Question", questionnaire_id=qid, label="Je me sens à l'aise", kind="scale")
    gid = _creer(app, "QuestionnaireResponseGroup", questionnaire_id=qid, participant_id=a, secteur="Numérique")
    _creer(app, "QuestionResponse", response_group_id=gid, question_id=q1, value_number=4)
    page = _lire(admin_client, f"/pedagogie/participant/{a}/passeport")
    for attendu in ("3 séances", "1 compétence acquise", "Mon avis compte", "A demandé le clavier agrandi",
                    f"Oser cliquer {m.suf} : atteint", f"Bienvenue {m.suf}", "Je me sens à l'aise : 4 sur 5",
                    "Encore réservée", f"{MARS:%d/%m/%Y}, Camille{m.suf}"):
        assert attendu in page, attendu


def test_la_feuille_ne_montre_jamais_une_note_d_equipe(app, admin_client, monde):
    m = monde
    a = m.personne("Durand")
    m.evaluer(a, m.c_mail, OCT, 0)
    m.evaluer(a, m.c_mail, MARS, 2, commentaire="SECRET commentaire")
    m.evaluer(a, m.c_souris, MARS, 1)
    for categorie in ("journal", "participation", "progression", "temoignage", "session", "suite"):
        _creer(app, "PasseportNote", participant_id=a, categorie=categorie, contenu=f"SECRET {categorie}")
    _creer(app, "HartEvaluation", participant_id=a, niveau=2, date_evaluation=MARS,
           temoignage="SECRET temoin", remarque_pro="SECRET pro")
    _creer(app, "PasseportNote", participant_id=a, categorie="temoignage", contenu="« J'ai écrit seule »",
           partage_personne=True)
    _creer(app, "PasseportNote", participant_id=a, categorie="suite", contenu="Prendre un rendez-vous",
           partage_personne=True)
    _creer(app, "PasseportNote", participant_id=a, categorie="progression", contenu="Aide sa voisine",
           partage_personne=True)
    page = _lire(admin_client, f"/pedagogie/participant/{a}/passeport/feuille")
    assert "SECRET" not in page
    assert "sans plus" not in page and "On me fait venir" not in page   # constat d'équipe, pas à remettre
    feuille = page.split('<article class="feuille">')[1].split("</article>")[0]
    for attendu in ("Ma réussite", m.mail, "Je sais le faire", "Au début : je découvre", "J’y arrive avec de l’aide",
                    "« J'ai écrit seule »", "Prendre un rendez-vous", "Aide sa voisine", "07/10/2006"):
        assert attendu in feuille, attendu
    assert "acquis" not in feuille.lower() and "Expert" not in feuille
    # Partager puis reprendre une note, depuis l'onglet Notes.
    with app.app_context():
        from app.models import PasseportNote
        nid = PasseportNote.query.filter_by(participant_id=a, categorie="journal").one().id
    url = f"/pedagogie/participant/{a}/passeport/note/{nid}/update"
    admin_client.post(url, data={"contenu": "Désormais visible", "categorie": "journal", "partage_personne": "1"})
    assert "Désormais visible" in _lire(admin_client, f"/pedagogie/participant/{a}/passeport/feuille")
    admin_client.post(url, data={"contenu": "Désormais visible", "categorie": "journal"})
    assert "Désormais visible" not in _lire(admin_client, f"/pedagogie/participant/{a}/passeport/feuille")


def test_la_feuille_dit_la_place_quand_elle_est_reelle(app, admin_client, monde):
    a = monde.personne("Durand")
    assert "Mon parcours commence" in _lire(admin_client, f"/pedagogie/participant/{a}/passeport/feuille")
    _creer(app, "HartEvaluation", participant_id=a, niveau=5, date_evaluation=MARS)
    assert "Mon avis compte" in _lire(admin_client, f"/pedagogie/participant/{a}/passeport/feuille")


def test_une_rechute_ne_garde_pas_son_tampon(app, admin_client, monde):
    m = monde
    a = m.personne("Durand")
    m.evaluer(a, m.c_mail, OCT, 2)
    m.evaluer(a, m.c_mail, MARS, 1)
    page = _lire(admin_client, f"/pedagogie/participant/{a}/passeport/feuille")
    assert "Ma réussite" not in page and "J’y arrive avec de l’aide" in page


def test_atelier_intersecteur_l_animateur_retrouve_son_evaluation(app, monde):
    """Il évaluait dans l'atelier intersecteur sans la retrouver au passeport."""
    m = monde
    a = m.personne("Durand")
    aid = _creer(app, "AtelierActivite", nom=f"Inter-{m.suf}", secteur="Familles", est_intersecteur=True)
    sid = _creer(app, "SessionActivite", atelier_id=aid, secteur="Familles", date_session=MARS)
    ferme = _creer(app, "AtelierActivite", nom=f"Ferme-{m.suf}", secteur="Familles")
    sid2 = _creer(app, "SessionActivite", atelier_id=ferme, secteur="Familles", date_session=MARS)
    m.evaluer(a, m.c_mail, MARS, 2, session_id=sid)
    m.evaluer(a, m.c_souris, MARS, 2, session_id=sid2)
    client, _ = _client_role(app, "animateur", "Numérique")
    page = _lire(client, f"/pedagogie/participant/{a}/passeport")
    assert f"Inter-{m.suf}" in page and f"Ferme-{m.suf}" not in page
    # Pas d'onglet qui répondrait « interdit ».
    assert "secteur=Familles" not in page
    feuille = _lire(client, f"/pedagogie/participant/{a}/passeport/feuille")
    assert m.mail in feuille and m.souris not in feuille and "autre secteur" in feuille


def test_la_feuille_suit_les_droits(app, client, monde):
    a = monde.personne("Durand", secteur="Familles")
    url = f"/pedagogie/participant/{a}/passeport/feuille"
    assert client.get(url).status_code in (302, 401)
    etranger, _ = _client_role(app, "animateur", "Jeunesse")
    assert etranger.get(url).status_code == 403


# ---------------- Le bilan ----------------

def _bilan(app, m, **filtres):
    with app.test_request_context():
        from flask_login import login_user
        from app.models import User
        from app.services import acquis
        login_user(User.query.filter_by(email="admin@example.org").one())
        b = acquis.bilan(dt.date(2006, 9, 1), dt.date(2007, 3, 31), atelier_id=m.atelier,
                         avec_questionnaires=True, **filtres)
        return b, acquis.paragraphe(b)


def test_le_bilan_compte_juste(app, admin_client, monde):
    m = monde
    progresse, savait, perd, stagne, une_fois, jamais = (
        m.personne(n) for n in ("Progresse", "Savait", "Perd", "Stagne", "Unefois", "Jamais"))
    m.personne("Excusee", "absent_excuse")
    for pid, avant, apres in ((progresse, 0, 2), (savait, 2, 3), (perd, 2, 1), (stagne, 0, 1)):
        m.evaluer(pid, m.c_mail, OCT, avant)
        m.evaluer(pid, m.c_mail, MARS, apres)
    m.evaluer(progresse, m.c_souris, OCT, 1)
    m.evaluer(progresse, m.c_souris, JAN, 3)
    # Deux compétences vues une fois chacune ne font pas une progression.
    m.evaluer(une_fois, m.c_mail, OCT, 0)
    m.evaluer(une_fois, m.c_souris, MARS, 2)
    # Hors période, puis séance à la corbeille : ni l'une ni l'autre ne comptent.
    m.evaluer(stagne, m.c_mail, dt.date(2007, 6, 1), 3, session_id=m.seances[JAN])
    jetee = _creer(app, "SessionActivite", atelier_id=m.atelier, secteur="Numérique", date_session=MARS, is_deleted=True)
    m.evaluer(stagne, m.c_mail, MARS, 3, session_id=jetee)
    for pid, d, f in ((progresse, 2, 5), (savait, 5, 6), (une_fois, 1, 8)):
        _creer(app, "HartEvaluation", participant_id=pid, niveau=d, date_evaluation=OCT)
        _creer(app, "HartEvaluation", participant_id=pid, niveau=f, date_evaluation=MARS)

    b, texte = _bilan(app, m)
    assert (b["presents"], b["evalues"], b["comptes"], b["une_seule_fois"]) == (6, 5, 4, 1)
    assert (b["progresses"], b["nb_acquis"]) == (1, 2)
    lignes = {c["competence"].id: c for c in b["competences"]}
    mail = lignes[m.c_mail]
    assert (mail["nb"], mail["depart"], mail["fin"], mail["gardes"], mail["acquis"], mail["perdus"]) == (4, 2, 2, 1, 1, 1)
    assert (lignes[m.c_souris]["nb"], lignes[m.c_souris]["depart"], lignes[m.c_souris]["fin"]) == (1, 0, 1)
    assert b["place"] == {"nb": 2, "depart": 1, "fin": 2}   # « une fois » n'est pas dans le bilan
    assert "4 personnes ont été évaluées" in texte and "1 a acquis au moins une nouvelle compétence" in texte
    assert jamais


def test_le_bilan_compare_les_questionnaires_des_memes_personnes(app, monde):
    m = monde
    a, b = m.personne("Durand"), m.personne("Benali")
    for pid in (a, b):
        m.evaluer(pid, m.c_mail, OCT, 0)
        m.evaluer(pid, m.c_mail, MARS, 2)
    for genre, quand, notes in (("avant", OCT, {a: 1, b: 5}), ("apres", MARS, {a: 4})):
        qid = _creer(app, "Questionnaire", nom=f"Q-{genre}-{m.suf}", type_questionnaire=genre)
        question = _creer(app, "Question", questionnaire_id=qid, kind="scale", label=f"À l'aise {m.suf}" + " " * (genre == "apres"))
        for pid, note in notes.items():
            gid = _creer(app, "QuestionnaireResponseGroup", questionnaire_id=qid, participant_id=pid,
                         secteur="Numérique", created_at=dt.datetime.combine(quand, dt.time(23, 30)))
            _creer(app, "QuestionResponse", response_group_id=gid, question_id=question, value_number=note)
    r, _ = _bilan(app, m)
    # Benali n'a pas répondu « après » : son 5 de départ fausserait la moyenne.
    assert [(x["nb"], x["avant"], x["apres"]) for x in r["ressentis"]] == [(1, 1.0, 4.0)]


def test_la_page_du_bilan_n_imprime_pas_les_preuves(app, admin_client, monde):
    m = monde
    a = m.personne("Durand")
    m.evaluer(a, m.c_mail, OCT, 0)
    m.evaluer(a, m.c_mail, MARS, 2)
    page = _lire(admin_client, f"/pedagogie/bilan?{PERIODE}&atelier_id={m.atelier}")
    assert "1 personne sur 1 a acquis" in page and "Petit groupe" in page and "0 → 1" in page
    assert f"Durand{m.suf}" not in page
    avant, preuves = page.split("Les preuves, à garder dans l’équipe")
    assert "Personne 01" in preuves and "Personne 01" not in avant
    assert avant.rstrip().endswith("<h2>") and 'class="card no-print"' in avant[-60:]


def test_un_bilan_vide_explique_quoi_faire(app, admin_client, monde):
    m = monde
    url = f"/pedagogie/bilan?{PERIODE}&atelier_id={m.atelier}"
    assert "Aucune évaluation" in _lire(admin_client, url)
    m.evaluer(m.personne("Durand"), m.c_mail, OCT, 0)
    assert "une seule fois par compétence" in _lire(admin_client, url)
    assert admin_client.get("/pedagogie/bilan?du=hier&au=&atelier_id=").status_code == 200
    assert admin_client.get("/pedagogie/bilan?du=2007-03-31&au=2006-09-01").status_code == 200


def test_le_bilan_suit_les_secteurs(app, monde):
    m = monde
    a = m.personne("Durand")
    m.evaluer(a, m.c_mail, OCT, 0)
    m.evaluer(a, m.c_mail, MARS, 2)
    url = f"/pedagogie/bilan?{PERIODE}"
    mien, _ = _client_role(app, "animateur", "Numérique")
    assert m.mail in _lire(mien, url)
    autre, _ = _client_role(app, "animateur", "Jeunesse")
    assert m.mail not in _lire(autre, url)
    assert autre.get(f"{url}&atelier_id={m.atelier}").status_code == 404
    assert autre.get(f"{url}&secteur=Num%C3%A9rique").status_code == 403


def test_l_accueil_mene_a_la_seance_et_au_bilan(app, admin_client, monde):
    sid = _creer(app, "SessionActivite", atelier_id=monde.atelier, secteur="Numérique", date_session=dt.date.today())
    page = _lire(admin_client, "/pedagogie/")
    assert f"/activite/session/{sid}/evaluation_batch" in page and "/pedagogie/bilan" in page


def test_migration_les_anciennes_notes_restent_internes(tmp_path):
    """Rejouable, et rien de ce qui existait ne devient visible par la personne."""
    import importlib.util
    from pathlib import Path

    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    chemin = next(Path("migrations/versions").glob("c8f2b6e0d5a7*.py"))
    spec = importlib.util.spec_from_file_location("mig_notes", chemin)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    moteur = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with moteur.begin() as cx:
        with Operations.context(MigrationContext.configure(cx)):
            mig.upgrade()   # table absente : rien à faire, pas de plantage
            cx.execute(sa.text("CREATE TABLE passeport_note (id INTEGER PRIMARY KEY, contenu TEXT)"))
            cx.execute(sa.text("INSERT INTO passeport_note (contenu) VALUES ('ancienne')"))
            mig.upgrade()
            mig.upgrade()
            assert cx.execute(sa.text("SELECT contenu, partage_personne FROM passeport_note")).all() == [("ancienne", 0)]
            mig.downgrade()
            assert cx.execute(sa.text("SELECT contenu FROM passeport_note")).scalar() == "ancienne"
