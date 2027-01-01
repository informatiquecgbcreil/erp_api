"""« École », « ÉCOLE » et « école » : le même nom, trouvé partout, créé une fois.

Constats 04 et 05 de la revue de code, et les écrans qui avaient le même défaut.
"""
import uuid
from datetime import date

import pytest


@pytest.fixture()
def ctx(app):
    with app.app_context():
        yield


def _suf():
    return uuid.uuid4().hex


def _ajouter(*objets):
    from app.extensions import db

    db.session.add_all(objets)
    db.session.commit()
    return objets[0]


# ------------------------------------------------- reconnaître un même nom

def test_objet_du_meme_nom(ctx):
    from app.models import Quartier
    from app.services.recherche_texte import objet_du_meme_nom, objets_du_meme_nom

    suf = _suf()
    q = _ajouter(Quartier(ville=f"Étampes {suf}", nom=f"L'Îlot {suf}"))

    def chercher(texte):
        return objet_du_meme_nom(Quartier.query, (Quartier.nom, texte))

    for ecrit in (f"L'Îlot {suf}", f"L'ÎLOT {suf.upper()}", f"  l’îlot {suf} "):
        assert chercher(ecrit).id == q.id
    for autre in (f"L'Ilot {suf}", f"L'Îlot {suf}x", f"Îlot {suf}", f"L_Îlot {suf}", "%", ""):
        assert chercher(autre) is None, autre
    assert objets_du_meme_nom(Quartier.query, (Quartier.ville, f"ÉTAMPES {suf}"), (Quartier.nom, "ailleurs")) == []


# -------------------------------------------------- importer deux fois

def test_reimporter_un_partenaire_ne_le_double_pas(ctx):
    from app.models import Partenaire
    from app.partenaires.import_csv import importer_csv

    nom = f"École Macé {_suf()}"
    assert importer_csv(f"nom;ville\n{nom};Ici\n".encode())["crees"] == 1
    for variante in (nom, nom.upper(), nom.lower()):
        bilan = importer_csv(f"nom;adresse\n{variante};1 rue\n".encode())
        assert (bilan["crees"], bilan["maj"]) == (0, 1), variante
    assert Partenaire.query.filter(Partenaire.nom.like(f"%{nom[-32:]}")).count() == 1


def test_reimporter_une_personne_ou_un_quartier(ctx):
    from app.ateliers.excel_import import _find_participant, _quartier_connu_sans_ville
    from app.extensions import db
    from app.participants.routes import _import_resoudre_quartier_id

    suf = _suf()
    ids = {_find_participant(nom, prenom, 1980, "F", None, "Numérique").id
           for nom, prenom in ((f"Évrard{suf}", "Élise"), (f"ÉVRARD{suf}", "ÉLISE"), (f"évrard{suf}", "élise"))}
    assert len(ids) == 1
    assert _find_participant(f"Évrard{suf}", "Élise", 1990, "F", None, "Numérique").id not in ids, "née une autre année"

    quartiers = {_import_resoudre_quartier_id(v, n) for v, n in (
        (f"Étampes{suf}", f"Éden {suf}"), (f"ÉTAMPES{suf}", f"ÉDEN {suf}"), (f"étampes{suf}", f"éden {suf}"))}
    assert len(quartiers) == 1
    assert _quartier_connu_sans_ville(f"ÉDEN {suf}").id in quartiers
    db.session.rollback()


def test_une_reference_d_insertion_n_est_creee_qu_une_fois(admin_client, ctx):
    from app.extensions import db
    from app.insertion.routes import REFERENCE_MODELS
    from app.services.insertion import get_or_create_reference

    cle, meta = next(iter(REFERENCE_MODELS.items()))
    nom = f"Éducation {_suf()}"
    un = get_or_create_reference(meta["model"], nom)
    assert get_or_create_reference(meta["model"], nom.upper()).id == un.id
    db.session.commit()
    page = admin_client.post(f"/insertion/referentiels/{cle}/new", data={"label": nom.lower(), "is_active": "1"})
    assert "existe déjà" in page.get_data(as_text=True)


def test_modifier_un_mot_du_glossaire_ne_le_double_pas(admin_client, ctx):
    from app.models import GlossaireTerme

    suf = _suf()
    for terme in (f"Épicerie {suf}", f"ÉPICERIE {suf}"):
        admin_client.post("/guides/glossaire/enregistrer", data={"terme": terme, "definition": "Solidaire"})
    assert [t.terme for t in GlossaireTerme.query.filter(GlossaireTerme.terme.like(f"%{suf}"))] == [f"ÉPICERIE {suf}"]


# ----------------------------------------------------- chercher sans accents

@pytest.fixture()
def decor(app):
    """Une chose de chaque sorte, dont le nom commence par une lettre accentuée."""
    from app.extensions import db
    from app.models import (
        AtelierActivite, Depense, InscriptionAnnuelle, InventaireItem, LigneBudget, OrientationAccesDroit,
        Partenaire, Participant, Preneur, PresenceActivite, Questionnaire, SessionActivite, Subvention,
        VeilleOpportunite,
    )

    from app.services.cotisations import annee_scolaire_courante

    suf = _suf()
    nom = f"Élan{suf}"
    with app.app_context():
        p = Participant(nom=nom, prenom="Zoé", created_secteur="Numérique")
        a = AtelierActivite(nom=f"{nom} atelier", secteur="Numérique", type_atelier="COLLECTIF")
        sub = Subvention(nom=f"Sub{suf}", secteur="Numérique", annee_exercice=date.today().year)
        db.session.add_all([p, a, sub])
        db.session.flush()
        s = SessionActivite(atelier_id=a.id, secteur="Numérique", session_type="COLLECTIF",
                            date_session=date.today(), statut="realisee")
        ligne = LigneBudget(subvention_id=sub.id, nature="charge", compte="60", libelle="Achats",
                            montant_base=10, montant_reel=10)
        db.session.add_all([
            Participant(nom=nom, prenom=f"Absent{suf}", created_secteur="Numérique"),
            s, ligne, Partenaire(nom=nom), Preneur(nom=nom), Questionnaire(nom=nom),
            InventaireItem(secteur="Numérique", id_interne=f"REF_{suf}", designation=nom),
            InscriptionAnnuelle(nom=nom, prenom="Zoé", annee_scolaire=annee_scolaire_courante(), type_inscription="individuelle",
                                statut="en_attente"),
            OrientationAccesDroit(domaine="caf", statut="en_cours", demande=f"{nom} demande", date_orientation=date.today(), ville=f"Évian{suf}"),
            VeilleOpportunite(titre=nom, url=f"https://exemple.test/{suf}", url_hash=suf),
        ])
        db.session.flush()
        db.session.add_all([
            PresenceActivite(session_id=s.id, participant_id=p.id),
            Depense(ligne_budget_id=ligne.id, libelle=nom, montant=5, date_paiement=date.today()),
        ])
        db.session.commit()
        yield {"suf": suf, "nom": nom, "seance": s.id, "atelier": a.id, "personne": p.id}


ECRANS = [
    "/partenaires/?vue=complete&q={q}",
    "/partenaires/orientations?q={q}",
    "/inventaire/?q={q}",
    "/questionnaires/?q={q}",
    "/salles/preneurs?q={q}",
    "/activite/participants?q={q}",
    "/inscriptions-annuelles/?vue=complete&q={q}",
    "/transitions/?q_defi={q}",
    "/transitions/ateliers?q={q}",
    "/activite/saisie-grille?atelier_id={atelier}&q_personne={q}",
    "/veille-financements/?q={q}",
    "/depenses?q={q}",
    "/stats/pedagogie?tab=passport&participant_q={q}",
]


@pytest.mark.parametrize("ecran", ECRANS)
def test_chaque_ecran_retrouve_sans_accents(admin_client, decor, ecran):
    """Écrit sans accent, ou en minuscules accentuées : trouvé. Autre chose : rien."""
    def lire(texte):
        r = admin_client.get(ecran.format(q=texte, **{k: decor[k] for k in ("atelier", "seance")}))
        assert r.status_code == 200, (ecran, r.status_code, r.headers.get("Location"))
        return r.get_data(as_text=True)

    # Le nom seul ne suffit pas là où il figure aussi dans une liste déroulante.
    attendu = f"{decor['nom']} demande" if "orientations" in ecran else decor["nom"]
    attendu = f"Absent{decor['suf']}" if "grille" in ecran else attendu
    for texte in (f"elan{decor['suf']}", f"élan{decor['suf']}", decor["nom"]):
        assert attendu in lire(texte), texte
    assert attendu not in lire(f"autre{_suf()}")


def test_le_total_des_depenses_suit_la_recherche(admin_client, decor):
    page = admin_client.get(f"/depenses?q=elan{decor['suf']}").get_data(as_text=True)
    assert "5,00" in page or "5.00" in page


def test_le_trait_bas_des_references_se_cherche(admin_client, decor):
    """« REF_12 » était cherché sans son trait, donc jamais trouvé."""
    suf = decor["suf"]
    assert decor["nom"] in admin_client.get(f"/inventaire/?q=ref_{suf}").get_data(as_text=True)
    assert decor["nom"] not in admin_client.get(f"/inventaire/?q=re_{suf}").get_data(as_text=True), "pas un joker"


def test_nom_et_prenom_ensemble(decor):
    from app.models import Participant
    from app.services.recherche_texte import filtre_personnes

    trouves = filtre_personnes(Participant.query, f"elan{decor['suf']} zoe", email=True).all()
    assert [p.id for p in trouves] == [decor["personne"]], "chaque mot compte"


def test_la_recherche_dans_les_statistiques(admin_client, decor):
    """Le tableau des présences à télécharger, et celui du tableau de bord."""
    jours = f"date_from={date.today()}&date_to={date.today()}"
    fichier = admin_client.get(f"/stats-impact/magatomatique.csv?{jours}&participant_q=elan{decor['suf']}")
    assert fichier.status_code == 200
    assert decor["nom"] in fichier.get_data().decode("utf-8-sig")
    autre = admin_client.get(f"/stats-impact/magatomatique.csv?{jours}&participant_q=autre{_suf()}")
    assert decor["nom"] not in autre.get_data().decode("utf-8-sig")


def test_les_quartiers_d_une_ville_accentuee(ctx):
    from app.models import Quartier
    from app.nouvelle_interface.personnes import _quartiers

    suf = _suf()
    q = _ajouter(Quartier(ville=f"Étampes{suf}", nom="Centre"))
    assert [x.id for x in _quartiers(f" étampes{suf} ")] == [q.id]
