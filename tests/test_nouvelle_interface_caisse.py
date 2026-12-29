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
    for geste in ("comptage", "depot", "ajustement", "fond"):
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


def test_la_migration_des_cheques_se_rejoue():
    import importlib.util
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    import sqlalchemy as sa
    chemin = next((CSS.parents[3] / "migrations" / "versions").glob("e6b1d4a8f3c2_*.py"))
    spec = importlib.util.spec_from_file_location("migration_cheques", chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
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
