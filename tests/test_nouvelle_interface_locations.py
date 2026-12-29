"""Nouvelle interface, lot B : louer une salle, et suivre la location jusqu'à la caution rendue."""
import re
import warnings
from datetime import date, timedelta

import pytest
from test_nouvelle_interface import _client_droits, _essayer, _texte, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_ateliers import AJAX, jeu, prochain, salles  # noqa: F401

LISTE = "/salles/reservations"
LOUER = "/salles/reservation/nouvelle"


@pytest.fixture
def loc(app, jeu):  # noqa: F811
    """La grande salle à 15 € l'heure ou 90 € la journée, un ménage à 30 €, deux locataires."""
    from app.extensions import db
    from app.models import CategoriePreneur, Preneur, PrestationSalle, TarifSalle
    tag = jeu["tag"]
    with app.app_context():
        c = CategoriePreneur(code="a" + tag, libelle="Association " + tag)
        menage = PrestationSalle(libelle="Ménage " + tag, montant=30.0, unite="forfait")
        db.session.add_all([c, menage])
        db.session.flush()
        for unite, montant in (("heure", 15.0), ("journee", 90.0)):
            db.session.add(TarifSalle(espace_id=jeu["grande"], categorie_id=c.id, unite=unite, montant=montant, date_debut=date(2020, 1, 1)))
        danse = Preneur(nom="Danse " + tag, categorie_id=c.id, telephone="03 00 00 00 01", assurance_rc_fin=date.today() + timedelta(days=400))
        chorale = Preneur(nom="Chorale " + tag, categorie_id=c.id)
        db.session.add_all([danse, chorale])
        db.session.commit()
        d = {**jeu, "danse": danse.id, "chorale": chorale.id, "menage": menage.id, "categorie": c.id, "samedi": prochain(5, 20)}
    yield d
    with app.app_context():  # ne pas laisser de prestation dans le catalogue des autres tests
        db.session.get(PrestationSalle, d["menage"]).actif = False
        db.session.commit()


@pytest.fixture
def accueil(app):
    return _essayer(app, "accueil", None)[0]


@pytest.fixture
def exiger(app):
    from app.extensions import db
    from app.models import InstanceSettings

    def _regler(oui):
        with app.app_context():
            reglages = InstanceSettings.query.first() or InstanceSettings()
            reglages.location_assurance_exigee = oui
            db.session.add(reglages)
            db.session.commit()
    yield lambda: _regler(True)
    _regler(False)


def demande(loc, **plus):
    return {"ecran": "simple", "preneur_id": loc["danse"], "espace_id": loc["grande"], "date_debut": loc["samedi"].isoformat(),
            "effectif": "40", "moment": "journee", "caution_montant": "200", **plus}


def _prix(client, donnees):
    r = client.post("/locations/prix", data=donnees, headers=AJAX)
    assert r.status_code == 200
    return re.sub(r"[\u202f\xa0]", " ", _texte(r))


def _creer(app, client, donnees):
    """(numéro, page du dossier) de la location créée."""
    r = client.post(LOUER, data=donnees)
    assert r.status_code == 302, _texte(r)[-3000:]
    numero = int(re.search(r"[?&]i=(\d+)", r.location)[1])
    return numero, re.sub(r"[\u202f\xa0]", " ", _texte(client.get(r.location)))


def _lire(app, numero, *champs):
    from app.extensions import db
    from app.models import Reservation
    with app.app_context():
        r = db.session.get(Reservation, numero)
        return tuple(getattr(r, c) for c in champs)


def _etape(client, numero, etape, **plus):
    return re.sub(r"[\u202f\xa0]", " ", _texte(client.post(f"/locations/{numero}/etape", data={"etape": etape, **plus}, follow_redirects=True)))


def _suite(page):
    m = re.search(r'<h3 id="ni-prochaine">(.*?)</h3>', page)
    return m and m[1]


# ---------------------------------------------------------- louer une salle

def test_le_prix_avant_de_confirmer(app, accueil, loc):
    page = _prix(accueil, demande(loc, **{f"prestation_{loc['menage']}": "1"}))
    assert ">120 €<" in page and "Forfait le moins cher retenu : 45 € de moins." in page and "Caution : 200 €" in page
    assert "La salle est libre" in page and "40 personnes pour 80 places" in page and "Assurance valable" in page
    assert "data-ni-manque" not in page
    assert ">45 €<" in _prix(accueil, demande(loc, moment="matin"))
    assert ">30 €<" in _prix(accueil, demande(loc, moment="heures", heure_debut="18:00", heure_fin="20:00"))
    sans_tarif = _prix(accueil, demande(loc, espace_id=loc["cuisine"], effectif=""))
    assert "Prix à préciser" in sans_tarif and "Aucun tarif" in sans_tarif


def test_regarder_un_prix_n_enregistre_rien(app, accueil, loc):
    from app.models import Occupation, Preneur, Reservation
    def compter():
        with app.app_context():
            return [m.query.count() for m in (Reservation, Occupation, Preneur)]
    avant = compter()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _prix(accueil, demande(loc))
        _prix(accueil, demande(loc, preneur_id="nouveau", nouveau_nom="Neuf " + loc["tag"], nouveau_categorie=loc["categorie"]))
    assert compter() == avant


@pytest.mark.parametrize("change, attendu", [
    ({"preneur_id": ""}, "Choisissez qui loue."),
    ({"preneur_id": "nouveau"}, "Écrivez le nom de l'association ou de la personne."),
    ({"preneur_id": "nouveau", "nouveau_nom": "Neuf"}, "le prix en dépend"),
    ({"espace_id": ""}, "Choisissez une salle."),
    ({"date_debut": ""}, "Indiquez la date."),
    ({"moment": "heures", "heure_debut": "12:00", "heure_fin": "10:00"}, "Vérifiez les heures"),
    ({"effectif": "beaucoup"}, "s'écrit en chiffres"),
    ({"caution_montant": "12o"}, "La caution"),
    ({"gratuite": "1"}, "Dites pourquoi c'est gratuit"),
])
def test_ce_qui_manque_se_dit_et_rien_ne_part(app, accueil, loc, change, attendu):
    d = demande(loc, titre="Bal " + loc["tag"], **change)
    assert attendu in _prix(accueil, d) and "data-ni-manque" in _prix(accueil, d)
    r = accueil.post(LOUER, data=d)
    assert r.status_code == 200 and attendu in _texte(r) and "Bal " + loc["tag"] in _texte(r)  # la saisie n'est pas perdue


def test_quelqu_un_de_nouveau(app, accueil, loc):
    from app.models import Preneur
    d = demande(loc, preneur_id="nouveau", nouveau_nom="Théâtre " + loc["tag"], nouveau_categorie=loc["categorie"], nouveau_telephone="06 00")
    numero, page = _creer(app, accueil, d)
    assert _lire(app, numero, "statut", "montant_calcule", "titre") == ("confirmee", 90.0, "Théâtre " + loc["tag"])
    with app.app_context():
        assert [p.telephone for p in Preneur.query.filter_by(nom="Théâtre " + loc["tag"])] == ["06 00"]
    assert "est déjà dans la liste" in _prix(accueil, {**d, "nouveau_nom": "theatre " + loc["tag"]})


def test_sans_assurance_on_confirme_et_on_la_reclame(app, accueil, loc):
    d = demande(loc, preneur_id=loc["chorale"])
    assert "L'assurance n'est pas encore là" in _prix(accueil, d) and "À recevoir au plus tard le jour de la remise des clés" in _prix(accueil, d)
    numero, page = _creer(app, accueil, d)
    assert _lire(app, numero, "statut") == ("confirmee",) and "location confirmée, 90 €" in page
    assert _suite(page) == "Faire signer le contrat" and "L'assurance n'est pas encore là" in page
    for etape in ("convention", "caution"):
        _etape(accueil, numero, etape)
    accueil.post(f"/salles/reservation/{numero}/encaissement", data={"ecran": "simple", "montant": "90", "mode": "cheque", "jeton": "j" + loc["tag"]})
    assert _suite(_texte(accueil.get(f"{LISTE}?i={numero}"))) == "Il manque l'assurance"
    trop_courte = (loc["samedi"] - timedelta(days=1)).isoformat()
    assert "demandez-en une plus récente" in _etape(accueil, numero, "assurance", assurance_fin=trop_courte)
    assert _suite(_etape(accueil, numero, "assurance", assurance_fin=loc["samedi"].isoformat())) == "Remettre les clés"


def test_quand_le_centre_exige_l_assurance(app, accueil, loc, exiger):
    exiger()
    d = demande(loc, preneur_id=loc["chorale"])
    page = _prix(accueil, d)
    assert "Un point empêche de confirmer" in page and "Garder en option" in page and ">Confirmer la location<" not in page
    numero, page = _creer(app, accueil, d)  # même envoyée quand même, elle reste en option
    assert _lire(app, numero, "statut") == ("option",) and _suite(page) == "Il manque l'assurance"
    page = _etape(accueil, numero, "assurance", assurance_fin=loc["samedi"].isoformat())
    assert _suite(page) == "Attendre la réponse" and "Confirmer la location" in page


def test_une_option_garde_la_salle(app, accueil, loc):
    numero, page = _creer(app, accueil, demande(loc, poser_option="1"))
    statut, jusqu_au = _lire(app, numero, "statut", "option_expire_le")
    assert statut == "option" and date.today() < jusqu_au <= loc["samedi"] - timedelta(days=5)
    assert "salle gardée jusqu'au" in page and _suite(page) == "Attendre la réponse"
    assert "Confirmez d'abord" in _etape(accueil, numero, "convention")
    # Pendant ce temps, personne d'autre ne peut la louer.
    autre = demande(loc, preneur_id=loc["chorale"])
    assert "La salle est déjà prise" in _prix(accueil, autre) and ">Prise<" in _prix(accueil, autre)
    r = accueil.post(LOUER, data=autre)
    assert r.status_code == 200 and "La salle est déjà prise" in _texte(r)
    accueil.post(f"/salles/reservation/{numero}/statut", data={"ecran": "simple", "statut": "confirmee"})
    assert _lire(app, numero, "statut", "option_expire_le") == ("confirmee", None)


def test_plusieurs_dates_et_gratuit(app, accueil, loc):
    d = demande(loc, date_fin=(loc["samedi"] + timedelta(weeks=2)).isoformat(), jour_semaine=["5"], gratuite="1", motif_gratuite="Convention mairie",
                caution_montant="")
    page = _prix(accueil, d)
    assert "3 dates" in page and ">Gratuit<" in page and "Valeur au tarif habituel : 270 €" in page
    numero, page = _creer(app, accueil, d)
    assert "Faire signer la convention" in page and "Location payée" not in page and "Caution reçue" not in page and "data-ni-encaisser" not in page


def test_les_jours_qui_se_repetent(accueil, loc):
    # Un jour resté coché ne fait pas disparaître une date choisie seule.
    assert "La salle est libre" in _prix(accueil, demande(loc, jour_semaine=["1"]))
    fin = (loc["samedi"] + timedelta(weeks=2)).isoformat()
    assert "3 dates" in _prix(accueil, demande(loc, date_fin=fin))  # rien de coché : le même jour chaque semaine
    assert "5 dates" in _prix(accueil, demande(loc, date_fin=fin, jour_semaine=["5", "6"]))


# ------------------------------------------------------------ les locations

def test_une_etape_apres_l_autre(app, accueil, loc):
    numero, page = _creer(app, accueil, demande(loc))
    assert _suite(page) == "Faire signer le contrat"
    assert _suite(_etape(accueil, numero, "convention")) == "Recevoir le paiement"
    page = _texte(accueil.post(f"/salles/reservation/{numero}/encaissement", follow_redirects=True, data={
        "ecran": "simple", "montant": "40", "mode": "cheque", "numero_cheque": "77", "jeton": "a" + loc["tag"]}))
    assert "Reste 50" in page.replace("\xa0", " ") and _suite(page) == "Recevoir le paiement"
    page = _texte(accueil.post(f"/salles/reservation/{numero}/encaissement", follow_redirects=True, data={
        "ecran": "simple", "montant": "50", "mode": "especes", "jeton": "b" + loc["tag"]}))
    assert _suite(page) == "Recevoir la caution"
    assert _suite(_etape(accueil, numero, "caution")) == "Remettre les clés"
    assert _suite(_etape(accueil, numero, "cles")) == "Récupérer les clés"
    page = _etape(accueil, numero, "retour", degradations="Une vitre fêlée")
    assert _suite(page) == "Rendre la caution" and "Une vitre fêlée" in page
    page = _etape(accueil, numero, "caution_rendue")
    assert _suite(page) is None and "le dossier est terminé" in page
    auj = date.today()
    assert _lire(app, numero, "contrat_signe_le", "cles_remises_le", "etat_lieux_entree_le", "cles_rendues_le", "etat_lieux_sortie_le",
                 "caution_restituee_le") == (auj,) * 6
    # La date n'est pas passée : le dossier est complet, mais la salle reste retenue.
    assert _lire(app, numero, "statut") == ("confirmee",)
    terminees = _texte(accueil.get(LISTE + "?filtre=terminees"))
    assert f"i={numero}" in terminees and f"i={numero}" not in _texte(accueil.get(LISTE + "?filtre=en_cours"))


def test_noter_une_etape_ne_touche_pas_au_reste(app, accueil, loc):
    """L'ancien formulaire « Suivi » remplace tout le bloc ; ici, une seule date bouge."""
    numero, _page = _creer(app, accueil, demande(loc, acompte_montant="20"))
    _etape(accueil, numero, "cles")
    assert _lire(app, numero, "caution_montant", "acompte_montant", "contrat_signe_le", "caution_encaissee") == (200.0, 20.0, None, False)
    assert "déjà noté" in _etape(accueil, numero, "cles") and "ne se note pas ici" in _etape(accueil, numero, "paiement")


def test_une_location_passee_se_range(app, accueil, loc):
    from app.extensions import db
    from app.models import Reservation
    hier = date.today() - timedelta(days=1)
    numero, page = _creer(app, accueil, demande(loc, date_debut=hier.isoformat(), gratuite="1", motif_gratuite="Partenaire", caution_montant=""))
    assert "La location est passée : classer le dossier" in page
    for etape in ("convention", "cles", "retour"):
        page = _etape(accueil, numero, etape)
    assert _lire(app, numero, "statut") == ("realisee",) and "le dossier est terminé" in page
    with app.app_context():
        assert db.session.get(Reservation, numero).occupations[0].statut != "annule"


def test_changer_la_date(app, accueil, loc):
    numero, _page = _creer(app, accueil, demande(loc))
    _etape(accueil, numero, "convention")
    from app.extensions import db
    from app.models import Reservation
    with app.app_context():
        occupation = db.session.get(Reservation, numero).occupations[0].id
    def deplacer(jour, debut="09:00", fin="12:00"):
        return re.sub(r"[\u202f\xa0]", " ", _texte(accueil.post(f"/locations/{numero}/deplacer", follow_redirects=True, data={
            "occupation_id": occupation, "date": jour.isoformat(), "heure_debut": debut, "heure_fin": fin})))
    dimanche = loc["samedi"] + timedelta(days=1)
    page = deplacer(dimanche)
    assert "Le prix passe de 90 € à 45 €." in page and "faites signer le nouveau" in page and _suite(page) == "Faire signer le contrat"
    autre, _page = _creer(app, accueil, demande(loc, preneur_id=loc["chorale"]))
    assert "La salle est déjà prise" in deplacer(loc["samedi"])
    with app.app_context():
        o = db.session.get(Reservation, numero).occupations[0]
        assert (o.date_jour, o.minute_debut, o.minute_fin) == (dimanche, 540, 720)
    accueil.post(f"/salles/reservation/{numero}/document/facture", data={"ecran": "simple"})
    if _lire(app, numero, "facture_numero")[0]:
        assert "ne se déplace plus" in deplacer(dimanche + timedelta(days=1))


def test_annuler_libere_la_salle(app, accueil, loc):
    numero, page = _creer(app, accueil, demande(loc))
    assert "Oui, annuler la location" in page
    page = _texte(accueil.post(f"/salles/reservation/{numero}/statut", data={"ecran": "simple", "statut": "annulee"}, follow_redirects=True))
    assert "Location annulée" in page and "Annulées : " in page and "data-ni-encaisser" not in page
    assert "La salle est libre" in _prix(accueil, demande(loc, preneur_id=loc["chorale"]))


def test_qui_peut_quoi(app, loc, accueil):
    numero, _page = _creer(app, accueil, demande(loc))
    lecteur = _client_droits(app, "locations:view", "salles:view")
    lecteur.post("/nouvelle-interface", data={"choix": "nouvelle"})
    page = _texte(lecteur.get(f"{LISTE}?i={numero}"))
    assert _suite(page) and "signé</button>" not in page and "data-ni-encaisser" not in page and "Changer la date" not in page and ">Louer une salle<" not in page
    assert lecteur.post("/locations/prix", data=demande(loc)).status_code == 403
    assert lecteur.post(f"/locations/{numero}/etape", data={"etape": "convention"}).status_code == 403
    assert lecteur.post(f"/locations/{numero}/deplacer").status_code == 403
    assert accueil.post("/locations/999999/etape").status_code == 404


def test_les_ecrans_complets_restent(app, accueil, loc):
    from test_nouvelle_interface import _client_role
    numero, _page = _creer(app, accueil, demande(loc))
    assert "ni-locations" not in _texte(accueil.get(LISTE + "?vue=complete")) and "ni-louer" not in _texte(accueil.get(LOUER + "?vue=complete"))
    assert "Le prix, ligne par ligne" in _texte(accueil.get(f"/salles/reservation/{numero}"))
    ancien, _ = _client_role(app, "accueil", None)
    assert "ni-locations" not in _texte(ancien.get(LISTE)) and "ni-louer" not in _texte(ancien.get(LOUER))


def test_arriver_depuis_la_page_des_salles(accueil, loc):
    page = _texte(accueil.get(f"{LOUER}?espace_id={loc['grande']}&date_debut={loc['samedi']}&heure_debut=18:00&heure_fin=22:00&effectif=12"))
    assert re.search(r'name="moment" value="soiree" checked', page) and f'name="espace_id" value="{loc["grande"]}" checked' in page
    page = _texte(accueil.get(f"{LOUER}?heure_debut=18:00&heure_fin=20:30"))
    assert re.search(r'name="moment" value="heures" checked', page) and 'name="heure_fin" value="20:30"' in page


def test_chercher_un_nom_sans_accent(accueil, loc):
    page = _prix(accueil, demande(loc, preneur_id="", qui="CHORALE " + loc["tag"]))
    assert "Chorale " + loc["tag"] in page and "Danse " + loc["tag"] not in page
