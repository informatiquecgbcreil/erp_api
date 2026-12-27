"""Nouvelle interface, étape 4 : les statistiques.

La page ne recalcule rien à sa façon : chaque chiffre est comparé ici à celui
de l'analyse détaillée, que les bilans utilisent déjà.
"""
import re
from collections import Counter
from datetime import date

import pytest
from flask_login import login_user
from test_nouvelle_interface import _client_droits, _essayer, _texte, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_personnes import _corps, _lettres
from test_selecteur_ateliers import _client_role

PAGE = "/stats-impact/dashboard"
AUJ = date(2007, 6, 15)
ANNEE = {"date_from": "2007-01-01", "date_to": "2007-12-31"}


@pytest.fixture
def jeu(app):
    """Un secteur inventé, en 2006 et 2007, loin des autres suites."""
    from app.extensions import db
    from app.models import AtelierActivite, Participant, PresenceActivite, Quartier, SessionActivite
    tag = _lettres()
    secteur, voisin = "Stat-" + tag, "Voisin-" + tag
    with app.app_context():
        hauts = Quartier(nom="Hauts " + tag, ville="Ville" + tag, is_qpv=True)
        gare = Quartier(nom="Gare " + tag, ville="Ville" + tag, is_qpv=False)
        ordi = AtelierActivite(nom="Ordi " + tag, secteur=secteur, capacite_defaut=10)
        libre = AtelierActivite(nom="Libre " + tag, secteur=secteur)
        photo = AtelierActivite(nom="Photo " + tag, secteur=secteur, is_active=False)
        chez_eux = AtelierActivite(nom="Couture " + tag, secteur=voisin)
        db.session.add_all([hauts, gare, ordi, libre, photo, chez_eux])
        db.session.flush()

        def personne(prenom, naissance=None, genre=None, quartier=None, type_public="H"):
            p = Participant(nom="Test" + tag, prenom=prenom, created_secteur=secteur, date_naissance=naissance,
                            genre=genre, quartier_id=quartier and quartier.id, type_public=type_public,
                            ville=quartier and quartier.ville)
            db.session.add(p)
            db.session.flush()
            return p

        ana = personne("Ana", date(1940, 1, 1), "Femme", hauts)
        rosa = personne("Rosa", date(1980, 1, 1), "Femme", gare)
        # 17 ans à la fin de la période, bien plus aujourd'hui.
        leo = personne("Léo", date(1990, 6, 1), "Homme", hauts, "B")
        max_ = personne("Max")

        def seance(a, jour, *presents, statut="realisee", genre="COLLECTIF"):
            s = SessionActivite(atelier_id=a.id, secteur=a.secteur, date_session=jour, session_type=genre, statut=statut)
            db.session.add(s)
            db.session.flush()
            for p in presents:
                p, etat = p if isinstance(p, tuple) else (p, "present")
                db.session.add(PresenceActivite(session_id=s.id, participant_id=p.id, presence_type=etat))

        seance(ordi, date(2004, 1, 6), rosa)  # assez d'historique pour comparer les nouveaux
        seance(ordi, date(2006, 1, 10), rosa, ana)
        seance(ordi, date(2006, 10, 10), rosa, ana, leo)  # après le 15 juin : hors comparaison
        seance(photo, date(2006, 3, 7), rosa, max_)
        seance(ordi, date(2007, 1, 9), ana, rosa, (max_, "excuse"))
        seance(ordi, date(2007, 1, 16), ana, leo, (rosa, "retard"))
        seance(ordi, date(2007, 2, 6), ana, rosa, leo, max_, statut="annulee")
        seance(ordi, date(2007, 3, 6), ana)
        seance(libre, date(2007, 3, 8), ana, max_)
        seance(chez_eux, date(2007, 3, 9), rosa)
        db.session.commit()
        return {"tag": tag, "secteur": secteur, "voisin": voisin, "ordi": ordi.id, "libre": libre.id, "photo": photo.id,
                "chez_eux": chez_eux.id}


def _page(app, email, auj=AUJ, **args):
    """Ce que la page affiche, un jour donné."""
    from app.models import User
    from app.nouvelle_interface.statistiques import construire
    with app.test_request_context(PAGE, query_string=args or ANNEE):
        login_user(User.query.filter_by(email=email).one())
        return construire(auj)


@pytest.fixture
def animateur(app, jeu):
    return _client_role(app, "animateur", jeu["secteur"])[1]


def _dico(lignes):
    return {x["nom"]: x["nb"] for x in lignes}


def test_les_quatre_chiffres(app, animateur):
    page = _page(app, animateur)
    assert page["phrase"] == "Du 1er janvier au 15 juin 2007"
    cartes = {c["nom"]: (c["valeur"], c["texte"]) for c in page["cartes"]}
    # Ni l'excusé, ni la séance annulée ; l'an dernier s'arrête au 15 juin lui aussi.
    assert cartes == {"Personnes différentes": ("4", "2 de plus qu'un an plus tôt"),
                      "Présences": ("8", "6 de plus qu'un an plus tôt"),
                      "Nouvelles personnes": ("0", "1 de moins qu'un an plus tôt"),
                      "En quartier prioritaire": ("50 %", "2 personnes sur 4")}
    assert page["cartes"][3]["detail"] == "Quartier inconnu pour 1 personne"


@pytest.mark.parametrize("role, reglages", [("animateur", {}), ("animateur", {"atelier_ids": "ordi"}),
                                            ("direction", {}), ("direction", {"secteur": "voisin"})])
def test_les_memes_chiffres_que_l_analyse_detaillee(app, jeu, role, reglages):
    """Deux écrans qui se contredisent, et plus personne ne croit l'un ni l'autre."""
    from app.models import User
    from app.statsimpact import engine as m
    email = _client_role(app, role, jeu["secteur"])[1]
    args = {**ANNEE, **{k: jeu[v] for k, v in reglages.items()}}
    page = _page(app, email, **args)
    with app.test_request_context(PAGE, query_string=args):
        login_user(User.query.filter_by(email=email).one())
        from flask import request
        flt = m.normalize_filters(request.args)
        volume, publics = m.compute_volume_activity_stats(flt), m.compute_demography_stats(flt)
        fidele = m.compute_participation_frequency_stats(flt)
    kpi = volume["kpi"]
    assert [c["valeur"] for c in page["cartes"][:3]] == [str(kpi[k]) for k in ("uniques", "presences", "new_participants")]
    assert sum(c["nb"] for c in page["rythme"]["colonnes"]) == kpi["presences"] > 0
    assert sum(a["nb"] for a in page["ateliers"]) == kpi["presences"]
    detail = {a["nom"]: (a["presences"], a["uniques"])
              for a in volume["table_ateliers"] if a["presences"]}
    assert {a["nom"]: (a["nb"], a["personnes"]) for a in page["ateliers"] if a["nb"]} == detail
    qui = page["publics"]
    for liste in ("ages", "genres", "types", "quartiers", "villes", "assiduite"):
        assert sum(x["nb"] for x in qui[liste]) == qui["total"] == kpi["uniques"], liste
    assert {k: v for k, v in qui["qpv"].items() if v} == {k: v for k, v in publics["qpv"].items() if v}
    from app.nouvelle_interface.statistiques import AGES
    noms = dict(AGES)
    assert {k: v for k, v in _dico(qui["ages"]).items() if v} == {
        noms[k]: v for k, v in publics["age_buckets"].items() if v}
    assert [x["nb"] for x in qui["assiduite"]] == list(fidele["buckets"].values())


def test_qui_vient(app, jeu, animateur):
    qui = _page(app, animateur)["publics"]
    assert _dico(qui["ages"]) == {"10 ans et moins": 0, "11 à 17 ans": 1, "18 à 25 ans": 0, "26 à 59 ans": 1,
                                  "60 ans et plus": 1, "Âge inconnu": 1}
    assert _dico(qui["genres"]) == {"Femmes et filles": 2, "Hommes et garçons": 1, "Autre ou non renseigné": 1}
    assert _dico(qui["types"]) == {"Habitants": 3, "Bénévoles": 1}
    assert _dico(qui["assiduite"]) == {"Une seule fois": 2, "2 ou 3 fois": 1, "4 à 6 fois": 1, "7 fois et plus": 0}
    # Un seul nom de ville : inutile de le répéter. L'inconnu est dit, en dernier.
    assert [(x["nom"], x["nb"], x["marque"]) for x in qui["quartiers"]] == [
        ("Hauts " + jeu["tag"], 2, "QPV"), ("Gare " + jeu["tag"], 1, ""), ("Quartier inconnu", 1, "")]
    assert [x["nom"] for liste in ("ages", "genres", "quartiers", "villes") for x in qui[liste] if x.get("inconnu")] == [
        "Âge inconnu", "Autre ou non renseigné", "Quartier inconnu", "Ville inconnue"]


def test_les_ateliers(app, jeu, animateur):
    ordi, libre = _page(app, animateur)["ateliers"]
    assert ordi["nom"] == "Ordi " + jeu["tag"] and ordi["compare"]["texte"] == "4 de plus qu'un an plus tôt"
    # 6 présences pour 3 séances tenues de 10 places.
    assert ordi["details"] == "3 personnes, 3 séances, 2 par séance, 20 % des places occupées"
    # Sans nombre de places renseigné, aucun taux : le moteur en supposerait 12.
    assert libre["details"] == "2 personnes, 1 séance, 2 par séance" and libre["compare"] is None
    seul = _page(app, animateur, **ANNEE, atelier_ids=jeu["ordi"])
    assert seul["titre"] == "Ordi " + jeu["tag"] and seul["un_atelier"] and seul["tout"]
    assert seul["cartes"][1]["valeur"] == "6" and not seul["arretes"]


def test_un_atelier_arrete_ne_disparait_pas_en_silence(app, jeu, animateur):
    page = _page(app, animateur)
    assert page["arretes"] == ["Photo " + jeu["tag"]] and "arretes=1" in page["avec_arretes"]
    avec = _page(app, animateur, **ANNEE, arretes="1")
    # Les 2 présences de mars 2006 reviennent dans la comparaison.
    assert avec["cartes"][1]["texte"] == "4 de plus qu'un an plus tôt" and not avec["arretes"]
    assert avec["arretes_compris"] and "arretes" not in avec["sans_arretes"]


def test_le_rythme(app, animateur):
    r = _page(app, animateur)["rythme"]
    assert r["pas"] == "mois" and [(c["court"], c["nb"], c["avant"]) for c in r["colonnes"]] == [
        ("Janv.", 5, 2), ("Févr.", 0, 0), ("Mars", 3, 0), ("Avr.", 0, 0), ("Mai", 0, 0), ("Juin", 0, 0)]
    assert r["phrase"] == "Le plus fort : janvier, 5 présences."
    assert r["colonnes"][0]["phrase"] == "Janvier : 5 présences, contre 2 un an plus tôt."
    r = _page(app, animateur, date_from="2007-01-03", date_to="2007-03-31")["rythme"]
    assert r["pas"] == "semaine" and r["colonnes"][0]["nom"] == "Semaine du 3 janvier"
    assert [c["court"] for c in r["colonnes"] if c["nb"]] == ["8/1", "15/1", "5/3"]
    r = _page(app, animateur, date_from="2003-01-01", date_to="2007-12-31")["rythme"]
    assert r["pas"] == "année" and not r["compare"] and [c["nb"] for c in r["colonnes"]] == [0, 1, 0, 5, 8]


def test_le_29_fevrier():
    from app.nouvelle_interface.accueil import _un_an_avant
    from app.nouvelle_interface.statistiques import _un_an_apres
    assert _un_an_avant(date(2008, 2, 29)) == date(2007, 2, 28)
    assert _un_an_apres(date(2008, 2, 29)) == date(2009, 2, 28)


def test_les_dates(app, animateur):
    # À l'envers : remises dans l'ordre. Une seule : l'autre est complétée.
    assert _page(app, animateur, date_from="2007-12-31", date_to="2007-01-01")["phrase"] == "Du 1er janvier au 15 juin 2007"
    assert _page(app, animateur, date_from="2007-02-01")["phrase"] == "Du 1er février au 15 juin 2007"
    assert _page(app, animateur, date_to="2007-02-28")["phrase"] == "Du 1er janvier au 28 février 2007"
    assert _page(app, animateur, secteur="")["phrase"] == "Du 1er janvier au 15 juin 2007"
    page = _page(app, animateur, date_from="2006-09-01", date_to="2007-06-15")
    assert page["phrase"] == "Du 1er septembre 2006 au 15 juin 2007"
    assert [p["nom"] for p in page["periodes"] if p["ici"]] == ["Depuis la rentrée"]
    # Tout entière dans l'avenir : rien à compter, et pas d'erreur.
    assert _page(app, animateur, date_from="2090-01-01", date_to="2090-12-31")["vide"]


def test_la_premiere_annee_du_logiciel(app, jeu, animateur, monkeypatch):
    """Chaque habitué y paraît « nouveau » : s'y comparer annoncerait une chute."""
    from app.nouvelle_interface import accueil, statistiques
    monkeypatch.setattr(statistiques, "nouveaux_comparables", lambda avant: False)
    cartes = {c["nom"]: c["texte"] for c in _page(app, animateur)["cartes"]}
    assert cartes["Nouvelles personnes"] == "Historique trop court pour comparer"
    assert cartes["Présences"] == "6 de plus qu'un an plus tôt"
    with app.app_context():
        assert accueil.nouveaux_comparables(date(2005, 1, 6)) and not accueil.nouveaux_comparables(date(1950, 1, 1))


def test_chacun_son_secteur(app, jeu, animateur):
    page = _page(app, animateur, **ANNEE, secteur=jeu["voisin"])
    assert page["titre"] == jeu["secteur"] and not page["secteurs"] and not page["filtre"]["secteurs"]
    assert "Couture " + jeu["tag"] not in str(page["ateliers"]) + str([a.nom for a in page["filtre"]["ateliers"]])
    # L'atelier d'un autre secteur, demandé par son numéro : ignoré.
    page = _page(app, animateur, **ANNEE, atelier_ids=jeu["chez_eux"])
    assert page["titre"] == jeu["secteur"] and "Couture " + jeu["tag"] not in str(page["ateliers"])
    direction = _client_role(app, "direction", None)[1]
    page = _page(app, direction)
    assert page["titre"] == "Tous les secteurs"
    ici = {x["nom"]: x["nb"] for x in page["secteurs"]}
    assert (ici[jeu["secteur"]], ici[jeu["voisin"]]) == (8, 1)
    assert not _page(app, direction, **ANNEE, secteur=jeu["voisin"])["secteurs"]
    sans = _page(app, _client_role(app, "animateur", None)[1])
    assert sans["sans_secteur"] and sans["vide"] and not sans["ateliers"] and not sans["arretes"]


def test_les_longues_listes_regroupent_la_fin():
    from app.nouvelle_interface.statistiques import _les_premiers
    compte = Counter({f"Q{i}": 20 - i for i in range(12)})
    compte[None] = 3
    lignes = _les_premiers(compte, 8, 200, "autres quartiers", "Quartier inconnu")
    assert [x["nom"] for x in lignes[8:]] == ["4 autres quartiers", "Quartier inconnu"]
    assert lignes[8]["nb"] == 12 + 11 + 10 + 9
    # « 1 autre quartier » ne dirait pas moins que son nom.
    assert len(_les_premiers(Counter({f"Q{i}": 1 for i in range(9)}), 8, 9, "autres", "")) == 9


# ------------------------------------------------------------------ l'écran

def test_la_page_et_ses_liens(app, jeu):
    client, _ = _essayer(app, "direction", jeu["secteur"])
    page = _corps(client.get(PAGE, query_string={**ANNEE, "secteur": jeu["secteur"]}))
    for texte in ("Personnes différentes", "En quartier prioritaire", "Présences par mois", "Par atelier", "Qui vient ?",
                  "Voir les nombres", "Ordi " + jeu["tag"], "Le compter aussi", "Hauts " + jeu["tag"]):
        assert texte in page, texte
    assert "None" not in page
    liens = {x for x in re.findall(r'href="(/[^"]+)"', page)}
    assert len(liens) > 8
    retours = []
    for lien in liens:
        r = client.get(lien)
        assert r.status_code == 200, lien
        if "/qualite-donnees" in lien or lien.startswith("/stats-impact?"):  # « Retour » ramène à cette page
            retour = re.search(r'href="(/stats-impact/dashboard\?[^"]+)"', _texte(r))[1]
            assert "Stat-" + jeu["tag"] in _corps(client.get(retour))
            retours.append(lien)
    assert len(retours) == 2, liens


def test_les_liens_suivent_les_droits(app, jeu):
    """Un rôle qui n'a que les statistiques n'est envoyé vers aucune page fermée."""
    client = _client_droits(app, "statsimpact:view")
    page = _corps(client.get(PAGE, query_string=ANNEE))
    for lien in set(re.findall(r'href="(/[^"]+)"', page)):
        assert client.get(lien).status_code == 200, lien
    assert _client_droits(app, "dashboard:view").get(PAGE).status_code == 403


def test_l_analyse_detaillee_reste_entiere(app, jeu):
    client, _ = _essayer(app, "direction", jeu["secteur"])
    for args in ({"vue": "complete"}, {"tab": "magato"}, {"group_by": "atelier"}, {"tab": "participants", "secteur": ""}):
        page = _texte(client.get(PAGE, query_string=args))
        assert 'class="filters-panel"' in page and 'name="vue" value="complete"' in page, args
    # Un champ vide envoyé par un formulaire ne compte pas.
    assert 'class="ni-page ' in _texte(client.get(PAGE, query_string={"secteur": "", "q": ""}))
    # Qui garde l'interface habituelle ne voit aucun changement.
    ancien, _ = _client_role(app, "direction", jeu["secteur"])
    page = _texte(ancien.get(PAGE))
    assert 'class="filters-panel"' in page and 'name="vue"' not in page


def test_aucune_presence(app, jeu):
    client, _ = _essayer(app, "animateur", "Vide-" + jeu["tag"])
    page = _corps(client.get(PAGE))
    assert "Aucune présence sur cette période" in page and "ni-rythme" not in page
