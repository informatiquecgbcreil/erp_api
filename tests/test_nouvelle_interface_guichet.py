"""Nouvelle interface : inscriptions, guichet, qui doit payer.

Ce qui est vérifié ici : une somme reçue n'est comptée qu'une fois et jamais
au-delà de ce qui est dû, une personne déjà connue ne se crée pas en double, et
rien ne s'ouvre qui serait fermé dans les écrans habituels.
"""
import re
import uuid
from datetime import date, timedelta

import pytest
from test_nouvelle_interface import _client_droits, _essayer, _texte, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_personnes import AJAX, _corps, _lettres
from test_selecteur_ateliers import _client_role

ANNEE = 2043
INDEX, IMPAYES = "/inscriptions-annuelles/", "/impayes"


@pytest.fixture
def jeu(app):
    """Trois dettes dans le secteur (une famille, une personne, un bulletin sans
    fiche qui ressemble à une fiche), une autre ailleurs."""
    from app.extensions import db
    from app.models import AtelierActivite, Cotisation, InscriptionAnnuelle, InscriptionAnnuelleMembre, Participant, TarifBareme
    from app.services.inscriptions_annuelles import appliquer_ateliers, creer_participant
    tag, tel = _lettres(), str(uuid.uuid4().int)[:8]
    secteur = "Guichet-" + tag
    with app.app_context():
        TarifBareme.query.filter_by(annee_scolaire=ANNEE).delete()
        for code, montant in (("adhesion_individuelle", 8), ("adhesion_familiale", 12), ("participation", 15)):
            db.session.add(TarifBareme(annee_scolaire=ANNEE, type_tarif=code, montant=montant, date_debut=date(2000, 1, 1)))
        couture = AtelierActivite(nom="Couture " + tag, secteur=secteur)
        cuisine = AtelierActivite(nom="Cuisine " + tag, secteur=secteur)
        db.session.add_all([couture, cuisine])
        db.session.flush()

        def bulletin(prenom, nom, s=secteur, famille=(), **plus):
            i = InscriptionAnnuelle(annee_scolaire=ANNEE, prenom=prenom, nom=nom + tag, date_inscription=date.today(),
                                    type_inscription="familiale" if famille else "individuelle", created_secteur=s,
                                    secteur_orienteur=s, **plus)
            for ordre, p in enumerate(famille):
                i.membres.append(InscriptionAnnuelleMembre(prenom=p, nom=nom + tag, ordre=ordre, date_naissance=date(2033, 1, 1 + ordre)))
            db.session.add(i)
            appliquer_ateliers(i, [str(couture.id)])
            db.session.commit()
            return i
        fatou = bulletin("Fatou", "Diallo", famille=("Awa", "Moussa"), telephone=" ".join(["06"] + [tel[i:i + 2] for i in range(0, 8, 2)]), date_naissance=date(1990, 1, 1))
        jean = bulletin("Jean", "Petit")
        for i in (fatou, jean):
            creer_participant(i, user_id=None, secteur=secteur)
        db.session.add(Participant(nom="Verne" + tag, prenom="Colette", created_secteur=secteur, ville="Beauvais"))
        db.session.commit()
        colette = bulletin("Colette", "Verne")
        loin = bulletin("Zoé", "Loin", s="Ailleurs-" + tag)
        creer_participant(loin, user_id=None, secteur="Ailleurs-" + tag)
        assert Cotisation.query.filter_by(foyer_id=fatou.foyer_id).count() == 1
        return {"tag": tag, "tel": "06" + tel, "secteur": secteur, "couture": couture.id, "cuisine": cuisine.id,
                "fatou": fatou.id, "foyer": fatou.foyer_id, "p_fatou": fatou.participant_id,
                "jean": jean.id, "p_jean": jean.participant_id, "colette": colette.id, "loin": loin.id, "p_loin": loin.participant_id}


@pytest.fixture
def accueil(app, jeu):
    """Le poste d'accueil : toutes les inscriptions, tous les paiements, la caisse."""
    return _essayer(app, "accueil", None)[0]


def _lire(app, modele, **criteres):
    import app.models as m
    with app.app_context():
        return [{c.name: getattr(x, c.name) for c in x.__table__.columns}
                for x in getattr(m, modele).query.filter_by(**criteres).order_by(getattr(m, modele).id)]


def _reste(app, bulletin):
    from app.extensions import db
    from app.models import InscriptionAnnuelle
    from app.services.inscriptions_annuelles import etat_reglement
    with app.app_context():
        return etat_reglement(db.session.get(InscriptionAnnuelle, bulletin))["reste"]


# --------------------------------------------------------- les inscriptions

def test_la_liste_compte_cherche_et_filtre(jeu, accueil):
    page = _corps(accueil.get(f"{INDEX}?annee={ANNEE}&q={jeu['tag']}"))
    assert "Toutes : 4" in page and "À régler : 4" in page and "Pas encore venues : 4" in page
    assert "À relier à une fiche : 1" in page
    assert "Famille, 3 personnes" in page and "Reste 57\u00a0€" in page and "Reste 23\u00a0€" in page
    seule = _corps(accueil.get(f"{INDEX}?annee={ANNEE}&q={jeu['tag']}&filtre=a_relier"))
    assert "Colette Verne" in seule and "Fatou" not in seule and "1 inscription<" in seule
    # Par téléphone, dicté par paires.
    assert "Fatou" in _corps(accueil.get(f"{INDEX}?annee={ANNEE}&q=" + "+".join(re.findall("..", jeu["tel"]))))
    # La même liste au fil des lettres, et l'écran habituel intact.
    morceau = _texte(accueil.get(f"/inscriptions/chercher?annee={ANNEE}&q=couture{jeu['tag']}", headers=AJAX))
    assert "Personne à ce nom" in morceau and "<html" not in morceau
    assert "Exporter en XLSX" in _texte(accueil.get(f"{INDEX}?annee={ANNEE}&vue=complete"))
    assert "Exporter en XLSX" in _texte(accueil.get(f"{INDEX}?annee={ANNEE}&benevoles=1"))


def test_le_detail_dit_ce_qui_reste_et_propose_la_fiche_qui_ressemble(app, jeu, accueil):
    page = _corps(accueil.get(f"{INDEX}?annee={ANNEE}&i={jeu['colette']}"))
    assert "Une fiche lui ressemble" in page and "Première venue attendue" in page and "0\u00a0€ payés sur 23\u00a0€" in page
    fiche = _lire(app, "Participant", nom="Verne" + jeu["tag"])[0]["id"]
    r = accueil.post(f"/inscriptions-annuelles/{jeu['colette']}/rattacher", data={"participant_id": fiche, "ecran": "simple"})
    assert r.status_code == 302 and r.location.endswith(f"?annee={ANNEE}&i={jeu['colette']}")
    assert _lire(app, "InscriptionAnnuelle", id=jeu["colette"])[0]["participant_id"] == fiche
    assert len(_lire(app, "Participant", nom="Verne" + jeu["tag"])) == 1
    apres = _corps(accueil.get(r.location))
    assert "Une fiche lui ressemble" not in apres and "Ouvrir sa fiche" in apres


def test_sans_fiche_ressemblante_on_dit_quelqu_un_d_autre(app, jeu, accueil):
    r = accueil.post(f"/inscriptions-annuelles/{jeu['colette']}/creer-participant", data={"ecran": "simple"})
    assert r.status_code == 302 and f"i={jeu['colette']}" in r.location
    assert len(_lire(app, "Participant", nom="Verne" + jeu["tag"])) == 2


def test_un_autre_secteur_reste_ferme(app, jeu):
    client = _essayer(app, "responsable_secteur", jeu["secteur"])[0]
    page = _corps(client.get(f"{INDEX}?annee={ANNEE}"))
    assert "Fatou" in page and "Zoé" not in page
    assert "suivie par un autre secteur" in _corps(client.get(f"{INDEX}?annee={ANNEE}&i={jeu['loin']}"))
    assert client.get(f"/inscriptions/{jeu['loin']}/resume", headers=AJAX).status_code in (403, 404)
    liste = _corps(client.get(f"{IMPAYES}?annee={ANNEE}"))
    assert "Fatou" in liste and "Jean" in liste and "Zoé" not in liste
    assert client.get(f"/paiements/p{jeu['p_loin']}?annee={ANNEE}", headers=AJAX).status_code == 404
    for geste in ("encaisser", "relancer"):
        assert client.post(f"/paiements/p{jeu['p_loin']}/{geste}", data={"annee": ANNEE, "montant": "5", "mode": "especes"}).status_code == 404
    # Une personne du même nom suivie ailleurs se signale, sans coordonnées ni lien.
    morceau = _texte(client.get(f"/inscriptions/ressemblances?annee={ANNEE}&prenom=Zoé&nom=Loin{jeu['tag']}", headers=AJAX))
    assert "Fiche suivie par" in morceau and "Reprendre" not in morceau


def test_encaisser_depuis_l_inscription_avec_le_numero_du_cheque(app, jeu, accueil):
    url = f"/inscriptions-annuelles/{jeu['jean']}/reglement"
    jeton = uuid.uuid4().hex
    envoi = {"ecran": "simple", "montant": "10,50", "mode": "cheque", "numero_cheque": " 0012345 ", "jeton": jeton}
    r = accueil.post(url, data=envoi)
    assert r.status_code == 302 and f"i={jeu['jean']}" in r.location
    page = _texte(accueil.get(r.location))
    assert "10,50\u00a0€ notés pour Jean" in page and "Il reste 12,50\u00a0€ à payer" in page
    accueil.post(url, data=envoi)  # double clic
    encaisses = _lire(app, "Encaissement", inscription_annuelle_id=jeu["jean"])
    assert [(e["montant"], e["mode"], e["numero_cheque"]) for e in encaisses] == [(10.5, "cheque", "0012345")]
    # Une somme trop forte est de la monnaie à rendre, pas une recette.
    r = accueil.post(url, data={"ecran": "simple", "montant": "50", "mode": "especes", "jeton": uuid.uuid4().hex}, follow_redirects=True)
    assert "plus que ce qui reste" in _texte(r) and _reste(app, jeu["jean"]) == 12.5
    # Le numéro tapé avant de changer d'avis ne s'accroche pas à des espèces.
    accueil.post(url, data={"ecran": "simple", "montant": "2,50", "mode": "especes", "numero_cheque": "99", "jeton": uuid.uuid4().hex})
    assert _lire(app, "Encaissement", inscription_annuelle_id=jeu["jean"])[-1]["numero_cheque"] is None


def test_un_paiement_simultane_ne_depasse_pas_le_reste(app, jeu, accueil):
    """Deux postes ouvrent la même personne et encaissent chacun la totalité."""
    for _ in range(2):
        accueil.post(f"/inscriptions-annuelles/{jeu['jean']}/reglement",
                     data={"ecran": "simple", "montant": "23", "mode": "especes", "jeton": uuid.uuid4().hex})
    assert [e["montant"] for e in _lire(app, "Encaissement", inscription_annuelle_id=jeu["jean"])] == [23]


# --------------------------------------------------------------- le guichet

def _envoi(jeu, prenom="Omar", nom=None, **plus):
    return {"ecran": "simple", "annee": ANNEE, "jeton": uuid.uuid4().hex, "prenom": prenom, "nom": nom or "Nouveau" + jeu["tag"],
            "type_inscription": "individuelle", "mode": "plus_tard", **plus}


def test_inscrire_une_famille_et_encaisser_en_une_fois(app, jeu, accueil):
    page = _corps(accueil.get(f"{INDEX}nouvelle?annee={ANNEE}"))
    assert "Adhésion simple : 8\u00a0€" in page and "Participation : 15\u00a0€ par personne" in page and "Couture " + jeu["tag"] in page
    r = accueil.post(f"{INDEX}nouvelle", data=_envoi(
        jeu, type_inscription="familiale", membre_prenom=["Lina", ""], membre_nom=["", ""], membre_date_naissance=["2035-02-03", ""],
        ateliers=[jeu["couture"], jeu["cuisine"]], mode="cheque", montant="30", numero_cheque="77"))
    assert r.status_code == 302 and r.location.endswith("/faite")
    faite = _corps(accueil.get(r.location))
    assert "Omar Nouveau" in faite and "et sa famille" in faite and "30\u00a0€ payés, il reste 12\u00a0€ à payer" in faite
    i = _lire(app, "InscriptionAnnuelle", nom="Nouveau" + jeu["tag"])[0]
    assert i["participant_id"] and i["foyer_id"]
    assert sorted(p["prenom"] for p in _lire(app, "Participant", nom="Nouveau" + jeu["tag"])) == ["Lina", "Omar"]
    assert [(e["montant"], e["numero_cheque"]) for e in _lire(app, "Encaissement", inscription_annuelle_id=i["id"])] == [(30, "77")]


def test_un_double_clic_ne_cree_pas_deux_inscriptions(app, jeu, accueil):
    envoi = _envoi(jeu, mode="especes", montant="23")
    premier, second = accueil.post(f"{INDEX}nouvelle", data=envoi), accueil.post(f"{INDEX}nouvelle", data=envoi)
    assert premier.location == second.location
    # Sans paiement, c'est le nom qui protège : on demande avant de recommencer.
    encore = accueil.post(f"{INDEX}nouvelle", data=_envoi(jeu))
    assert encore.status_code == 200 and "a déjà une inscription cette année" in _corps(encore)
    assert len(_lire(app, "InscriptionAnnuelle", nom="Nouveau" + jeu["tag"])) == 1
    # Un vrai homonyme passe, une fois confirmé — et sa fiche n'est pas devinée.
    r = accueil.post(f"{INDEX}nouvelle", data=_envoi(jeu, meme_nom="1"))
    assert r.status_code == 302 and "Une fiche lui ressemble" in _corps(accueil.get(r.location))
    assert len(_lire(app, "Participant", nom="Nouveau" + jeu["tag"])) == 1


@pytest.mark.parametrize("faute, dit", [({"mode": "especes", "montant": "12o"}, "12o"),
                                        ({"mode": "especes", "montant": "500"}, "plus que ce qui reste"),
                                        ({"type_inscription": "familiale", "membre_prenom": [""], "membre_nom": ["Oublié"],
                                          "membre_date_naissance": [""]}, "Il manque un prénom"),
                                        ({"email": "pas-une-adresse"}, "e-mail invalide")])
def test_une_faute_ne_perd_rien_et_n_enregistre_rien(app, jeu, accueil, faute, dit):
    r = accueil.post(f"{INDEX}nouvelle", data=_envoi(jeu, telephone="06 99 88 77 66", ateliers=[jeu["couture"]], **faute))
    page = _corps(r)
    assert r.status_code == 200 and dit in page and "06 99 88 77 66" in page and "checked" in page.split("Couture " + jeu["tag"])[0][-60:]
    assert _lire(app, "InscriptionAnnuelle", nom="Nouveau" + jeu["tag"]) == []


def test_reprendre_une_fiche_relie_sans_doublon(app, jeu, accueil):
    fiche = _lire(app, "Participant", nom="Verne" + jeu["tag"])[0]["id"]
    morceau = _texte(accueil.get(f"/inscriptions/ressemblances?annee={ANNEE - 1}&prenom=colette&nom=VERNE{jeu['tag']}", headers=AJAX))
    assert f"participant_id={fiche}" in morceau and "Reprendre sa fiche" in morceau
    page = _corps(accueil.get(f"{INDEX}nouvelle?annee={ANNEE - 1}&participant_id={fiche}"))
    assert "Sa fiche est reprise" in page and f'value="Verne{jeu["tag"]}"' in page
    accueil.post(f"{INDEX}nouvelle", data=_envoi(jeu, "Colette", "Verne" + jeu["tag"], annee=ANNEE - 1, participant_id=fiche))
    neuf = _lire(app, "InscriptionAnnuelle", nom="Verne" + jeu["tag"], annee_scolaire=ANNEE - 1)
    assert [i["participant_id"] for i in neuf] == [fiche]
    # Déjà inscrite : on ouvre son inscription au lieu d'en refaire une.
    r = accueil.get(f"{INDEX}nouvelle?annee={ANNEE - 1}&participant_id={fiche}")
    assert r.status_code == 302 and f"i={neuf[0]['id']}" in r.location


def test_sans_tarif_on_inscrit_quand_meme(app, jeu, accueil):
    page = _corps(accueil.get(f"{INDEX}nouvelle?annee={ANNEE + 40}"))
    assert "pas complet : prévenez la direction" in page
    r = accueil.post(f"{INDEX}nouvelle", data=_envoi(jeu, annee=ANNEE + 40))
    assert "Montant à préciser" in _corps(accueil.get(r.location))


def test_sans_le_droit_d_encaisser_la_somme_ne_passe_pas(app, jeu):
    client = _client_droits(app, "dashboard:view", "inscriptions_annuelles:view", "inscriptions_annuelles:edit",
                            "inscriptions_annuelles:tous_secteurs")
    assert "Somme reçue" not in _corps(client.get(f"{INDEX}nouvelle?annee={ANNEE}"))
    client.post(f"{INDEX}nouvelle", data=_envoi(jeu, mode="especes", montant="23"))
    i = _lire(app, "InscriptionAnnuelle", nom="Nouveau" + jeu["tag"])[0]
    assert _lire(app, "Encaissement", inscription_annuelle_id=i["id"]) == []


# ----------------------------------------------------------- qui doit payer

def test_une_ligne_par_famille_la_plus_grosse_somme_d_abord(jeu, accueil):
    page = _corps(accueil.get(f"{IMPAYES}?annee={ANNEE}&q={jeu['tag']}"))
    noms = re.findall(r"<span><strong>(\w+) ", page)
    assert noms[0] == "Fatou" and sorted(noms) == ["Colette", "Fatou", "Jean", "Zoé"]
    assert "57\u00a0€" in page and "Famille, 3 personnes" in page
    # On cherche souvent une famille par un enfant.
    assert re.findall(r"<span><strong>(\w+) ", _corps(accueil.get(f"{IMPAYES}?annee={ANNEE}&q=moussa+{jeu['tag']}"))) == ["Fatou"]
    assert re.findall(r"<span><strong>(\w+) ", _corps(accueil.get(f"{IMPAYES}?annee={ANNEE}&q={jeu['tel']}"))) == ["Fatou"]
    assert 'class="ni-page ' not in _texte(accueil.get(f"{IMPAYES}?annee={ANNEE}&vue=complete"))


def test_une_seule_somme_regle_la_famille_l_adhesion_d_abord(app, jeu, accueil):
    cle, jeton = f"f{jeu['foyer']}", uuid.uuid4().hex
    envoi = {"annee": ANNEE, "montant": "20", "mode": "especes", "jeton": jeton}
    r = accueil.post(f"/paiements/{cle}/encaisser", data=envoi, follow_redirects=True)
    assert "20\u00a0€ notés pour Fatou" in _texte(r) and "Il reste 37\u00a0€ à payer" in _texte(r)
    accueil.post(f"/paiements/{cle}/encaisser", data=envoi)  # double clic
    encaisses = _lire(app, "Encaissement", foyer_id=jeu["foyer"])
    assert [e["montant"] for e in encaisses] == [20]
    paiements = _lire(app, "Paiement", encaissement_id=encaisses[0]["id"])
    types = {c["id"]: c["type_cotisation"] for c in _lire(app, "Cotisation", annee_scolaire=ANNEE)}
    assert [(types[p["cotisation_id"]], p["montant"]) for p in paiements] == [("adhesion_familiale", 12), ("participation", 8)]
    assert _reste(app, jeu["fatou"]) == 37  # l'inscription et la liste disent la même chose
    # Trop, zéro, illisible, mode inconnu : rien.
    for montant, mode in (("38", "especes"), ("0", "especes"), ("1x", "especes"), ("", "especes"), ("5", "troc")):
        accueil.post(f"/paiements/{cle}/encaisser", data={"annee": ANNEE, "montant": montant, "mode": mode, "jeton": uuid.uuid4().hex})
    assert len(_lire(app, "Encaissement", foyer_id=jeu["foyer"])) == 1
    fini = accueil.post(f"/paiements/{cle}/encaisser", data={"annee": ANNEE, "montant": "37", "mode": "carte", "jeton": uuid.uuid4().hex},
                        follow_redirects=True)
    assert "Tout est réglé" in _corps(fini)
    assert "Fatou" not in _corps(accueil.get(f"{IMPAYES}?annee={ANNEE}&q={jeu['tag']}"))


def test_un_bulletin_sans_fiche_s_encaisse_depuis_la_liste(app, jeu, accueil):
    page = _corps(accueil.get(f"{IMPAYES}?annee={ANNEE}&i=b{jeu['colette']}"))
    action = re.search(r'action="([^"]+/reglement)"', page)[1]
    r = accueil.post(action, data={"ecran": "paiements", "montant": "23", "mode": "especes", "jeton": uuid.uuid4().hex})
    assert r.status_code == 302 and r.location.endswith(f"/impayes?annee={ANNEE}&i=b{jeu['colette']}")
    assert "Tout est réglé" in _corps(accueil.get(r.location)) and _reste(app, jeu["colette"]) == 0


def test_la_date_de_relance_s_affiche_et_ne_se_double_pas(app, jeu, accueil):
    from app.extensions import db
    from app.models import SuiviRappel
    cle = f"p{jeu['p_jean']}"
    liste = f"{IMPAYES}?annee={ANNEE}&q={jeu['tag']}"
    assert "Dernière relance" not in _corps(accueil.get(liste))
    for _ in range(2):
        accueil.post(f"/paiements/{cle}/relancer", data={"annee": ANNEE})
    page = _corps(accueil.get(liste))
    assert page.count("Dernière relance : aujourd") == 1
    with app.app_context():
        r = SuiviRappel.query.filter(SuiviRappel.titre.contains("Jean Petit" + jeu["tag"])).one()
        assert r.categorie == "cotisation" and r.echeance == date.today() + timedelta(days=14)
        r.created_at -= timedelta(days=20)
        db.session.commit()
    # Trois semaines plus tard : la nouvelle remplace l'ancienne dans « À traiter ».
    accueil.post(f"/paiements/{cle}/relancer", data={"annee": ANNEE})
    with app.app_context():
        statuts = [r.statut for r in SuiviRappel.query.filter(SuiviRappel.titre.contains("Jean Petit" + jeu["tag"])).order_by(SuiviRappel.id)]
    assert statuts == ["fait", "ouvert"]
    # Une famille et un bulletin sans fiche se relancent aussi.
    for autre in (f"f{jeu['foyer']}", f"b{jeu['colette']}"):
        assert "Dernière relance : aujourd" in _corps(accueil.post(f"/paiements/{autre}/relancer", data={"annee": ANNEE}, follow_redirects=True))


def test_voir_sans_pouvoir_encaisser(app, jeu):
    client = _client_droits(app, "dashboard:view", "cotisations:view", "scope:all_secteurs")
    page = _corps(client.get(f"{IMPAYES}?annee={ANNEE}&i=p{jeu['p_jean']}"))
    assert "Jean" in page and "Somme reçue" not in page and "Noter une relance" not in page
    assert client.post(f"/paiements/p{jeu['p_jean']}/encaisser", data={"annee": ANNEE, "montant": "1", "mode": "especes"}).status_code == 403
    # Sans « voir les inscriptions », un bulletin sans fiche ne se montre pas non plus.
    assert "Personne à ce nom" in _corps(client.get(f"{IMPAYES}?annee={ANNEE}&q=Verne{jeu['tag']}"))


@pytest.mark.parametrize("cle", ["p0", "f999999999", "b999999999", "x1", "p1p2", "p٣"])
def test_une_adresse_inventee_ne_casse_rien(accueil, cle):
    assert "existe plus" in _corps(accueil.get(IMPAYES, query_string={"annee": ANNEE, "i": cle}))
    assert accueil.get(f"/paiements/{cle}?annee={ANNEE}", headers=AJAX).status_code == 404
    assert accueil.post(f"/paiements/{cle}/encaisser", data={"annee": ANNEE}).status_code == 404


def test_l_interface_habituelle_ne_change_pas(app, jeu):
    """Ni ses écrans, ni l'endroit où mènent ses gestes."""
    client, _ = _client_role(app, "direction", None)
    for url in (INDEX, INDEX + "nouvelle", IMPAYES, "/caisse"):
        page = _texte(client.get(url + f"?annee={ANNEE}"))
        assert "ni-page" not in page and "nouvelle.css" not in page
    r = client.post(f"/inscriptions-annuelles/{jeu['jean']}/reglement", data={"montant": "30", "mode": "especes"})
    assert r.location.endswith(f"/inscriptions-annuelles/{jeu['jean']}")
    assert _lire(app, "Encaissement", inscription_annuelle_id=jeu["jean"])[0]["montant"] == 30  # le trop-perçu y reste possible
