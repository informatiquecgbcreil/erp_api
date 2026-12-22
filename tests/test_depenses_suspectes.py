"""La liste « Dépenses à vérifier ».

Les défauts corrigés en décembre 2026 ont pu laisser en base des dépenses à
0 € et des répartitions restées à l'ancien montant. Cette liste est le seul
moyen de les retrouver : elle ne doit ni en oublier, ni crier au loup, ni
montrer les dépenses d'un autre secteur.
"""
import datetime as dt
import re
import uuid
from types import SimpleNamespace

import pytest

MDP = "motdepasse-tests"
URL = "/depenses/a-verifier"


@pytest.fixture()
def centre(app):
    """Un secteur à part (les autres tests laissent des dépenses), sa
    personne responsable et une subvention à deux lignes de 1 000 €."""
    suf = uuid.uuid4().hex[:8]
    secteur = f"Secteur {suf}"
    with app.app_context():
        from app.extensions import db
        from app.models import LigneBudget, Role, Subvention, User
        email = f"verif-{suf}@test.fr"
        u = User(email=email, nom="Verif", secteur_assigne=secteur)
        u.set_password(MDP)
        u.roles.append(Role.query.filter_by(code="responsable_secteur").one())
        sub = Subvention(nom=f"CAF {suf}", secteur=secteur, annee_exercice=2026)
        db.session.add_all([u, sub])
        db.session.flush()
        lignes = [LigneBudget(subvention_id=sub.id, nature="charge", compte="60", libelle=f"L{i} {suf}",
                              montant_base=1000, montant_reel=1000) for i in range(2)]
        db.session.add_all(lignes)
        db.session.commit()
        ids = [l.id for l in lignes]
        sub_id = sub.id
    client = app.test_client()
    assert client.post("/", data={"email": email, "password": MDP}).status_code == 302
    return SimpleNamespace(app=app, client=client, suf=suf, secteur=secteur, sub=sub_id, lignes=ids)


def _depense(centre, libelle, montant, parts=(), **champs):
    """Écrit directement en base ce que l'ancienne version y laissait."""
    with centre.app.app_context():
        from app.extensions import db
        from app.models import Depense, DepenseAffectation
        dep = Depense(libelle=f"{libelle} {centre.suf}", montant=montant,
                      **{"ligne_budget_id": centre.lignes[0], "date_paiement": dt.date(2026, 3, 1), **champs})
        db.session.add(dep)
        db.session.flush()
        for ligne, part in zip(centre.lignes, parts):
            db.session.add(DepenseAffectation(depense_id=dep.id, subvention_id=centre.sub,
                                              ligne_budget_id=ligne, montant=part))
        db.session.commit()
        return dep.id


def _natures(centre) -> dict[str, list[int]]:
    with centre.app.app_context():
        from app.models import Subvention
        from app.services import depenses_suspectes as ds
        critere = Subvention.secteur == centre.secteur
        listes = {n: [d.id for d in ds.lister(n, critere)] for n in ds.NATURES}
        comptes = ds.compter(critere).par_nature
        assert comptes == {n: len(ids) for n, ids in listes.items() if ids}, "le compteur contredit la liste"
        return listes


def _page(client, url=URL) -> str:
    r = client.get(url)
    assert r.status_code == 200
    return r.get_data(as_text=True)


@pytest.mark.parametrize("montant, parts, attendu", [
    (0, (), "zero"),                     # saisie illisible à la création, ligne de facture
    (0, (0,), "zero"),
    (0, (40,), "zero"),                  # montant illisible lors d'une correction
    (10, (40,), "trop"),                 # 40 corrigé en 10, part restée à 40
    (50, (70, 30), "trop"),
    (-50, (40,), "trop"),                # avoir dont la part est restée positive
    (-50, (-20,), "trop"),
    (100, (40,), "incomplete"),          # 40 corrigé en 100
    (100, (100,), None),
    (100, (70, 30), None),
    (100, (33.33, 66.66), None),         # un centime : arrondi de partage
    (100, (33.34, 66.67), None),
    (0.3, (0.1, 0.2), None),             # 0.1 + 0.2 != 0.3 en virgule flottante
    (0.01, (0.01,), None),               # un centime n'est pas zéro
    (100, (), None),                     # ancienne dépense, comptée à 100 %
    (-50, (-50,), None),                 # avoir en règle
    (-50, (), None),
])
def test_classement(centre, montant, parts, attendu):
    ident = _depense(centre, "Cas", montant, parts)
    natures = _natures(centre)
    assert [n for n, ids in natures.items() if ident in ids] == ([attendu] if attendu else [])


def test_montant_vide_en_base_est_un_zero(centre):
    ident = _depense(centre, "Vide", 0)
    with centre.app.app_context():
        from app.extensions import db
        db.session.execute(db.text("UPDATE depense SET montant = NULL, est_supprimee = NULL WHERE id = :i"), {"i": ident})
        db.session.commit()
    assert _natures(centre)["zero"] == [ident]
    assert f"Vide {centre.suf}" in _page(centre.client)


def test_depense_supprimee_ignoree(centre):
    _depense(centre, "Corbeille", 0, est_supprimee=True)
    assert not any(_natures(centre).values())
    assert "Aucune dépense à vérifier" in _page(centre.client)


def test_plus_gros_ecart_en_premier(centre):
    petit, gros, moyen = (_depense(centre, "E", 10, (p,)) for p in (12, 500, 40))
    assert _natures(centre)["trop"] == [gros, moyen, petit]


def test_la_page_dit_quoi_combien_et_ou_corriger(centre):
    ident = _depense(centre, "Imprimante", 10, (40,), fournisseur="Papeterie", reference_piece="F-12")
    page = _page(centre.client)
    for texte in ("Répartition différente du montant (1)", f"Imprimante {centre.suf}", "Papeterie", "F-12",
                  f"CAF {centre.suf}", "01/03/2026", "10.00", "Répartis : 40.00", "Écart : 30.00",
                  f"/depense/{ident}/edit"):
        assert texte in page, texte
    assert "Montant à 0 €" not in page  # pas de section vide


def test_filtre_par_exercice(centre):
    _depense(centre, "Zero", 0)
    assert f"Zero {centre.suf}" in _page(centre.client, f"{URL}?annee=2026")
    autre = _page(centre.client, f"{URL}?annee=2025")
    assert f"Zero {centre.suf}" not in autre and "Aucune dépense à vérifier" in autre
    assert f"Zero {centre.suf}" in _page(centre.client, f"{URL}?annee=n-importe-quoi")


def test_exercice_archive_reste_controlable(centre):
    _depense(centre, "Ancienne", 0)
    with centre.app.app_context():
        from app.extensions import db
        from app.models import Subvention
        sub = db.session.get(Subvention, centre.sub)
        sub.est_archive, sub.annee_exercice = True, 2019
        db.session.commit()
    page = _page(centre.client, f"{URL}?annee=2019")
    assert f"Ancienne {centre.suf}" in page
    assert re.search(r'<option value="2019" selected', page)


# ---------------------------------------------------------------------------
# Droits
# ---------------------------------------------------------------------------

def test_chacun_son_secteur(centre, app, admin_client):
    _depense(centre, "Privée", 0)
    with app.app_context():
        from app.extensions import db
        from app.models import Role, User
        voisins = []
        for i, secteur in enumerate((f"Voisin {centre.suf}", None)):
            u = User(email=f"voisin{i}-{centre.suf}@test.fr", nom="Voisin", secteur_assigne=secteur)
            u.set_password(MDP)
            u.roles.append(Role.query.filter_by(code="responsable_secteur").one())
            db.session.add(u)
            voisins.append(u.email)
        db.session.commit()
    assert f"Privée {centre.suf}" in _page(centre.client)
    assert f"Privée {centre.suf}" in _page(admin_client)
    for email in voisins:  # autre secteur, puis compte sans secteur
        c = app.test_client()
        assert c.post("/", data={"email": email, "password": MDP}).status_code == 302
        assert f"Privée {centre.suf}" not in _page(c)
        assert "à vérifier avant vos bilans" not in _page(c, "/depenses")


def test_sans_le_droit_de_modifier_pas_de_bouton(centre, app):
    ident = _depense(centre, "Lecture", 0)
    with app.app_context():
        from app.extensions import db
        from app.models import Permission, Role, User
        role = Role(code=f"lecture-{centre.suf}", label="Lecture")
        role.permissions = Permission.query.filter_by(code="depenses:view").all()
        sans = Role(code=f"rien-{centre.suf}", label="Rien")
        db.session.add_all([role, sans])
        for nom, r in (("lit", role), ("rien", sans)):
            u = User(email=f"{nom}-{centre.suf}@test.fr", nom=nom, secteur_assigne=centre.secteur)
            u.set_password(MDP)
            u.roles.append(r)
            db.session.add(u)
        db.session.commit()
    lit, rien = app.test_client(), app.test_client()
    lit.post("/", data={"email": f"lit-{centre.suf}@test.fr", "password": MDP})
    rien.post("/", data={"email": f"rien-{centre.suf}@test.fr", "password": MDP})
    page = _page(lit)
    assert f"Lecture {centre.suf}" in page and f"/depense/{ident}/edit" not in page
    assert "Comment corriger" not in page
    assert rien.get(URL).status_code in (302, 403)
    assert app.test_client().get(URL).status_code == 302


def test_depense_sans_ligne_rattachee_par_sa_part(centre):
    """Même règle que l'ouverture de la dépense : chaque ligne affichée
    s'ouvre, aucun bouton ne mène à un refus."""
    ident = _depense(centre, "Par sa part", 10, (40,), ligne_budget_id=None)
    assert f"/depense/{ident}/edit" in _page(centre.client)
    assert centre.client.get(f"/depense/{ident}/edit").status_code == 200


# ---------------------------------------------------------------------------
# De la liste à la réparation
# ---------------------------------------------------------------------------

def _enregistrer(centre, ident, montant, **extra):
    return centre.client.post(f"/depense/{ident}/edit", data={
        "action": "update", "libelle": f"Corrigée {centre.suf}", "montant": montant, **extra})


@pytest.mark.parametrize("montant, parts, saisie", [
    (0, (), "1.255,50"), (0, (0,), "125"), (0, (40,), "125"),  # la facture donne le montant
    (10, (40,), "10.00"),                                      # rien à changer, juste enregistrer
    (-50, (40,), "-50.00"),
])
def test_une_depense_corrigee_quitte_la_liste(centre, montant, parts, saisie):
    ident = _depense(centre, "Reparer", montant, parts)
    assert any(ident in ids for ids in _natures(centre).values())
    assert _enregistrer(centre, ident, saisie).status_code == 302
    assert not any(_natures(centre).values())


def test_depense_partagee_reparee_par_l_ecran_de_repartition(centre):
    ident = _depense(centre, "Partagee", 50, (70, 30))
    page = _enregistrer(centre, ident, "50.00").get_data(as_text=True)
    parts = re.findall(r'name="(part_\d+)"[^>]*value="([\d.]+)"', page, re.S)
    assert [v for _n, v in parts] == ["35.00", "15.00"]
    assert _natures(centre)["trop"] == [ident]  # rien d'écrit avant la réponse
    _enregistrer(centre, ident, "50.00", repartition_confirmee="1", **dict(parts))
    assert not any(_natures(centre).values())


def test_repartition_incomplete_completee(centre):
    ident = _depense(centre, "Incomplete", 100, (40,))
    with centre.app.app_context():
        from app.models import DepenseAffectation
        aff = DepenseAffectation.query.filter_by(depense_id=ident).one().id
    centre.client.post(f"/depense/{ident}/edit", data={
        "action": "update_affectation", "affectation_id": aff, "montant": "100"})
    assert not any(_natures(centre).values())


# ---------------------------------------------------------------------------
# On la trouve sans la chercher
# ---------------------------------------------------------------------------

def test_alerte_sur_la_liste_et_retour_depuis_la_depense(centre):
    assert "à vérifier avant vos bilans" not in _page(centre.client, "/depenses")
    saine = _depense(centre, "Saine", 100, (100,))
    assert URL not in _page(centre.client, f"/depense/{saine}/edit")

    _depense(centre, "Incomplete", 100, (40,))  # peut-être voulue : pas d'alerte
    liste = _page(centre.client, "/depenses")
    assert "à vérifier avant vos bilans" not in liste and URL in liste

    _depense(centre, "Zero", 0)
    assert "1 dépense à vérifier avant vos bilans" in _page(centre.client, "/depenses")
    _depense(centre, "Trop", 10, (40,))
    assert "2 dépenses à vérifier avant vos bilans" in _page(centre.client, "/depenses")
    assert "Dépenses à vérifier (2)" in _page(centre.client, f"/depense/{saine}/edit")


def test_longue_liste_annoncee_et_sans_requete_par_depense(centre):
    from test_requetes_budget import _compter
    _depense(centre, "N", 10, (40,))
    centre.client.get(URL)
    with _compter(centre.app) as vues:
        centre.client.get(URL)
    avant = len(vues)
    for _ in range(104):
        _depense(centre, "N", 10, (40,))
    with _compter(centre.app) as vues:
        page = _page(centre.client)
    assert len(vues) == avant
    assert "Répartition différente du montant (105)" in page
    assert "Seules les 100 premières sont affichées" in page
    assert page.count("Corriger : ") == 100
