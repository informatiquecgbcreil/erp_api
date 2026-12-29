"""Nouvelle interface : évaluer un groupe, ouvrir un passeport, prouver les acquis.

Ces gestes écrivent dans le dossier des personnes : chaque test vérifie ce qui
est enregistré, pas seulement ce qui s'affiche.
"""
import html
import re
import uuid
from datetime import date, timedelta

import pytest
from test_nouvelle_interface import _client_droits, _essayer, comptes_fermes_ensuite  # noqa: F401

AJAX = {"X-Appel": "1"}
NOMS = ("Ana", "Colette", "Fatima", "Gérard", "Mamadou", "Nora")


@pytest.fixture
def classe(app):
    """Un atelier à nous seuls : trois séances passées, six personnes, deux compétences."""
    from app.extensions import db
    from app.models import AtelierActivite, Competence, Participant, PresenceActivite, Referentiel, SessionActivite
    tag = uuid.uuid4().hex[:6]
    secteur = "Classe-" + tag
    with app.app_context():
        ref = Referentiel(nom="Ref " + tag)
        db.session.add(ref)
        db.session.flush()
        mail, photo = (Competence(referentiel_id=ref.id, code=c + tag, nom=f"{n} {tag}") for c, n in (("M", "Envoyer un mail"), ("P", "Prendre une photo")))
        a = AtelierActivite(nom="Smartphone " + tag, secteur=secteur, competences=[mail, photo])
        gens = [Participant(nom="V" + tag, prenom=p, created_secteur=secteur) for p in NOMS]
        db.session.add_all([mail, photo, a, *gens])
        db.session.flush()
        ids = {"tag": tag, "secteur": secteur, "atelier": a.id, "mail": mail.id, "photo": photo.id, "gens": [p.id for p in gens]}
        for nom, jours in (("hier", 1), ("avant", 8), ("debut", 45)):
            s = SessionActivite(atelier=a, secteur=secteur, session_type="COLLECTIF", date_session=date.today() - timedelta(days=jours),
                                heure_debut="14:00", heure_fin="16:00", statut="realisee")
            db.session.add(s)
            db.session.flush()
            db.session.add_all(PresenceActivite(session_id=s.id, participant_id=p.id,
                                                presence_type="absent_excuse" if i == 5 and nom == "hier" else "present")
                               for i, p in enumerate(gens))
            ids[nom] = s.id
        db.session.commit()
    return ids


@pytest.fixture
def anim(app, classe):
    return _essayer(app, "animateur", classe["secteur"])[0]


@pytest.fixture
def evaluer(app, classe, admin_client):
    """Pose un niveau, comme si l'équipe l'avait noté ce jour-là."""
    def _evaluer(quand, qui, quoi, etat):
        from app.extensions import db
        from app.models import SessionActivite, User
        from app.services.acquis import poser_evaluation
        with app.app_context():
            s = db.session.get(SessionActivite, classe[quand])
            poser_evaluation(classe["gens"][qui], classe[quoi], etat, user_id=User.query.first().id, session=s)
            db.session.commit()
    return _evaluer


def _lire(client, url, code=200, **kw):
    r = client.get(url, **kw)
    assert r.status_code == code, (url, r.status_code)
    return re.sub(r"\s+", " ", html.unescape(r.get_data(as_text=True)))


def _niveaux(app, classe, quand="hier"):
    from app.models import Evaluation
    with app.app_context():
        return {(classe["gens"].index(e.participant_id), e.competence_id): e.etat
                for e in Evaluation.query.filter_by(session_id=classe[quand])}


def _noter(client, classe, qui, etat, quoi="mail", quand="hier", **kw):
    return client.post(f"/apprentissages/seance/{classe[quand]}/niveau",
                       data={"participant_id": classe["gens"][qui], "competence_id": classe[quoi], "etat": etat}, **kw)


def _competence(client, classe, geste=None, garder=None, quand="hier", **data):
    url = f"/apprentissages/seance/{classe[quand]}/competence"
    return client.post(url, query_string={"garder": garder} if garder is not None else None,
                       data={**({"geste": geste} if geste else {}), **data}, follow_redirects=True)


def _batch(classe, quand="hier", **args):
    return f"/activite/session/{classe[quand]}/evaluation_batch" + ("?" + "&".join(f"{k}={v}" for k, v in args.items()) if args else "")


# --------------------------------------------------------- Apprentissages

def test_ce_qui_reste_a_evaluer(app, anim, classe, evaluer):
    page = _lire(anim, "/pedagogie/")
    assert "À évaluer : 3" in page and "Évaluées : 0" in page
    # La séance la plus récente est déjà choisie ; l'excusée n'est pas comptée.
    assert "5 personnes venues, aucune évaluée" in page and "Évaluer le groupe</a>" in page
    evaluer("hier", 0, "mail", 1)
    page = _lire(anim, "/pedagogie/")
    assert "Il reste 4 personnes à évaluer sur 5" in page and "1 sur 5" in page and ">Terminer</a>" in page
    # Commencée il y a longtemps : ceux qu'on a laissés de côté l'ont été exprès.
    evaluer("debut", 0, "mail", 0)
    page = _lire(anim, "/pedagogie/")
    assert "À évaluer : 2" in page and "Évaluées : 1" in page
    assert ">Revoir la séance</a>" not in page and "Terminer" in _lire(anim, f"/pedagogie/?quoi=faites&seance={classe['debut']}")


def test_un_atelier_sans_competence_n_est_pas_un_retard(app, anim, classe):
    from app.extensions import db
    from app.models import AtelierActivite
    with app.app_context():
        db.session.get(AtelierActivite, classe["atelier"]).competences = []
        db.session.commit()
    page = _lire(anim, "/pedagogie/")
    assert "À évaluer : 0" in page and "Rien à évaluer." in page
    # Mais on peut quand même commencer.
    assert "Évaluer une séance d'un autre atelier" in page and _batch(classe) in page


def test_les_personnes_evaluees_une_seule_fois(anim, classe, evaluer):
    for qui in (0, 1):
        evaluer("debut", qui, "mail", 0)
    evaluer("hier", 0, "mail", 2)
    page = _lire(anim, "/pedagogie/")
    assert "1 personne sur 1 a appris quelque chose" in page
    assert "1 autre personne</strong> n'a été évaluée qu'une fois. Elle comptera" in page
    liste = _lire(anim, "/pedagogie/?une_fois=1").split('id="ni-passeports"')[1]
    assert "Colette" in liste and "Ana" not in liste and "Fatima" not in liste


def test_chercher_un_passeport(app, anim, classe, evaluer):
    evaluer("debut", 1, "mail", 0)
    url = "/apprentissages/passeports"
    page = _lire(anim, url, headers=AJAX)
    assert "Les derniers passeports remplis" in page and "Colette" in page and "Ana" not in page and "<html" not in page
    page = _lire(anim, f"{url}?q=v{classe['tag']}", headers=AJAX)
    assert page.count("Pas encore évaluée") == 5 and page.count("Une évaluation") == 1
    assert "Personne à ce nom" in _lire(anim, f"{url}?q=zzz{classe['tag']}", headers=AJAX)
    # Ouverte directement, c'est la page entière, avec la recherche.
    assert anim.get(url + "?q=ana").location.endswith("/pedagogie/?q=ana")
    # Un autre secteur ne voit pas ces personnes.
    autre = _essayer(app, "animateur", "Ailleurs-" + classe["tag"])[0]
    assert "Personne à ce nom" in _lire(autre, f"{url}?q=v{classe['tag']}", headers=AJAX)


# ----------------------------------------------------- Évaluer le groupe

def test_un_appui_enregistre_un_deuxieme_efface(app, anim, classe, evaluer):
    evaluer("avant", 0, "mail", 1)
    _competence(anim, classe, garder=1, competence_id=classe["mail"])
    page = _lire(anim, _batch(classe))
    assert "Avant : avec de l’aide" in page and page.count("Première fois") == 4 and "0 sur 5 pour" in page
    assert "Nora" not in page  # excusée : on ne l'a pas vue
    r = _noter(anim, classe, 0, "2", headers=AJAX).get_json()
    assert r["bilan"].startswith("1 sur 5 pour « Envoyer un mail") and "gardent leur niveau" in r["reste"]
    assert r["comptes"][str(classe["mail"])] == "1 sur 5"
    assert _niveaux(app, classe) == {(0, classe["mail"]): 2}
    # Le même appui, envoyé deux fois par un réseau hésitant : même résultat.
    _noter(anim, classe, 0, "2", headers=AJAX)
    assert _niveaux(app, classe) == {(0, classe["mail"]): 2}
    _noter(anim, classe, 0, "efface", headers=AJAX)
    assert _niveaux(app, classe) == {} and _niveaux(app, classe, "avant") == {(0, classe["mail"]): 1}
    # Sans JavaScript : retour sur la même ligne.
    r = _noter(anim, classe, 0, "3")
    assert r.status_code == 302 and r.location.endswith(f"competence={classe['mail']}#p-{classe['gens'][0]}")
    page = _lire(anim, _batch(classe))
    assert re.search(r'value="efface" data-ni-niveau="3" aria-pressed="true"', page)


def test_on_ne_note_ni_un_absent_ni_n_importe_quoi(app, anim, classe):
    _competence(anim, classe, garder=1, competence_id=classe["mail"])
    assert _noter(anim, classe, 5, "2", headers=AJAX).get_json()["erreur"]       # excusée
    assert _noter(anim, classe, 0, "2", quoi="photo", headers=AJAX).get_json()["erreur"]  # pas travaillée
    assert _noter(anim, classe, 0, "7", headers=AJAX).status_code == 400
    assert _niveaux(app, classe) == {}


def test_les_competences_travaillees(app, anim, classe):
    from app.extensions import db
    from app.models import Competence, SessionActivite
    page = _lire(anim, _batch(classe))
    # Rien n'est choisi d'office : les deux compétences de l'atelier sont proposées.
    assert "Choisissez au moins une compétence" in page and page.count('class="ni-puce"') == 2 and 'id="ni-groupe"' not in page
    page = html.unescape(_competence(anim, classe, garder=1, competence_id=classe["mail"]).get_data(as_text=True))
    assert "vous pouvez évaluer le groupe" in page and 'id="ni-groupe"' in page
    _noter(anim, classe, 0, "1")
    page = html.unescape(_competence(anim, classe, garder=0, competence_id=classe["mail"]).get_data(as_text=True))
    assert "reste dans la séance : des niveaux sont déjà notés" in page
    assert _niveaux(app, classe) == {(0, classe["mail"]): 1}
    _noter(anim, classe, 0, "efface")
    _competence(anim, classe, garder=0, competence_id=classe["mail"])
    with app.app_context():
        assert db.session.get(SessionActivite, classe["hier"]).competences == []
    # « Autre chose » : une compétence neuve, rangée à part…
    nom = f"Coudre un bouton {classe['tag']}"
    _competence(anim, classe, "ajouter", nom=f"  Coudre  un bouton {classe['tag']} ")
    _competence(anim, classe, "ajouter", nom=nom.upper(), quand="avant")
    _competence(anim, classe, "ajouter", nom=f"envoyer un mail {classe['tag']}")
    with app.app_context():
        neuves = Competence.query.filter_by(nom=nom).all()
        # … une seule fois, même redemandée en majuscules un autre jour.
        assert len(neuves) == 1 and neuves[0].referentiel.nom == "Ajoutées pendant une séance"
        assert {c.id for c in db.session.get(SessionActivite, classe["hier"]).competences} == {neuves[0].id, classe["mail"]}
        assert [c.id for c in db.session.get(SessionActivite, classe["avant"]).competences] == [neuves[0].id]


def test_une_phrase_et_qui_la_lira(app, anim, classe):
    from app.models import PasseportNote
    _competence(anim, classe, garder=1, competence_id=classe["mail"])
    url = f"/apprentissages/seance/{classe['hier']}/phrase"
    ana = classe["gens"][0]
    r = anim.post(url, data={"participant_id": ana, "contenu": "J'ai écrit !", "lecteur": "parole"}, headers=AJAX).get_json()
    assert not r["erreur"] and "Sur sa feuille" in r["phrases"]
    anim.post(url, data={"participant_id": ana, "contenu": "Arrive en retard", "lecteur": "bidon"}, headers=AJAX)
    assert anim.post(url, data={"participant_id": ana, "contenu": "  "}, headers=AJAX).get_json()["erreur"]
    assert anim.post(url, data={"participant_id": classe["gens"][5], "contenu": "x"}, headers=AJAX).get_json()["erreur"]
    with app.app_context():
        notes = PasseportNote.query.filter_by(participant_id=ana).order_by(PasseportNote.id).all()
        # Un choix illisible reste dans l'équipe, jamais l'inverse.
        assert [(n.categorie, n.partage_personne, n.secteur) for n in notes] == [
            ("temoignage", True, classe["secteur"]), ("session", False, classe["secteur"])]


def test_qui_peut_evaluer(app, classe):
    url = f"/apprentissages/seance/{classe['hier']}/niveau"
    data = {"participant_id": classe["gens"][0], "competence_id": classe["mail"], "etat": "2"}
    ailleurs = _essayer(app, "animateur", "Ailleurs-" + classe["tag"])[0]
    assert ailleurs.post(url, data=data, headers=AJAX).status_code in (302, 403)
    lecteur = _client_droits(app, "emargement:view", "pedagogie:view", "scope:all_secteurs")
    assert lecteur.post(url, data=data, headers=AJAX).status_code in (302, 403)
    page = _lire(lecteur, _batch(classe))
    assert "Évaluer le groupe" in page and "Qu'avez-vous travaillé" not in page
    assert _niveaux(app, classe) == {}


def test_l_ecran_complet_reste_ouvert(anim, classe):
    page = _lire(anim, _batch(classe, vue="complete"))
    assert "ni-evaluer" not in page
    r = anim.post(_batch(classe, vue="complete"), data={}, headers={"Referer": "http://localhost" + _batch(classe, vue="complete")})
    assert "vue=complete" in r.location


# ------------------------------------------------------------ Le passeport

def _passeport(classe, qui=1, **args):
    return f"/pedagogie/participant/{classe['gens'][qui]}/passeport" + ("?" + "&".join(f"{k}={v}" for k, v in args.items()) if args else "")


def test_le_passeport(app, anim, classe, evaluer):
    evaluer("debut", 1, "mail", 0)
    evaluer("hier", 1, "mail", 2)
    evaluer("hier", 1, "photo", 1)
    page = _lire(anim, _passeport(classe))
    assert "1 compétence acquise, aucune au départ" in page and "3 séances depuis" in page
    assert "Au départ : découvre. Aujourd'hui : sait le faire." in page and "une seule évaluation" in page
    tous = _lire(anim, _passeport(classe, montrer="questionnaires"))
    assert "Rien à montrer ici" in tous
    # Un lien vers un onglet du passeport complet l'ouvre toujours.
    assert "ni-passeport" not in _lire(anim, _passeport(classe, tab="notes"))


def test_la_feuille_ne_montre_que_ce_qui_est_partage(app, anim, classe, evaluer):
    evaluer("hier", 1, "mail", 2)
    phrase = f"/apprentissages/passeport/{classe['gens'][1]}/phrase"
    for contenu, lecteur in (("Secret d'équipe", "equipe"), ("A aidé sa voisine", "observation"), ("Je suis fière", "parole")):
        assert anim.post(phrase, data={"contenu": contenu, "lecteur": lecteur}).status_code == 302
    equipe, feuille = _lire(anim, _passeport(classe)), _lire(anim, _passeport(classe, pour="personne"))
    assert "Secret d'équipe" in equipe and "Équipe seulement</strong>" in equipe
    assert "Secret d'équipe" not in feuille and "A aidé sa voisine" in feuille and "« Je suis fière »" in feuille
    assert "Mon passeport" in feuille and "Je sais le faire" in feuille
    filtre = _lire(anim, _passeport(classe, montrer="equipe")).split('class="ni-parcours"')[1]
    assert "Secret d'équipe" in filtre and "A aidé sa voisine" not in filtre


def test_la_suite_garde_les_etapes_passees(app, anim, classe):
    from app.models import PasseportNote
    url = f"/apprentissages/passeport/{classe['gens'][1]}/suite"
    anim.post(url, data={"contenu": "Envoyer une photo", "partage": "1"})
    assert "Envoyer une photo" in _lire(anim, _passeport(classe, pour="personne"))
    anim.post(url, data={"contenu": "Envoyer une photo"})  # même texte, case décochée
    assert "Envoyer une photo" not in _lire(anim, _passeport(classe, pour="personne"))
    anim.post(url, data={"contenu": "Aider un voisin", "partage": "1"})
    anim.post(url, data={"contenu": " "})
    with app.app_context():
        notes = PasseportNote.query.filter_by(participant_id=classe["gens"][1], categorie="suite").order_by(PasseportNote.id)
        assert [(n.contenu, n.partage_personne) for n in notes] == [("Envoyer une photo", False), ("Aider un voisin", True)]


def test_sa_place_au_centre(app, anim, classe):
    from app.models import HartEvaluation
    pid = classe["gens"][1]
    page = _lire(anim, _passeport(classe))
    assert "Pas encore placée sur les marches" in page and 'name="type_evaluation" value="initiale"' in page
    r = anim.post(f"/hart/{pid}/evaluer", data={"niveau": "5", "type_evaluation": "initiale", "ecran": "simple", "next": _passeport(classe)})
    assert r.location.endswith(_passeport(classe))
    page = _lire(anim, _passeport(classe))
    assert "Mon avis compte" in page and "Marche 5 sur 8" in page and "échelle de Hart" not in page.split("<main")[1].split("ni-aide")[0]
    with app.app_context():
        assert [(h.niveau, h.type_evaluation) for h in HartEvaluation.query.filter_by(participant_id=pid)] == [(5, "initiale")]


def test_le_passeport_d_un_autre_secteur_reste_ferme(app, classe):
    ailleurs = _essayer(app, "animateur", "Ailleurs-" + classe["tag"])[0]
    pid = classe["gens"][1]
    assert ailleurs.get(_passeport(classe)).status_code in (302, 403, 404)
    for geste in ("phrase", "suite"):
        r = ailleurs.post(f"/apprentissages/passeport/{pid}/{geste}", data={"contenu": "x"})
        assert r.status_code in (302, 403, 404) and "/passeport" not in (r.location or "")
    from app.models import PasseportNote
    with app.app_context():
        assert PasseportNote.query.filter_by(participant_id=pid).count() == 0


# --------------------------------------------------------------- Le bilan

def test_le_bilan(anim, classe, evaluer):
    for qui in (0, 1, 2):
        evaluer("debut", qui, "mail", 0)
    evaluer("hier", 0, "mail", 2)
    evaluer("hier", 1, "mail", 1)
    page = _lire(anim, "/pedagogie/bilan")
    assert "1 personne sur 2 a acquis au moins une nouvelle compétence" in page and "0 puis 1, sur 2" in page
    entonnoir = re.findall(r'ni-entonnoir__barre"[^>]*>(\d+)</span><span>([^<]+)', page)
    assert [int(n) for n, _ in entonnoir] == [6, 3, 2, 1]
    assert entonnoir[2][1] == "l'ont été deux fois : ce sont elles qui comptent"
    assert "Petit groupe." in page
    # Les preuves : jamais un nom, jamais imprimées.
    preuves = page.split("Voir les preuves")
    assert "no-print" in preuves[0].rsplit("<details", 1)[1] and "Personne 01" in preuves[1]
    assert not any(n in preuves[1].split("</table>")[0] for n in NOMS)
    assert f"atelier_id={classe['atelier']}" in page
    vide = _lire(anim, "/pedagogie/bilan?du=2001-01-01&au=2001-12-31")
    assert "Pas encore de quoi comparer" in vide and "Imprimer pour un financeur</button>" not in vide
