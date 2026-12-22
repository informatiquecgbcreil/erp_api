"""Projet → Finances : les trois ajouts rapides ne transforment plus une somme en 0 €.

« 5.000,00 » (l'écriture des tableurs et des courriers de financeurs) y
devenait 0 €, avec un message de réussite : la subvention disparaissait des
bilans sans que personne ne le voie.
"""
import uuid

import pytest


@pytest.fixture()
def projet(app):
    suf = uuid.uuid4().hex[:8]
    with app.app_context():
        from app.extensions import db
        from app.models import Projet
        objet = Projet(nom=f"Projet {suf}", secteur="Numérique")
        db.session.add(objet)
        db.session.commit()
        return {"id": objet.id, "suf": suf, "nom": f"Ajout {suf}"}


#: action → (champ du nom, onglet de retour, champs d'argent, message de refus)
FORMULAIRES = {
    "quick_charge": ("libelle", "budget", ["montant_previsionnel"], "La charge n'a pas été ajoutée"),
    "quick_produit": ("financeur", "budget", ["montant_demande", "montant_accorde"], "Le produit n'a pas été ajouté"),
    "create_subvention_linked": ("nom", "financements", ["montant_demande", "montant_attribue", "montant_recu"],
                                 "La subvention n'a pas été créée"),
}
CHAMPS = [(action, champ) for action, (_n, _o, champs, _m) in FORMULAIRES.items() for champ in champs]


def _envoyer(client, projet, action, **champs):
    return client.post(f"/projets/{projet['id']}/finance/action",
                       data={"action": action, "year": 2026, FORMULAIRES[action][0]: projet["nom"], **champs})


def _objets(app, projet, action):
    """Les montants enregistrés, un dictionnaire par objet créé."""
    with app.app_context():
        from app.models import ChargeProjet, ProduitProjet, Subvention
        modele = {"quick_charge": ChargeProjet, "quick_produit": ProduitProjet}.get(action, Subvention)
        nom = getattr(modele, FORMULAIRES[action][0])
        return [{champ: getattr(o, champ) for champ in FORMULAIRES[action][2]}
                for o in modele.query.filter(nom == projet["nom"])]


def _messages(client):
    with client.session_transaction() as s:
        return " | ".join(m for _c, m in s.pop("_flashes", []))


@pytest.mark.parametrize("action, champ", CHAMPS)
@pytest.mark.parametrize("saisie, attendu", [("5.000,00", 5000.0), ("5 000,50 €", 5000.5), ("1200", 1200.0)])
def test_montant_enregistre_tel_que_tape(app, admin_client, projet, action, champ, saisie, attendu):
    _envoyer(admin_client, projet, action, **{champ: saisie})
    vides = dict.fromkeys(FORMULAIRES[action][2], 0.0)  # un montant encore inconnu reste permis
    assert _objets(app, projet, action) == [{**vides, champ: attendu}]


@pytest.mark.parametrize("action, champ", CHAMPS)
@pytest.mark.parametrize("saisie, message", [("12o", "pas lisible"), ("5.000", "deux façons")])
def test_montant_illisible_refuse_sans_rien_creer(app, admin_client, projet, action, champ, saisie, message):
    autres = dict.fromkeys(FORMULAIRES[action][2], "100")
    _messages(admin_client)
    r = _envoyer(admin_client, projet, action, **{**autres, champ: saisie})
    assert f"tab={FORMULAIRES[action][1]}" in r.headers["Location"]
    assert _objets(app, projet, action) == []
    recu = _messages(admin_client)
    assert message in recu and FORMULAIRES[action][3] in recu


def test_subvention_liee_et_sa_ligne_produit(app, admin_client, projet):
    """La ligne 74 créée avec la subvention reprend les mêmes sommes."""
    _envoyer(admin_client, projet, "create_subvention_linked", create_product_line="1",
             montant_demande="5.000,00", montant_attribue="4.000,00", montant_recu="2.000,00")
    with app.app_context():
        from app.models import LigneBudget, Subvention, SubventionProjet
        sub = Subvention.query.filter_by(nom=projet["nom"]).one()
        ligne = LigneBudget.query.filter_by(subvention_id=sub.id).one()
        assert (ligne.nature, ligne.compte, ligne.montant_base, ligne.montant_reel) == ("produit", "74", 5000.0, 2000.0)
        assert SubventionProjet.query.filter_by(projet_id=projet["id"], subvention_id=sub.id).count() == 1
    page = admin_client.get(f"/projets/{projet['id']}/finance?year=2026&tab=financements").get_data(as_text=True)
    assert projet["nom"] in page and "5000.00" in page


def test_une_subvention_refusee_ne_laisse_pas_de_ligne(app, admin_client, projet):
    with app.app_context():
        from app.models import LigneBudget
        avant = LigneBudget.query.count()
    _envoyer(admin_client, projet, "create_subvention_linked", create_product_line="1", montant_recu="12o")
    with app.app_context():
        from app.models import LigneBudget
        assert LigneBudget.query.count() == avant


def test_tous_les_champs_d_argent_sont_controles_avant_l_envoi(admin_client, projet):
    """Un futur champ d'argent ajouté à ces formulaires sans contrôle se voit ici."""
    import re
    for onglet, attendus in (("budget", 3), ("financements", 3)):
        page = admin_client.get(f"/projets/{projet['id']}/finance?year=2026&tab={onglet}").get_data(as_text=True)
        champs = re.findall(r'<input[^>]*name="montant_[^>]*>', page)
        assert len(champs) == attendus and all("data-money-input" in c for c in champs)
        assert "js/montants.js" in page
