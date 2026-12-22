"""Les pages budget ne doivent plus interroger la base dépense par dépense.

Mesuré en décembre 2026 sur 5 000 dépenses : plus de 6 000 requêtes pour
afficher un bilan (2,6 s), et 13 s chacun à trois personnes en même temps.
Un temps dépend de la machine ; un nombre de requêtes, non. On vérifie donc
que ce nombre ne grandit pas quand on ajoute des subventions et des dépenses.
"""
import datetime as dt
import uuid
from contextlib import contextmanager

import pytest

ANNEE = 2026
SECTEUR = "Numérique"

PAGES = [
    "/bilan", "/bilan/export.xlsx", "/stats", "/stats-bilans", "/comparaison", "/direction/pilotage",
    "/depense/nouvelle", "/depenses", "/projets", "/projets/export.xlsx", "/documents", "/tresorerie",
    f"/finance?secteur={SECTEUR}&year={ANNEE}", "/dashboard",
]


@contextmanager
def _compter(app):
    from sqlalchemy import event
    from app.extensions import db
    with app.app_context():
        moteur = db.engine
    vues = []

    def noter(_c, _cu, requete, *_reste):
        vues.append(requete)

    event.listen(moteur, "before_cursor_execute", noter)
    try:
        yield vues
    finally:
        event.remove(moteur, "before_cursor_execute", noter)


def _remplir(app, nb_subventions: int, projet_id: int | None = None) -> int:
    """Des subventions à deux lignes, trois dépenses par ligne (deux
    affectées, une ancienne sans affectation), rattachées à un projet."""
    suf = uuid.uuid4().hex[:6]
    with app.app_context():
        from app.extensions import db
        from app.models import Depense, DepenseAffectation, LigneBudget, Projet, Subvention, SubventionProjet
        if projet_id is None:
            projet = Projet(nom=f"Perf {suf}", secteur=SECTEUR)
            db.session.add(projet)
            db.session.flush()
            projet_id = projet.id
        for i in range(nb_subventions):
            sub = Subvention(nom=f"Perf {suf} {i}", secteur=SECTEUR, annee_exercice=ANNEE, montant_recu=500)
            db.session.add(sub)
            db.session.flush()
            db.session.add(SubventionProjet(projet_id=projet_id, subvention_id=sub.id))
            for j in range(2):
                ligne = LigneBudget(subvention_id=sub.id, nature="charge", compte="60", libelle=f"L{j}",
                                    montant_base=100, montant_reel=100)
                db.session.add(ligne)
                db.session.flush()
                for k in range(3):
                    dep = Depense(ligne_budget_id=ligne.id, libelle=f"D{k} {suf}", montant=10,
                                  date_paiement=dt.date(ANNEE, 3, 1))
                    db.session.add(dep)
                    db.session.flush()
                    if k:
                        db.session.add(DepenseAffectation(depense_id=dep.id, subvention_id=sub.id,
                                                          ligne_budget_id=ligne.id, montant=10))
        db.session.commit()
    return projet_id


def test_le_nombre_de_requetes_ne_suit_pas_le_nombre_de_depenses(app, admin_client):
    projet_id = _remplir(app, 2)
    pages = [*PAGES, f"/projets/{projet_id}"]

    def releve():
        nombres = {}
        for page in pages:
            admin_client.get(page)  # caches chauds : on compare ce qui est comparable
            with _compter(app) as vues:
                reponse = admin_client.get(page)
            assert reponse.status_code == 200, (page, reponse.status_code)
            nombres[page] = len(vues)
        return nombres

    avant = releve()
    _remplir(app, 12, projet_id)  # 24 lignes et 72 dépenses de plus
    apres = releve()
    # Tolérance : les projets et finances gardent quelques requêtes par
    # subvention, jamais par ligne (24) ni par dépense (72).
    fautives = {p: (avant[p], apres[p]) for p in pages if apres[p] - avant[p] > 14}
    assert not fautives, f"requêtes avant/après par page : {fautives}"


def test_les_totaux_sont_les_memes_charges_par_lots_ou_un_par_un(app):
    projet_id = _remplir(app, 3)
    with app.app_context():
        from app.extensions import db
        from app.models import Depense, LigneBudget, Projet, Subvention, SubventionProjet
        from app.services.engagements import (
            lignes_avec_engage, projets_avec_engage, subventions_avec_imputations)

        ids = [s for (s,) in db.session.query(SubventionProjet.subvention_id).filter_by(projet_id=projet_id)]
        # Une dépense supprimée et un avoir : les cas où un total se trompe.
        ligne = LigneBudget.query.filter_by(subvention_id=ids[0]).first()
        ligne.depenses[1].est_supprimee = True
        db.session.add(Depense(ligne_budget_id=ligne.id, libelle="Avoir", montant=-4))
        db.session.commit()

        def lire(avec_options: bool):
            db.session.expunge_all()
            subs = Subvention.query.filter(Subvention.id.in_(ids)).order_by(Subvention.id)
            lignes = LigneBudget.query.filter(LigneBudget.subvention_id.in_(ids)).order_by(LigneBudget.id)
            projet = Projet.query.filter_by(id=projet_id)
            if avec_options:
                resultat = [[l.engage for l in lignes.options(*lignes_avec_engage())]]
                db.session.expunge_all()
                subs = subs.options(*subventions_avec_imputations())
            else:
                resultat = [[l.engage for l in lignes]]
            resultat.append([(s.total_engage, s.total_reste, s.total_impute_affectations) for s in subs])
            db.session.expunge_all()
            if avec_options:
                projet = projet.options(*projets_avec_engage())
            p = projet.one()
            resultat.append((p.total_engage, p.total_reste, p.total_recu))
            return resultat

        un_par_un, par_lots = lire(False), lire(True)
        assert par_lots == un_par_un
        assert un_par_un[2][0] == 166.0  # 18 dépenses de 10 €, une supprimée, un avoir de 4 €


@pytest.mark.parametrize("fonction", ["lignes_avec_engage", "subventions_avec_imputations", "projets_avec_engage"])
def test_apres_chargement_les_totaux_ne_requetent_plus(app, fonction):
    projet_id = _remplir(app, 3)
    with app.app_context():
        from app.extensions import db
        from app.models import LigneBudget, Projet, Subvention, SubventionProjet
        from app.services import engagements

        ids = [s for (s,) in db.session.query(SubventionProjet.subvention_id).filter_by(projet_id=projet_id)]
        options = getattr(engagements, fonction)()
        db.session.expunge_all()
        if fonction == "lignes_avec_engage":
            objets = LigneBudget.query.filter(LigneBudget.subvention_id.in_(ids)).options(*options).all()
            champs = ("engage", "reste")
        elif fonction == "projets_avec_engage":
            objets = Projet.query.filter_by(id=projet_id).options(*options).all()
            champs = ("total_engage", "total_reste", "total_recu", "total_reel_lignes")
        else:
            objets = Subvention.query.filter(Subvention.id.in_(ids)).options(*options).all()
            champs = ("total_engage", "total_reste", "total_impute_affectations", "reste_imputable")
    with app.app_context(), _compter(app) as vues:
        for objet in objets:
            for champ in champs:
                getattr(objet, champ)
    assert vues == []
