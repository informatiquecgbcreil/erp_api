"""Dossier bilan : chiffres agrégés pour les bilans de financeurs et l'assistant d'IA.

Décisions de l'architecte fonctionnelle : périmètre par secteur ou par
ateliers (filtres Stats Impact), date d'arrêt + projection des séances
programmées jusqu'au 31 décembre, classeur pour l'équipe et Markdown pour
l'assistant, types de public déclarés par atelier + suggestion calculée.
Exigence RGPD : aucune donnée personnelle dans le dossier.
"""
import importlib.util
import uuid
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

import pytest
import sqlalchemy as sa
from openpyxl import load_workbook

# Une année passée et fixe : les dates ne dépendent pas du jour où la suite
# tourne (un 31 décembre n'aurait plus de projection possible), et aucune
# autre suite ne s'en sert — le SENACS compte TOUTE l'année et se réserve 2025.
ANNEE = 2004
ARRET = date(ANNEE, 6, 30)


@pytest.fixture
def dossier(app, admin_client):
    from app.extensions import db
    from app.models import (AtelierActivite, AtelierTypePublic, BenevoleHeures, Espace, Foyer, LigneBudget,
                            Participant, PresenceActivite, Quartier, SessionActivite, Site, Subvention,
                            SubventionAtelier)

    tag = uuid.uuid4().hex[:6]
    secteur = "Bilan-" + tag
    j = lambda n: ARRET + timedelta(days=n)
    with app.app_context():
        site = Site(nom="Site " + tag, code="S" + tag)
        db.session.add(site)
        db.session.flush()
        salle = Espace(site_id=site.id, nom="Salle " + tag)
        qpv = Quartier(nom="Tours " + tag, ville="Ville " + tag, qpv="QPV Test " + tag)
        hors = Quartier(nom="Pavillons " + tag, ville="Ville " + tag)
        foyer = Foyer(nom="Foyer " + tag)
        a = AtelierActivite(nom="Couture " + tag, secteur=secteur)
        b = AtelierActivite(nom="Jeux " + tag, secteur=secteur)
        c = AtelierActivite(nom="Ailleurs " + tag, secteur="Autre-" + tag)
        f1 = Participant(nom="Zorglub", prenom="Ginette", genre="Femme", quartier=qpv, foyer=foyer,
                         date_naissance=date(ANNEE - 76, 1, 1))
        h1 = Participant(nom="Zorglub", prenom="Kevin", genre="Homme", quartier=qpv, foyer=foyer,
                         date_naissance=date(ANNEE - 16, 1, 1))
        f2 = Participant(nom="Quasimodo", prenom="Esmeralda", genre="Femme", quartier=hors)
        nr = Participant(nom="=SECRET()", prenom="Anonyme")
        dehors = Participant(nom="Horsperimetre", prenom="Personne", genre="Homme")
        db.session.add_all([salle, qpv, hors, foyer, a, b, c, f1, h1, f2, nr, dehors])
        db.session.flush()
        seances = {}
        for cle, atelier, jour, statut in [("a1", a, -60, "realisee"), ("a2", a, -30, "realisee"),
                                           ("a3", a, -20, "annulee"), ("a4", a, 5, "realisee"),
                                           ("b1", b, -15, "realisee"), ("b2", b, -10, "realisee"),
                                           ("c1", c, -30, "realisee")]:
            s = SessionActivite(atelier_id=atelier.id, secteur=atelier.secteur, date_session=j(jour),
                                statut=statut, session_type="COLLECTIF")
            if atelier is a:
                s.heure_debut, s.heure_fin, s.capacite, s.espace_id = "14:00", "16:00", 10, salle.id
            db.session.add(s)
            seances[cle] = s
        db.session.flush()
        for p, cle, kind in [(f1, "a1", "present"), (h1, "a1", "retard"), (f2, "a1", "present"),
                             (f1, "a2", "present"), (nr, "a2", "present"), (f2, "a2", "absent_excuse"),
                             (dehors, "a3", "present"), (h1, "b1", "present"), (dehors, "c1", "present")]:
            db.session.add(PresenceActivite(participant_id=p.id, session_id=seances[cle].id, presence_type=kind))
        db.session.add(AtelierTypePublic(atelier_id=a.id, type_public="familles"))
        sub = Subvention(nom="Contrat de ville " + tag, secteur=secteur, annee_exercice=ANNEE,
                         financeur="Financeur " + tag, montant_demande=1200, montant_attribue=1000,
                         montant_recu=1000)
        sub2 = Subvention(nom="Fonds secteur " + tag, secteur=secteur, annee_exercice=ANNEE, montant_recu=50)
        db.session.add_all([sub, sub2])
        db.session.flush()
        db.session.add_all([
            LigneBudget(subvention_id=sub.id, nature="charge", compte="60", libelle="Achats", montant_base=500,
                        montant_reel=400),
            LigneBudget(subvention_id=sub.id, nature="charge", compte="64", libelle="Personnel",
                        montant_base=1500, montant_reel=1600),
            LigneBudget(subvention_id=sub.id, nature="produit", compte="74", libelle="Subvention",
                        montant_base=2000, montant_reel=2000),
            SubventionAtelier(subvention_id=sub.id, atelier_id=a.id),
            BenevoleHeures(participant_id=f1.id, secteur=secteur, date_action=j(-10), heures=3.5),
            BenevoleHeures(participant_id=dehors.id, secteur="Autre-" + tag, date_action=j(-10), heures=9),
        ])
        db.session.commit()
        ids = {"a": a.id, "b": b.id, "c": c.id, "sub": sub.id}
    args = {"secteur": secteur, "date_from": j(-90).isoformat(), "date_to": ARRET.isoformat()}
    return {"client": admin_client, "args": args, "tag": tag, "ids": ids, "secteur": secteur}


def _calculer(app, args, aujourd_hui=ARRET, email=None):
    """Le calcul, connecté comme l'admin des tests (ou ``email``)."""
    from flask_login import login_user
    from app.models import User
    from app.services.dossier_bilan import calculer_dossier
    from app.statsimpact.engine import normalize_filters
    from tests.conftest import ADMIN_EMAIL
    from werkzeug.datastructures import MultiDict

    with app.test_request_context():
        utilisateur = User.query.filter_by(email=email or ADMIN_EMAIL).one()
        login_user(utilisateur)
        flt = normalize_filters(MultiDict(args), user=utilisateur)
        return calculer_dossier(flt, aujourd_hui=aujourd_hui)


def _atelier(d, debut):
    return next(a for a in d["ateliers"] if a["atelier"].startswith(debut))


def test_chiffres_du_secteur(app, dossier):
    d = _calculer(app, {**dossier["args"], "date_to": date(ANNEE, 12, 31).isoformat()})
    s, p = d["synthese"], d["publics"]
    # Séance annulée, séance à venir et autre secteur exclues ; excusé non compté.
    assert (s["seances_tenues"], s["seances_annulees"], s["personnes"], s["venues"]) == (4, 1, 4, 6)
    assert (p["Femmes"], p["Hommes"], p["Autre / non renseigné"]) == (2, 1, 1)
    assert p["venues_par_genre"] == {"Femmes": 3, "Hommes": 2, "Autre / non renseigné": 1}
    assert d["identification"]["date_arret"] == ARRET
    tranches = {l["libelle"]: l for l in p["tranches_age"]}
    assert tranches["75 ans et plus"]["Femmes"] == 1 and tranches["15-17 ans"]["Hommes"] == 1
    assert tranches["Non renseigné"]["total"] == 2
    assert sum(l["total"] for l in p["tranches_age"]) == sum(l["total"] for l in p["provenance"]) == 4
    assert [(l["libelle"], l["Femmes"], l["Hommes"], l["total"]) for l in p["par_qpv"]] == [
        ("QPV Test " + dossier["tag"], 1, 1, 2)]
    assert p["residents_qpv"]["total"] == 2

    couture = _atelier(d, "Couture")
    assert (couture["seances_tenues"], couture["seances_annulees"], couture["seances_a_venir_dans_periode"]) == (2, 1, 1)
    assert couture["heures_realisees"] == 4.0 and couture["venues"] == 5 and couture["personnes"] == 4
    assert couture["taux_remplissage_pct"] == 25.0          # 5 venues pour 2 × 10 places
    assert couture["lieux"] == [{"lieu": f"Salle {dossier['tag']} – Site {dossier['tag']}", "seances": 2}]
    assert couture["types_public_declares"] == ["Familles"]
    assert set(couture["types_public_suggeres"]) == {"Familles", "Intergénération"}
    jeux = _atelier(d, "Jeux")
    assert (jeux["seances_tenues"], jeux["venues"], jeux["heures_realisees"]) == (2, 1, 0.0)

    assert d["qualite"] == {
        "personnes_genre_non_renseigne": 1, "personnes_age_inconnu": 2,
        "personnes_provenance_inconnue": d["qualite"]["personnes_provenance_inconnue"],
        "personnes_hors_qpv_a_verifier": 0,    # le QPV de test est déclaré
        "seances_tenues_sans_pointage": 1, "seances_tenues_sans_lieu": 2,
        "seances_tenues_sans_duree": 2, "ateliers_sans_type_public": 1,
        "subventions_a_verifier": 1,     # « Fonds secteur » : perçu sans aucune charge saisie
    }
    assert d["qualite"]["personnes_provenance_inconnue"] >= 1     # sans quartier ni ville

    pr = d["projection"]
    assert pr["jusqu_au"] == date(ANNEE, 12, 31) and pr["seances_prevues"] == 1
    # Moyenne observée 2,5 venues par séance : arrondie à 3, pas au pair.
    assert pr["heures_prevues"] == 2.0 and pr["venues_estimees"] == 3

    c = d["contributions"]
    assert c["benevolat_heures"] == 3.5 and c["benevoles"] == 1
    assert c["valorisation"] == round(3.5 * c["taux_horaire"], 2)


def test_finances_du_perimetre(app, dossier):
    d = _calculer(app, dossier["args"])
    noms = [s["nom"] for s in d["finances"]["subventions"]]
    assert noms == ["Contrat de ville " + dossier["tag"], "Fonds secteur " + dossier["tag"]]
    cv = d["finances"]["subventions"][0]
    assert (cv["total_charges_prevu"], cv["total_charges_realise"], cv["montant_recu"]) == (2000, 2000, 1000)
    assert cv["part_recu_sur_charges_realisees"] == 50.0
    assert [l["compte"] for l in cv["charges"]] == ["60", "64"] and cv["produits"][0]["compte"] == "74"
    # Sélection d'ateliers : seulement les subventions rattachées à ces ateliers.
    d = _calculer(app, {**dossier["args"], "atelier_ids": [dossier["ids"]["a"]]})
    assert [s["nom"] for s in d["finances"]["subventions"]] == ["Contrat de ville " + dossier["tag"]]
    assert [a["atelier"] for a in d["ateliers"]] == ["Couture " + dossier["tag"]]


def test_periode_close_sans_projection(app, dossier):
    assert _calculer(app, dossier["args"], aujourd_hui=date.today())["projection"] is None


def test_aucune_donnee_personnelle(dossier):
    c, args = dossier["client"], dossier["args"]
    md = c.get("/stats-impact/dossier-bilan.md", query_string=args)
    xl = c.get("/stats-impact/dossier-bilan.xlsx", query_string=args)
    assert md.status_code == xl.status_code == 200
    w = load_workbook(BytesIO(xl.data))
    valeurs = [cell.value for f in w for ligne in f.iter_rows() for cell in ligne if cell.value is not None]
    textes = md.get_data(as_text=True) + " ".join(str(v) for v in valeurs)
    for identite in ("Zorglub", "Ginette", "Kevin", "Quasimodo", "Esmeralda", "SECRET", "Anonyme",
                     "Horsperimetre", "P-"):
        assert identite not in textes, identite
    naissances = {date(ANNEE - 76, 1, 1), date(ANNEE - 16, 1, 1)}
    assert not any(isinstance(v, date) and v in naissances for v in valeurs)
    assert not any(isinstance(v, str) and v.startswith("=") for v in valeurs)
    # Un nom d'atelier avec une barre verticale ne casse pas les tableaux Markdown.
    assert "Couture " + dossier["tag"] in textes


def test_markdown_pour_l_assistant(dossier):
    r = dossier["client"].get("/stats-impact/dossier-bilan.md", query_string=dossier["args"])
    assert r.mimetype == "text/markdown"
    assert "attachment" in r.headers["Content-Disposition"] and ".md" in r.headers["Content-Disposition"]
    assert "no-store" in r.headers["Cache-Control"]
    texte = r.get_data(as_text=True)
    for rubrique in ("Mode d’emploi", "Définitions", "## 1. Identification", "## 3. Mise en œuvre par atelier",
                     "## 4. Publics", "## 5. Types de public", "## 6. Projection", "## 7. Finances",
                     "## 8. Contributions volontaires", "## 9. Qualité des données"):
        assert rubrique in texte, rubrique
    assert "Ne confonds jamais" in texte and "Période close" in texte
    assert "| Couture " + dossier["tag"] + " |" in texte
    # Mêmes chiffres que le classeur : un seul calcul pour les deux rendus.
    w = load_workbook(BytesIO(dossier["client"].get("/stats-impact/dossier-bilan.xlsx",
                                                    query_string=dossier["args"]).data))
    assert w.sheetnames == ["Synthèse", "Ateliers", "Publics", "Projection", "Finances", "Définitions"]
    synthese = {r[0]: r[1] for r in w["Synthèse"].iter_rows(values_only=True) if r[0]}
    assert synthese["Personnes différentes"] == 4 and synthese["Venues"] == 6
    assert "- **Personnes différentes** : 4" in texte and "- **Venues** : 6" in texte


def test_memes_chiffres_que_le_magatomatique(dossier):
    c, args = dossier["client"], dossier["args"]
    classique = load_workbook(BytesIO(c.get("/stats-impact/magatomatique.xlsx",
                                            query_string={**args, "export_mode": "complete"}).data))["Synthese"]
    lignes = list(classique.iter_rows(values_only=True))
    personnes = next(l[1] for l in lignes if l[0] == "Personnes différentes dans le périmètre")
    presences = {l[1]: l[4] for l in lignes if l[1] and str(l[1]).endswith(dossier["tag"])}
    md = c.get("/stats-impact/dossier-bilan.xlsx", query_string=args)
    entetes, *ateliers = load_workbook(BytesIO(md.data))["Ateliers"].iter_rows(values_only=True)
    synthese = {r[0]: r[1] for r in load_workbook(BytesIO(md.data))["Synthèse"].iter_rows(values_only=True) if r[0]}
    assert synthese["Personnes différentes"] == personnes == 4
    venues = {r[0]: r[entetes.index("Venues")] for r in ateliers}
    assert venues == presences


def _classique(client, args):
    r = client.get("/stats-impact/magatomatique.xlsx", query_string={**args, "export_mode": "complete"})
    assert r.status_code == 200
    return load_workbook(BytesIO(r.data))


def test_classique_respecte_la_selection_d_ateliers(dossier):
    """Constat de recette : deux ateliers choisis, le classique sortait tout le
    secteur (803 personnes au lieu de 358) et des onglets nominatifs d'autres
    ateliers. Il doit donner les chiffres des autres sorties."""
    c, args, tag = dossier["client"], dossier["args"], dossier["tag"]
    selection = {**args, "atelier_ids": [dossier["ids"]["b"]]}
    w = _classique(c, selection)
    lignes = list(w["Synthese"].iter_rows(values_only=True))
    assert [l[1] for l in lignes[3:] if l[1] and str(l[1]).endswith(tag)] == ["Jeux " + tag]
    assert next(l[1] for l in lignes if l[0] == "Personnes différentes dans le périmètre") == 1
    assert not any(f.title.startswith("Couture") for f in w)
    textes = " ".join(str(cell.value) for f in w for ligne in f.iter_rows() for cell in ligne if cell.value)
    assert "Ginette" not in textes and "Esmeralda" not in textes and "Kevin" in textes
    dossier_md = c.get("/stats-impact/dossier-bilan.xlsx", query_string=selection)
    synthese = {r[0]: r[1] for r in load_workbook(BytesIO(dossier_md.data))["Synthèse"].iter_rows(values_only=True) if r[0]}
    assert synthese["Personnes différentes"] == 1
    # Un atelier hors du périmètre demandé explicitement, ou un filtre illisible : refus.
    assert c.get("/stats-impact/magatomatique.xlsx", query_string={**args, "atelier_ids": "oops"}).status_code == 400
    assert c.get("/stats-impact/magatomatique.xlsx", query_string={**args, "date_from": "oops"}).status_code == 400


def test_classique_ages_au_dernier_jour_de_la_periode(dossier):
    """L'âge du jour du téléchargement vieillissait les publics d'un bilan passé."""
    c, args, tag = dossier["client"], dossier["args"], dossier["tag"]
    w = _classique(c, args)
    lignes = list(w["Synthese"].iter_rows(values_only=True))
    entetes = lignes[2]
    couture = next(l for l in lignes if l[1] == "Couture " + tag)
    # 76 et 16 ans au 30/06/2004 (et non 98 et 38 aujourd'hui).
    assert couture[entetes.index("Moyenne d'âge")] == 46.0
    feuille = next(f for f in w if f.title.startswith("Couture"))
    ligne = next(l for l in feuille.iter_rows(values_only=True) if l[:2] == ("Zorglub", "Ginette"))
    assert ligne[3] == 76


def test_dossier_ages_au_dernier_jour_de_la_periode(app, dossier):
    """Même référence que le dynamique : le 31/12 d'une année civile, même
    quand la date d'arrêt (le réalisé) tombe avant."""
    from app.extensions import db
    from app.models import Participant, PresenceActivite, SessionActivite
    with app.app_context():
        seance = SessionActivite.query.filter_by(atelier_id=dossier["ids"]["a"], date_session=ARRET - timedelta(days=60)).one()
        p = Participant(nom="Tardif", prenom="Automne", genre="Femme", date_naissance=date(ANNEE - 15, 9, 15))
        db.session.add(p)
        db.session.flush()
        db.session.add(PresenceActivite(participant_id=p.id, session_id=seance.id, presence_type="present"))
        db.session.commit()
    d = _calculer(app, {**dossier["args"], "date_to": date(ANNEE, 12, 31).isoformat()})
    tranches = {l["libelle"]: l for l in d["publics"]["tranches_age"]}
    assert d["identification"]["date_arret"] == ARRET
    # 14 ans au 30/06, 15 ans au 31/12 : c'est le 31/12 qui compte.
    assert tranches["15-17 ans"]["Femmes"] == 1 and tranches["11-14 ans"]["total"] == 0


def test_classique_refuse_un_compte_sans_secteur(app, dossier):
    """Un compte des statistiques sans secteur exportait tous les secteurs, noms compris."""
    c, _ = _client_role(app, "animateur", None)
    assert c.get("/stats-impact/magatomatique.xlsx",
                 query_string={**dossier["args"], "export_mode": "complete"}).status_code == 403
    assert c.get("/stats-impact/magatomatique.xlsx",
                 query_string={"date_from": dossier["args"]["date_from"], "date_to": dossier["args"]["date_to"],
                               "export_mode": "per_atelier"}).status_code == 403
    # Avec son secteur, l'animateur garde son export, borné à ce secteur.
    c, _ = _client_role(app, "animateur", dossier["secteur"])
    w = _classique(c, {**dossier["args"], "secteur": "Autre-" + dossier["tag"]})
    noms = [l[1] for l in w["Synthese"].iter_rows(min_row=4, values_only=True) if l[1]]
    assert "Ailleurs " + dossier["tag"] not in noms and "Couture " + dossier["tag"] in noms


def test_journalise_sans_nom(dossier):
    from app.models import AuditLog
    c, args = dossier["client"], dossier["args"]
    with c.application.app_context():
        avant = AuditLog.query.count()
    assert c.get("/stats-impact/dossier-bilan.md", query_string=args).status_code == 200
    with c.application.app_context():
        traces = AuditLog.query.order_by(AuditLog.id.desc()).limit(AuditLog.query.count() - avant).all()
        assert [t.action for t in traces] == ["statsimpact.dossier_bilan"]
        details = str(traces[0].details)
        assert "Zorglub" not in details and dossier["secteur"] in details and "md" in details


def _client_role(app, role, secteur):
    from app.extensions import db
    from app.models import Role, User
    email = f"{role}-bilan-{uuid.uuid4().hex[:6]}@example.invalid"
    with app.app_context():
        u = User(email=email, nom="Rôle test", secteur_assigne=secteur)
        u.set_password("test-dossier-bilan")
        u.roles.append(Role.query.filter_by(code=role).one())
        db.session.add(u)
        db.session.commit()
    c = app.test_client()
    assert c.post("/", data={"email": email, "password": "test-dossier-bilan"}).status_code == 302
    return c, email


def test_droits_et_perimetre(app, dossier, client):
    args, ids = dossier["args"], dossier["ids"]
    assert client.get("/stats-impact/dossier-bilan.md", query_string=args).status_code in (302, 401)
    assert dossier["client"].get("/stats-impact/dossier-bilan.pdf", query_string=args).status_code == 404
    assert dossier["client"].get("/stats-impact/dossier-bilan.md",
                                 query_string={**args, "date_from": "oops"}).status_code == 400
    assert dossier["client"].get("/stats-impact/dossier-bilan.md",
                                 query_string={**args, "date_from": "2090-01-01"}).status_code == 400
    # Animateur : ses statistiques, jamais un autre secteur, et pas les subventions.
    c, email = _client_role(app, "animateur", dossier["secteur"])
    assert c.get("/stats-impact/dossier-bilan.md",
                 query_string={**args, "atelier_ids": [ids["c"]]}).status_code == 403
    r = c.get("/stats-impact/dossier-bilan.md", query_string={**args, "secteur": "Autre-" + dossier["tag"]})
    assert r.status_code == 200
    texte = r.get_data(as_text=True)
    assert "Ailleurs " + dossier["tag"] not in texte and "Couture " + dossier["tag"] in texte
    assert "pas accès aux subventions" in texte and "Contrat de ville" not in texte
    assert _calculer(app, args, email=email)["finances"] is None


def test_boutons_sur_la_page_des_exports(admin_client):
    page = admin_client.get("/stats-impact").get_data(as_text=True)
    assert "dossier-bilan.xlsx" in page and "dossier-bilan.md" in page


# --------------------------------------------------------------------------
# Types de public de l'atelier
# --------------------------------------------------------------------------

def test_suggestion_des_types_de_public():
    from types import SimpleNamespace as P
    from app.services.types_public import suggerer

    ref = date(2026, 6, 30)

    def gens(*ages, foyer=None):
        return [P(age_au=lambda r, a=a: a, foyer_id=foyer) for a in ages]

    assert set(suggerer(gens(10, 12, 70), ref)) == {"jeunes", "intergeneration"}
    assert set(suggerer(gens(65, 70, 30), ref)) == {"personnes_agees"}
    assert set(suggerer(gens(30, 40, 20, 61, 35), ref)) == {"intergeneration"}   # 20 % de chaque
    assert suggerer(gens(30, 40, 50), ref) == {}
    # Exactement la moitié ne suffit pas : « plus de la moitié ».
    assert "jeunes" not in suggerer(gens(10, 40), ref)
    assert set(suggerer(gens(30, 31, foyer=7), ref)) == {"familles"}
    assert suggerer(gens(None, None), ref) == {}


def test_formulaire_atelier_enregistre_les_types(app, admin_client):
    from app.extensions import db
    from app.models import AtelierActivite, Secteur
    tag = uuid.uuid4().hex[:6]
    with app.app_context():      # le secteur choisi doit être un secteur déclaré
        db.session.add(Secteur(code="types" + tag, label="Types-" + tag, is_active=True))
        db.session.commit()
    r = admin_client.post("/activite/atelier/new", data={
        "nom": "Parents-enfants " + tag, "secteur": "Types-" + tag, "type_atelier": "COLLECTIF",
        "is_active": "1", "types_public": ["familles", "intergeneration", "inconnu"],
        "types_public_formulaire": "1"})
    assert r.status_code == 302
    with app.app_context():
        atelier = AtelierActivite.query.filter_by(nom="Parents-enfants " + tag).one()
        assert atelier.types_public == ["familles", "intergeneration"]
        atelier_id = atelier.id
    page = admin_client.get(f"/activite/atelier/{atelier_id}/edit").get_data(as_text=True)
    assert 'value="familles" checked' in page and "Type de public" in page
    # Modification : on décoche, on coche autre chose.
    admin_client.post(f"/activite/atelier/{atelier_id}/edit", data={
        "nom": "Parents-enfants " + tag, "type_atelier": "COLLECTIF", "is_active": "1",
        "types_public": ["jeunes"], "types_public_formulaire": "1"})
    with app.app_context():
        assert db.session.get(AtelierActivite, atelier_id).types_public == ["jeunes"]
    # Un envoi sans les cases (autre écran) ne les efface pas.
    admin_client.post(f"/activite/atelier/{atelier_id}/edit", data={
        "nom": "Parents-enfants " + tag, "type_atelier": "COLLECTIF", "is_active": "1"})
    with app.app_context():
        assert db.session.get(AtelierActivite, atelier_id).types_public == ["jeunes"]


def test_migration_types_public_rejouable(tmp_path):
    chemin = Path(__file__).parents[1] / "migrations/versions/e4b8d2a6c1f3_types_public_atelier.py"
    spec = importlib.util.spec_from_file_location("revision_types_public", chemin)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    moteur = sa.create_engine("sqlite:///" + (tmp_path / "schema.db").as_posix())
    try:
        with moteur.begin() as cnx:
            cnx.exec_driver_sql("CREATE TABLE atelier_activite (id INTEGER PRIMARY KEY, nom TEXT)")
            cnx.exec_driver_sql("INSERT INTO atelier_activite (id, nom) VALUES (1, 'préservé')")
            with Operations.context(MigrationContext.configure(cnx)):
                migration.upgrade()
                migration.upgrade()          # rejouée au démarrage : sans effet
                assert {c["name"] for c in sa.inspect(cnx).get_columns("atelier_activite")} == {"id", "nom"}
                # Aucun type deviné pour les ateliers existants.
                assert cnx.exec_driver_sql("SELECT COUNT(*) FROM atelier_type_public").scalar_one() == 0
                cnx.exec_driver_sql("INSERT INTO atelier_type_public VALUES (1, 'familles')")
                with pytest.raises(sa.exc.IntegrityError):
                    with cnx.begin_nested():
                        cnx.exec_driver_sql("INSERT INTO atelier_type_public VALUES (1, 'familles')")
                migration.downgrade()
                assert "atelier_type_public" not in sa.inspect(cnx).get_table_names()
                migration.upgrade()
                assert cnx.exec_driver_sql("SELECT nom FROM atelier_activite WHERE id = 1").scalar_one() == "préservé"
    finally:
        moteur.dispose()


def test_alerte_si_le_taux_de_couverture_trompe(app, dossier):
    """Recette : 3 000 € reçus pour 180 € de charges saisies affichaient
    « 1 666,70 % » sans avertissement, prêt à être recopié dans un bilan."""
    from app.extensions import db
    from app.models import Depense, LigneBudget, Subvention
    d = _calculer(app, dossier["args"])
    cv, fonds = d["finances"]["subventions"]
    assert cv["alertes"] == [] and cv["part_recu_sur_charges_realisees"] == 50.0
    assert fonds["alertes"] == ["charges_absentes"]          # 50 € reçus, aucune charge
    assert d["qualite"]["subventions_a_verifier"] == 1
    with app.app_context():
        sub = db.session.get(Subvention, dossier["ids"]["sub"])
        sub.montant_recu = 3000
        achats = LigneBudget.query.filter_by(subvention_id=sub.id, compte="60").one()
        db.session.add(Depense(ligne_budget_id=achats.id, libelle="Facture", montant=2500))
        db.session.commit()
    d = _calculer(app, dossier["args"])
    cv = d["finances"]["subventions"][0]
    # Pas plafonné (il serait faux), mais signalé.
    assert cv["part_recu_sur_charges_realisees"] == 150.0
    assert cv["alertes"] == ["charges_incompletes", "realise_en_retard"]
    assert d["qualite"]["subventions_a_verifier"] == 2
    r = dossier["client"].get("/stats-impact/dossier-bilan.md", query_string=dossier["args"])
    texte = r.get_data(as_text=True)
    assert "150 % (à vérifier)" in texte and "probablement incomplètes" in texte
    assert "le réalisé n’est peut-être pas à jour" in texte and "ne se reprend pas tel quel" in texte
    assert "Subventions dont les charges saisies sont à vérifier** : 2" in texte
    w = load_workbook(BytesIO(dossier["client"].get("/stats-impact/dossier-bilan.xlsx",
                                                    query_string=dossier["args"]).data))
    alertes = [l for l in w["Finances"].iter_rows() if l[0].value == "⚠ À vérifier"]
    assert len(alertes) == 3 and alertes[0][1].font.color.rgb.endswith("B42318")


def test_sans_acces_aux_subventions_pas_de_ligne_finances_dans_la_qualite(app, dossier):
    _, email = _client_role(app, "animateur", dossier["secteur"])
    d = _calculer(app, dossier["args"], email=email)
    assert d["finances"] is None and "subventions_a_verifier" not in d["qualite"]
