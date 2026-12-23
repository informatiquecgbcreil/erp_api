"""Personnel, SENACS, banque, salles, indicateurs : une faute de frappe n'invente plus de chiffre.

Ces écrans remplaçaient une saisie illisible par une valeur par défaut, avec
un message de réussite : salaire effacé, 1 ETP déclaré à SENACS, chèques
absents du bordereau, prestation à 0 €, prix imposé abandonné.
"""
import datetime as dt
import io
import json
import re
import uuid
from pathlib import Path

import pytest
from flask import url_for

from app.utils.montants import MontantIllisible, lire_nombre_strict

GABARITS = Path(__file__).resolve().parents[1] / "app" / "templates"


@pytest.fixture()
def suf(app):
    """Identifiant du test ; les salariés et postes créés avec lui sont retirés
    ensuite, car d'autres tests comptent l'effectif total du centre."""
    valeur = uuid.uuid4().hex[:8]
    yield valeur
    with app.app_context():
        from app.extensions import db
        from app.models import Salarie, SenacsEmploi
        Salarie.query.filter(Salarie.nom.contains(valeur)).delete(synchronize_session=False)
        SenacsEmploi.query.filter(SenacsEmploi.intitule.contains(valeur)).delete(synchronize_session=False)
        db.session.commit()


def _poster(app, client, endpoint, donnees, **valeurs):
    """Envoie le formulaire et rend les messages affichés à l'utilisateur."""
    with app.test_request_context():
        url = url_for(endpoint, **valeurs)
    with client.session_transaction() as s:
        s.pop("_flashes", None)
    reponse = client.post(url, data=donnees)
    assert reponse.status_code in (200, 302)
    if reponse.status_code == 200:  # formulaire réaffiché avec son message
        return reponse.get_data(as_text=True)
    with client.session_transaction() as s:
        return " | ".join(m for _c, m in s.pop("_flashes", []))


def _lire(app, modele, champ, **filtre):
    with app.app_context():
        from app import models
        objets = getattr(models, modele).query.filter_by(**filtre).all()
        return [getattr(o, champ) for o in objets]


# ---------------------------------------------------------------------------
# La lecture des nombres
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("brut, bornes, attendu", [
    ("0,5", {"mini": 0, "maxi": 2}, 0.5), ("0.80", {"mini": 0, "maxi": 2}, 0.8), ("0", {"mini": 0, "maxi": 2}, 0.0),
    ("2", {"mini": 0, "maxi": 2}, 2.0), ("1.234,5", {}, 1234.5), ("-3", {}, -3.0),
    # Trois décimales ne sont ambiguës que si le millier est possible.
    ("33,333", {"mini": 0, "maxi": 100, "decimales": None}, 33.333), ("1,125", {"mini": 0, "maxi": 2}, 1.12),
])
def test_nombres_lisibles(brut, bornes, attendu):
    assert lire_nombre_strict(brut, nom="Le nombre", **bornes) == attendu


@pytest.mark.parametrize("brut, bornes, message", [
    ("12o", {}, "pas lisible"), ("", {}, "est à indiquer"), ("nan", {}, "pas lisible"), ("1.255", {}, "deux façons"),
    ("35", {"mini": 0, "maxi": 2}, "compris entre 0 et 2"), ("-1", {"mini": 0, "maxi": 2}, "compris entre 0 et 2"),
    ("-1", {"mini": 0}, "inférieur à 0"), ("9" * 400, {}, "trop grand"),
])
def test_nombres_refuses(brut, bornes, message):
    with pytest.raises(MontantIllisible, match=message):
        lire_nombre_strict(brut, nom="Le nombre", **bornes)


# ---------------------------------------------------------------------------
# Personnel
# ---------------------------------------------------------------------------

@pytest.fixture()
def salarie(app, suf):
    with app.app_context():
        from app.extensions import db
        from app.models import Salarie
        objet = Salarie(nom=f"Zz{suf}", etp=0.5, salaire_brut_charge=32450.75, type_contrat="cdi")
        db.session.add(objet)
        db.session.commit()
        return objet.id


def _fiche(app, ident):
    return (_lire(app, "Salarie", "etp", id=ident) + _lire(app, "Salarie", "salaire_brut_charge", id=ident))


@pytest.mark.parametrize("champs, message", [
    ({"salaire_brut_charge": "2.45o"}, "pas lisible"), ({"salaire_brut_charge": "2.450"}, "deux façons"),
    ({"etp": "0,5o"}, "pas lisible"), ({"etp": "35"}, "compris entre 0 et 2"),
])
def test_fiche_salarie_intacte_apres_un_refus(app, admin_client, suf, salarie, champs, message):
    donnees = {"nom": f"Autre{suf}", "etp": "0,8", "salaire_brut_charge": "30000", **champs}
    recu = _poster(app, admin_client, "main.rh_salarie_update", donnees, salarie_id=salarie)
    assert message in recu and "pas été modifiée" in recu
    assert _fiche(app, salarie) == [0.5, 32450.75]
    assert _lire(app, "Salarie", "nom", id=salarie) == [f"Zz{suf}"]


def test_fiche_salarie_lisible_et_effacement_volontaire(app, admin_client, suf, salarie):
    base = {"nom": f"Zz{suf}"}
    _poster(app, admin_client, "main.rh_salarie_update", {**base, "etp": "0,8", "salaire_brut_charge": "32.450,00"},
            salarie_id=salarie)
    assert _fiche(app, salarie) == [0.8, 32450.0]
    # Champ vidé exprès : le salaire s'efface ; l'ETP, lui, ne s'invente pas.
    _poster(app, admin_client, "main.rh_salarie_update", {**base, "etp": "", "salaire_brut_charge": ""},
            salarie_id=salarie)
    assert _fiche(app, salarie) == [0.8, None]


def test_le_salaire_reaffiche_garde_ses_centimes(admin_client, salarie):
    """« 32450.8 » s'affichait pour 32 450,75 : réenregistrer la fiche l'abîmait."""
    assert 'value="32450.75"' in admin_client.get("/rh").get_data(as_text=True)


def test_ajout_d_un_salarie(app, admin_client, suf):
    nom = f"Nouveau{suf}"
    assert "pas été ajouté" in _poster(app, admin_client, "main.rh_salarie_create", {"nom": nom, "etp": "50"})
    assert _lire(app, "Salarie", "etp", nom=nom) == []
    _poster(app, admin_client, "main.rh_salarie_create", {"nom": nom})
    assert _lire(app, "Salarie", "etp", nom=nom) == [1.0]


def test_import_du_personnel_dit_ce_qu_il_ne_reprend_pas(app, admin_client, suf):
    def importer(contenu):
        return _poster(app, admin_client, "main.rh_import",
                       {"fichier": (io.BytesIO(contenu.encode("utf-8")), "rh.csv")})
    entete = "reference;nom;etp;salaire\n"
    recu = importer(f"{entete}A{suf};Aa{suf};0,5;24.500,00\nB{suf};Bb{suf};100;28000\n")
    assert "1 valeur(s) non reprise(s)" in recu and "ligne 3" in recu and "compris entre 0 et 2" in recu
    assert _lire(app, "Salarie", "salaire_brut_charge", source_ref=f"A{suf}") == [24500.0]
    assert _lire(app, "Salarie", "salaire_brut_charge", source_ref=f"B{suf}") == [28000.0]
    recu = importer(f"{entete}A{suf};Aa{suf};0,6;24.5oo\n")
    assert "ligne 2" in recu
    assert _lire(app, "Salarie", "salaire_brut_charge", source_ref=f"A{suf}") == [24500.0]  # l'ancien reste
    assert _lire(app, "Salarie", "etp", source_ref=f"A{suf}") == [0.6]
    assert "non reprise" not in importer(f"{entete}A{suf};Aa{suf};0,6;\n")  # une case vide n'est pas une erreur


# ---------------------------------------------------------------------------
# SENACS et part d'un atelier dans une subvention
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("etp", ["0,5o", "35", "-1"])
def test_poste_senacs_refuse(app, admin_client, suf, etp):
    recu = _poster(app, admin_client, "bilans.bilan_senacs_emploi_create",
                   {"annee": 2026, "intitule": f"P{suf}", "etp": etp})
    assert "pas été ajouté" in recu and _lire(app, "SenacsEmploi", "etp", intitule=f"P{suf}") == []


def test_poste_senacs_lu(app, admin_client, suf):
    _poster(app, admin_client, "bilans.bilan_senacs_emploi_create", {"annee": 2026, "intitule": f"P{suf}", "etp": "0,5"})
    assert _lire(app, "SenacsEmploi", "etp", intitule=f"P{suf}") == [0.5]


def test_part_d_un_atelier(app, admin_client, suf):
    with app.app_context():
        from app.extensions import db
        from app.models import AtelierActivite, Subvention
        sub = Subvention(nom=f"CAF {suf}", secteur="Numérique", annee_exercice=2026)
        atelier = AtelierActivite(nom=f"Atelier {suf}", secteur="Numérique")
        db.session.add_all([sub, atelier])
        db.session.commit()
        sub_id, atelier_id = sub.id, atelier.id

    def rattacher(part):
        return _poster(app, admin_client, "main.subvention_pilotage",
                       {"action": "add_atelier", "atelier_id": atelier_id, "poids_pct": part}, subvention_id=sub_id)
    for part in ("4o", "400", "50 %"):  # devenaient 100 % de la subvention
        assert "pas été rattaché" in rattacher(part)
    assert _lire(app, "SubventionAtelier", "poids_pct", subvention_id=sub_id) == []
    rattacher("33,333")
    assert _lire(app, "SubventionAtelier", "poids_pct", subvention_id=sub_id) == [33.333]


# ---------------------------------------------------------------------------
# Dépôt en banque
# ---------------------------------------------------------------------------

@pytest.fixture()
def caisse(app):
    """Une caisse avec 200 € d'espèces et 1 255,50 € de chèques à déposer."""
    from test_caisse import _encaissement_especes, _vider_caisse
    _vider_caisse(app)
    _encaissement_especes(app, 200.0)
    _encaissement_especes(app, 1255.5, mode="cheque")
    yield
    _vider_caisse(app)


def _depots(app):
    with app.app_context():
        from app.models import CaisseMouvement
        return sorted((m.canal, m.montant) for m in CaisseMouvement.query.filter_by(type_mouvement="depot"))


@pytest.mark.parametrize("champs, message", [
    ({"montant_especes": "10", "montant_cheques": "12o", "nb_cheques": "3"}, "Le montant des chèques"),
    ({"montant_especes": "1o", "montant_cheques": "1255,50", "nb_cheques": "3"}, "Le montant des espèces"),
    ({"montant_especes": "10", "montant_cheques": "-5", "nb_cheques": "3"}, "négatif"),
    ({"montant_especes": "10", "montant_cheques": "", "nb_cheques": "3"}, "Indiquez le montant des chèques"),
])
def test_depot_incomplet_refuse_en_entier(app, admin_client, caisse, champs, message):
    assert message in _poster(app, admin_client, "main.caisse_depot", champs)
    assert _depots(app) == []


def test_depot_complet(app, admin_client, caisse):
    _poster(app, admin_client, "main.caisse_depot",
            {"montant_especes": "10", "montant_cheques": "1.255,50", "nb_cheques": "3"})
    assert _depots(app) == [("cheque", 1255.5), ("especes", 10.0)]


# ---------------------------------------------------------------------------
# Salles
# ---------------------------------------------------------------------------

@pytest.fixture()
def salle(app, suf):
    with app.app_context():
        from app.extensions import db
        from app.models import CategoriePreneur, Espace, Preneur, PrestationSalle, Site
        site = Site(nom=f"Site {suf}", code=f"s-{suf}", valeur_locative_annuelle=12000)
        espace = Espace(site=site, nom=f"Salle {suf}", louable=True, reservable=True, surface_m2=45.125)
        categorie = CategoriePreneur(code=f"c_{suf}", libelle=f"Asso {suf}")
        db.session.add_all([site, espace, categorie])
        db.session.flush()
        preneur = Preneur(nom=f"Preneur {suf}", categorie_id=categorie.id)
        prestation = PrestationSalle(libelle=f"Sono {suf}", montant=20, unite="forfait")
        db.session.add_all([preneur, prestation])
        db.session.commit()
        return {"site": site.id, "espace": espace.id, "categorie": categorie.id, "preneur": preneur.id,
                "prestation": prestation.id}


def test_tarifs_tous_ou_aucun(app, admin_client, salle):
    base = {"espace_id": salle["espace"], "categorie_id": salle["categorie"], "date_debut": "2026-01-01"}
    recu = _poster(app, admin_client, "salles.tarifs", {**base, "montant_heure": "12", "montant_journee": "6o"})
    assert "Aucun tarif" in recu and _lire(app, "TarifSalle", "montant", espace_id=salle["espace"]) == []
    _poster(app, admin_client, "salles.tarifs", {**base, "montant_heure": "12,50", "montant_journee": "1.200,00"})
    assert sorted(_lire(app, "TarifSalle", "montant", espace_id=salle["espace"])) == [12.5, 1200.0]


def test_prestation_et_majoration(app, admin_client, suf):
    prestation = {"cible": "prestation", "libelle": f"Vidéo {suf}"}
    assert "Rien" in _poster(app, admin_client, "salles.prestations", {**prestation, "montant": "2o"})
    assert _lire(app, "PrestationSalle", "montant", libelle=f"Vidéo {suf}") == []
    _poster(app, admin_client, "salles.prestations", {**prestation, "montant": "1.200,00"})
    _poster(app, admin_client, "salles.prestations", {**prestation, "montant": ""})  # offerte
    assert sorted(_lire(app, "PrestationSalle", "montant", libelle=f"Vidéo {suf}")) == [0.0, 1200.0]

    # Pourcentage illisible + montant fixe : la majoration partait avec le seul montant.
    majoration = {"cible": "majoration", "libelle_majoration": f"Soirée {suf}", "condition": "soiree"}
    assert "Rien" in _poster(app, admin_client, "salles.prestations",
                             {**majoration, "pourcentage": "2o", "montant_fixe": "15"})
    assert _lire(app, "MajorationSalle", "pourcentage", libelle=f"Soirée {suf}") == []
    _poster(app, admin_client, "salles.prestations", {**majoration, "pourcentage": "12,5"})
    assert _lire(app, "MajorationSalle", "pourcentage", libelle=f"Soirée {suf}") == [12.5]


def test_site_et_espace_gardent_leurs_chiffres(app, admin_client, suf, salle):
    recu = _poster(app, admin_client, "salles.site_form",
                   {"nom": f"Renommé {suf}", "valeur_locative_annuelle": "12.ooo"}, site_id=salle["site"])
    assert "La valeur locative" in recu
    assert _lire(app, "Site", "valeur_locative_annuelle", id=salle["site"]) == [12000.0]
    assert _lire(app, "Site", "nom", id=salle["site"]) == [f"Site {suf}"]

    with app.test_request_context():
        url = url_for("salles.espace_form", espace_id=salle["espace"])
    assert "La surface" in admin_client.post(url, data={"nom": "X", "surface_m2": "4o"}).get_data(as_text=True)
    assert _lire(app, "Espace", "surface_m2", id=salle["espace"]) == [45.125]
    # Une surface au millimètre, déjà en base, ne doit pas bloquer la fiche.
    affichee = re.search(r'name="surface_m2"[^>]*value="([^"]*)"', admin_client.get(url).get_data(as_text=True)).group(1)
    assert lire_nombre_strict(affichee, nom="La surface", mini=0) == pytest.approx(45.125, abs=0.01)


def test_reservation_et_suivi(app, admin_client, suf, salle):
    base = {"preneur_id": salle["preneur"], "espace_id": salle["espace"], "titre": f"Bal {suf}",
            "date_debut": "2027-03-04", "heure_debut": "09:00", "heure_fin": "11:00"}
    quantite = f"prestation_{salle['prestation']}"
    for champs in ({"caution_montant": "3oo"}, {"acompte_montant": "5o"}, {quantite: "deux"}, {quantite: "-1"}):
        _poster(app, admin_client, "salles.reservation_nouvelle", {**base, **champs})
        assert _lire(app, "Reservation", "id", titre=f"Bal {suf}") == [], champs
    _poster(app, admin_client, "salles.reservation_nouvelle",
            {**base, "caution_montant": "1.300,00", "acompte_montant": "50", quantite: "2"})
    [ident] = _lire(app, "Reservation", "id", titre=f"Bal {suf}")
    assert _lire(app, "Reservation", "caution_montant", id=ident) == [1300.0]
    assert _lire(app, "ReservationPrestation", "quantite", reservation_id=ident) == [2.0]

    suivi = {"caution_montant": "1300", "acompte_montant": "50", "montant_manuel": "80",
             "motif_montant_manuel": "Geste commercial"}
    _poster(app, admin_client, "salles.reservation_reglements", suivi, reservation_id=ident)
    for champ in ("caution_montant", "acompte_montant", "montant_manuel"):
        recu = _poster(app, admin_client, "salles.reservation_reglements", {**suivi, champ: "9o"}, reservation_id=ident)
        assert "pas été modifié" in recu
    etat = [_lire(app, "Reservation", c, id=ident)[0] for c in ("caution_montant", "acompte_montant", "montant_manuel")]
    assert etat == [1300.0, 50.0, 80.0]


# ---------------------------------------------------------------------------
# Indicateurs de projet
# ---------------------------------------------------------------------------

def test_indicateur_garde_valeur_et_objectif(app, admin_client, suf):
    with app.app_context():
        from app.extensions import db
        from app.models import Projet
        projet = Projet(nom=f"Projet {suf}", secteur="Numérique")
        db.session.add(projet)
        db.session.commit()
        pid = projet.id

    def envoyer(**champs):
        return _poster(app, admin_client, "projets.projet_indicateurs", champs, projet_id=pid)

    def params():
        return [json.loads(p) for p in _lire(app, "ProjetIndicateur", "params_json", projet_id=pid)]
    nouveau = {"action": "add_manual_number", "label": f"Vues {suf}"}
    assert "Rien" in envoyer(**nouveau, manual_value="4o")
    assert "Rien" in envoyer(**nouveau, target="8o")
    assert params() == []

    envoyer(**nouveau)  # la valeur sera relevée plus tard
    page = admin_client.get(f"/projets/{pid}/indicateurs").get_data(as_text=True)
    assert 'value="None"' not in page  # réaffiché tel quel, il bloquerait la ligne
    [ident] = _lire(app, "ProjetIndicateur", "id", projet_id=pid)
    modif = {"action": "update_indicateur", "indicateur_id": ident, "label": f"Vues {suf}", "is_active": "1"}
    envoyer(**modif, manual_value="1.250.000", target="2000000")  # un nombre de vues peut dépasser le million
    assert "Rien" in envoyer(**modif, manual_value="1250oo", target="2000000")
    assert "Rien" in envoyer(**modif, manual_value="1250000", target="2.000")
    [p] = params()
    assert (p["manual_value"], p["target"]) == (1250000.0, 2000000.0)


# ---------------------------------------------------------------------------
# Garde-barrière : aucun nouveau champ décimal sans contrôle
# ---------------------------------------------------------------------------

#: Champs en texte libre dont le serveur refuse déjà les saisies illisibles
#: (« 12o »). Ils lisent toutefois encore « 5.000 » comme 5, sans demander.
#: Un nouveau champ ne s'ajoute PAS ici : il prend ``data-money-input`` ou
#: ``data-nombre-input``, et le serveur le lit avec ``lire_*_strict``.
DEJA_REFUSES_PAR_LE_SERVEUR = {
    "benevolat.html": {"taux", "heures"},
    "caisse_a_qualifier.html": {"montant_{{ i }}"},
    "caisse_rapprochement_bulletins.html": {"montant"},
    "cout_unitaire.html": {"montant"},  # simple calcul, rien n'est enregistré
    "dons_registre.html": {"montant"},
    "inscriptions_annuelles/detail.html": {"montant"},
    "salaries/_calculateur.html": {"heures", "heures_semaine", "semaines", "budget"},
    "salaries/mes_frais_km.html": {"distance_km"},
    "salles/reservation_fiche.html": {"montant"},
    "transitions/dashboard.html": {"valeur"},
}


def test_aucun_champ_decimal_sans_controle():
    oublis = []
    for gabarit in sorted(GABARITS.rglob("*.html")):
        nom_gabarit = gabarit.relative_to(GABARITS).as_posix()
        source = gabarit.read_text(encoding="utf-8")
        for balise in re.findall(r"<input\b[^>]*>", source, re.S):
            if 'inputmode="decimal"' not in balise or 'type="number"' in balise:
                continue
            nom = re.search(r'name="([^"]+)"', balise)
            controle = "data-money-input" in balise or "data-nombre-input" in balise
            if controle:
                # Un champ peut être posé par une page qui inclut ce gabarit.
                assert "montants.js" in source or nom_gabarit.split("/")[-1].startswith("_"), nom_gabarit
            elif not nom or nom.group(1) not in DEJA_REFUSES_PAR_LE_SERVEUR.get(nom_gabarit, set()):
                oublis.append((nom_gabarit, nom.group(1) if nom else balise))
    assert oublis == []
