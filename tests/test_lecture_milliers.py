"""« 5.000 » : cinq mille ou cinq ? Aucun écran ne tranche à la place de celui qui tape.

Un don de 5 000 € noté « 5.000 » s'enregistrait à 5 €, reçu fiscal numéroté
compris ; une subvention, un fond de caisse ou un tarif aussi. Chaque écran
d'argent est rejoué ici : « 5.000 » n'enregistre rien et pose la question,
« 5.000,00 » et « 5000 » valent cinq mille.
"""
import datetime as dt
import re
import uuid

import pytest

from app.utils.montants import MontantAmbigu, MontantIllisible, parse_montant
from test_encaissements import _reservation
from test_montants import _cotisation, _vider
from test_saisies_strictes import GABARITS, _lire

QUESTION = "peut se lire de deux façons"
ANNEE = 2071  # campagne réservée à ces tests


# ---------------------------------------------------------------------------
# La lecture commune
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("brut", ["5.000", "5,000", "1.255", "12.344", "-5.000", " 5.000 € ", "999.999"])
def test_un_texte_a_double_sens_est_refuse(brut):
    with pytest.raises(MontantAmbigu, match=QUESTION):
        parse_montant(brut, 0.0, negatif=True)


@pytest.mark.parametrize("brut, attendu", [
    ("5.000,00", 5000.0), ("5 000", 5000.0), ("1.255.000,5", None), ("0,529", 0.53), ("12,3456", 12.35),
    # Un nombre déjà calculé n'a qu'un sens : un reste dû à trois décimales passe.
    (12.344, 12.34), (5.0, 5.0),
    ("12o", None), ("", None),
])
def test_ce_qui_n_a_qu_un_sens_se_lit(brut, attendu):
    assert parse_montant(brut) == attendu


def test_heures_kilometres_et_taux_de_salaire():
    from app.salaries.salaire import _nombre
    from app.services.espace_salarie import parse_euros
    from app.services.frais_km import parse_taux_millieme
    assert (parse_euros("12,50"), parse_euros("1.065,00 €"), parse_euros("")) == (1250, 106500, 0)
    assert parse_euros("-1,20") == -120
    assert parse_taux_millieme("0,529") == 529  # trois décimales normales pour un €/km
    assert str(_nombre("35", "Les heures")) == "35.0" and _nombre(" ", "Les heures") is None
    for lire in (lambda: parse_euros("1.065"), lambda: _nombre("1.607", "Le total d'heures")):
        with pytest.raises(MontantIllisible, match=QUESTION):
            lire()


# ---------------------------------------------------------------------------
# Chaque écran, de la saisie à la base
# ---------------------------------------------------------------------------

@pytest.fixture()
def suf():
    return uuid.uuid4().hex[:8]


def _creer(app, modele, **valeurs):
    with app.app_context():
        from app import models
        from app.extensions import db
        objet = getattr(models, modele)(**valeurs)
        db.session.add(objet)
        db.session.commit()
        return objet.id


def _don(app, suf):
    return ("/dons/nouveau", {"donateur_nom": f"Don {suf}", "forme_don": "numeraire", "mode_versement": "virement"},
            "montant", ("Don", "montant", {"donateur_nom": f"Don {suf}"}))


def _mouvement(route, champ, type_mouvement):
    def preparer(app, suf):
        return (f"/caisse/{route}", {"commentaire": suf, "motif": f"motif {suf}"}, champ,
                ("CaisseMouvement", "montant", {"type_mouvement": type_mouvement}))
    return preparer


def _versement(app, suf):
    pid, cid = _cotisation(app, 6000.0)
    return (f"/participants/{pid}/cotisation/{cid}/versement", {"mode": "cheque"}, "montant",
            ("Paiement", "montant", {"cotisation_id": cid}))


def _montant_du(app, suf):
    pid, cid = _cotisation(app, 20.0)
    return (f"/participants/{pid}/cotisation/{cid}/montant", {}, "montant_du", ("Cotisation", "montant_du", {"id": cid}))


def _tarif(app, suf):
    return ("/tarifs/ligne", {"annee": ANNEE, "type_tarif": "participation", "commentaire": suf}, "montant",
            ("TarifBareme", "montant", {"commentaire": suf}))


def _bulletin(app, suf):
    bid = _creer(app, "InscriptionAnnuelle", annee_scolaire=ANNEE, nom=f"Milliers {suf}", prenom="Test",
                 date_inscription=dt.date(ANNEE, 9, 10))
    return (f"/inscriptions-annuelles/{bid}/reglement", {"action": "encaisser", "mode": "cheque"}, "montant",
            ("Encaissement", "montant", {"inscription_annuelle_id": bid}))


def _location(app, suf):
    rid = _reservation(app)
    return (f"/salles/reservation/{rid}/encaissement", {"mode": "cheque"}, "montant",
            ("Encaissement", "montant", {"reservation_id": rid}))


def _a_qualifier(app, suf):
    eid = _creer(app, "Encaissement", montant=5000.0, mode="inconnu", a_qualifier=True, hors_caisse=True,
                 date_encaissement=dt.date(2026, 1, 5), libelle=suf)
    return ("/caisse/a-qualifier", {"encaissement_id": eid, "mode_0": "cheque", "caisse": "hors"}, "montant_0",
            ("Encaissement", "a_qualifier", {"id": eid}))


def _subvention(app, suf, **valeurs):
    return _creer(app, "Subvention", nom=f"Sub {suf}", secteur="Numérique", annee_exercice=2026, **valeurs)


def _subvention_nouvelle(champ):
    def preparer(app, suf):
        return ("/subvention/nouvelle", {"nom": f"Sub {suf}", "secteur": "Numérique", "annee_exercice": 2026}, champ,
                ("Subvention", champ, {"nom": f"Sub {suf}"}))
    return preparer


def _subvention_montants(champ):
    def preparer(app, suf):
        sid = _subvention(app, suf, montant_demande=70.0, montant_attribue=70.0, montant_recu=70.0)
        return (f"/subvention/{sid}/pilotage", {"action": "update_montants"}, champ, ("Subvention", champ, {"id": sid}))
    return preparer


def _ligne_ajout(app, suf):
    sid = _subvention(app, suf)
    return (f"/subvention/{sid}/pilotage", {"action": "add_ligne", "libelle": "Fournitures", "montant_reel": "0"},
            "montant_base", ("LigneBudget", "montant_base", {"subvention_id": sid}))


def _ligne_edit(app, suf):
    lid = _creer(app, "LigneBudget", subvention_id=_subvention(app, suf), nature="charge", compte="60",
                 libelle="Fournitures", montant_base=70.0, montant_reel=0.0)
    return (f"/ligne/{lid}/edit", {"montant_base": "70"}, "montant_reel", ("LigneBudget", "montant_reel", {"id": lid}))


def _projet(app, suf):
    return _creer(app, "Projet", nom=f"Projet {suf}", secteur="Numérique")


def _charge(app, suf):
    pid = _projet(app, suf)
    return (f"/projets/{pid}/budget/charges", {"libelle": "Goûters"}, "montant_previsionnel",
            ("ChargeProjet", "montant_previsionnel", {"projet_id": pid}))


def _charge_edit(app, suf):
    pid = _projet(app, suf)
    cid = _creer(app, "ChargeProjet", projet_id=pid, libelle="Goûters", montant_previsionnel=70.0, montant_reel=70.0)
    return (f"/projets/{pid}/budget/charges/{cid}/edit", {"libelle": "Goûters", "montant_previsionnel": "70"},
            "montant_reel", ("ChargeProjet", "montant_reel", {"id": cid}))


def _produit(app, suf):
    pid = _projet(app, suf)
    return (f"/projets/{pid}/budget/produits", {"financeur": "CAF"}, "montant_accorde",
            ("ProduitProjet", "montant_accorde", {"projet_id": pid}))


def _produit_edit(app, suf):
    pid = _projet(app, suf)
    fid = _creer(app, "ProduitProjet", projet_id=pid, financeur="CAF", montant_demande=70.0)
    return (f"/projets/{pid}/budget/produits/{fid}/edit", {"financeur": "CAF"}, "montant_demande",
            ("ProduitProjet", "montant_demande", {"id": fid}))


def _ventilation(app, suf):
    pid = _projet(app, suf)
    cid = _creer(app, "ChargeProjet", projet_id=pid, libelle="Goûters", montant_previsionnel=9000.0)
    fid = _creer(app, "ProduitProjet", projet_id=pid, financeur="CAF", montant_demande=9000.0)
    return (f"/projets/{pid}/budget/ventilation", {}, f"v_{cid}_{fid}",
            ("VentilationProjet", "montant_ventile", {"charge_id": cid}))


def _budget(app, suf):
    return _creer(app, "BudgetPrevisionnel", nom=f"Prév {suf}", annee=2027, secteur="Numérique")


def _previsionnel_ligne(app, suf):
    bid = _budget(app, suf)
    return (f"/previsionnel/{bid}", {"action": "add_line", "nature": "charge", "libelle": "Fournitures"}, "montant",
            ("BudgetPrevisionnelLigne", "montant", {"budget_id": bid}))


def _previsionnel_appel(app, suf):
    bid = _budget(app, suf)
    lid = _creer(app, "BudgetPrevisionnelLigne", budget_id=bid, nature="charge", compte="60",
                 libelle="Fournitures", montant=9000.0)
    aid = _creer(app, "AppelProjetBudget", budget_id=bid, nom=f"Appel {suf}")
    rid = _creer(app, "AppelProjetBudgetLigne", appel_id=aid, budget_ligne_id=lid, montant_retenu=70.0)
    return (f"/previsionnel/appel/{aid}", {"action": "update_lines"}, f"montant_{rid}",
            ("AppelProjetBudgetLigne", "montant_retenu", {"id": rid}))


def _inventaire(app, suf):
    return ("/inventaire/new", {"secteur": "Numérique", "designation": f"Écran {suf}"}, "valeur_unitaire",
            ("InventaireItem", "valeur_unitaire", {"designation": f"Écran {suf}"}))


def _inventaire_edit(app, suf):
    iid = _creer(app, "InventaireItem", secteur="Numérique", id_interne=f"T-{suf}", designation="Écran",
                 valeur_unitaire=70.0)
    return (f"/inventaire/{iid}", {"designation": "Écran"}, "valeur_unitaire",
            ("InventaireItem", "valeur_unitaire", {"id": iid}))


def _benevolat_heures(app, suf):
    pid = _creer(app, "Participant", nom=f"Bénévole {suf}", prenom="Test")
    return ("/benevolat/heures", {"participant_id": pid}, "heures", ("BenevoleHeures", "heures", {"participant_id": pid}))


def _mesure(app, suf):
    aid = _creer(app, "AtelierActivite", nom=f"Compost {suf}", secteur="Numérique")
    return ("/transitions/mesures/creer", {"atelier_id": aid, "libelle": "Déchets évités"}, "valeur",
            ("TransitionMesure", "valeur", {"atelier_id": aid}))


ECRANS = {
    "don": _don,
    "caisse, fond": _mouvement("fond", "montant", "fond"),
    "caisse, comptage": _mouvement("comptage", "montant_constate", "comptage"),
    "caisse, ajustement": _mouvement("ajustement", "montant", "ajustement"),
    "cotisation, versement": _versement, "cotisation, montant dû": _montant_du, "tarif": _tarif,
    "bulletin d'inscription": _bulletin, "location de salle": _location, "somme à qualifier": _a_qualifier,
    "subvention, demandé": _subvention_nouvelle("montant_demande"),
    "subvention, attribué": _subvention_montants("montant_attribue"),
    "subvention, reçu": _subvention_montants("montant_recu"),
    "subvention, nouvelle ligne": _ligne_ajout, "subvention, ligne modifiée": _ligne_edit,
    "projet, charge": _charge, "projet, charge modifiée": _charge_edit, "projet, financeur": _produit,
    "projet, financeur modifié": _produit_edit, "projet, répartition": _ventilation,
    "prévisionnel, ligne": _previsionnel_ligne, "prévisionnel, appel à projet": _previsionnel_appel,
    "inventaire": _inventaire, "inventaire, fiche modifiée": _inventaire_edit,
    "bénévolat, heures": _benevolat_heures, "transitions, mesure": _mesure,
}


@pytest.fixture()
def propre(app):
    """La caisse et les barèmes sont communs à tous les tests : on rend la place nette."""
    _vider(app)
    yield
    _vider(app)
    with app.app_context():
        from app.extensions import db
        from app.models import InscriptionAnnuelle, TarifBareme
        TarifBareme.query.filter_by(annee_scolaire=ANNEE).delete()
        InscriptionAnnuelle.query.filter_by(annee_scolaire=ANNEE).delete()
        db.session.commit()


def _envoyer(client, url, donnees):
    with client.session_transaction() as s:
        s.pop("_flashes", None)
    r = client.post(url, data=donnees, headers={"Referer": f"http://localhost{url}"})
    assert r.status_code in (302, 303), (url, r.status_code)
    with client.session_transaction() as s:
        return r.headers["Location"], " | ".join(m for _c, m in s.pop("_flashes", []))


@pytest.mark.parametrize("ecran", ECRANS)
def test_la_question_est_posee_et_rien_n_est_enregistre(app, admin_client, suf, propre, ecran):
    url, donnees, champ, (modele, attribut, filtre) = ECRANS[ecran](app, suf)
    avant = _lire(app, modele, attribut, **filtre)
    _, message = _envoyer(admin_client, url, {**donnees, champ: "5.000"})
    assert QUESTION in message and "écrivez 5000 ou 5,00" in message
    assert _lire(app, modele, attribut, **filtre) == avant

    _envoyer(admin_client, url, {**donnees, champ: "5.000,00"})
    apres = _lire(app, modele, attribut, **filtre)
    if ecran == "somme à qualifier":
        assert (avant, apres) == ([True], [False])
    else:
        assert apres == [5000.0]


def test_le_message_ramene_au_formulaire(app, admin_client, suf, propre):
    """Sans le contrôle du navigateur, on revient où l'on était, pas à l'accueil ni sur une erreur."""
    sid = _subvention(app, suf)
    url = f"/subvention/{sid}/pilotage"
    retour, message = _envoyer(admin_client, url, {"action": "update_montants", "montant_recu": "5.000"})
    assert retour.endswith(url)
    assert message == ("Le montant reçu « 5.000 » peut se lire de deux façons : écrivez 5000 ou 5,00. "
                       "Rien n'a été enregistré.")


def test_une_subvention_au_dela_du_million_reste_permise(app, admin_client, suf):
    """Ces écrans n'avaient pas de plafond : un programme pluriannuel ne doit pas être refusé."""
    url, donnees, champ, (modele, attribut, filtre) = _subvention_nouvelle("montant_demande")(app, suf)
    _envoyer(admin_client, url, {**donnees, champ: "1.250.000,00"})
    assert _lire(app, modele, attribut, **filtre) == [1250000.0]


def test_un_champ_laisse_vide_garde_son_comportement(app, admin_client, suf):
    """Vide = 0 à la création, valeur conservée à la modification d'une ligne."""
    url, donnees, _champ, (modele, attribut, filtre) = _subvention_nouvelle("montant_demande")(app, suf)
    _envoyer(admin_client, url, donnees)
    assert _lire(app, modele, attribut, **filtre) == [0.0]
    url, donnees, champ, (modele, attribut, filtre) = _ligne_edit(app, suf + "b")
    _envoyer(admin_client, url, {**donnees, "montant_base": "", champ: ""})
    assert _lire(app, modele, "montant_base", **filtre) == [70.0]


def test_bouton_solder_ne_depend_pas_du_montant_tape(app, admin_client, suf, propre):
    """Le reste dû est connu : ce qui traîne dans le champ n'a pas à bloquer."""
    url, donnees, champ, _ = _bulletin(app, suf)
    _, message = _envoyer(admin_client, url, {**donnees, "solder": "1", champ: "5.000"})
    assert QUESTION not in message


def test_cout_unitaire_repond_sans_tourner_en_rond(admin_client):
    r = admin_client.get("/cout-unitaire?montant=5.000", headers={"Referer": "http://localhost/cout-unitaire?montant=5.000"})
    assert r.status_code == 200 and QUESTION in r.get_data(as_text=True)


def test_calculateur_de_salaire_et_bareme_kilometrique(app, admin_client, suf):
    from app.salaries.km import _lire_formulaire
    sid = _creer(app, "Salarie", nom=f"Calcul {suf}", prenom="Test", etp=1.0, date_entree=dt.date(2025, 1, 1),
                 date_sortie=dt.date(2025, 1, 2))
    try:
        url = f"/salarie/equipe/salaires/{sid}"
        _, message = _envoyer(admin_client, url, {"taux_brut": "1.255", "taux_charge": "20"})
        assert "Le taux horaire hors charges" in message and QUESTION in message
        assert _lire(app, "ProfilSalarial", "id", salarie_id=sid) == []
        _envoyer(admin_client, url, {"taux_brut": "12,55", "taux_charge": "20"})
        assert _lire(app, "ProfilSalarial", "taux_horaire_brut_centimes", salarie_id=sid) == [1255]
        page = admin_client.post(url, data={"action": "calculer", "heures": "1.607"}).get_data(as_text=True)
        assert QUESTION in page

        bareme = {"annee": ANNEE, "type_vehicule": "voiture", "puissance_fiscale": 5, "km_de": 5001, "taux": "0,357"}
        _, message = _envoyer(admin_client, "/salarie/frais-km/baremes", {**bareme, "forfait": "1.395"})
        assert "Le forfait annuel" in message and QUESTION in message
        assert _lire(app, "BaremeKilometrique", "id", annee=ANNEE) == []
        trajet = {"date_trajet": "2026-01-05", "type_vehicule": "voiture", "puissance_fiscale": "5", "motif": "Réunion"}
        with pytest.raises(ValueError, match="La distance « 1.255 » peut se lire"):
            _lire_formulaire({**trajet, "distance_km": "1.255"})
        assert _lire_formulaire({**trajet, "distance_km": "12,6"})["distance_km"] == 13
    finally:
        with app.app_context():
            from app.extensions import db
            from app.models import ProfilSalarial, Salarie
            ProfilSalarial.query.filter_by(salarie_id=sid).delete()
            Salarie.query.filter_by(id=sid).delete()
            db.session.commit()


def test_taux_de_benevolat(app, admin_client):
    _, message = _envoyer(admin_client, "/benevolat/taux", {"taux": "12.500"})
    assert "Le taux horaire « 12.500 »" in message and QUESTION in message


# ---------------------------------------------------------------------------
# Garde-barrière
# ---------------------------------------------------------------------------

def test_aucun_montant_dans_un_champ_nombre():
    """Le navigateur accepte « 5.000 » et « 5.000,00 » dans un champ « nombre »,
    et envoie 5 sans rien signaler : l'argent prend ``data-money-input``."""
    fautifs = []
    for gabarit in sorted(GABARITS.rglob("*.html")):
        source = gabarit.read_text(encoding="utf-8")
        for balise in re.findall(r"<input\b(?:\{\{.*?\}\}|\{%.*?%\}|[^>])*>", source, re.S):
            if 'type="number"' not in balise:
                continue
            nom = re.search(r'name="([^"]*)"', balise)
            nom = nom.group(1) if nom else ""
            if 'step="0.01"' in balise or re.search(r"montant|valeur|prix|^budget$|tarif", nom):
                fautifs.append((gabarit.relative_to(GABARITS).as_posix(), nom))
    assert fautifs == []
