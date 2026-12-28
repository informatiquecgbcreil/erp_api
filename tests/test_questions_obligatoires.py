"""« Obligatoire » veut enfin dire obligatoire : on répond, ou on dit qu'on ne
souhaite pas répondre. La règle vaut pour la saisie par l'équipe et pour la
tablette, et une question oubliée ne fait rien perdre de ce qui est rempli."""
import json
import re
from uuid import uuid4

import pytest
from test_recherche_doublons import _fiche, seance  # noqa: F401

from app.extensions import db
from app.models import (
    PresenceActivite,
    Question,
    Questionnaire,
    QuestionnaireResponseGroup,
    QuestionResponse,
)

REFUS = "Ne souhaite pas répondre"


@pytest.fixture()
def enquete(app, seance):  # noqa: F811
    pid = _fiche(app, f"Oblig{seance['cle']}", "Zoé")
    with app.app_context():
        db.session.add(PresenceActivite(session_id=seance["sid"], participant_id=pid))
        q = Questionnaire(nom=f"Obligatoire {uuid4().hex[:8]}", type_questionnaire="satisfaction", is_active=True)
        db.session.add(q)
        db.session.flush()
        ids = {}
        for rang, (kind, obligatoire) in enumerate(
                [("scale", True), ("yesno", True), ("multi", True), ("text", True), ("scale", False)]):
            question = Question(
                questionnaire_id=q.id, label=f"Question {kind} {rang}", kind=kind, is_required=obligatoire,
                position=rang, options_json=json.dumps(["Le café", "L'accueil"]) if kind == "multi" else None)
            db.session.add(question)
            db.session.flush()
            ids[kind if obligatoire else "libre"] = question.id
        db.session.commit()
        qid = q.id
    # Hors du contexte : sinon la personne connectée reste en mémoire d'une
    # requête à l'autre, et l'anonyme de la tablette déconnecte l'équipe.
    yield {
        "qid": qid, "pid": pid, "ids": ids,
        "equipe": f"/questionnaires/session/{seance['sid']}",
        "tablette": f"/kiosk/session/{seance['token']}/feedback",
    }
    with app.app_context():
        # Proposé partout, il s'inviterait dans les autres tests.
        db.session.get(Questionnaire, qid).is_active = False
        db.session.commit()


def _envoyer(client, enquete, ecran, **reponses):
    donnees = {"questionnaire_id": enquete["qid"], "participant_id": enquete["pid"]}
    for nom, valeur in reponses.items():
        prefixe, _, kind = nom.rpartition("_")
        donnees[f"{prefixe or 'question'}_{enquete['ids'][kind]}"] = valeur
    return client.post(enquete[ecran], data=donnees, environ_base={"REMOTE_ADDR": f"10.9.{enquete['qid'] % 250}.7"})


def _reponses(app, enquete):
    with app.app_context():
        lignes = (db.session.query(QuestionResponse).join(QuestionnaireResponseGroup)
                  .filter(QuestionnaireResponseGroup.questionnaire_id == enquete["qid"]).all())
        noms = {v: k for k, v in enquete["ids"].items()}
        return {noms[r.question_id]: (r.value_number, r.value_text, r.value_json) for r in lignes}


@pytest.fixture(params=["equipe", "tablette"])
def ecran(request):
    return request.param


@pytest.fixture()
def navigateur_de(app, admin_client, ecran):
    return admin_client if ecran == "equipe" else app.test_client()


def test_un_oubli_ne_s_enregistre_pas_et_ne_fait_rien_perdre(app, navigateur_de, ecran, enquete):
    r = _envoyer(navigateur_de, enquete, ecran, scale="4", multi=["L'accueil"], text="Mon avis, à garder")
    page = r.get_data(as_text=True)
    assert r.status_code == 422
    assert _reponses(app, enquete) == {}
    assert "Il reste une question à compléter" in page

    # Une seule question signalée, la bonne, et c'est là qu'on atterrit.
    ids = enquete["ids"]
    assert re.findall(r'id="(?:question|fb)_erreur_(\d+)"', page) == [str(ids["yesno"])]
    assert page.count("autofocus") == 1
    # Le reste est resté rempli, y compris la personne choisie.
    assert "Mon avis, à garder" in page
    assert re.search(r'value="4" (?:selected|checked)', page)
    assert re.search(r'value="L&#39;accueil" checked', page)
    assert not re.search(r'value="Le café" checked', page)
    assert re.search(rf'value="{enquete["pid"]}"(?: selected)?', page)


def test_reponse_complete(app, navigateur_de, ecran, enquete):
    r = _envoyer(navigateur_de, enquete, ecran, scale="4", yesno="non", multi=["Le café"], text=" Bien ")
    assert r.status_code == 302
    assert _reponses(app, enquete) == {
        "scale": (4.0, None, None), "yesno": (None, "non", None),
        "multi": (None, None, '["Le café"]'), "text": (None, "Bien", None),
        "libre": (None, None, None),        # facultative : on a le droit de la sauter
    }


def test_le_refus_est_une_vraie_reponse(app, admin_client, navigateur_de, ecran, enquete):
    page = navigateur_de.get(enquete[ecran], query_string={"questionnaire_id": enquete["qid"]}).get_data(as_text=True)
    # Un refus par question obligatoire ; la facultative peut rester vide.
    assert len(re.findall("souhaite pas répondre</", page)) == 4

    r = _envoyer(navigateur_de, enquete, ecran, scale="refus", yesno="refus",
                 multi=["Le café"], refus_multi="1", text="", refus_text="1")
    assert r.status_code == 302
    attendu = {k: (None, REFUS, None) for k in ("scale", "yesno", "multi", "text")}
    assert _reponses(app, enquete) == {**attendu, "libre": (None, None, None)}

    # Résultats : le refus est compté à part, il ne dilue rien.
    from app.questionnaires.stats import compute_questionnaire_stats
    with app.app_context():
        stats = compute_questionnaire_stats(db.session.get(Questionnaire, enquete["qid"]))
    for item in stats["questions"][:4]:
        assert (item["nb"], item["refus"], item["moyenne"], item["textes"]) == (0, 1, None, [])
        assert sum(d["count"] for d in item["distribution"]) == 0
    page = admin_client.get(f"/questionnaires/{enquete['qid']}/statistiques").get_data(as_text=True)
    assert page.count("1 personne ne souhaite pas répondre") == 4
    # Et il se lit dans les exports.
    assert admin_client.get(f"/questionnaires/{enquete['qid']}/export.csv").get_data(as_text=True).count(REFUS) == 4


def test_une_reponse_hors_du_choix_n_en_est_pas_une(app, navigateur_de, ecran, enquete):
    """La page de la tablette est publique : une note de 99 fausserait la moyenne."""
    r = _envoyer(navigateur_de, enquete, ecran, scale="99", yesno="peut-être", multi=["Autre"], text="x")
    assert r.status_code == 422 and "Il reste 3 questions" in r.get_data(as_text=True)
    assert _reponses(app, enquete) == {}


def test_un_oubli_sur_la_tablette_ne_consomme_pas_d_envoi(app, enquete):
    from app.kiosk import routes as kiosque
    client = app.test_client()
    for _ in range(kiosque._AVIS.maximum + 3):
        assert _envoyer(client, enquete, "tablette", scale="4").status_code == 422
    r = _envoyer(client, enquete, "tablette", scale="4", yesno="oui", multi=["Le café"], text="x")
    assert r.status_code == 302 and len(_reponses(app, enquete)) == 5


def test_l_ecran_de_reglage_parle_francais(admin_client, enquete):
    page = admin_client.get(f"/questionnaires/{enquete['qid']}/edit").get_data(as_text=True)
    tableau = page.split("<th>Obligatoire</th>")[1].split("</table>")[0]
    assert "Échelle 1-5" in tableau and "Le café · L&#39;accueil" in tableau
    assert ">scale<" not in tableau and "[&#34;" not in tableau
