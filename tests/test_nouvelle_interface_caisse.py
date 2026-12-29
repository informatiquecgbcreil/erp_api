"""Nouvelle interface : la caisse. Compter pièce par pièce, cocher les chèques
un par un, et un total qui reste celui de l'écran habituel."""
import re
import uuid
from datetime import date, timedelta

import pytest
from test_nouvelle_interface import CSS, _client_droits, _essayer, _texte, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_personnes import _corps


@pytest.fixture
def caisse(app):
    """Une caisse vide, puis ce que chaque test y met."""
    from test_encaissements import _vider
    _vider(app)
    yield _essayer(app, "accueil", None)[0]
    _vider(app)


def _recevoir(app, montant, mode="cheque", nom="Diallo", il_y_a=0, **plus):
    """Un vrai règlement : personne et encaissement. Renvoie la clé du chèque."""
    from app.extensions import db
    from app.models import Participant
    from app.services.encaissements import enregistrer
    with app.app_context():
        p = Participant(nom=nom + uuid.uuid4().hex[:5], prenom="Ana", created_secteur="Numérique")
        db.session.add(p)
        db.session.flush()
        e = enregistrer(montant, mode, participant_id=p.id, date_encaissement=date.today() - timedelta(days=il_y_a),
                        user_id=None, **plus)
        db.session.commit()
        return f"e{e.id}"


def _don(app, montant):
    from app.extensions import db
    from app.models import Don
    with app.app_context():
        d = Don(numero=int(uuid.uuid4().int % 10**8), annee=2026, donateur_nom="Mécène", date_don=date.today(), montant=montant,
                forme_don="numeraire", mode_versement="cheque")
        db.session.add(d)
        db.session.commit()
        return f"d{d.id}"


def _etat(app):
    from app.services.caisse import cheques_a_deposer, etat_caisse
    with app.app_context():
        c = cheques_a_deposer()
        return {**etat_caisse(), "liste": [x["cle"] for x in c["liste"]], "anciens": [x["cle"] for x in c["anciens"]], "ecart": c["ecart"]}


def _deposer(client, *cheques, especes="0", suivre=False, **plus):
    return client.post("/caisse/depot", data={"montant_especes": especes, "cheques_coches": "1", "cheque": list(cheques),
                                              "jeton": uuid.uuid4().hex, **plus}, follow_redirects=suivre)


def _mouvements(app, genre):
    from app.models import CaisseMouvement
    with app.app_context():
        return [(m.canal, m.montant, m.nb_cheques, m.detail, m.ecart)
                for m in CaisseMouvement.query.filter_by(type_mouvement=genre).order_by(CaisseMouvement.id)]


# ------------------------------------------------------------- compter

def test_compter_piece_par_piece(app, caisse):
    _recevoir(app, 86.42, "especes")
    page = _corps(caisse.get("/caisse"))
    assert "86,42\u00a0€" in page and 'data-attendu="8642"' in page and "jamais été comptée" in page
    r = caisse.post("/caisse/comptage", data={"par_piece": "1", "nb_5000": "1", "nb_1000": "3", "nb_200": "3", "nb_20": "2", "nb_2": "1", "nb_1": ""},
                    follow_redirects=True)
    assert _mouvements(app, "comptage") == [("especes", 86.42, None, '{"5000": 1, "1000": 3, "200": 3, "20": 2, "2": 1}', 0)]
    page = _corps(r)
    assert "compte juste" in page and "1 × 50\u00a0€, 3 × 10\u00a0€, 3 × 2\u00a0€, 2 × 20 centimes, 1 × 2 centimes" in page
    # Un écart se dit avec des mots.
    r = caisse.post("/caisse/comptage", data={"par_piece": "1", "nb_5000": "1"}, follow_redirects=True)
    assert "il manquait 36,42\u00a0€" in _corps(r)


@pytest.mark.parametrize("saisie, dit", [({}, "Indiquez combien"), ({"nb_500": "deux"}, "deux"), ({"nb_500": "-1"}, "-1"),
                                         ({"nb_500": "1,5"}, "1,5"), ({"nb_500": "²"}, "²"), ({"nb_500": "99999"}, "99999")])
def test_un_comptage_illisible_ne_s_enregistre_pas(app, caisse, saisie, dit):
    page = _texte(caisse.post("/caisse/comptage", data={"par_piece": "1", **saisie}, follow_redirects=True))
    assert dit in page and _mouvements(app, "comptage") == []


def test_une_caisse_vide_se_compte_aussi(app, caisse):
    caisse.post("/caisse/comptage", data={"par_piece": "1", "nb_5000": "0"})
    assert [(m[1], m[4]) for m in _mouvements(app, "comptage")] == [(0, 0)]


def test_l_ancien_comptage_marche_toujours(app, caisse):
    caisse.post("/caisse/comptage", data={"montant_constate": "12,50"})
    assert [(m[1], m[3]) for m in _mouvements(app, "comptage")] == [(12.5, None)]


# ------------------------------------------------------ aller à la banque

def test_deposer_les_cheques_coches(app, caisse):
    from app.extensions import db
    from app.models import CaisseMouvement, Don, Encaissement
    _recevoir(app, 80, "especes")
    un, deux, trois, don = (_recevoir(app, 30, numero_cheque="0012345"), _recevoir(app, 45.5), _recevoir(app, 10), _don(app, 100))
    caisse.post("/caisse/fond", data={"montant": "50"})
    page = _corps(caisse.get("/caisse"))
    assert "50\u00a0€ pour rendre la monnaie, 80\u00a0€ à porter à la banque" in page and 'value="80"' in page
    assert "185,50\u00a0€" in page and "4 chèques attendent la banque" in page and "n° 0012345" in page and "Mécène (don)" in page
    assert len(re.findall(r'name="cheque"[^>]* checked', page)) == 4  # tous cochés d'avance
    r = _deposer(caisse, un, deux, don, especes="80")
    bordereau = _texte(caisse.get(r.location))
    assert "Détail des chèques" in bordereau and "0012345" in bordereau and "45.50" in bordereau and "Mécène" in bordereau
    assert [m[:3] for m in _mouvements(app, "depot")] == [("especes", 80, None), ("cheque", 175.5, 3)]
    e = _etat(app)
    assert (e["liste"], e["anciens"], e["cheques_en_attente"], e["ecart"]) == ([trois], [], 10, 0)
    with app.app_context():
        depot = CaisseMouvement.query.filter_by(type_mouvement="depot", canal="cheque").one().id
        assert {db.session.get(Encaissement, int(c[1:])).depot_id for c in (un, deux)} == {depot}
        assert db.session.get(Don, int(don[1:])).depot_id == depot


def test_un_cheque_ne_part_pas_deux_fois(app, caisse):
    """Deux postes ont la même liste sous les yeux."""
    un, deux = _recevoir(app, 30), _recevoir(app, 30)
    _deposer(caisse, un)
    page = _texte(_deposer(caisse, un, deux, suivre=True))
    assert "attend plus" in page and _etat(app)["liste"] == [deux]
    assert len(_mouvements(app, "depot")) == 1
    # Ni un chèque inventé, ni un double clic.
    assert "attend plus" in _texte(_deposer(caisse, "e999999999", "n'importe quoi", suivre=True))
    jeton = uuid.uuid4().hex
    for _ in range(2):
        _deposer(caisse, deux, jeton=jeton)
    assert len(_mouvements(app, "depot")) == 2 and _etat(app)["liste"] == []


def test_un_depot_vide_ne_s_enregistre_pas(app, caisse):
    _recevoir(app, 30)
    _deposer(caisse)
    assert _mouvements(app, "depot") == [] and _etat(app)["cheques_en_attente"] == 30


def test_un_cheque_annule_quitte_la_liste(app, caisse):
    from app.extensions import db
    from app.models import Encaissement
    from app.services.encaissements import contre_passer
    un, deux = _recevoir(app, 30), _recevoir(app, 45)
    with app.app_context():
        contre_passer(db.session.get(Encaissement, int(un[1:])), motif="erreur de personne")
        db.session.commit()
    e = _etat(app)
    assert (e["liste"], e["cheques_en_attente"], e["ecart"]) == ([deux], 45, 0)


def test_un_cheque_revenu_impaye_ne_retire_rien_aux_autres(app, caisse):
    """Déposé, puis refusé par la banque : il n'était plus dans la caisse."""
    from app.extensions import db
    from app.models import Encaissement
    from app.services.encaissements import contre_passer
    un, deux = _recevoir(app, 30), _recevoir(app, 45)
    _deposer(caisse, un)
    with app.app_context():
        contre_passer(db.session.get(Encaissement, int(un[1:])), motif="chèque impayé")
        db.session.commit()
    e = _etat(app)
    assert (e["liste"], e["cheques_en_attente"], e["ecart"]) == ([deux], 45, 0)


def test_un_don_annule_apres_son_depot(app, caisse):
    don, deux = _don(app, 100), _recevoir(app, 45)
    _deposer(caisse, don)
    direction = _essayer(app, "direction", None)[0]
    direction.post(f"/dons/{don[1:]}/annuler", data={"motif": "chèque sans provision"})
    e = _etat(app)
    assert (e["liste"], e["cheques_en_attente"], e["ecart"]) == ([deux], 45, 0)


def test_les_anciens_depots_ne_disaient_pas_quels_cheques(app, caisse):
    """Avant la mise à jour : un total, sans détail. Les plus anciens sont
    supposés partis, et l'écran le dit au lieu de réclamer des chèques absents."""
    vieux, moyen, neuf = _recevoir(app, 30, il_y_a=40), _recevoir(app, 45, il_y_a=20), _recevoir(app, 10)
    caisse.post("/caisse/depot", data={"montant_especes": "0", "montant_cheques": "75", "nb_cheques": "2"})
    e = _etat(app)
    assert (e["liste"], e["anciens"], e["ecart"]) == ([neuf], [vieux, moyen], 0)
    page = _corps(caisse.get("/caisse"))
    assert "Un chèque manque à la liste" in page and len(re.findall(r'name="cheque"[^>]* checked', page)) == 1
    # C'était en fait le chèque du milieu qui était resté : on peut le cocher à la place.
    _deposer(caisse, vieux)
    assert _mouvements(app, "depot")[-1][:3] == ("cheque", 75, 2)  # 30 > 10 en attente : refusé
    _deposer(caisse, neuf)
    assert _etat(app)["cheques_en_attente"] == 0


def test_un_ancien_depot_qui_ne_tombe_pas_juste(app, caisse):
    _recevoir(app, 30, il_y_a=3), _recevoir(app, 45)
    caisse.post("/caisse/depot", data={"montant_especes": "0", "montant_cheques": "40", "nb_cheques": "1"})
    page = _corps(caisse.get("/caisse"))
    assert "Cochez seulement ceux que vous avez en main" in page and not re.findall(r'name="cheque"[^>]* checked', page)


# ------------------------------------------------------ annuler un dépôt

def _dernier_depot(app):
    from app.models import CaisseMouvement
    with app.app_context():
        return CaisseMouvement.query.filter_by(type_mouvement="depot", origine_id=None).order_by(CaisseMouvement.id.desc()).first().id


def _annuler(client, depot, motif="un chèque coché en trop"):
    return _texte(client.post(f"/caisse/depot/{depot}/annuler", data={"motif": motif}, follow_redirects=True))


def test_annuler_un_depot_rend_les_especes_et_les_cheques(app, caisse):
    _recevoir(app, 80, "especes")
    un, deux, don = _recevoir(app, 30, numero_cheque="0012345"), _recevoir(app, 45), _don(app, 100)
    avant = _etat(app)
    bordereau = _deposer(caisse, un, don, especes="80").location
    assert 'class="annuler-depot' in _texte(caisse.get(bordereau))
    page = _annuler(caisse, _dernier_depot(app))
    assert "Les chèques attendent de nouveau la banque" in page and "espèces sont de nouveau attendues" in page
    apres = _etat(app)
    for cle in ("theorique_especes", "cheques_en_attente", "ecart", "anciens"):
        assert apres[cle] == avant[cle], cle
    assert set(apres["liste"]) == {un, deux, don}
    # Rien n'est effacé : le bordereau dit qu'il ne vaut plus, avec ses chèques.
    vieux = _texte(caisse.get(bordereau))
    assert "DÉPÔT ANNULÉ" in vieux and "un chèque coché en trop" in vieux and "0012345" in vieux and "Mécène" in vieux
    assert 'class="annuler-depot' not in vieux
    journal = _corps(caisse.get("/caisse"))
    assert "Dépôt annulé : espèces" in journal and "Dépôt annulé : 2 chèques" in journal and journal.count("(annulé depuis)") == 2
    assert "(annulé)" in _texte(caisse.get("/caisse?vue=complete"))
    # Et on refait le bon dépôt.
    _deposer(caisse, un, especes="80")
    assert _etat(app)["cheques_en_attente"] == 145


def test_un_depot_ne_s_annule_qu_une_fois_et_avec_un_motif(app, caisse):
    un = _recevoir(app, 30)
    _deposer(caisse, un)
    depot = _dernier_depot(app)
    assert "Dites pourquoi" in _annuler(caisse, depot, "  ") and _etat(app)["cheques_en_attente"] == 0
    _annuler(caisse, depot)
    assert "déjà annulé" in _annuler(caisse, depot) and _etat(app)["cheques_en_attente"] == 30
    # Ni l'annulation elle-même, ni un comptage ne s'annulent.
    caisse.post("/caisse/comptage", data={"montant_constate": "0"})
    from app.models import CaisseMouvement
    with app.app_context():
        autres = [m.id for m in CaisseMouvement.query.filter(CaisseMouvement.id != depot)]
    for autre in autres:
        assert "pas un dépôt" in _annuler(caisse, autre)
    assert len(_mouvements(app, "depot")) == 2


def test_apres_un_comptage_les_especes_ne_comptent_pas_double(app, caisse):
    """Le dépôt n'a jamais eu lieu, la caisse a été comptée : 80 € y étaient,
    le comptage les a déjà retrouvés. L'annulation ne doit pas en réclamer 160."""
    _recevoir(app, 80, "especes")
    un = _recevoir(app, 30)
    bordereau = _deposer(caisse, un, especes="80").location
    caisse.post("/caisse/comptage", data={"montant_constate": "80"})
    assert _etat(app)["theorique_especes"] == 80
    assert "le total des espèces ne changera pas" in _texte(caisse.get(bordereau))
    assert "ne change pas : la caisse a été comptée depuis" in _annuler(caisse, _dernier_depot(app))
    e = _etat(app)
    assert (e["theorique_especes"], e["cheques_en_attente"], e["liste"]) == (80, 30, [un])


def test_annuler_un_ancien_depot_sans_detail(app, caisse):
    vieux, neuf = _recevoir(app, 30, il_y_a=20), _recevoir(app, 45)
    caisse.post("/caisse/depot", data={"montant_especes": "0", "montant_cheques": "30", "nb_cheques": "1"})
    assert _etat(app)["anciens"] == [vieux]
    _annuler(caisse, _dernier_depot(app))
    e = _etat(app)
    assert (e["liste"], e["anciens"], e["cheques_en_attente"]) == ([vieux, neuf], [], 75)


def test_annuler_un_depot_dont_un_cheque_est_revenu_impaye(app, caisse):
    from app.extensions import db
    from app.models import Encaissement
    from app.services.encaissements import contre_passer
    un, deux = _recevoir(app, 30), _recevoir(app, 45)
    _deposer(caisse, un, deux)
    with app.app_context():
        contre_passer(db.session.get(Encaissement, int(un[1:])), motif="chèque impayé")
        db.session.commit()
    _annuler(caisse, _dernier_depot(app))
    e = _etat(app)
    assert (e["liste"], e["cheques_en_attente"], e["ecart"]) == ([deux], 45, 0)


# ------------------------------------------------------------ le reste

def test_une_sortie_d_argent_s_ecrit_sans_signe_moins(app, caisse):
    _recevoir(app, 80, "especes")
    caisse.post("/caisse/ajustement", data={"montant": "12", "motif": "timbres", "sens": "sortie"})
    assert _etat(app)["theorique_especes"] == 68
    page = _corps(caisse.get("/caisse"))
    assert "-12\u00a0€" in page and "timbres" in page


def test_voir_sans_pouvoir_toucher(app, caisse):
    client = _client_droits(app, "dashboard:view", "caisse:view")
    page = _corps(client.get("/caisse"))
    assert "Il doit y avoir en espèces" in page and "<form" not in page and "Qui doit payer" not in page
    _deposer(caisse, _recevoir(app, 30))
    depot = _dernier_depot(app)
    assert 'class="annuler-depot' not in _texte(client.get(f"/caisse/depot/{depot}/bordereau"))
    for geste in ("comptage", "depot", "ajustement", "fond", f"depot/{depot}/annuler"):
        assert client.post("/caisse/" + geste, data={"montant": "5"}).status_code == 403


def test_l_ecran_complet_reste_la(app, caisse):
    page = _texte(caisse.get("/caisse?vue=complete"))
    assert 'class="ni-page ' not in page and "montant_constate" in page


def test_le_numero_du_cheque_part_avec_les_donnees_personnelles(app, caisse):
    from app.extensions import db
    from app.models import Encaissement
    from app.services.participant_suppression import supprimer_definitivement
    cle = _recevoir(app, 30, numero_cheque="0012345")
    with app.app_context():
        e = db.session.get(Encaissement, int(cle[1:]))
        supprimer_definitivement(e.participant)
        db.session.commit()
        e = db.session.get(Encaissement, int(cle[1:]))
        assert (e.montant, e.numero_cheque, e.participant_id) == (30, None, None)
    assert "30\u00a0€" in _corps(caisse.get("/caisse")) and _etat(app)["liste"] == [cle]


def _migration(nom):
    import importlib.util
    chemin = next((CSS.parents[3] / "migrations" / "versions").glob(nom + "_*.py"))
    spec = importlib.util.spec_from_file_location("migration_" + nom, chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_la_migration_des_annulations_se_rejoue():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    import sqlalchemy as sa
    module = _migration("f2c7a9e4b6d1")
    with sa.create_engine("sqlite://").begin() as cx, Operations.context(MigrationContext.configure(cx)):
        module.upgrade()
        cx.execute(sa.text("CREATE TABLE caisse_mouvement (id INTEGER PRIMARY KEY, montant FLOAT)"))
        cx.execute(sa.text("INSERT INTO caisse_mouvement (montant) VALUES (12.5), (7)"))
        module.upgrade()
        module.upgrade()
        assert cx.execute(sa.text("SELECT montant, origine_id FROM caisse_mouvement")).all() == [(12.5, None), (7, None)]
        module.downgrade()
        module.downgrade()
        assert {c["name"] for c in sa.inspect(cx).get_columns("caisse_mouvement")} == {"id", "montant"}


def test_la_migration_des_cheques_se_rejoue():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    import sqlalchemy as sa
    module = _migration("e6b1d4a8f3c2")
    moteur = sa.create_engine("sqlite://")

    def colonnes(cx, table):
        return {c["name"] for c in sa.inspect(cx).get_columns(table)}
    with moteur.begin() as cx, Operations.context(MigrationContext.configure(cx)):
        module.upgrade()  # tables absentes : rien à faire, et surtout pas de plantage
        for table in ("caisse_mouvement", "encaissement", "don"):
            cx.execute(sa.text(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, montant FLOAT)"))
            cx.execute(sa.text(f"INSERT INTO {table} (montant) VALUES (12.5)"))
        module.upgrade()
        module.upgrade()
        assert {"numero_cheque", "depot_id"} <= colonnes(cx, "encaissement") and "depot_id" in colonnes(cx, "don")
        assert "detail" in colonnes(cx, "caisse_mouvement")
        assert cx.execute(sa.text("SELECT montant, depot_id, numero_cheque FROM encaissement")).one() == (12.5, None, None)
        module.downgrade()
        module.downgrade()
        assert colonnes(cx, "encaissement") == {"id", "montant"}
