"""Montant d'une dépense : ce qui est tapé est ce qui est compté.

Relecture de décembre 2026, trois scénarios rejoués à l'identique :

- « 12o » ou « 1.255,50 » s'enregistraient à 0,00 € avec le message « La
  dépense a bien été enregistrée » ;
- une dépense ramenée de 40 à 10 € engageait toujours 40 € sur la ligne
  budgétaire, donc dans le bilan du financeur ;
- « -500 » passait sans un mot, faute de frappe comme avoir.
"""
import re
import uuid

import pytest

from app.utils.montants import MontantIllisible, lire_montant_strict

LISIBLES = [
    ("155", 155.0), ("155,5", 155.5), ("155.50", 155.5), ("155,", 155.0), (",5", 0.5), ("0", 0.0), ("-0", 0.0),
    ("1 255,50 €", 1255.5), ("1\u00a0255,50", 1255.5), ("1\u202f255,50", 1255.5),
    ("1.255,50", 1255.5), ("1,255.50", 1255.5), ("12.345,6", 12345.6), ("100.000,00", 100000.0), ("0,005", 0.01),
    ("-500", -500.0), ("\u2212500", -500.0), ("-1.255,50", -1255.5), ("+12", 12.0), ("€12", 12.0), ("12€50", 12.5),
    ("12.3456", 12.35), ("1000000", 1000000.0),
]
ILLISIBLES = [
    "", "   ", None, "12o", "abc", "nan", "inf", "1e3", "12,5,3", "1.25,50", "1.2.3", "--5", "5-", "12€5", "1€2€3", "1.005",
    "1.255", "12,345", "-1.255", "1000000,01", "1.000.001", "9" * 40, "\u0661\u0662",
]


@pytest.mark.parametrize("brut, attendu", LISIBLES)
def test_montants_lisibles(brut, attendu):
    assert lire_montant_strict(brut) == attendu


@pytest.mark.parametrize("brut", ILLISIBLES)
def test_montants_refuses_jamais_zero(brut):
    with pytest.raises(MontantIllisible):
        lire_montant_strict(brut)


def test_montant_ambigu_propose_les_deux_lectures():
    with pytest.raises(MontantIllisible, match="écrivez 1255 ou 1,26"):
        lire_montant_strict("1.255")


# ---------------------------------------------------------------------------
# Écrans
# ---------------------------------------------------------------------------

@pytest.fixture()
def budget(app):
    """Un projet, une subvention et trois lignes de charge de 1 000 €."""
    suf = uuid.uuid4().hex[:6]
    with app.app_context():
        from app.extensions import db
        from app.models import LigneBudget, Projet, Subvention, SubventionProjet

        projet = Projet(nom=f"Projet {suf}", secteur="Numérique")
        sub = Subvention(nom=f"CAF {suf}", secteur="Numérique", annee_exercice=2026)
        db.session.add_all([projet, sub])
        db.session.flush()
        db.session.add(SubventionProjet(projet_id=projet.id, subvention_id=sub.id))
        lignes = [LigneBudget(subvention_id=sub.id, nature="charge", compte="60", libelle=f"L{i} {suf}",
                              montant_base=1000, montant_reel=1000) for i in range(3)]
        db.session.add_all(lignes)
        db.session.commit()
        yield {"suf": suf, "sub": sub.id, "lignes": [l.id for l in lignes], "projet": projet.id}


def _creer(client, budget, montant, **extra):
    donnees = {"subvention_id": budget["sub"], "ligne_budget_id": budget["lignes"][0],
               "libelle": f"Dep {uuid.uuid4().hex[:8]}", "montant": montant, **extra}
    r = client.post("/depense/nouvelle", data=donnees)
    trouve = re.search(r"/depense/(\d+)/edit", r.headers.get("Location", ""))
    return int(trouve.group(1)) if trouve else None, donnees["libelle"]


def _corriger(client, depense_id, montant, **extra):
    return client.post(f"/depense/{depense_id}/edit", data={
        "action": "update", "libelle": "Corrigée", "montant": montant, "type_depense": "Prestations", **extra})


def _etat(app, depense_id):
    with app.app_context():
        from app.extensions import db
        from app.models import Depense
        dep = db.session.get(Depense, depense_id)
        return {"montant": dep.montant, "libelle": dep.libelle, "statut": dep.statut_affectation,
                "parts": {a.ligne_budget_id: a.montant for a in dep.affectations},
                "ids": {a.ligne_budget_id: a.id for a in dep.affectations}}


def _engage(app, ligne_id):
    with app.app_context():
        from app.extensions import db
        from app.models import LigneBudget
        return db.session.get(LigneBudget, ligne_id).engage


def _nombre(app, libelle):
    with app.app_context():
        from app.models import Depense
        return Depense.query.filter_by(libelle=libelle).count()


def _messages(client):
    with client.session_transaction() as s:
        return " | ".join(m for _c, m in s.pop("_flashes", []))


@pytest.mark.parametrize("saisie", ["12o", "abc", "", "1.255", "nan"])
def test_creation_refuse_un_montant_illisible(app, admin_client, budget, saisie):
    ident, libelle = _creer(admin_client, budget, saisie)
    assert ident is None
    assert _nombre(app, libelle) == 0
    message = _messages(admin_client)
    assert "Rien n'a été enregistré" in message and "bien été enregistrée" not in message


def test_creation_lit_le_point_des_milliers(app, admin_client, budget):
    ident, _ = _creer(admin_client, budget, "1.255,50")
    assert _etat(app, ident)["montant"] == 1255.5


def test_avoir_demande_confirmation(app, admin_client, budget):
    ident, libelle = _creer(admin_client, budget, "-50")
    assert ident is None and _nombre(app, libelle) == 0
    assert "avoir" in _messages(admin_client)

    _creer(admin_client, budget, "80")
    ident, _ = _creer(admin_client, budget, "-50", avoir_confirme="1")
    assert _etat(app, ident)["montant"] == -50.0
    # L'avoir rend bien son argent à la ligne.
    assert _engage(app, budget["lignes"][0]) == 30.0

    # Corriger le libellé d'un avoir ne redemande pas la confirmation.
    _corriger(admin_client, ident, "-50")
    assert _etat(app, ident)["libelle"] == "Corrigée"


def test_part_illisible_ne_bascule_pas_sur_la_ligne_de_depart(app, admin_client, budget):
    ident, libelle = _creer(admin_client, budget, "100", **{
        "aff_source_type[]": "subvention", "aff_ligne_budget_id[]": budget["lignes"][1], "aff_montant[]": "6o"})
    assert ident is None and _nombre(app, libelle) == 0


def test_avoir_reparti_a_la_creation_refuse_clairement(app, admin_client, budget):
    ident, libelle = _creer(admin_client, budget, "-100", avoir_confirme="1", **{
        "aff_source_type[]": "subvention", "aff_ligne_budget_id[]": budget["lignes"][1], "aff_montant[]": "-60"})
    assert ident is None and _nombre(app, libelle) == 0
    assert "un avoir par financeur" in _messages(admin_client)


def test_valeur_inventaire_illisible_refusee_avant_la_depense(app, admin_client, budget):
    ident, libelle = _creer(admin_client, budget, "100", create_inventory="1", inv_valeur_unitaire="1oo")
    assert ident is None and _nombre(app, libelle) == 0


@pytest.mark.parametrize("nouveau", [10.0, 75.5, 40.0])
def test_correction_la_ligne_unique_suit(app, admin_client, budget, nouveau):
    ident, _ = _creer(admin_client, budget, "40")
    _corriger(admin_client, ident, str(nouveau))
    etat = _etat(app, ident)
    assert etat["montant"] == nouveau and etat["statut"] == "ok"
    assert etat["parts"] == {budget["lignes"][0]: nouveau}
    assert _engage(app, budget["lignes"][0]) == nouveau


def test_correction_illisible_ne_change_rien(app, admin_client, budget):
    ident, libelle = _creer(admin_client, budget, "40")
    _corriger(admin_client, ident, "4o")
    assert _etat(app, ident)["montant"] == 40.0 and _etat(app, ident)["libelle"] == libelle


def test_correction_signale_un_budget_depasse(app, admin_client, budget):
    ident, _ = _creer(admin_client, budget, "40")
    _messages(admin_client)
    _corriger(admin_client, ident, "1100")
    assert _etat(app, ident)["parts"] == {budget["lignes"][0]: 1100.0}
    assert "dépasse maintenant son budget de 100.00" in _messages(admin_client)


def test_enregistrer_repare_une_repartition_restee_a_l_ancien_montant(app, admin_client, budget):
    """Les dépenses déjà faussées par l'ancien défaut : les rouvrir et
    enregistrer suffit à remettre la ligne budgétaire d'aplomb."""
    ident, _ = _creer(admin_client, budget, "40")
    with app.app_context():
        from app.extensions import db
        from app.models import Depense
        db.session.get(Depense, ident).montant = 10.0
        db.session.commit()
    assert _etat(app, ident)["statut"] == "depassement"
    _corriger(admin_client, ident, "10")
    assert _etat(app, ident)["statut"] == "ok" and _engage(app, budget["lignes"][0]) == 10.0


def test_part_laissee_incomplete_n_est_pas_gonflee(app, admin_client, budget):
    ident, _ = _creer(admin_client, budget, "100", **{
        "aff_source_type[]": "subvention", "aff_ligne_budget_id[]": budget["lignes"][0], "aff_montant[]": "60"})
    _corriger(admin_client, ident, "120")
    assert _etat(app, ident)["parts"] == {budget["lignes"][0]: 60.0}
    _corriger(admin_client, ident, "50")
    assert _etat(app, ident)["parts"] == {budget["lignes"][0]: 50.0}


# --- Plusieurs financeurs : on demande ------------------------------------

@pytest.fixture()
def partagee(admin_client, budget):
    a, b, _c = budget["lignes"]
    ident, _ = _creer(admin_client, budget, "100", **{
        "aff_source_type[]": ["subvention", "subvention"], "aff_ligne_budget_id[]": [a, b],
        "aff_montant[]": ["70", "30"]})
    return ident, a, b


def test_plusieurs_lignes_rien_n_est_ecrit_avant_la_reponse(app, admin_client, partagee):
    ident, a, b = partagee
    r = _corriger(admin_client, ident, "50")
    page = r.get_data(as_text=True)
    assert r.status_code == 200 and "Répartir le nouveau montant" in page
    assert 'value="35.00"' in page and 'value="15.00"' in page  # au prorata
    etat = _etat(app, ident)
    assert etat["montant"] == 100.0 and etat["parts"] == {a: 70.0, b: 30.0} and etat["libelle"] != "Corrigée"


def test_plusieurs_lignes_reponse_appliquee(app, admin_client, partagee):
    ident, a, b = partagee
    ids = _etat(app, ident)["ids"]
    r = _corriger(admin_client, ident, "50", repartition_confirmee="1",
                  **{f"part_{ids[a]}": "20", f"part_{ids[b]}": "30,00"})
    assert r.status_code == 302
    etat = _etat(app, ident)
    assert etat["montant"] == 50.0 and etat["parts"] == {a: 20.0, b: 30.0} and etat["statut"] == "ok"
    assert etat["libelle"] == "Corrigée"
    assert _engage(app, a) == 20.0 and _engage(app, b) == 30.0


@pytest.mark.parametrize("pa, pb, attendu", [
    ("30", "30", "de trop"), ("2o", "30", "lisible"), ("-5", "30", "négative"), ("0", "0", "au moins une part")])
def test_plusieurs_lignes_reponse_impossible_redemandee(app, admin_client, partagee, pa, pb, attendu):
    ident, a, b = partagee
    ids = _etat(app, ident)["ids"]
    r = _corriger(admin_client, ident, "50", repartition_confirmee="1",
                  **{f"part_{ids[a]}": pa, f"part_{ids[b]}": pb})
    page = r.get_data(as_text=True)
    assert r.status_code == 200 and attendu in page
    assert f'value="{pa}"' in page  # la saisie n'est pas perdue
    assert _etat(app, ident)["montant"] == 100.0


def test_plusieurs_lignes_zero_retire_la_ligne(app, admin_client, partagee):
    ident, a, b = partagee
    ids = _etat(app, ident)["ids"]
    _corriger(admin_client, ident, "70", repartition_confirmee="1", **{f"part_{ids[a]}": "70", f"part_{ids[b]}": "0"})
    assert _etat(app, ident)["parts"] == {a: 70.0}
    assert _engage(app, b) == 0.0


def test_plusieurs_lignes_budget_insuffisant(app, admin_client, partagee):
    ident, a, b = partagee
    ids = _etat(app, ident)["ids"]
    r = _corriger(admin_client, ident, "1500", repartition_confirmee="1",
                  **{f"part_{ids[a]}": "1200", f"part_{ids[b]}": "300"})
    assert "Budget insuffisant" in r.get_data(as_text=True)
    assert _etat(app, ident)["montant"] == 100.0


def test_plusieurs_lignes_montant_inchange_on_ne_demande_rien(app, admin_client, partagee):
    ident, _a, _b = partagee
    assert _corriger(admin_client, ident, "100").status_code == 302
    assert _etat(app, ident)["libelle"] == "Corrigée"


def test_prorata_tombe_juste_au_centime(app, admin_client, budget):
    a, b, c = budget["lignes"]
    ident, _ = _creer(admin_client, budget, "99", **{
        "aff_source_type[]": ["subvention"] * 3, "aff_ligne_budget_id[]": [a, b, c], "aff_montant[]": ["33"] * 3})
    with app.app_context():
        from app.extensions import db
        from app.models import Depense
        from app.services.depenses import proposer_repartition
        parts = proposer_repartition(db.session.get(Depense, ident), 100.0)
    assert round(sum(parts.values()), 2) == 100.0
    assert sorted(parts.values()) == [33.33, 33.33, 33.34]


# --- Les autres portes d'entrée ---------------------------------------------

def test_depense_rapide_du_projet(app, admin_client, budget):
    url = f"/projets/{budget['projet']}/finance/action"
    with app.test_request_context():
        from flask import url_for
        url = url_for("projets.projet_finance_action", projet_id=budget["projet"])
    libelle = f"Rapide {budget['suf']}"
    base = {"action": "quick_depense", "ligne_budget_id": budget["lignes"][0], "libelle": libelle, "year": 2026}
    admin_client.post(url, data={**base, "montant": "12o"})
    admin_client.post(url, data={**base, "montant": "-12"})
    assert _nombre(app, libelle) == 0
    admin_client.post(url, data={**base, "montant": "1.200,50"})
    assert _nombre(app, libelle) == 1
    assert _engage(app, budget["lignes"][0]) == 1200.5


def test_finance_simple_refuse_une_part_illisible(app, admin_client, budget):
    libelle = f"Simple {budget['suf']}"
    base = {"libelle": libelle, "montant": "100", "secteur": "Numérique", "year": 2026, "auto_complete_reste": "1",
            "ligne_budget_id[]": [budget["lignes"][0], budget["lignes"][1]]}
    url = "/finance/simple?secteur=Numérique&year=2026"
    for part in ("6o", "-60"):
        admin_client.post(url, data={**base, "montant_affecte[]": ["40", part]})
        assert _nombre(app, libelle) == 0
    admin_client.post(url, data={**base, "montant_affecte[]": ["40", "60"]})
    assert _nombre(app, libelle) == 1
