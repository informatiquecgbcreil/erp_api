"""Finances dans la nouvelle interface : ce qui reste, une dépense, un projet, le justificatif.

Les quatre règles du centre : le reste se compte sur la somme accordée ; une
facture qui manque se signale sans bloquer ; un poste ne paie jamais plus que
ce qui lui reste ; chaque versement a sa date.
"""
import importlib.util
import io
import re
import uuid
from datetime import date, timedelta
from html import unescape
from pathlib import Path

import pytest
import sqlalchemy as sa
from test_nouvelle_interface import _client_droits, _essayer, comptes_fermes_ensuite  # noqa: F401

RACINE = Path(__file__).resolve().parent.parent
ANNEE = date.today().year
HIER = (date.today() - timedelta(days=1)).isoformat()
AUJOURD_HUI = date.today().isoformat()


def _lire(reponse, statut=200):
    assert reponse.status_code == statut, reponse.headers.get("Location")
    texte = unescape(reponse.get_data(as_text=True))
    # Sans la fiche d'aide, qui cite les boutons.
    texte = re.sub(r'(?s)<details class="ni-aide.*?</details>', "", texte)
    return re.sub(r"[ \n]+", " ", texte.replace("\u202f", " ").replace("\xa0", " "))


def _vu(page):
    """Le texte de l'écran, sans les balises ni le menu."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page.split('class="ni-page', 1)[1]))


@pytest.fixture(scope="module")
def direction(app):
    return _essayer(app, "direction")[0]


@pytest.fixture
def sub(app):
    """3 000 € accordés sur deux postes, 1 200 € reçus, rien de dépensé ; et un second financement."""
    from app.extensions import db
    from app.models import LigneBudget, Subvention
    suf = uuid.uuid4().hex[:8]
    with app.app_context():
        a = Subvention(nom=f"Numérique {suf}", financeur=f"Mairie {suf}", secteur="Numérique", annee_exercice=ANNEE,
                       montant_demande=4000, montant_attribue=3000, montant_recu=1200, statut_cycle="accordee",
                       date_depot=date(ANNEE, 1, 1), date_decision=date(ANNEE, 1, 2))
        a.lignes += [LigneBudget(nature="charge", compte="60", libelle="Petit matériel", montant_base=1000, montant_reel=0),
                     LigneBudget(nature="charge", compte="61", libelle="Intervenants", montant_base=2000, montant_reel=0),
                     LigneBudget(nature="produit", compte="74", libelle="Recette", montant_base=3000, montant_reel=0)]
        b = Subvention(nom=f"Familles {suf}", secteur="Numérique", annee_exercice=ANNEE, montant_attribue=500, statut_cycle="accordee")
        b.lignes.append(LigneBudget(nature="charge", compte="60", libelle="Sorties", montant_base=500, montant_reel=0))
        db.session.add_all([a, b])
        db.session.commit()
        d = {"suf": suf, "id": a.id, "nom": a.nom, "materiel": a.lignes[0].id, "intervenants": a.lignes[1].id, "autre": b.id, "sorties": b.lignes[0].id}
    yield d
    with app.app_context():
        for i in (d["id"], d["autre"]):
            db.session.get(Subvention, i).est_archive = True
        db.session.commit()


def _achat(sub, **k):
    return {"montant": "100", "libelle": "Encre " + sub["suf"], "date_paiement": AUJOURD_HUI, "annee": ANNEE,
            "subvention_id": sub["id"], "ligne_budget_id": sub["materiel"], **k}


def _depenses(app, sub):
    from app.models import Depense
    with app.app_context():
        return [(d.id, d.libelle, d.montant, d.ligne_budget_id, sorted((a.source_type, a.subvention_id, a.ligne_budget_id, a.montant) for a in d.affectations))
                for d in Depense.query.filter(Depense.libelle.contains(sub["suf"])).order_by(Depense.id)]


# ------------------------------------------------------- les règles d'argent

def test_le_reste_se_compte_sur_la_somme_accordee(app, sub):
    from app.extensions import db
    from app.models import Depense, Subvention
    from app.services import financements as argent
    with app.app_context():
        s = db.session.get(Subvention, sub["id"])
        assert (argent.accorde(s), argent.reste(s), argent.avance(s), argent.a_recevoir(s)) == (3000, 3000, 0, 1800)
        assert argent.budgets(s) == {sub["materiel"]: 1000, sub["intervenants"]: 2000}
        db.session.add(Depense(ligne_budget_id=sub["materiel"], libelle="Gros achat " + sub["suf"], montant=1900))
        db.session.commit()
        s = db.session.get(Subvention, sub["id"])
        # Dépensé 1 900 € pour 1 200 € reçus : le centre avance 700 €.
        assert (argent.reste(s), argent.avance(s)) == (1100, 700)
        # Le poste est dépassé ; l'autre ne peut pas promettre plus que le reste du dossier.
        assert argent.restes(s) == {sub["materiel"]: 0, sub["intervenants"]: 1100}


def test_le_partage_d_une_somme_tombe_juste_au_centime(app):
    from app.models import LigneBudget, Subvention
    from app.services import financements as argent
    s = Subvention(nom="x", montant_attribue=100, statut_cycle="accordee")
    s.lignes = [LigneBudget(id=i, nature="charge", compte="60", libelle=str(i), montant_base=10, montant_reel=0) for i in (1, 2, 3)]
    parts = argent.budgets(s)
    assert round(sum(parts.values()), 2) == 100 and sorted(parts.values()) == [33.33, 33.33, 33.34]
    # Ce qui est déjà réparti dans l'écran complet reste à son poste.
    s.lignes[0].montant_reel = 70
    assert argent.budgets(s) == {1: 80, 2: 10, 3: 10}
    s.statut_cycle = "refusee"
    assert argent.accorde(s) == 0


def test_la_liste_dit_ce_qui_reste_et_qui_avance(app, direction, sub):
    from app.extensions import db
    from app.models import Depense, Subvention
    with app.app_context():
        db.session.add(Depense(ligne_budget_id=sub["intervenants"], libelle="Ateliers " + sub["suf"], montant=1500))
        db.session.get(Subvention, sub["id"]).date_bilan_prevu = date.today() - timedelta(days=9000)
        db.session.commit()
    page = _vu(_lire(direction.get("/subventions")))
    assert f"{sub['nom']} Reste 1 500 €" in page and "1 500 € dépensés sur 3 000 €" in page
    assert "Le centre avance" in page and "En retard de 300 mois" in page
    assert "Ajouter une dépense" in page and "Écran complet" in page


def test_une_demande_sans_reponse_puis_accordee(app, direction, sub):
    from app.extensions import db
    from app.models import Subvention
    with app.app_context():
        s = db.session.get(Subvention, sub["id"])
        s.statut_cycle, s.montant_attribue, s.montant_recu, s.date_decision = "sollicitee", 0, 0, None
        db.session.commit()
    url, noter = f"/subvention/{sub['id']}/pilotage", f"/financements/{sub['id']}/reponse"
    page = _lire(direction.get(url))
    assert "En attente de réponse" in page and "Noter la réponse" in page and "Noter un versement" not in page
    assert sub["nom"] in _lire(direction.get("/subventions?t=sans_reponse"))
    # Une somme illisible, une réponse absente, une date à venir : rien n'est écrit, la saisie reste.
    page = _lire(direction.post(noter, data={"reponse": "oui", "montant": "beaucoup", "date_decision": HIER}), 400)
    assert "Rien n'a été enregistré" in page and 'value="beaucoup"' in page
    demain = (date.today() + timedelta(days=1)).isoformat()
    assert direction.post(noter, data={"reponse": "oui", "montant": "10", "date_decision": demain}).status_code == 400
    assert direction.post(noter, data={"montant": "10", "date_decision": HIER}).status_code == 400
    page = _lire(direction.post(noter, data={"reponse": "oui", "montant": "2 500,50", "date_decision": HIER}, follow_redirects=True))
    assert "2 500,50 € accordés : c'est noté." in page and "Il reste 2 500,50 € à dépenser" in page
    with app.app_context():
        s = db.session.get(Subvention, sub["id"])
        assert (s.statut_cycle, s.montant_attribue, s.date_decision.isoformat()) == ("accordee", 2500.5, HIER)


def test_un_refus_sort_du_decompte(app, direction, sub):
    from app.extensions import db
    from app.models import Subvention
    with app.app_context():
        db.session.get(Subvention, sub["id"]).statut_cycle = "sollicitee"
        db.session.commit()
    page = _lire(direction.post(f"/financements/{sub['id']}/reponse", data={"reponse": "non", "date_decision": HIER}, follow_redirects=True))
    assert "Demande refusée" in page and "Refus noté." in page and "Ajouter une dépense" not in page


# --------------------------------------------------------------- versements

def test_chaque_versement_garde_sa_date(app, direction, sub):
    from app.extensions import db
    from app.models import Subvention, SubventionVersement
    noter = f"/financements/{sub['id']}/versement"
    page = _lire(direction.get(f"/subvention/{sub['id']}/pilotage"))
    assert "Il manque encore 1 800 € à recevoir." in page and 'value="1800"' in page
    page = _lire(direction.post(noter, data={"montant": "800", "recu_le": HIER}, follow_redirects=True))
    assert "800 € notés" in page and "Il manque encore 1 000 €" in page and "Versement, 800 €" in page
    # Le même deux fois, trop d'argent, une date à venir, zéro : refusés, avec la raison.
    for data, raison in (({"montant": "800", "recu_le": HIER}, "déjà noté"), ({"montant": "1000,01", "recu_le": AUJOURD_HUI}, "plus que ce qui reste à recevoir"),
                         ({"montant": "10", "recu_le": (date.today() + timedelta(days=2)).isoformat()}, "pas encore passée"),
                         ({"montant": "0", "recu_le": HIER}, "supérieure à 0"), ({"montant": "10"}, "Indiquez le jour")):
        assert raison in _lire(direction.post(noter, data=data), 400)
    # Les 1 200 € déjà comptés reçoivent leur date sans être comptés deux fois.
    _lire(direction.post(noter, data={"montant": "1200", "recu_le": "2026-02-01", "deja_compte": "1"}, follow_redirects=True))
    page = _lire(direction.post(noter, data={"montant": "1000", "recu_le": AUJOURD_HUI}, follow_redirects=True))
    assert "Tout est arrivé." in page
    with app.app_context():
        s = db.session.get(Subvention, sub["id"])
        assert (s.montant_recu, s.statut_cycle, [v.montant for v in s.versements]) == (3000, "versee", [1200, 800, 1000])
        faux = next(v.id for v in s.versements if v.montant == 1000)
    page = _lire(direction.post(f"/financements/versement/{faux}/retirer", follow_redirects=True))
    assert "Versement de 1 000 € retiré." in page
    with app.app_context():
        s = db.session.get(Subvention, sub["id"])
        assert (s.montant_recu, s.statut_cycle) == (2000, "accordee")
        # Supprimer le dossier emporte ses versements (PostgreSQL le refusait sinon).
        ident = s.versements[0].id
        db.session.delete(db.session.get(Subvention, sub["autre"]))
        db.session.flush()
        db.session.rollback()
        assert db.session.get(SubventionVersement, ident) is not None


def test_terminer_puis_reconduire(app, direction, sub):
    from app.extensions import db
    from app.models import Subvention
    page = _lire(direction.post(f"/financements/{sub['id']}/terminer", follow_redirects=True))
    assert "Dossier terminé" in page and f"Reconduire en {ANNEE + 1}" in page and "Noter un versement" not in page
    for _ in range(2):  # un double appui ne crée pas deux dossiers
        page = _lire(direction.post(f"/financements/{sub['id']}/reconduire", follow_redirects=True))
    assert "existe déjà" in page
    with app.app_context():
        copies = Subvention.query.filter_by(nom=sub["nom"], annee_exercice=ANNEE + 1).all()
        assert len(copies) == 1 and len(copies[0].lignes) == 3 and not copies[0].montant_recu and not copies[0].versements
        copies[0].est_archive = True
        db.session.commit()


# --------------------------------------------------------- noter une dépense

def test_une_depense_simple(app, direction, sub):
    page = _lire(direction.get(f"/depense/nouvelle?subvention_id={sub['id']}"))
    assert "Petit matériel" in page and "reste 1 000 €" in page and "Recette" not in page
    r = direction.post("/depenses/enregistrer", data=_achat(sub, montant="104,90", mode_paiement="Chèque", fournisseur="Papeterie"))
    page = _lire(direction.get(r.headers["Location"]))
    assert f"Encre {sub['suf']}, 104,90 € : c'est noté" in page and "Il reste 895,10 € pour « Petit matériel »" in page
    assert "Il manque la facture" in page
    (ident, _, montant, ligne, parts), = _depenses(app, sub)
    assert (montant, ligne, parts) == (104.9, sub["materiel"], [("subvention", sub["id"], sub["materiel"], 104.9)])
    # Un double appui ne note pas deux fois le même achat.
    again = direction.post("/depenses/enregistrer", data=_achat(sub, montant="104,90", mode_paiement="Chèque", fournisseur="Papeterie"))
    assert again.headers["Location"].endswith(f"faite={ident}") and len(_depenses(app, sub)) == 1


def test_le_poste_ne_suffit_pas_on_choisit_qui_paie(app, direction, sub):
    achat = _achat(sub, montant="1 300")
    page = _vu("<div class=\"ni-page\">" + _lire(direction.post("/depenses/relire", data=achat, headers={"X-Appel": "1"})))
    assert "Il manque 300 € sur ce poste." in page and "Fonds propres du centre" in page and "Choisissez qui paie la différence." in page
    assert f"{sub['nom']}, Intervenants reste 2 000 €" in page and f"Familles {sub['suf']}, Sorties reste 500 €" in page
    # Sans choix, rien n'est enregistré.
    assert "Choisissez qui paie la différence." in _lire(direction.post("/depenses/enregistrer", data=achat), 400)
    assert _depenses(app, sub) == []
    direction.post("/depenses/enregistrer", data={**achat, "relais": sub["sorties"]})
    direction.post("/depenses/enregistrer", data=_achat(sub, montant="50", libelle="Autre " + sub["suf"], relais="fp"))
    un, deux = _depenses(app, sub)
    assert un[4] == [("subvention", sub["id"], sub["materiel"], 1000), ("subvention", sub["autre"], sub["sorties"], 300)] or \
        sorted(p[3] for p in un[4]) == [300, 1000]
    # Le poste est vide : les fonds propres paient tout, et aucune part à 0 € n'est écrite.
    assert deux[4] == [("fonds_propres", None, None, 50)]


def test_un_relais_trop_pauvre_ou_invente_est_refuse(app, direction, sub):
    for relais in (sub["sorties"], sub["materiel"], "999999", "x"):
        r = direction.post("/depenses/enregistrer", data=_achat(sub, montant="1 900", relais=relais))
        assert r.status_code == 400, relais
    assert _depenses(app, sub) == []


def test_ce_qui_manque_est_dit_et_rien_n_est_perdu(app, direction, sub):
    for change, raison in (({"montant": ""}, "Indiquez le montant"), ({"montant": "12,3,4"}, "Rien n'a été enregistré"), ({"montant": "0"}, "supérieur à 0"),
                           ({"montant": "-5"}, "écran complet"), ({"libelle": " "}, "ce que vous avez acheté"), ({"date_paiement": ""}, "le jour du paiement"),
                           ({"ligne_budget_id": ""}, "Choisissez le poste"), ({"subvention_id": "0"}, "Choisissez le financement")):
        page = _lire(direction.post("/depenses/enregistrer", data=_achat(sub, fournisseur="Chez Lulu", **change)), 400)
        assert raison in page and 'value="Chez Lulu"' in page, change
    assert _depenses(app, sub) == []


def test_deja_notee_previent_sans_bloquer(app, direction, sub):
    direction.post("/depenses/enregistrer", data=_achat(sub, fournisseur="Papeterie " + sub["suf"]))
    achat = _achat(sub, fournisseur="papeterie " + sub["suf"], libelle="Ramettes " + sub["suf"])
    assert "Déjà notée" in _lire(direction.post("/depenses/relire", data=achat, headers={"X-Appel": "1"}))
    assert direction.post("/depenses/enregistrer", data=achat).status_code == 302
    assert len(_depenses(app, sub)) == 2


def test_la_facture_se_joint_maintenant_ou_plus_tard(app, direction, sub):
    faux = _achat(sub, facture=(io.BytesIO(b"x"), "virus.exe"))
    assert "pas accepté" in _lire(direction.post("/depenses/enregistrer", data=faux, content_type="multipart/form-data"), 400)
    assert _depenses(app, sub) == []
    direction.post("/depenses/enregistrer", data=_achat(sub, facture=(io.BytesIO(b"%PDF-1.4 x"), "facture mai.pdf")), content_type="multipart/form-data")
    direction.post("/depenses/enregistrer", data=_achat(sub, libelle="Sans " + sub["suf"]))
    avec, sans = (d[0] for d in _depenses(app, sub))
    page = _lire(direction.get(f"/depenses/{avec}/resume"))
    assert "facture_mai.pdf" in page and "Il manque la facture" not in page
    liste = _lire(direction.get(f"/depenses?subvention_id={sub['id']}&filtre=sans_facture"))
    assert "Sans " + sub["suf"] in liste and "Encre " + sub["suf"] not in liste
    page = _lire(direction.post(f"/depenses/{sans}/facture", data={"facture": (io.BytesIO(b"x"), "ticket.jpg")},
                                content_type="multipart/form-data", follow_redirects=True))
    assert "Facture jointe." in page and "ticket.jpg" in page


# -------------------------------------------------------- retrouver une dépense

def test_la_liste_se_cherche_par_mot_et_par_montant(app, direction, sub):
    direction.post("/depenses/enregistrer", data=_achat(sub, montant="87,40", libelle="Éponges " + sub["suf"], fournisseur="Droguerie"))
    direction.post("/depenses/enregistrer", data=_achat(sub, montant="12", libelle="Stylos " + sub["suf"]))
    for q, vue, absente in (("eponges " + sub["suf"], "Éponges", "Stylos"), ("droguerie " + sub["suf"], "Éponges", "Stylos"), ("87,40", "Éponges", "Stylos")):
        page = _lire(direction.get("/depenses/chercher", query_string={"q": q, "annee": ANNEE}))
        assert f"{vue} {sub['suf']}" in page and f"{absente} {sub['suf']}" not in page, q
    page = _lire(direction.get(f"/depenses?subvention_id={sub['id']}"))
    assert "2 dépenses, 99,40 €" in page and "Payées par" in page and 'name="subvention_id"' in page
    # Sans poste (fonds propres seuls), elle se range à sa date au lieu de disparaître.
    from app.extensions import db
    from app.models import Depense, DepenseAffectation
    with app.app_context():
        db.session.add(Depense(libelle="Orpheline " + sub["suf"], montant=9, date_paiement=date.today(), affectations=[
            DepenseAffectation(source_type="fonds_propres", libelle_source="Fonds propres", montant=9)]))
        db.session.commit()
    assert "Orpheline " + sub["suf"] in _lire(direction.get("/depenses/chercher", query_string={"q": sub["suf"], "annee": ANNEE}))
    assert "Orpheline " + sub["suf"] not in _lire(direction.get("/depenses/chercher", query_string={"q": sub["suf"], "annee": ANNEE - 1}))
    assert "Aucune dépense ne correspond" in _lire(direction.get("/depenses/chercher?q=introuvablexyz"))


def test_une_depense_mal_partagee_dit_quoi_faire(app, direction, sub):
    from app.extensions import db
    from app.models import Depense, DepenseAffectation
    with app.app_context():
        d = Depense(ligne_budget_id=sub["materiel"], libelle="Écran " + sub["suf"], montant=400, affectations=[
            DepenseAffectation(source_type="subvention", subvention_id=sub["id"], ligne_budget_id=sub["materiel"], montant=250)])
        z = Depense(ligne_budget_id=sub["materiel"], libelle="Zéro " + sub["suf"], montant=0)
        db.session.add_all([d, z])
        db.session.commit()
        ids = d.id, z.id
    page = _lire(direction.get(f"/depenses?subvention_id={sub['id']}&filtre=a_verifier&i={ids[0]}"))
    assert "Partage incomplet" in page and "Montant à vérifier" in page and "150 € ne sont payés par personne" in page
    assert "Le montant est à 0 €" in _lire(direction.get(f"/depenses/{ids[1]}/resume"))


# --------------------------------------------------------------- justificatif

def _atelier(app, sub, venus):
    from app.extensions import db
    from app.models import AtelierActivite, Participant, PresenceActivite, SessionActivite, SubventionAtelier
    with app.app_context():
        a = AtelierActivite(nom=f"Atelier {sub['suf']}", secteur="Numérique", type_atelier="COLLECTIF")
        db.session.add(a)
        db.session.flush()
        jour = date(ANNEE, 1, 1)
        s = SessionActivite(atelier_id=a.id, secteur="Numérique", session_type="COLLECTIF", date_session=jour, heure_debut="10:00", heure_fin="11:00", statut="realisee")
        db.session.add_all([s, SubventionAtelier(subvention_id=sub["id"], atelier_id=a.id, poids_pct=100)])
        db.session.flush()
        for i in range(venus):
            p = Participant(nom=f"SECRET{sub['suf']}", prenom=f"P{i}", genre="Femme" if i % 2 else "Homme", date_naissance=date(1950, 1, 1), created_secteur="Numérique")
            db.session.add(p)
            db.session.flush()
            db.session.add(PresenceActivite(session_id=s.id, participant_id=p.id))
        db.session.commit()
        return a.id


def test_le_justificatif_compte_sans_nommer(app, direction, sub):
    _atelier(app, sub, 6)
    direction.post("/depenses/enregistrer", data=_achat(sub))
    url = f"/subvention/{sub['id']}/justificatif"
    page = _lire(direction.get(url))
    assert "SECRET" not in page and "Avec 3 000 €, le centre a tenu 1 séance pour 6 habitants." in page
    assert "Il en manque 1 sur 1" in page and "3 femmes ou filles, 3 hommes ou garçons." in page
    feuille = page.split('class="ni-feuille"')[1]
    assert 'data-ni-bloc="depenses" hidden' in feuille and 'data-ni-bloc="publics">' in feuille
    r = direction.post(f"/financements/{sub['id']}/mot", data={"mot": "Merci à vous.", "b": ["argent", "depenses"]})
    page = _lire(direction.get(r.headers["Location"]))
    feuille = page.split('class="ni-feuille"')[1]
    assert "Merci à vous." in feuille and 'data-ni-bloc="publics" hidden' in feuille and 'data-ni-bloc="depenses">' in feuille
    # Le mot reste là la fois suivante.
    assert "Merci à vous." in _lire(direction.get(url))


def test_sous_cinq_personnes_pas_d_age(app, direction, sub):
    _atelier(app, sub, 3)
    page = _lire(direction.get(f"/subvention/{sub['id']}/justificatif"))
    assert "Moins de cinq personnes" in page and "60 ans et plus" not in page and "hommes ou garçons" not in page


# --------------------------------------------------------------------- projet

@pytest.fixture
def projet(app, sub):
    from app.extensions import db
    from app.models import Projet, ProjetJalon, SubventionProjet
    with app.app_context():
        p = Projet(nom=f"Projet {sub['suf']}", secteur="Numérique", description="Que chacun se débrouille.")
        db.session.add(p)
        db.session.flush()
        db.session.add_all([SubventionProjet(projet_id=p.id, subvention_id=sub["id"]),
                            ProjetJalon(projet_id=p.id, libelle="Réserver la salle", date_echeance=date.today() - timedelta(days=3)),
                            ProjetJalon(projet_id=p.id, libelle="Imprimer les affiches")])
        db.session.commit()
        return p.id


def test_un_projet_sur_une_page(app, direction, sub, projet):
    from app.extensions import db
    from app.models import Projet, ProjetJalon
    page = _lire(direction.get(f"/projets/{projet}"))
    assert "Que chacun se débrouille." in page and "Réserver la salle" in page and "En retard" in page and "Reste 3 000 €" in page
    assert f"Projet {sub['suf']}" in _lire(direction.get("/projets"))
    with app.app_context():
        jalon = ProjetJalon.query.filter_by(projet_id=projet, libelle="Réserver la salle").one().id
    for _ in range(2):  # le deuxième appui ne rouvre pas l'étape
        page = _lire(direction.post(f"/projets/{projet}/etape-faite", data={"jalon_id": jalon}, follow_redirects=True))
    assert "« Réserver la salle » : c'est fait." in page and "Imprimer les affiches" in page
    assert direction.post(f"/projets/{projet}/etape-faite", data={"jalon_id": 0}).status_code == 404
    for _ in range(2):
        page = _lire(direction.post(f"/projets/{projet}/note", data={"contenu": "Belle affluence."}, follow_redirects=True))
    assert "Belle affluence." in page
    direction.post(f"/projets/{projet}/note", data={"contenu": "  "})
    direction.post(f"/projets/{projet}/synthese?year={ANNEE}", data={"action": "add_project_action", "titre": "Portes ouvertes", "date_debut": HIER})
    assert "Portes ouvertes" in _lire(direction.get(f"/projets/{projet}"))
    with app.app_context():
        assert len(db.session.get(Projet, projet).journal_entries) == 1


# ----------------------------------------------------- droits et retours

def test_chacun_ne_voit_que_son_secteur(app, sub, projet):
    from app.models import Depense
    familles = _essayer(app, "responsable_secteur", "Familles")[0]
    assert sub["nom"] not in _lire(familles.get("/subventions"))
    assert "Familles " + sub["suf"] not in _lire(familles.get("/depense/nouvelle"))
    assert familles.post("/depenses/enregistrer", data=_achat(sub)).status_code == 400
    for url in (f"/subvention/{sub['id']}/pilotage", f"/subvention/{sub['id']}/justificatif", f"/projets/{projet}", f"/projets?p={projet}",
                f"/depenses?subvention_id={sub['id']}"):
        assert familles.get(url).status_code in (302, 403), url
    for url in (f"/financements/{sub['id']}/versement", f"/financements/{sub['id']}/reponse", f"/financements/{sub['id']}/terminer",
                f"/financements/{sub['id']}/reconduire", f"/financements/{sub['id']}/mot", f"/projets/{projet}/note", f"/projets/{projet}/etape-faite"):
        assert familles.post(url).status_code in (302, 403), url
    with app.app_context():
        assert Depense.query.filter(Depense.libelle.contains(sub["suf"])).count() == 0
        from app.extensions import db
        from app.models import Subvention
        assert db.session.get(Subvention, sub["id"]).statut_cycle == "accordee"


def test_lire_sans_pouvoir_modifier(app, sub, projet):
    client = _client_droits(app, "dashboard:view", "subventions:view", "depenses:view", "projets:view", "scope:all_secteurs")
    page = _lire(client.get(f"/subvention/{sub['id']}/pilotage")).split('class="ni-page', 1)[1]
    assert "Noter" not in page and "Reconduire" not in page and "Ajouter une dépense" not in page
    page = _lire(client.get(f"/projets/{projet}")).split('class="ni-page', 1)[1]
    assert "C'est fait" not in page and "Garder" not in page and "Dupliquer" not in page
    page = _lire(client.get(f"/subvention/{sub['id']}/justificatif?choisi=1&b=depenses")).split('class="ni-page', 1)[1]
    assert "Garder ce mot" not in page and 'data-ni-bloc="argent" hidden' in page
    for url in (f"/financements/{sub['id']}/versement", "/depenses/enregistrer", "/depenses/relire", f"/projets/{projet}/note"):
        assert client.post(url, data=_achat(sub)).status_code in (302, 403), url
    assert _depenses(app, sub) == []


def test_l_ecran_complet_reste_ouvert_et_on_y_reste(app, direction, sub, projet):
    for url, signe in (("/subventions", "creer-subvention"), (f"/subvention/{sub['id']}/pilotage", 'id="postes"'), ("/depenses", "expenses-toolbar"),
                       ("/depense/nouvelle", "ligneSelect"), (f"/projets/{projet}", "Supprimer"), ("/projets", "Voir le projet")):
        assert signe in _lire(direction.get(url + "?vue=complete")) and "ni-finances" not in _lire(direction.get(url + "?vue=complete")), url
        assert "ni-finances" in _lire(direction.get(url)), url
    r = direction.post(f"/projets/{projet}", data={"action": "update", "nom": f"Projet {sub['suf']}", "secteur": "Numérique"},
                       headers={"Referer": f"http://localhost/projets/{projet}?vue=complete"})
    assert "vue=complete" in r.headers["Location"]
    # Archives : l'écran complet, qui sait les montrer.
    assert "ni-finances" not in _lire(direction.get("/subventions?archives=1"))


# ------------------------------------------------------------------ migration

def test_la_migration_garde_les_dossiers_et_se_rejoue():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    spec = importlib.util.spec_from_file_location("migration_versements", RACINE / "migrations/versions/d8e3a6b1f4c7_versements_dates.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    with sa.create_engine("sqlite://").begin() as c, Operations.context(MigrationContext.configure(c)):
        m.upgrade()  # base sans les tables : ne plante pas
        c.execute(sa.text("CREATE TABLE user (id INTEGER PRIMARY KEY)"))
        c.execute(sa.text("CREATE TABLE subvention (id INTEGER PRIMARY KEY, montant_recu FLOAT)"))
        c.execute(sa.text("INSERT INTO subvention VALUES (1, 1200)"))
        m.upgrade()
        m.upgrade()
        assert c.execute(sa.text("SELECT montant_recu, mot_financeur FROM subvention")).one() == (1200, None)
        assert c.execute(sa.text("SELECT COUNT(*) FROM subvention_versement")).scalar() == 0
