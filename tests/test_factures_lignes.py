"""Factures d'achat : de la ligne saisie à la dépense, sans zéro ni page en panne.

Module resté sans aucun test jusqu'en décembre 2026. Deux défauts y dormaient :
la page d'une facture tombait en erreur dès sa première ligne (donc plus de
validation possible), et un montant négatif ou illisible devenait 0 €.
"""
import re
import uuid

import pytest


@pytest.fixture()
def facture(app, admin_client):
    """Une facture en brouillon, créée par l'écran, et une ligne de budget."""
    suf = uuid.uuid4().hex[:8]
    with app.app_context():
        from app.extensions import db
        from app.models import LigneBudget, Subvention
        sub = Subvention(nom=f"CAF {suf}", secteur="Numérique", annee_exercice=2026)
        db.session.add(sub)
        db.session.flush()
        ligne = LigneBudget(subvention_id=sub.id, nature="charge", compte="60", libelle=f"Matériel {suf}",
                            montant_base=5000, montant_reel=5000)
        db.session.add(ligne)
        db.session.commit()
        ids = sub.id, ligne.id
    r = admin_client.post("/factures/nouvelle", data={
        "secteur_principal": "Numérique", "fournisseur": f"Fournisseur {suf}", "reference_facture": f"F-{suf}",
        "date_facture": "2026-03-12"})
    url = re.search(r"/factures/\d+", r.headers["Location"]).group(0)
    return {"url": url, "id": int(url.rsplit("/", 1)[1]), "sub": ids[0], "ligne": ids[1], "suf": suf}


def _ajouter(client, facture, **champs):
    donnees = {"action": "add_line", "financement_type": "subvention", "subvention_id": facture["sub"],
               "ligne_budget_id": facture["ligne"], "libelle": f"Article {facture['suf']}", "quantite": "1", **champs}
    return client.post(facture["url"], data=donnees)


def _lignes(app, facture):
    with app.app_context():
        from app.models import FactureLigne
        return [(l.quantite, l.prix_unitaire, l.montant_ligne)
                for l in FactureLigne.query.filter_by(facture_id=facture["id"]).order_by(FactureLigne.id)]


def _depenses(app, facture):
    with app.app_context():
        from app.models import Depense
        return [(d.montant, d.ligne_budget_id, d.fournisseur)
                for d in Depense.query.filter_by(reference_piece=f"F-{facture['suf']}").order_by(Depense.id)]


def _messages(client):
    with client.session_transaction() as s:
        return " | ".join(m for _c, m in s.pop("_flashes", []))


# ---------------------------------------------------------------------------
# La page de la facture
# ---------------------------------------------------------------------------

def test_de_la_ligne_a_la_depense_et_a_l_inventaire(app, admin_client, facture):
    """Le parcours complet. La page tombait en erreur 500 dès la première ligne."""
    _ajouter(admin_client, facture, quantite="2", prix_unitaire="12,50")
    page = admin_client.get(facture["url"])
    assert page.status_code == 200
    texte = page.get_data(as_text=True)
    assert f"CAF {facture['suf']}" in texte and f"60 · Matériel {facture['suf']}" in texte and "25.00 €" in texte

    admin_client.post(f"{facture['url']}/validate")
    assert _depenses(app, facture) == [(25.0, facture["ligne"], f"Fournisseur {facture['suf']}")]
    assert admin_client.get(facture["url"]).status_code == 200  # validée, avec ses lignes

    with app.app_context():
        from app.models import FactureLigne
        ligne_id = FactureLigne.query.filter_by(facture_id=facture["id"]).one().id
    r = admin_client.post(f"/inventaire/from_facture_ligne/{ligne_id}")
    assert r.status_code == 302 and admin_client.get(r.headers["Location"]).status_code == 200


@pytest.mark.parametrize("financement", ["fonds_propres", "don", "autre"])
def test_page_lisible_sans_subvention(app, admin_client, facture, financement):
    _ajouter(admin_client, facture, financement_type=financement, subvention_id="", ligne_budget_id="",
             montant_ligne="10")
    page = admin_client.get(facture["url"])
    assert page.status_code == 200 and "Hors subvention" in page.get_data(as_text=True)


# ---------------------------------------------------------------------------
# Les montants
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("champs, attendu", [
    ({"montant_ligne": "1.255,50"}, (1, 0.0, 1255.5)),
    ({"montant_ligne": "1 255,50 €"}, (1, 0.0, 1255.5)),
    ({"quantite": "3", "prix_unitaire": "1.255,50"}, (3, 1255.5, 3766.5)),
    ({"quantite": "3", "prix_unitaire": "10", "montant_ligne": "0"}, (3, 10.0, 30.0)),
    ({"quantite": "3", "prix_unitaire": "0,1"}, (3, 0.1, 0.3)),
    ({"quantite": "2", "prix_unitaire": "10", "montant_ligne": "18"}, (2, 10.0, 18.0)),  # remise comprise
])
def test_montants_lus(app, admin_client, facture, champs, attendu):
    _ajouter(admin_client, facture, **champs)
    assert _lignes(app, facture) == [attendu]


@pytest.mark.parametrize("champs, message", [
    ({"montant_ligne": "12o"}, "pas lisible"),
    ({"montant_ligne": "1.255"}, "deux façons"),
    ({"prix_unitaire": "12o"}, "pas lisible"),
    ({"prix_unitaire": "12o", "montant_ligne": "50"}, "pas lisible"),
    ({}, "Indiquez le montant"),
    ({"montant_ligne": "0", "prix_unitaire": "0"}, "Indiquez le montant"),
    ({"prix_unitaire": "-5"}, "ne peut pas être négatif"),
    ({"quantite": "500", "prix_unitaire": "9000"}, "million"),
    ({"quantite": "0", "montant_ligne": "5"}, "quantité"),
    ({"quantite": "deux", "montant_ligne": "5"}, "quantité"),
    ({"quantite": "2,5", "montant_ligne": "5"}, "quantité"),
])
def test_refus_sans_rien_enregistrer(app, admin_client, facture, champs, message):
    r = _ajouter(admin_client, facture, **champs)
    assert r.status_code == 302 and _lignes(app, facture) == []
    recu = _messages(admin_client)
    assert message in recu and "La ligne n'a pas été ajoutée" in recu


def test_un_refus_ne_cree_pas_l_enveloppe_hors_subvention(app, admin_client):
    secteur = f"Secteur {uuid.uuid4().hex[:8]}"
    r = admin_client.post("/factures/nouvelle", data={"secteur_principal": secteur})
    admin_client.post(r.headers["Location"], data={
        "action": "add_line", "financement_type": "don", "libelle": "X", "montant_ligne": "12o"})
    with app.app_context():
        from app.models import Subvention
        assert Subvention.query.filter_by(secteur=secteur).count() == 0


def test_remise_negative_a_confirmer_puis_comptee(app, admin_client, facture):
    """« -50 » était remplacé en silence par quantité × prix, donc 0 €."""
    _ajouter(admin_client, facture, montant_ligne="-50")
    assert _lignes(app, facture) == [] and "négatif" in _messages(admin_client)
    _ajouter(admin_client, facture, montant_ligne="200")
    _ajouter(admin_client, facture, montant_ligne="-50", avoir_confirme="1")
    assert "Total <strong>150.00 €" in admin_client.get(facture["url"]).get_data(as_text=True)
    admin_client.post(f"{facture['url']}/validate")
    assert [m for m, *_ in _depenses(app, facture)] == [200.0, -50.0]


# ---------------------------------------------------------------------------
# La validation
# ---------------------------------------------------------------------------

def test_ancienne_ligne_a_zero_bloque_la_validation_puis_se_remplace(app, admin_client, facture):
    _ajouter(admin_client, facture, montant_ligne="80")
    with app.app_context():
        from app.extensions import db
        from app.models import FactureLigne
        db.session.add(FactureLigne(facture_id=facture["id"], secteur="Numérique", libelle="Vieille ligne",
                                    subvention_id=facture["sub"], ligne_budget_id=facture["ligne"], montant_ligne=0))
        db.session.commit()
        ancienne = FactureLigne.query.filter_by(facture_id=facture["id"], libelle="Vieille ligne").one().id
    _messages(admin_client)
    admin_client.post(f"{facture['url']}/validate")
    assert "Vieille ligne" in _messages(admin_client) and _depenses(app, facture) == []

    admin_client.post(facture["url"], data={"action": "delete_line", "line_id": ancienne})
    admin_client.post(f"{facture['url']}/validate")
    assert [m for m, *_ in _depenses(app, facture)] == [80.0]


def test_pas_d_ajout_apres_validation(app, admin_client, facture):
    _ajouter(admin_client, facture, montant_ligne="80")
    admin_client.post(f"{facture['url']}/validate")
    _ajouter(admin_client, facture, montant_ligne="20")
    assert len(_lignes(app, facture)) == 1 and "déjà validée" in _messages(admin_client)


# ---------------------------------------------------------------------------
# Voir n'est pas modifier
# ---------------------------------------------------------------------------

def test_consulter_l_inventaire_ne_permet_pas_de_modifier_une_facture(app, admin_client, facture):
    """Le seul droit « Voir l'inventaire » ajoutait et supprimait des lignes."""
    from test_selecteur_ateliers import _client_role
    code = f"lecteur_{facture['suf']}"
    with app.app_context():
        from app.extensions import db
        from app.models import Permission, Role
        role = Role(code=code, label=code)
        role.permissions = Permission.query.filter(
            Permission.code.in_(["inventaire:view", "scope:all_secteurs"])).all()
        assert len(role.permissions) == 2
        db.session.add(role)
        db.session.commit()
    lecteur, _ = _client_role(app, code, "Numérique")
    assert _ajouter(admin_client, facture, montant_ligne="50").status_code == 302
    avant = _lignes(app, facture)
    with app.app_context():
        from app.models import FactureLigne
        ligne = FactureLigne.query.filter_by(facture_id=facture["id"]).one().id

    page = lecteur.get(facture["url"])
    assert page.status_code == 200
    html = page.get_data(as_text=True).split('id="top"')[1]
    assert f"Article {facture['suf']}" in html and "consulter cette facture" in html
    for interdit in ("add_line", "delete_line", "/validate", "Inventaire</button>"):
        assert interdit not in html, interdit
    assert _ajouter(lecteur, facture, montant_ligne="70").status_code == 403
    assert lecteur.post(facture["url"], data={"action": "delete_line", "line_id": ligne}).status_code == 403
    assert _lignes(app, facture) == avant

    # Qui peut modifier garde tous ses boutons.
    html = admin_client.get(facture["url"]).get_data(as_text=True)
    assert all(mot in html for mot in ("add_line", "delete_line", "/validate", "Inventaire</button>"))
