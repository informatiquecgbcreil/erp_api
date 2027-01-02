"""Évaluer, préparer un questionnaire et y répondre dans un vrai navigateur.
Se saute sans Playwright ni Chromium."""
import pytest

pytest.importorskip("playwright.sync_api")

from test_depense_navigateur import navigateur  # noqa: F401
from test_nouvelle_interface import comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_apprentissages import _batch, _competence, _niveaux, classe, evaluer  # noqa: F401
from test_nouvelle_interface_guichet_navigateur import _dit, ouvrir  # noqa: F401
from test_nouvelle_interface_questionnaires import _creer, _questions, anim  # noqa: F401


@pytest.fixture
def accueil(anim):  # noqa: F811
    """Le compte derrière « ouvrir »."""
    return anim


def _reponses(app, qid):
    from app.models import QuestionnaireResponseGroup, QuestionResponse
    with app.app_context():
        return [[(r.value_number, r.value_text) for r in QuestionResponse.query.filter_by(response_group_id=g.id).order_by(QuestionResponse.question_id)]
                for g in QuestionnaireResponseGroup.query.filter_by(questionnaire_id=qid)]


def test_evaluer_au_doigt(app, anim, classe, ouvrir):  # noqa: F811
    _competence(anim, classe, garder=1, competence_id=classe["mail"])
    page = ouvrir(_batch(classe))
    ligne = f"#p-{classe['gens'][0]}"
    page.click(f"{ligne} [data-ni-niveau='2']")
    _dit(page, "main", "1 sur 5 pour")
    assert page.get_attribute(f"{ligne} [data-ni-niveau='2']", "aria-pressed") == "true"
    assert _niveaux(app, classe) == {(0, classe["mail"]): 2}
    # Deux appuis de suite, sans attendre la réponse : le dernier gagne.
    page.click(f"{ligne} [data-ni-niveau='0']")
    page.click(f"{ligne} [data-ni-niveau='3']")
    page.wait_for_function("l => document.querySelector(l + \" [data-ni-niveau='3']\").getAttribute('aria-pressed') === 'true'", arg=ligne)
    page.wait_for_timeout(300)
    assert _niveaux(app, classe) == {(0, classe["mail"]): 3}
    page.click(f"{ligne} [data-ni-niveau='3']")
    _dit(page, "main", "0 sur 5 pour")
    assert _niveaux(app, classe) == {} and page.erreurs == []


def test_une_coupure_ne_fait_pas_croire_que_c_est_enregistre(app, anim, classe, ouvrir):  # noqa: F811
    _competence(anim, classe, garder=1, competence_id=classe["mail"])
    page = ouvrir(_batch(classe))
    bouton = f"#p-{classe['gens'][1]} [data-ni-niveau='1']"
    page.coupe = True
    page.click(bouton)
    page.wait_for_selector("[data-ni-panne]:not([hidden])")
    assert page.get_attribute(bouton, "aria-pressed") == "false" and _niveaux(app, classe) == {}


def test_preparer_en_voyant_ce_que_la_personne_verra(app, classe, ouvrir):  # noqa: F811
    page = ouvrir("/questionnaires/new")
    vue = "[data-ni-part=apercu]"
    page.fill("[name=nom]", "Essai " + classe["tag"])
    page.click("label:has-text('Smartphone')")
    assert not page.is_checked("[name=tous]")
    page.fill("[name=texte_1]", "Une question à moi")
    _dit(page, vue, "Une question à moi")
    # Taper ne remplace pas le champ où l'on écrit.
    assert page.input_value("[name=texte_1]") == "Une question à moi"
    page.click("[name=texte_3]")
    _dit(page, vue, "Question 3 sur 4")
    page.click("[data-ni-question='3'] button:has-text('Monter')")
    _dit(page, vue, "Question 2 sur 4")
    page.click("button:has-text('Ajouter une question')")
    _dit(page, "[data-ni-part=questions]", "5 questions")
    page.fill("[name=texte_5]", "Vos goûts")
    page.press("[name=texte_5]", "Enter")  # n'enregistre pas un questionnaire à moitié écrit
    page.click("[data-ni-question='5'] label:has-text('Choix dans une liste')")
    page.fill("[name=options_5]", "Thé, Café")
    _dit(page, vue, "Café")
    page.click("button:has-text('Enregistrer'):visible >> nth=-1")
    _dit(page, "main", "est prêt")
    from app.models import Questionnaire
    with app.app_context():
        qid = Questionnaire.query.filter_by(nom="Essai " + classe["tag"]).one().id
    assert [x[1] for x in _questions(app, qid)] == [
        "Une question à moi", "Reviendrez-vous ?", "Vous sentez-vous bien accueilli dans le groupe ?", "Que faudrait-il changer ?", "Vos goûts"]
    assert _questions(app, qid)[-1][4] == ["Thé", "Café"] and page.erreurs == []


def test_la_tablette_une_question_a_la_fois(app, anim, classe, ouvrir):  # noqa: F811
    qid = _creer(app, anim, classe, "satisfaction")
    borne = anim.post(f"/questionnaires/{qid}/faire-repondre", data={"session_id": classe["hier"], "moyen": "tablette"}).location
    page = ouvrir(borne)
    vue = "[data-k-question]:not([hidden])"
    assert page.locator(vue).count() == 1 and page.is_hidden("[data-k-envoyer]")
    _dit(page, vue, "Question 1 sur 4")
    page.click("[data-k-apres]")
    _dit(page, "[data-k-manque]", "ou choisissez")  # obligatoire : on ne passe pas sans répondre
    page.click(f"{vue} .k-choice:has-text('Tout à fait')")
    page.click("[data-k-apres]")
    _dit(page, vue, "Question 2 sur 4")
    page.click(f"{vue} .k-choice:has-text('souhaite pas')")
    page.click("[data-k-apres]")
    page.click("[data-k-avant]")
    assert page.is_checked(f"{vue} [value=refus], {vue} .k-choices--refus input")
    page.click("[data-k-apres]")
    page.click(f"{vue} .k-choice:has-text('Oui')")
    page.click("[data-k-apres]")
    assert _reponses(app, qid) == []  # rien n'est parti avant la fin
    page.fill(f"{vue} textarea", "Plus de temps")
    page.click("[data-k-envoyer]")
    _dit(page, ".k-merci", "Vos réponses sont enregistrées")
    lignes = _reponses(app, qid)
    assert len(lignes) == 1 and lignes[0][0][0] == 5 and lignes[0][-1][1] == "Plus de temps"
    page.click("text=Répondre à mon tour")
    _dit(page, vue, "Question 1 sur 4")
    assert page.erreurs == []


def test_la_lecture_a_voix_haute(app, anim, classe, ouvrir):  # noqa: F811
    """Le Chromium des tests n'a pas de voix : on lui en donne une, et on écoute ce
    qui lui est demandé."""
    qid = _creer(app, anim, classe, "envies")
    borne = anim.post(f"/questionnaires/{qid}/faire-repondre", data={"session_id": classe["hier"], "moyen": "tablette"}).location
    page = ouvrir(borne)
    assert page.is_hidden("[data-k-ecouter]")  # aucune voix installée : pas de bouton qui ne fait rien
    page.evaluate("""() => { window.dit = [];
        window.SpeechSynthesisUtterance = function (t) { this.text = t; };
        speechSynthesis.getVoices = () => [{lang: 'fr-FR', localService: true}];
        speechSynthesis.speak = p => window.dit.push([p.lang, p.text]);
        speechSynthesis.dispatchEvent(new Event('voiceschanged')); }""")
    page.click("[data-k-ecouter]")
    assert page.evaluate("dit") == [["fr-FR", "Qu'aimeriez-vous faire ? Sorties, Cuisine, Numérique, Couture."]]
    _dit(page, "[data-k-ecouter]", "Arrêter")
    page.click("[data-k-apres]")
    assert page.erreurs == []


def test_ce_qui_sort_de_l_imprimante(app, classe, evaluer, ouvrir):  # noqa: F811
    """La feuille va à la personne, le bilan à un financeur : ni bouton, ni consigne d'équipe."""
    for qui in (0, 1):
        evaluer("debut", qui, "mail", 0)
        evaluer("hier", qui, "mail", 2)
    page = ouvrir(f"/pedagogie/participant/{classe['gens'][0]}/passeport?pour=personne")
    page.evaluate("document.documentElement.dataset.ambiance = 'sombre'")
    page.emulate_media(media="print")
    papier = page.inner_text("body")
    assert "Mon passeport" in papier and "équipe n'apparaissent" not in papier and "Imprimer" not in papier
    page.goto("http://erp.test/pedagogie/bilan")
    page.evaluate("document.documentElement.dataset.ambiance = 'sombre'")
    papier = page.inner_text("body")
    assert "Bilan des acquis" in papier and "2 personnes sur 2" in papier
    assert not any(x in papier for x in ("À coller", "Imprimer", "Petit groupe", "Voir les preuves", "Afficher"))
    # Écran sombre ou non, le papier est clair et les barres y sont.
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(255, 255, 255)"
    assert page.evaluate("getComputedStyle(document.querySelector('.ni-entonnoir__barre')).printColorAdjust") == "exact"
    assert page.erreurs == []
