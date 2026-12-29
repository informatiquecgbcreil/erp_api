"""Nouvelle interface : préparer un questionnaire, faire répondre, lire les réponses."""
import json
import re

import pytest
from test_nouvelle_interface import _client_droits, _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_apprentissages import AJAX, _lire, classe  # noqa: F401


@pytest.fixture
def anim(app, classe):  # noqa: F811
    """La personne responsable du secteur : par défaut, l'équipe d'animation lit et fait répondre, sans créer."""
    return _essayer(app, "responsable_secteur", classe["secteur"])[0]


@pytest.fixture
def direction(app):
    """Un compte à part : le compte partagé, lui, doit rester dans l'interface habituelle."""
    return _essayer(app, "direction")[0]


@pytest.fixture
def q(app, classe, anim):  # noqa: F811
    """« Satisfaction », tel que le modèle le propose, réservé à l'atelier du test."""
    return _creer(app, anim, classe, "satisfaction")


def _creer(app, client, classe, modele, **plus):  # noqa: F811
    from app.nouvelle_interface.questionnaires import MODELES
    data = {"nom": f"{modele} {classe['tag']}", "actif": "1", "atelier_id": classe["atelier"], "modele": modele,
            "type_questionnaire": MODELES[modele]["type"], "k": []}
    if modele == "avant_apres":
        data["deux_fois"] = "1"
    for i, (texte, genre, oblige, options) in enumerate(MODELES[modele]["questions"], 1):
        data["k"].append(str(i))
        data.update({f"texte_{i}": texte, f"genre_{i}": genre, f"options_{i}": options, **({f"oblige_{i}": "1"} if oblige else {})})
    r = client.post("/questionnaires/enregistrer", data={**data, **plus})
    assert r.status_code == 302, r.get_data(as_text=True)[:500]
    return int(re.search(r"/questionnaires/(\d+)/statistiques", r.location)[1])


def _questions(app, qid):
    from app.models import Question
    with app.app_context():
        return [(x.id, x.label, x.kind, x.is_required, json.loads(x.options_json or "[]"))
                for x in Question.query.filter_by(questionnaire_id=qid).order_by(Question.position)]


def _repondre(app, classe, qid, reponses, qui=None, quand="hier"):  # noqa: F811
    """Un avis tel que la tablette l'enregistre ; reponses = valeur par rang de question."""
    from app.extensions import db
    from app.models import QuestionResponse, QuestionnaireResponseGroup, SessionActivite
    questions = _questions(app, qid)
    with app.app_context():
        s = db.session.get(SessionActivite, classe[quand])
        g = QuestionnaireResponseGroup(questionnaire_id=qid, session_id=s.id, atelier_id=s.atelier_id, secteur=s.secteur,
                                       participant_id=classe["gens"][qui] if qui is not None else None)
        db.session.add(g)
        db.session.flush()
        for (ident, _, genre, *_), valeur in zip(questions, reponses):
            if valeur is not None:
                champ = {"scale": "value_number", "multi": "value_json"}.get(genre, "value_text")
                valeur = json.dumps(valeur) if genre == "multi" else valeur
                db.session.add(QuestionResponse(response_group_id=g.id, question_id=ident, **{champ: valeur}))
        db.session.commit()


# ------------------------------------------------------------- préparer

def test_partir_d_un_modele(app, anim, classe):  # noqa: F811
    page = _lire(anim, "/questionnaires/new")
    assert "Nouveau questionnaire" in page and page.count('class="ni-question') >= 4 and "Question 1 sur 4" in page
    assert 'value="Sorties, Cuisine, Numérique, Couture"' in _lire(anim, "/questionnaires/new?modele=envies")
    assert _lire(anim, "/questionnaires/new?modele=nimporte") .count("data-ni-question=") == 4
    from app.models import Questionnaire
    qid = _creer(app, anim, classe, "satisfaction")
    with app.app_context():
        x = app.extensions["sqlalchemy"].session.get(Questionnaire, qid)
        assert [a.atelier_id for a in x.ateliers] == [classe["atelier"]] and x.is_active and x.type_questionnaire == "satisfaction"
        # Créé par un compte de secteur : il reste chez lui.
        assert [s.secteur for s in x.secteurs] == [classe["secteur"]]
    assert [(g, o) for _, _, g, o, _ in _questions(app, qid)] == [("scale", True), ("scale", True), ("yesno", True), ("text", False)]


def test_les_gestes_ne_s_enregistrent_pas(app, anim, classe):  # noqa: F811
    from app.models import Questionnaire
    base = {"nom": "Gestes " + classe["tag"], "k": ["1", "2"], "texte_1": "Un", "genre_1": "scale", "texte_2": "Deux", "genre_2": "yesno"}

    def geste(quoi, **kw):
        r = anim.post("/questionnaires/enregistrer", data={**base, "geste": quoi}, **kw)
        assert r.status_code == 200
        return re.findall(r'name="k" value="(\d+)"', r.get_data(as_text=True))
    assert geste("descendre:1") == ["2", "1"] and geste("monter:1") == ["1", "2"]
    assert geste("enlever:1") == ["2"] and geste("ajouter", headers=AJAX) == ["1", "2", "3"]
    # En tapant : l'aperçu seul revient, sinon le champ où l'on écrit serait remplacé.
    r = anim.post("/questionnaires/enregistrer", data={**base, "voir": "2"}, headers=AJAX).get_data(as_text=True)
    assert "data-ni-part=\"apercu\"" in r and "data-ni-part=\"questions\"" not in r and "Deux" in r and "Question 2 sur 2" in r
    with app.app_context():
        assert Questionnaire.query.filter_by(nom=base["nom"]).count() == 0


@pytest.mark.parametrize("change, dit", [
    ({"nom": " "}, "Donnez un nom"), ({"texte_1": ""}, "Écrivez au moins une question"),
    ({"genre_1": "multi", "options_1": "Seul,  , Seul"}, "au moins deux choix"), ({"texte_1": "x" * 256}, "trop longue")])
def test_ce_qui_manque_est_dit_sans_rien_perdre(anim, classe, change, dit):  # noqa: F811
    data = {"nom": "Essai", "k": "1", "texte_1": "Ma question", "genre_1": "scale", "atelier_id": classe["atelier"], **change}
    r = anim.post("/questionnaires/enregistrer", data=data)
    page = r.get_data(as_text=True)
    assert r.status_code == 422 and dit in page
    assert re.search(rf'value="{classe["atelier"]}"[^>]* checked', page)


def test_modifier_garde_l_identite_des_questions(app, anim, classe, q):  # noqa: F811
    avant = _questions(app, q)
    page = _lire(anim, f"/questionnaires/{q}/edit")
    assert "Modifier le questionnaire" in page and "Partir de" not in page
    r = anim.post(f"/questionnaires/{q}/enregistrer", data={
        "nom": "Rebaptisé", "k": ["2", "1", "9"], "id_1": avant[0][0], "texte_1": "Reformulée", "genre_1": "scale",
        "id_2": avant[1][0], "texte_2": avant[1][1], "genre_2": "scale", "texte_9": "Neuve", "genre_9": "multi", "options_9": "A, B, A"})
    assert r.status_code == 302
    apres = _questions(app, q)
    assert [x[0] for x in apres[:2]] == [avant[1][0], avant[0][0]] and apres[1][1] == "Reformulée"
    assert apres[2][1:] == ("Neuve", "multi", False, ["A", "B"]) and len(apres) == 3


def test_deja_rempli_les_questions_sont_verrouillees(app, anim, classe, q):  # noqa: F811
    _repondre(app, classe, q, [4, 5, "oui", "Rien"])
    avant = _questions(app, q)
    page = _lire(anim, f"/questionnaires/{q}/edit")
    assert "ces questions ne changent plus" in page and "data-ni-question=" not in page
    # Une page restée ouverte pendant qu'on répondait ne passe pas en force.
    anim.post(f"/questionnaires/{q}/enregistrer", data={"nom": "Nouveau nom", "k": "1", "texte_1": "Piratée", "genre_1": "scale", "actif": "1"})
    assert _questions(app, q) == avant
    page = _lire(anim, f"/questionnaires/{q}/statistiques")
    assert "Nouveau nom" in page and "Refaire une version" in page and "Modifier les questions" not in page
    r = anim.post(f"/questionnaires/{q}/dupliquer", data={"ecran": "simple"})
    copie = int(re.search(r"/questionnaires/(\d+)/edit", r.location)[1])
    assert [x[1:] for x in _questions(app, copie)] == [x[1:] for x in avant]
    assert "Voici la copie" in _lire(anim, r.location) and "ces questions ne changent plus" not in _lire(anim, r.location)


# --------------------------------------------------------- les réponses

def test_lire_les_reponses(app, anim, classe, q):  # noqa: F811
    page = _lire(anim, f"/questionnaires/{q}/statistiques")
    assert "Pas encore de réponse" in page and "dès la première personne" in page and "Modifier les questions" in page
    _repondre(app, classe, q, [4, 5, "oui", "Plus de photos"], qui=0)
    _repondre(app, classe, q, [2, 3, "non", None])
    page = _lire(anim, f"/questionnaires/{q}/statistiques")
    assert '>2 réponses</h2>' in page and "Dont 1 sans nom" in page
    assert "« Plus de photos »" in page and "3 sur 5 en moyenne" in page
    # Ouvrir la liste choisit d'elle-même le questionnaire le plus récent.
    assert f"/questionnaires/{q}/statistiques" in _lire(anim, "/questionnaires/")


def test_avant_et_apres(app, anim, classe):  # noqa: F811
    q = _creer(app, anim, classe, "avant_apres")
    _repondre(app, classe, q, [1, 2, 2], qui=0, quand="debut")
    assert "quand une même personne aura répondu" in _lire(anim, f"/questionnaires/{q}/statistiques")
    _repondre(app, classe, q, [4, 4, 5], qui=0, quand="hier")
    _repondre(app, classe, q, [5, 5, 5], quand="hier")  # sans nom : ne compte pas
    page = _lire(anim, f"/questionnaires/{q}/statistiques")
    assert "1,7 avant, 4,3 après" in page and "de la personne qui a répondu les deux fois" in page
    assert "1 puis 4" in page and "--a:4.0%;--b:73.0%" in page


def test_arreter_reprendre_supprimer(app, direction, anim, classe, q):  # noqa: F811
    from app.extensions import db
    from app.models import Questionnaire, QuestionnaireResponseGroup
    _repondre(app, classe, q, [4, 5, "oui", None])
    # Supprimer demande un droit que la personne responsable du secteur n'a pas d'office.
    assert "Supprimer</summary>" not in _lire(anim, f"/questionnaires/{q}/statistiques")
    assert anim.post(f"/questionnaires/{q}/supprimer", data={"nb": 1}).status_code == 403
    page = _lire(direction, f"/questionnaires/{q}/statistiques")
    assert "1 réponse partira avec lui" in page
    page = _lire(anim, anim.post(f"/questionnaires/{q}/arreter").location)
    assert "Les questionnaires arrêtés" in page and "Faire répondre</h2>" not in page
    assert "Questionnaires arrêtés : 1" in _lire(anim, "/questionnaires/")
    anim.post(f"/questionnaires/{q}/reprendre")
    # Une réponse est arrivée depuis l'affichage : on redemande.
    _repondre(app, classe, q, [4, 5, "oui", None])
    assert "Rien n'est supprimé" in html_de(direction.post(f"/questionnaires/{q}/supprimer", data={"nb": 1}, follow_redirects=True))
    r = direction.post(f"/questionnaires/{q}/supprimer", data={"nb": 2})
    with app.app_context():
        parti = db.session.get(Questionnaire, q) is None
        assert parti == (QuestionnaireResponseGroup.query.filter_by(questionnaire_id=q).count() == 0)
        assert parti and r.location.endswith("/questionnaires/")


def html_de(r):
    import html
    return html.unescape(r.get_data(as_text=True))


# ------------------------------------------------------- faire répondre

def test_ouvrir_la_tablette_ou_le_code(app, anim, classe, q):  # noqa: F811
    from app.extensions import db
    from app.models import SessionActivite
    page = _lire(anim, f"/questionnaires/{q}/statistiques")
    assert "à quelle séance" in page and page.count('name="session_id"') == 1  # à une semaine près
    assert page.count('name="session_id"') and _lire(anim, f"/questionnaires/{q}/statistiques?seance={classe['debut']}").count('name="session_id"') == 2
    url = f"/questionnaires/{q}/faire-repondre"
    r = anim.post(url, data={"session_id": classe["hier"], "moyen": "tablette"})
    with app.app_context():
        jeton = db.session.get(SessionActivite, classe["hier"]).kiosk_token
    assert jeton and jeton in r.location and f"questionnaire_id={q}" in r.location
    public = app.test_client()
    assert "Vous sentez-vous bien accueilli" in _lire(public, r.location)
    # Déjà ouverte : la même adresse, la tablette en cours n'est pas coupée.
    r = anim.post(url, data={"session_id": classe["hier"], "moyen": "code"})
    page = _lire(anim, r.location)
    assert "Scannez pour répondre" in page and jeton in page and "tapez le code" in page
    anim.post(f"/activite/session/{classe['hier']}/kiosk_close")
    assert anim.get(r.location).status_code == 302
    assert "Choisissez la séance" in html_de(anim.post(url, data={}, follow_redirects=True))


def test_un_questionnaire_d_ailleurs_reste_ferme(app, classe, q):  # noqa: F811
    ailleurs = _essayer(app, "responsable_secteur", "Ailleurs-" + classe["tag"])[0]
    assert ailleurs.get(f"/questionnaires/{q}/statistiques").status_code in (302, 403)
    avant = _questions(app, q)
    for chemin in ("enregistrer", "arreter", "supprimer", "faire-repondre"):
        r = ailleurs.post(f"/questionnaires/{q}/{chemin}", data={"nom": "x", "nb": 0, "session_id": classe["hier"]})
        assert r.status_code in (302, 403) and f"/questionnaires/{q}" not in (r.location or "")
    assert _questions(app, q) == avant
    lecteur = _client_droits(app, "questionnaires:view", "scope:all_secteurs")
    page = _lire(lecteur, f"/questionnaires/{q}/statistiques")
    assert "Faire répondre</h2>" not in page and "Modifier les questions" not in page and "Nouveau questionnaire</a>" not in page
    assert lecteur.post("/questionnaires/enregistrer", data={"nom": "x"}).status_code in (302, 403)


def test_un_questionnaire_commun_se_lit_sans_se_modifier(app, anim, direction, classe):  # noqa: F811
    qid = _creer(app, direction, classe, "envies", atelier_id="")
    page = _lire(anim, f"/questionnaires/{qid}/statistiques")
    assert "à quelle séance" in page and "Modifier les questions" not in page
    assert anim.get(f"/questionnaires/{qid}/edit").status_code == 403
    assert anim.post(f"/questionnaires/{qid}/enregistrer", data={"nom": "x", "k": "1", "texte_1": "y"}).status_code == 403
    assert "ni-questionnaires" not in _lire(direction, f"/questionnaires/{qid}/statistiques?vue=complete")


def test_une_seance_annulee_ne_fait_repondre_personne(app, anim, classe, q):  # noqa: F811
    from app.extensions import db
    from app.models import SessionActivite
    with app.app_context():
        db.session.get(SessionActivite, classe["hier"]).statut = "annulee"
        db.session.commit()
    assert 'name="session_id"' not in _lire(anim, f"/questionnaires/{q}/statistiques?seance={classe['hier']}")
    anim.post(f"/questionnaires/{q}/faire-repondre", data={"session_id": classe["hier"], "moyen": "tablette"})
    with app.app_context():
        assert not db.session.get(SessionActivite, classe["hier"]).kiosk_token
